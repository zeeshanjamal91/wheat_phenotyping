"""Step 3, stage 5: load long-format traits from the local FIP Parquet shards.

Run from the repo root:  python -m src.ingestion.load_traits
Safe to re-run: existing trait observations are left unchanged.
Never reads or loads any *_blue or *_heritability column.
"""
import math
import time
from collections import defaultdict

import pyarrow.parquet as pq
from psycopg.types.json import Jsonb

from src.ingestion.load_images import sanitize_json
from src.ingestion.load_plots import SOURCE_ID, connect, verify_shards

TIME_SERIES_TRAITS = ("canopy_cover", "height", "spike_count", "senescence")
SCALAR_TRAITS = ("heading", "height_final", "yield", "yield_adjusted", "protein")
NON_NEGATIVE_TRAITS = frozenset({"yield", "yield_adjusted", "spike_count"})


def trait_columns(trait_name, is_time_series):
    if is_time_series:
        return [
            "plot_uid",
            f"{trait_name}_values",
            f"{trait_name}_dates",
            f"{trait_name}_method_id",
            f"{trait_name}_method_name",
            f"{trait_name}_si_unit",
        ]
    return [
        "plot_uid",
        f"{trait_name}_value",
        f"{trait_name}_date",
        f"{trait_name}_method_id",
        f"{trait_name}_method_name",
        f"{trait_name}_si_unit",
    ]


def normalize_unit(trait_name, source_unit):
    if trait_name == "canopy_cover":
        return "fraction"
    return source_unit


def _validate_observation(trait_name, observed_at, value, unit, method_id):
    """Return a quarantine reason string if invalid, else None."""
    if trait_name.endswith("_blue"):
        return "_blue trait disallowed"
    if method_id is None:
        return "missing method_id"
    if not unit:
        return "missing unit"
    try:
        fval = float(value)
    except (TypeError, ValueError):
        return "non-numeric value"
    if not math.isfinite(fval):
        return "non-finite value"
    if trait_name == "canopy_cover" and not (0.0 <= fval <= 1.0):
        return "canopy_cover out of [0, 1]"
    if trait_name in NON_NEGATIVE_TRAITS and fval < 0.0:
        return f"negative {trait_name} value"
    return None


def transform_trait_rows(trait_name, rows, plot_ids, is_time_series):
    """Validate and unpivot rows for one trait in one shard.

    Returns (valid_rows, rejected_rows, stats).
    Each valid row is (plot_id, source_id, trait_name, observed_at, obs_seq, value, unit, method_id, method_name).
    Repeats of the same (plot_id, trait_name, observed_at, method_id) are sorted ascending by value
    and numbered obs_seq = 1, 2, ... deterministically.
    """
    good_grouped = defaultdict(list)  # (plot_id, observed_at, method_id, method_name, unit) -> [float]
    bad = []
    rows_read = 0
    null_values = 0
    null_dates = 0

    for row in rows:
        plot_uid = row["plot_uid"]
        method_id = row[f"{trait_name}_method_id"]
        method_name = row[f"{trait_name}_method_name"]
        unit = normalize_unit(trait_name, row[f"{trait_name}_si_unit"])
        plot_id = plot_ids.get(plot_uid)

        if is_time_series:
            values = row[f"{trait_name}_values"] or []
            dates = row[f"{trait_name}_dates"] or []
            if plot_id is None:
                if values or dates:
                    rows_read += len(values)
                    bad.append((
                        f"{plot_uid}:{trait_name}",
                        "unknown plot_uid",
                        {"plot_uid": plot_uid, "trait_name": trait_name, "n_values": len(values)},
                    ))
                continue
            if len(values) != len(dates):
                rows_read += max(len(values), len(dates))
                bad.append((
                    f"{plot_uid}:{trait_name}",
                    "mismatched values and dates length",
                    {
                        "plot_uid": plot_uid,
                        "trait_name": trait_name,
                        "len_values": len(values),
                        "len_dates": len(dates),
                    },
                ))
                continue
            for idx, (val, obs_date) in enumerate(zip(values, dates)):
                rows_read += 1
                if val is None or obs_date is None:
                    if val is None:
                        null_values += 1
                    if obs_date is None:
                        null_dates += 1
                    if val is None:
                        continue
                reason = _validate_observation(trait_name, obs_date, val, unit, method_id)
                if reason:
                    bad.append((
                        f"{plot_uid}:{trait_name}:{obs_date}:{idx}",
                        reason,
                        {
                            "plot_uid": plot_uid,
                            "trait_name": trait_name,
                            "observed_at": obs_date,
                            "idx": idx,
                            "value": val,
                            "unit": unit,
                            "method_id": method_id,
                        },
                    ))
                    continue
                key = (plot_id, obs_date, int(method_id), method_name, unit)
                good_grouped[key].append(float(val))
        else:
            val = row[f"{trait_name}_value"]
            obs_date = row[f"{trait_name}_date"]
            if val is None:
                continue
            rows_read += 1
            if plot_id is None:
                bad.append((
                    f"{plot_uid}:{trait_name}",
                    "unknown plot_uid",
                    {"plot_uid": plot_uid, "trait_name": trait_name, "observed_at": obs_date, "value": val},
                ))
                continue
            reason = _validate_observation(trait_name, obs_date, val, unit, method_id)
            if reason:
                bad.append((
                    f"{plot_uid}:{trait_name}:{obs_date}",
                    reason,
                    {
                        "plot_uid": plot_uid,
                        "trait_name": trait_name,
                        "observed_at": obs_date,
                        "value": val,
                        "unit": unit,
                        "method_id": method_id,
                    },
                ))
                continue
            key = (plot_id, obs_date, int(method_id), method_name, unit)
            good_grouped[key].append(float(val))

    # Deterministic obs_seq: sort repeated values ascending within each (plot_id, trait, date, method)
    grouped_by_key = defaultdict(list)
    for (plot_id, obs_date, method_id, method_name, unit), vals in good_grouped.items():
        for v in vals:
            grouped_by_key[(plot_id, obs_date, method_id)].append((v, unit, method_name))

    valid_rows = []
    for (plot_id, obs_date, method_id), entries in grouped_by_key.items():
        entries.sort(key=lambda item: item[0])
        for seq, (fval, unit, method_name) in enumerate(entries, start=1):
            valid_rows.append(
                (plot_id, SOURCE_ID, trait_name, obs_date, seq, fval, unit, method_id, method_name)
            )

    stats = {
        "rows_read": rows_read,
        "valid": len(valid_rows),
        "rejected": len(bad),
        "null_values": null_values,
        "null_dates": null_dates,
    }
    return valid_rows, bad, stats


CREATE_TMP_TRAIT = """
CREATE TEMP TABLE tmp_trait (
    plot_id     bigint NOT NULL,
    source_id   text NOT NULL,
    trait_name  text NOT NULL,
    observed_at date,
    obs_seq     smallint NOT NULL,
    value       double precision NOT NULL,
    unit        text NOT NULL,
    method_id   integer NOT NULL,
    method_name text
) ON COMMIT DROP
"""

INSERT_TRAITS = """
INSERT INTO curated.trait (
    plot_id, source_id, trait_name, observed_at, obs_seq, value, unit, method_id, method_name
)
SELECT plot_id, source_id, trait_name, observed_at, obs_seq, value, unit, method_id, method_name
FROM tmp_trait
ON CONFLICT (plot_id, trait_name, observed_at, method_id, obs_seq) DO NOTHING
"""


def run_load(conn, paths, run_id):
    plot_ids = dict(
        conn.execute(
            "SELECT source_plot_uid, plot_id FROM curated.plot WHERE source_id = %s",
            (SOURCE_ID,),
        ).fetchall()
    )
    if not plot_ids:
        raise RuntimeError(f"No plots found in curated.plot for source_id={SOURCE_ID!r}")

    all_traits = [(t, True) for t in TIME_SERIES_TRAITS] + [(t, False) for t in SCALAR_TRAITS]
    total_read = 0
    all_rejected = []
    null_counts = {t: {"null_values": 0, "null_dates": 0} for t in TIME_SERIES_TRAITS}

    with conn.transaction(), conn.cursor() as cur:
        cur.execute(CREATE_TMP_TRAIT)
        with cur.copy(
            "COPY tmp_trait (plot_id, source_id, trait_name, observed_at, obs_seq, value, unit, method_id, method_name) FROM STDIN"
        ) as copy:
            for path in paths:
                for trait_name, is_ts in all_traits:
                    cols = trait_columns(trait_name, is_ts)
                    rows = pq.read_table(path, columns=cols).to_pylist()
                    good, bad, st = transform_trait_rows(trait_name, rows, plot_ids, is_ts)
                    total_read += st["rows_read"]
                    all_rejected.extend(bad)
                    if is_ts:
                        null_counts[trait_name]["null_values"] += st["null_values"]
                        null_counts[trait_name]["null_dates"] += st["null_dates"]
                    for rec in good:
                        copy.write_row(rec)
                    del rows, good

        cur.execute(INSERT_TRAITS)
        inserted = cur.rowcount

        for key, reason, payload in all_rejected:
            cur.execute(
                "INSERT INTO ops.quarantine (run_id, entity, record_key, reason, payload) "
                "VALUES (%s, 'trait', %s, %s, %s)",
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
        "rejected": len(all_rejected),
        "null_counts": null_counts,
    }


def main(dbname=None):
    t0 = time.perf_counter()
    paths, _, checksum = verify_shards()

    with connect(dbname=dbname) as conn:
        run_id = conn.execute(
            "INSERT INTO ops.ingestion_run (source_id, job, status, checksum) "
            "VALUES (%s, 'load_traits', 'running', %s) RETURNING run_id",
            (SOURCE_ID, checksum),
        ).fetchone()[0]
        try:
            stats = run_load(conn, paths, run_id)
        except Exception as exc:
            conn.execute(
                "UPDATE ops.ingestion_run SET status = 'failed', "
                "finished_at = clock_timestamp(), error = %s WHERE run_id = %s",
                (str(exc), run_id),
            )
            raise

        per_trait = conn.execute(
            "SELECT trait_name, unit, count(*) FROM curated.trait "
            "GROUP BY trait_name, unit ORDER BY trait_name"
        ).fetchall()
        total_traits = sum(c for _, _, c in per_trait)
        db_bytes = conn.execute("SELECT pg_database_size(current_database())").fetchone()[0]

    elapsed = time.perf_counter() - t0
    print(
        f"run {run_id} ({elapsed:.2f}s): read={stats['rows_read']} "
        f"inserted={stats['inserted']} rejected={stats['rejected']}"
    )
    print("time-series nulls:", stats["null_counts"])
    for name, unit, count in per_trait:
        print(f"  {name:16s} unit={unit:10s} count={count}")
    print(f"curated.trait total={total_traits} db_size={db_bytes / (1024 * 1024):.2f} MiB")


if __name__ == "__main__":
    main()
