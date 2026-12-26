"""Step 3, stage 3: load source, site and plots from the local FIP Parquet shards.

Run from the repo root:  python -m src.ingestion.load_plots
Safe to re-run: existing plots are left unchanged.
"""
import hashlib
import json
import math
import re
from pathlib import Path

import psycopg
import pyarrow.parquet as pq
from psycopg.types.json import Jsonb
from pyproj import Transformer

SOURCE_ID = "hf_fip1"
SITE_ID = "eschikon"
DATA_DIR = Path("data/raw/fip/data")
MANIFEST = Path("manifests/audit_downloads.jsonl")
COLUMNS = ["plot_uid", "yearsite_uid", "harvest_year", "sowing_date", "harvest_date",
           "genotype_id", "spatial_check", "plot_number", "range", "row", "lot",
           "latitude", "longitude"]
REQUIRED = ["plot_uid", "yearsite_uid", "harvest_year", "sowing_date",
            "genotype_id", "spatial_check", "latitude", "longitude"]
# The source's 'latitude' is really EPSG:3395 easting, 'longitude' is northing.
TO_WGS84 = Transformer.from_crs(3395, 4326, always_xy=True)


def read_env(path=".env"):
    pairs = (line.split("=", 1) for line in Path(path).read_text().splitlines()
             if "=" in line and not line.startswith("#"))
    return {k.strip(): v.strip() for k, v in pairs}


def connect(dbname=None):
    env = read_env()
    target_db = dbname or env["POSTGRES_DB"]
    return psycopg.connect(host="127.0.0.1", port=5433, dbname=target_db,
                           user=env["POSTGRES_USER"], password=env["POSTGRES_PASSWORD"],
                           autocommit=True)


def verify_shards():
    """Check every shard against the Step 1 manifest. Returns (paths, version, checksum)."""
    expected, version = {}, None
    for line in MANIFEST.read_text().splitlines():
        entry = json.loads(line)
        if entry["source"] == SOURCE_ID and entry["artifact_name"].endswith(".parquet"):
            expected[Path(entry["artifact_name"]).name] = entry["sha256"]
            version = entry["version"]
    paths = sorted(DATA_DIR.glob("*.parquet"))
    if not expected or {p.name for p in paths} != set(expected):
        raise RuntimeError("Parquet files on disk do not match the manifest")
    for path in paths:
        with path.open("rb") as handle:
            if hashlib.file_digest(handle, "sha256").hexdigest() != expected[path.name]:
                raise RuntimeError(f"Checksum mismatch: {path.name}")
    combined = hashlib.sha256("".join(expected[p.name] for p in paths).encode())
    return paths, version, combined.hexdigest()


def read_rows(paths):
    rows = []
    for path in paths:
        split = re.match(r"(.+)-\d{5}-of-\d{5}$", path.stem).group(1)
        for row in pq.read_table(path, columns=COLUMNS).to_pylist():
            rows.append(row | {"hf_split": split})
    return rows


def transform(rows):
    """Split rows into (plots to load, rejected rows with reasons)."""
    checks = {r["genotype_id"] for r in rows if r["spatial_check"] == 1}
    good, bad, seen = [], [], set()
    for row in rows:
        missing = [c for c in REQUIRED if row[c] is None
                   or (isinstance(row[c], float) and not math.isfinite(row[c]))]
        reason = None
        if missing:
            reason = "missing " + ", ".join(missing)
        elif row["plot_uid"] in seen:
            reason = "duplicate plot_uid"
        elif row["harvest_date"] and row["harvest_date"] <= row["sowing_date"]:
            reason = "harvest_date not after sowing_date"
        else:
            lon, lat = TO_WGS84.transform(row["latitude"], row["longitude"])
            if not (45.8 <= lat <= 47.9 and 5.9 <= lon <= 10.6):
                reason = "coordinates outside Switzerland"
        if reason:
            bad.append((str(row["plot_uid"]), reason, row))
            continue
        seen.add(row["plot_uid"])
        good.append(row | {"lat": lat, "lon": lon,
                           "is_check": row["genotype_id"] in checks,
                           "spatial": row["spatial_check"] == 1})
    return good, bad


INSERT_PLOT = """
INSERT INTO curated.plot (source_id, source_plot_uid, site_id, season, yearsite_uid,
    sowing_date, harvest_date, genotype_id, is_check_genotype, spatial_check, hf_split,
    plot_number, range_no, row_no, lot, geom)
VALUES (%(source)s, %(plot_uid)s, %(site)s, %(harvest_year)s, %(yearsite_uid)s,
    %(sowing_date)s, %(harvest_date)s, %(genotype_id)s, %(is_check)s, %(spatial)s,
    %(hf_split)s, %(plot_number)s, %(range)s, %(row)s, %(lot)s,
    ST_SetSRID(ST_MakePoint(%(lon)s, %(lat)s), 4326))
ON CONFLICT (source_id, source_plot_uid) DO NOTHING
"""


def load(conn, plots, rejected, run_id):
    with conn.transaction(), conn.cursor() as cur:
        cur.execute(
            "INSERT INTO curated.site (site_id, latitude, longitude, coordinate_accuracy) "
            "VALUES (%s, %s, %s, %s) ON CONFLICT (site_id) DO NOTHING",
            (SITE_ID, sum(p["lat"] for p in plots) / len(plots),
             sum(p["lon"] for p in plots) / len(plots), "mean of FIP plot coordinates"))
        cur.executemany(INSERT_PLOT,
                        [p | {"source": SOURCE_ID, "site": SITE_ID} for p in plots])
        inserted = cur.rowcount
        for key, reason, row in rejected:
            cur.execute(
                "INSERT INTO ops.quarantine (run_id, entity, record_key, reason, payload) "
                "VALUES (%s, 'plot', %s, %s, %s)",
                (run_id, key, reason, Jsonb(json.loads(json.dumps(
                    row, default=str).replace("NaN", "null")))))
        cur.execute(
            "UPDATE ops.ingestion_run SET status = 'succeeded', finished_at = clock_timestamp(), "
            "rows_read = %s, rows_inserted = %s, rows_rejected = %s WHERE run_id = %s",
            (len(plots) + len(rejected), inserted, len(rejected), run_id))
    return inserted


def main(dbname=None):
    paths, version, checksum = verify_shards()
    with connect(dbname=dbname) as conn:
        conn.execute(
            "INSERT INTO ops.source (source_id, name, version, license, uri) "
            "VALUES (%s, 'FIP 1.0 Hugging Face extract', %s, 'CC-BY-4.0', "
            "'https://huggingface.co/datasets/mikeboss/FIP1') "
            "ON CONFLICT (source_id) DO NOTHING", (SOURCE_ID, version))
        run_id = conn.execute(
            "INSERT INTO ops.ingestion_run (source_id, job, status, checksum) "
            "VALUES (%s, 'load_plots', 'running', %s) RETURNING run_id",
            (SOURCE_ID, checksum)).fetchone()[0]
        try:
            plots, rejected = transform(read_rows(paths))
            inserted = load(conn, plots, rejected, run_id)
        except Exception as exc:
            conn.execute("UPDATE ops.ingestion_run SET status = 'failed', "
                         "finished_at = clock_timestamp(), error = %s WHERE run_id = %s",
                         (str(exc), run_id))
            raise
        counts = conn.execute(
            "SELECT count(*), count(*) FILTER (WHERE spatial_check), "
            "count(*) FILTER (WHERE is_check_genotype) FROM curated.plot").fetchone()
    print(f"run {run_id}: inserted {inserted}, rejected {len(rejected)}")
    print(f"plots={counts[0]} spatial_check={counts[1]} check_genotype_plots={counts[2]}")


if __name__ == "__main__":
    main()