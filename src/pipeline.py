"""Single CLI command to build the PostgreSQL/PostGIS database from empty.

Usage:
  python -m src.pipeline
  python -m src.pipeline --dbname wheat_tmp_test

Also respects the POSTGRES_DB_OVERRIDE environment variable if --dbname is omitted.
Applies sql/001_schema.sql, then loads plots, images, traits, and weather in order,
stopping immediately on the first failure.
"""
import argparse
import os
import time
from pathlib import Path

from src.ingestion import load_images, load_nasa_power, load_plots, load_traits, load_weather

SCHEMA_SQL = Path("sql/001_schema.sql")


def apply_schema(dbname=None):
    sql_text = SCHEMA_SQL.read_text(encoding="utf-8")
    with load_plots.connect(dbname=dbname) as conn:
        conn.execute(sql_text)


def run_pipeline(dbname=None, skip_nasa_power=False):
    t0 = time.perf_counter()
    target = dbname or os.environ.get("POSTGRES_DB_OVERRIDE") or None
    print(f"=== pipeline target_db={target or '(from .env)'} ===")

    steps = [
        ("load_plots", load_plots),
        ("load_images", load_images),
        ("load_traits", load_traits),
        ("load_weather", load_weather),
    ]
    if not skip_nasa_power:
        steps.append(("load_nasa_power", load_nasa_power))
    total_steps = 1 + len(steps)

    print(f"\n--- [1/{total_steps}] applying schema (sql/001_schema.sql) ---")
    apply_schema(dbname=target)

    for idx, (label, mod) in enumerate(steps, start=2):
        print(f"\n--- [{idx}/{total_steps}] running {label} ---")
        mod.main(dbname=target)

    print(f"\n=== pipeline finished in {time.perf_counter() - t0:.2f}s ===")


def main():
    parser = argparse.ArgumentParser(description="Build wheat_phenotyping PostGIS DB from empty.")
    parser.add_argument(
        "--dbname",
        default=None,
        help="Override target PostgreSQL database name (defaults to POSTGRES_DB from .env).",
    )
    parser.add_argument(
        "--skip-nasa-power",
        action="store_true",
        help="Skip NASA POWER weather ingestion (Step 4).",
    )
    args = parser.parse_args()
    run_pipeline(dbname=args.dbname, skip_nasa_power=args.skip_nasa_power)


if __name__ == "__main__":
    main()
