"""Step 4: load daily NASA POWER weather for the eschikon site.

Run from the repo root:  python -m src.ingestion.load_nasa_power
Safe to re-run:
- Cached season JSONs under data/raw/nasa_power/ are validated (coordinates,
  parameters, time standard, date range, and SHA-256 against manifest) and never
  re-requested from the network.
- Rows are stored in curated.weather_daily under source_id='nasa_power', never
  overwriting FIP ('hf_fip1') rows.
"""
import argparse
import hashlib
import json
import math
import time
from datetime import date, datetime, timezone
from pathlib import Path

import httpx

from src.ingestion.load_plots import SITE_ID, connect

SOURCE_ID = "nasa_power"
SOURCE_NAME = "NASA POWER Daily API v2"
SOURCE_LICENSE = "NASA Open Data / Public Domain"
SOURCE_URI = "https://power.larc.nasa.gov/api/temporal/daily/point"
VERSION = "POWER Daily API v2 (community=AG, LST)"
COMMUNITY = "AG"
TIME_STANDARD = "LST"

CACHE_DIR = Path("data/raw/nasa_power")
MANIFEST_PATH = Path("manifests/nasa_power_downloads.jsonl")

# (nasa_param, (curated_variable, unit))
PARAM_MAP = (
    ("T2M", ("air_temp_200cm_mean", "degC")),
    ("T2M_MAX", ("air_temp_200cm_max", "degC")),
    ("T2M_MIN", ("air_temp_200cm_min", "degC")),
    ("RH2M", ("air_rh_200cm_mean", "%")),
    ("PRECTOTCORR", ("precipitation_sum", "mm/day")),
    ("ALLSKY_SFC_SW_DWN", ("solar_irradiance_mj_m2_day", "MJ/m^2/day")),
)
PARAMETERS = tuple(p for p, _ in PARAM_MAP)
RETRYABLE_STATUS_CODES = frozenset({429, 500, 502, 503, 504})


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def load_manifest(manifest_path=MANIFEST_PATH):
    """Load manifest entries keyed by local_path (prevents duplicate entries)."""
    entries = {}
    if not manifest_path.is_file():
        return entries
    for line in manifest_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        obj = json.loads(line)
        entries[obj["local_path"]] = obj
    return entries


def save_manifest(entries, manifest_path=MANIFEST_PATH):
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    with manifest_path.open("w", encoding="utf-8") as handle:
        for key in sorted(entries.keys()):
            handle.write(json.dumps(entries[key], ensure_ascii=False) + "\n")


def build_request_url(lat, lon, start_ymd, end_ymd):
    params = ",".join(PARAMETERS)
    return (
        f"{SOURCE_URI}?parameters={params}&community={COMMUNITY}"
        f"&longitude={lon}&latitude={lat}&start={start_ymd}&end={end_ymd}"
        f"&format=JSON&time-standard={TIME_STANDARD}"
    )


def validate_nasa_payload(payload, *, lat, lon, start_ymd, end_ymd):
    """Verify cached/fetched NASA POWER JSON matches requested coords, params, TZ, and dates."""
    if not isinstance(payload, dict):
        raise ValueError("NASA POWER payload is not a JSON object")

    header = payload.get("header") or {}
    if header.get("time_standard") != TIME_STANDARD:
        raise ValueError(
            f"time_standard mismatch: expected {TIME_STANDARD!r}, got {header.get('time_standard')!r}"
        )
    if str(header.get("start")) != start_ymd or str(header.get("end")) != end_ymd:
        raise ValueError(
            f"date range mismatch: expected {start_ymd}..{end_ymd}, "
            f"got {header.get('start')}..{header.get('end')}"
        )

    coords = (payload.get("geometry") or {}).get("coordinates") or []
    if len(coords) < 2:
        raise ValueError(f"missing geometry.coordinates in NASA POWER payload: {coords!r}")
    ret_lon, ret_lat = float(coords[0]), float(coords[1])
    if abs(ret_lat - lat) > 0.01 or abs(ret_lon - lon) > 0.01:
        raise ValueError(
            f"coordinate mismatch: requested ({lat}, {lon}), cached ({ret_lat}, {ret_lon})"
        )

    param_dict = (payload.get("properties") or {}).get("parameter") or {}
    missing_params = [p for p in PARAMETERS if p not in param_dict]
    if missing_params:
        raise ValueError(f"missing requested parameters in payload: {missing_params}")


def fetch_with_backoff(client, url, *, max_attempts=3, base_delay=1.0, sleep_fn=time.sleep):
    """GET url with exponential backoff on transient HTTP/transport failures."""
    last_exc = None
    for attempt in range(1, max_attempts + 1):
        try:
            resp = client.get(url, follow_redirects=True)
            if resp.status_code in RETRYABLE_STATUS_CODES:
                raise httpx.HTTPStatusError(
                    f"Retryable HTTP {resp.status_code}", request=resp.request, response=resp
                )
            resp.raise_for_status()
            return resp.content, str(resp.url)
        except (httpx.TransportError, httpx.HTTPStatusError) as exc:
            if isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code not in RETRYABLE_STATUS_CODES:
                raise
            last_exc = exc
            if attempt == max_attempts:
                break
            sleep_fn(base_delay * (2 ** (attempt - 1)))
    raise RuntimeError(f"NASA POWER request failed after {max_attempts} attempts: {last_exc}") from last_exc


def fetch_or_load_window(
    client,
    *,
    lat,
    lon,
    start_ymd,
    end_ymd,
    cache_dir=CACHE_DIR,
    manifest_path=MANIFEST_PATH,
    max_attempts=3,
    base_delay=1.0,
    sleep_fn=time.sleep,
):
    """Return (payload_dict, sha256, cache_hit) for one seasonal window.

    Raises RuntimeError on manifest SHA-256 mismatch or cached metadata mismatch.
    """
    cache_dir.mkdir(parents=True, exist_ok=True)
    cache_path = cache_dir / f"{SITE_ID}_{start_ymd}_{end_ymd}.json"
    rel_path = str(cache_path)
    entries = load_manifest(manifest_path)
    existing_entry = entries.get(rel_path)

    url = build_request_url(lat, lon, start_ymd, end_ymd)

    if cache_path.is_file():
        raw_bytes = cache_path.read_bytes()
        actual_sha = hashlib.sha256(raw_bytes).hexdigest()
        if existing_entry is not None and existing_entry.get("sha256") != actual_sha:
            raise RuntimeError(
                f"SHA-256 mismatch for cached {rel_path}: "
                f"manifest={existing_entry.get('sha256')}, actual={actual_sha}"
            )
        payload = json.loads(raw_bytes.decode("utf-8"))
        validate_nasa_payload(payload, lat=lat, lon=lon, start_ymd=start_ymd, end_ymd=end_ymd)
        if existing_entry is None:
            entries[rel_path] = {
                "source": SOURCE_ID,
                "artifact_name": cache_path.name,
                "url": url,
                "version": VERSION,
                "size_bytes": len(raw_bytes),
                "sha256": actual_sha,
                "retrieved_at_utc": utc_now(),
                "license": SOURCE_LICENSE,
                "local_path": rel_path,
                "start": start_ymd,
                "end": end_ymd,
                "latitude": lat,
                "longitude": lon,
                "time_standard": TIME_STANDARD,
            }
            save_manifest(entries, manifest_path)
        return payload, actual_sha, True

    raw_bytes, final_url = fetch_with_backoff(
        client, url, max_attempts=max_attempts, base_delay=base_delay, sleep_fn=sleep_fn
    )
    payload = json.loads(raw_bytes.decode("utf-8"))
    validate_nasa_payload(payload, lat=lat, lon=lon, start_ymd=start_ymd, end_ymd=end_ymd)
    actual_sha = hashlib.sha256(raw_bytes).hexdigest()

    tmp_path = cache_path.with_suffix(".json.part")
    tmp_path.write_bytes(raw_bytes)
    tmp_path.replace(cache_path)

    entries[rel_path] = {
        "source": SOURCE_ID,
        "artifact_name": cache_path.name,
        "url": url,
        "final_url": final_url,
        "version": VERSION,
        "size_bytes": len(raw_bytes),
        "sha256": actual_sha,
        "retrieved_at_utc": utc_now(),
        "license": SOURCE_LICENSE,
        "local_path": rel_path,
        "start": start_ymd,
        "end": end_ymd,
        "latitude": lat,
        "longitude": lon,
        "time_standard": TIME_STANDARD,
    }
    save_manifest(entries, manifest_path)
    return payload, actual_sha, False


def parse_nasa_rows(payload, grid_id):
    """Convert one NASA POWER daily payload into curated.weather_daily tuples."""
    header = payload.get("header") or {}
    fill_val = float(header.get("fill_value", -999.0))
    param_dict = (payload.get("properties") or {}).get("parameter") or {}

    rows = []
    missing_count = 0
    for nasa_param, (var_name, unit) in PARAM_MAP:
        series = param_dict.get(nasa_param) or {}
        for ymd, raw_val in sorted(series.items()):
            obs_date = date(int(ymd[:4]), int(ymd[4:6]), int(ymd[6:8]))
            if raw_val is None:
                val = None
            else:
                fval = float(raw_val)
                if not math.isfinite(fval) or fval == fill_val or fval == -999.0:
                    val = None
                else:
                    val = fval
            if val is None:
                n_obs = 0
                is_complete = False
                missing_count += 1
            else:
                n_obs = 1
                is_complete = True
            rows.append((SOURCE_ID, grid_id, SITE_ID, obs_date, var_name, val, unit, n_obs, is_complete))
    return rows, missing_count


CREATE_TMP_NASA = """
CREATE TEMP TABLE tmp_nasa_weather (
    source_id   text NOT NULL,
    grid_id     text NOT NULL,
    site_id     text NOT NULL,
    date        date NOT NULL,
    variable    text NOT NULL,
    value       double precision,
    unit        text NOT NULL,
    n_obs       smallint NOT NULL,
    is_complete boolean NOT NULL
) ON COMMIT DROP
"""

INSERT_NASA = """
INSERT INTO curated.weather_daily (
    source_id, grid_id, site_id, date, variable, value, unit, n_obs, is_complete
)
SELECT source_id, grid_id, site_id, date, variable, value, unit, n_obs, is_complete
FROM tmp_nasa_weather
ON CONFLICT (source_id, grid_id, date, variable) DO NOTHING
"""


def run_load(
    conn,
    run_id,
    *,
    cache_dir=CACHE_DIR,
    manifest_path=MANIFEST_PATH,
    http_client=None,
    sleep_fn=time.sleep,
):
    site_row = conn.execute(
        "SELECT latitude, longitude FROM curated.site WHERE site_id = %s",
        (SITE_ID,),
    ).fetchone()
    if site_row is None:
        raise RuntimeError(f"Site {SITE_ID!r} not found in curated.site")
    lat = round(float(site_row[0]), 5)
    lon = round(float(site_row[1]), 5)
    grid_id = f"nasa_power_{lat:.3f}_{lon:.3f}"

    seasons = [
        r[0]
        for r in conn.execute("SELECT DISTINCT season FROM curated.plot ORDER BY season").fetchall()
    ]
    if not seasons:
        raise RuntimeError("No seasons found in curated.plot")

    all_rows = []
    seen_keys = set()
    shas = []
    cache_hits = 0
    cache_misses = 0
    total_missing = 0

    own_client = http_client is None
    client = http_client or httpx.Client(
        headers={"User-Agent": "wheat-phenotyping-etl/1.0 (NASA POWER daily loader)"},
        timeout=60.0,
    )
    try:
        for hy in seasons:
            start_ymd = f"{hy - 1}0901"
            end_ymd = f"{hy}0831"
            payload, sha, hit = fetch_or_load_window(
                client,
                lat=lat,
                lon=lon,
                start_ymd=start_ymd,
                end_ymd=end_ymd,
                cache_dir=cache_dir,
                manifest_path=manifest_path,
                sleep_fn=sleep_fn,
            )
            shas.append(sha)
            if hit:
                cache_hits += 1
            else:
                cache_misses += 1
            rows, miss = parse_nasa_rows(payload, grid_id)
            total_missing += miss
            for rec in rows:
                k = (rec[3], rec[4])  # (date, variable)
                if k not in seen_keys:
                    seen_keys.add(k)
                    all_rows.append(rec)
    finally:
        if own_client:
            client.close()

    combined_sha = hashlib.sha256("".join(shas).encode()).hexdigest()

    with conn.transaction(), conn.cursor() as cur:
        cur.execute(CREATE_TMP_NASA)
        with cur.copy(
            "COPY tmp_nasa_weather (source_id, grid_id, site_id, date, variable, value, unit, n_obs, is_complete) FROM STDIN"
        ) as copy:
            for rec in all_rows:
                copy.write_row(rec)

        cur.execute(INSERT_NASA)
        inserted = cur.rowcount

        cur.execute(
            "UPDATE ops.ingestion_run SET status = 'succeeded', finished_at = clock_timestamp(), "
            "checksum = %s, rows_read = %s, rows_inserted = %s, rows_rejected = 0 WHERE run_id = %s",
            (combined_sha, len(all_rows), inserted, run_id),
        )

    return {
        "seasons": seasons,
        "grid_id": grid_id,
        "cache_hits": cache_hits,
        "cache_misses": cache_misses,
        "rows_read": len(all_rows),
        "inserted": inserted,
        "missing_values": total_missing,
    }


def main(dbname=None):
    t0 = time.perf_counter()
    with connect(dbname=dbname) as conn:
        conn.execute(
            "INSERT INTO ops.source (source_id, name, version, license, uri) "
            "VALUES (%s, %s, %s, %s, %s) ON CONFLICT (source_id) DO NOTHING",
            (SOURCE_ID, SOURCE_NAME, VERSION, SOURCE_LICENSE, SOURCE_URI),
        )
        run_id = conn.execute(
            "INSERT INTO ops.ingestion_run (source_id, job, status) "
            "VALUES (%s, 'load_nasa_power', 'running') RETURNING run_id",
            (SOURCE_ID,),
        ).fetchone()[0]
        try:
            stats = run_load(conn, run_id)
        except Exception as exc:
            conn.execute(
                "UPDATE ops.ingestion_run SET status = 'failed', "
                "finished_at = clock_timestamp(), error = %s WHERE run_id = %s",
                (str(exc), run_id),
            )
            raise

        total_nasa, null_nasa = conn.execute(
            "SELECT count(*), count(*) FILTER (WHERE value IS NULL) "
            "FROM curated.weather_daily WHERE source_id = %s",
            (SOURCE_ID,),
        ).fetchone()
        db_bytes = conn.execute("SELECT pg_database_size(current_database())").fetchone()[0]

    elapsed = time.perf_counter() - t0
    print(
        f"run {run_id} ({elapsed:.2f}s): grid={stats['grid_id']} "
        f"cache_hits={stats['cache_hits']} cache_misses={stats['cache_misses']} "
        f"read={stats['rows_read']} inserted={stats['inserted']} missing={stats['missing_values']}"
    )
    print(
        f"curated.weather_daily (nasa_power) total={total_nasa} null_value={null_nasa} "
        f"db_size={db_bytes / (1024 * 1024):.2f} MiB"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Load NASA POWER daily weather for eschikon.")
    parser.add_argument("--dbname", default=None, help="Target database override.")
    args = parser.parse_args()
    main(dbname=args.dbname)
