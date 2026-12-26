"""Step 3, stage 4: load aligned inner-plot images from local FIP Parquet shards.

Run from the repo root:  python -m src.ingestion.load_images
Safe to re-run: inserts new images and fills local_path/checksum_sha256 only
when a verified local file now exists and differs from the stored values.
"""
import hashlib
import json
import math
import re
import time
from datetime import datetime
from pathlib import Path

import pyarrow.parquet as pq
from psycopg.types.json import Jsonb

from src.ingestion.load_plots import SOURCE_ID, connect, verify_shards

COLUMNS = ["plot_uid", "inner_plot_images", "alignment_dates", "alignment_times"]
MANIFESTS = (
    Path("manifests/audit_downloads.jsonl"),
    Path("manifests/subsets_downloads.jsonl"),
)
FILENAME_TS_RE = re.compile(r"_(\d{8})_(\d{6})\.png$")
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


def sanitize_json(obj):
    """Recursively convert NaN/Infinity floats to None and dates/times to ISO strings."""
    if isinstance(obj, float):
        return obj if math.isfinite(obj) else None
    if isinstance(obj, dict):
        return {str(k): sanitize_json(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [sanitize_json(v) for v in obj]
    if hasattr(obj, "isoformat"):
        return obj.isoformat()
    return obj


def parse_filename_timestamp(uri):
    """Parse naive capture datetime from a FIP PNG filename."""
    name = uri.rsplit("/", 1)[-1]
    match = FILENAME_TS_RE.search(name)
    if not match:
        raise ValueError(f"cannot parse timestamp from filename: {name}")
    return datetime.strptime(match.group(1) + match.group(2), "%Y%m%d%H%M%S")


def load_local_manifest(manifests=MANIFESTS):
    """Build {object_uri: {'local_path': str, 'sha256': str}} from local JSONL manifests.

    Later manifests override earlier ones when the same URL appears in both.
    """
    index = {}
    for path in manifests:
        if not path.is_file():
            continue
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            entry = json.loads(line)
            if entry.get("source") != SOURCE_ID:
                continue
            url = entry.get("url")
            local_path = entry.get("local_path")
            sha256 = entry.get("sha256")
            if url and local_path and str(local_path).endswith(".png"):
                index[url] = {"local_path": str(local_path), "sha256": str(sha256 or "")}
    return index


def verify_local_file(entry):
    """Return (local_path, sha256, mismatch_reason) for a manifest entry.

    Hashes the local file on disk and compares against the manifest checksum.
    Returns (None, None, None) if the file does not exist locally.
    Returns (None, None, reason) on checksum format error or mismatch.
    """
    if not entry:
        return None, None, None
    local_path = Path(entry["local_path"])
    if not local_path.is_file():
        return None, None, None
    expected = entry.get("sha256", "").lower()
    if not SHA256_RE.match(expected):
        return None, None, f"invalid manifest sha256: {expected!r}"
    with local_path.open("rb") as handle:
        actual = hashlib.file_digest(handle, "sha256").hexdigest()
    if actual != expected:
        return (
            None,
            None,
            f"local file checksum mismatch (expected={expected}, actual={actual})",
        )
    return entry["local_path"], actual, None


def transform_shard_rows(rows, plot_ids, local_manifest, seen_global=None, local_cache=None):
    """Validate one shard's image rows.

    Returns (valid_rows, rejected_rows, duplicates_collapsed, rows_read).
    Each valid row is (plot_id, source_id, captured_at, object_uri, local_path, sha256).
    Each rejected row is (record_key, reason, payload_dict).
    """
    if seen_global is None:
        seen_global = {}
    if local_cache is None:
        local_cache = {}
    good, bad = [], []
    duplicates_collapsed = 0
    rows_read = 0

    for row in rows:
        plot_uid = row["plot_uid"]
        uris = row["inner_plot_images"] or []
        dates = row["alignment_dates"] or []
        times = row["alignment_times"] or []
        rows_read += len(uris)

        plot_id = plot_ids.get(plot_uid)
        if plot_id is None:
            bad.append((str(plot_uid), "unknown plot_uid", {"plot_uid": plot_uid, "n_images": len(uris)}))
            continue

        if len(uris) != len(dates) or len(uris) != len(times):
            bad.append((
                str(plot_uid),
                "alignment array length mismatch",
                {
                    "plot_uid": plot_uid,
                    "len_inner_plot_images": len(uris),
                    "len_alignment_dates": len(dates),
                    "len_alignment_times": len(times),
                },
            ))
            continue

        seen_plot = set()
        for idx, (uri, adate, atime) in enumerate(zip(uris, dates, times)):
            if not uri:
                bad.append((f"{plot_uid}[{idx}]", "missing object_uri", {"plot_uid": plot_uid, "idx": idx}))
                continue

            if uri in seen_plot:
                duplicates_collapsed += 1
                continue

            try:
                captured_at = parse_filename_timestamp(uri)
            except ValueError as exc:
                bad.append((uri, str(exc), {"plot_uid": plot_uid, "object_uri": uri}))
                continue

            if adate is None or atime is None:
                bad.append((
                    uri,
                    "missing alignment date or time",
                    {"plot_uid": plot_uid, "object_uri": uri, "alignment_date": adate, "alignment_time": atime},
                ))
                continue

            date_ok = captured_at.date() == adate
            time_ok = captured_at.time() == atime
            if not date_ok or not time_ok:
                if not date_ok and not time_ok:
                    reason = "filename timestamp disagrees with alignment_dates and alignment_times"
                elif not date_ok:
                    reason = "filename date disagrees with alignment_dates"
                else:
                    reason = "filename time disagrees with alignment_times"
                bad.append((
                    uri,
                    reason,
                    {
                        "plot_uid": plot_uid,
                        "object_uri": uri,
                        "filename_timestamp": captured_at,
                        "alignment_date": adate,
                        "alignment_time": atime,
                    },
                ))
                continue

            prev_plot = seen_global.get(uri)
            if prev_plot is not None and prev_plot != plot_uid:
                bad.append((
                    uri,
                    "duplicate object_uri across plots",
                    {"plot_uid": plot_uid, "previous_plot_uid": prev_plot, "object_uri": uri},
                ))
                continue

            if uri in local_cache:
                local_path, checksum, chk_err = local_cache[uri]
            else:
                local_path, checksum, chk_err = verify_local_file(local_manifest.get(uri))
                local_cache[uri] = (local_path, checksum, chk_err)
                if chk_err:
                    entry = local_manifest.get(uri, {})
                    bad.append((
                        uri,
                        chk_err,
                        {"plot_uid": plot_uid, "object_uri": uri, "local_path": entry.get("local_path")},
                    ))

            seen_plot.add(uri)
            seen_global[uri] = plot_uid
            good.append((plot_id, SOURCE_ID, captured_at, uri, local_path, checksum))

    return good, bad, duplicates_collapsed, rows_read


CREATE_TMP_IMAGE = """
CREATE TEMP TABLE tmp_image (
    plot_id         bigint NOT NULL,
    source_id       text NOT NULL,
    captured_at     timestamp NOT NULL,
    object_uri      text NOT NULL,
    local_path      text,
    checksum_sha256 text
) ON COMMIT DROP
"""

UPSERT_IMAGES = """
INSERT INTO curated.image (
    plot_id, source_id, captured_at, object_uri, local_path, checksum_sha256
)
SELECT plot_id, source_id, captured_at, object_uri, local_path, checksum_sha256
FROM tmp_image
ON CONFLICT (object_uri) DO UPDATE
SET local_path = EXCLUDED.local_path,
    checksum_sha256 = EXCLUDED.checksum_sha256
WHERE EXCLUDED.local_path IS NOT NULL
  AND (curated.image.local_path, curated.image.checksum_sha256)
      IS DISTINCT FROM (EXCLUDED.local_path, EXCLUDED.checksum_sha256)
RETURNING (xmax = 0) AS is_inserted
"""


def run_load(conn, paths, run_id, local_manifest):
    plot_ids = dict(
        conn.execute(
            "SELECT source_plot_uid, plot_id FROM curated.plot WHERE source_id = %s",
            (SOURCE_ID,),
        ).fetchall()
    )
    if not plot_ids:
        raise RuntimeError(f"No plots found in curated.plot for source_id={SOURCE_ID!r}")

    seen_global = {}
    local_cache = {}
    total_read = 0
    total_collapsed = 0
    all_rejected = []

    with conn.transaction(), conn.cursor() as cur:
        cur.execute(CREATE_TMP_IMAGE)
        with cur.copy(
            "COPY tmp_image (plot_id, source_id, captured_at, object_uri, local_path, checksum_sha256) FROM STDIN"
        ) as copy:
            for path in paths:
                rows = pq.read_table(path, columns=COLUMNS).to_pylist()
                good, bad, collapsed, n_read = transform_shard_rows(
                    rows, plot_ids, local_manifest, seen_global, local_cache
                )
                total_read += n_read
                total_collapsed += collapsed
                all_rejected.extend(bad)
                for rec in good:
                    copy.write_row(rec)
                del rows, good

        cur.execute(UPSERT_IMAGES)
        flags = cur.fetchall()
        inserted = sum(1 for (is_ins,) in flags if is_ins)
        updated = len(flags) - inserted

        for key, reason, payload in all_rejected:
            cur.execute(
                "INSERT INTO ops.quarantine (run_id, entity, record_key, reason, payload) "
                "VALUES (%s, 'image', %s, %s, %s)",
                (run_id, key, reason, Jsonb(sanitize_json(payload))),
            )

        cur.execute(
            "UPDATE ops.ingestion_run SET status = 'succeeded', finished_at = clock_timestamp(), "
            "rows_read = %s, rows_inserted = %s, rows_rejected = %s WHERE run_id = %s",
            (total_read, inserted, len(all_rejected), run_id),
        )

    return {
        "rows_read": total_read,
        "inserted": inserted,
        "updated": updated,
        "duplicates_collapsed": total_collapsed,
        "rejected": len(all_rejected),
    }


def main(dbname=None):
    t0 = time.perf_counter()
    paths, _, checksum = verify_shards()
    local_manifest = load_local_manifest()

    with connect(dbname=dbname) as conn:
        run_id = conn.execute(
            "INSERT INTO ops.ingestion_run (source_id, job, status, checksum) "
            "VALUES (%s, 'load_images', 'running', %s) RETURNING run_id",
            (SOURCE_ID, checksum),
        ).fetchone()[0]
        try:
            stats = run_load(conn, paths, run_id, local_manifest)
        except Exception as exc:
            conn.execute(
                "UPDATE ops.ingestion_run SET status = 'failed', "
                "finished_at = clock_timestamp(), error = %s WHERE run_id = %s",
                (str(exc), run_id),
            )
            raise

        total_imgs, with_local, with_sha = conn.execute(
            "SELECT count(*), count(local_path), count(checksum_sha256) FROM curated.image"
        ).fetchone()
        db_bytes = conn.execute("SELECT pg_database_size(current_database())").fetchone()[0]

    elapsed = time.perf_counter() - t0
    print(
        f"run {run_id} ({elapsed:.2f}s): read={stats['rows_read']} "
        f"inserted={stats['inserted']} updated={stats['updated']} "
        f"duplicates_collapsed={stats['duplicates_collapsed']} rejected={stats['rejected']}"
    )
    print(
        f"curated.image total={total_imgs} local_path={with_local} "
        f"checksum_sha256={with_sha} db_size={db_bytes / (1024 * 1024):.2f} MiB"
    )


if __name__ == "__main__":
    main()
