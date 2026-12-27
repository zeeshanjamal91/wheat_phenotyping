"""Full-dataset integration tests against a temporary PostgreSQL/PostGIS database.

Excluded from default pytest runs (marked 'integration'). Run explicitly with:
  .venv/bin/pytest -v -m integration

Skips cleanly if PostgreSQL is unreachable or local FIP Parquet shards are missing.
Never touches the working database defined in .env.
"""
import uuid
from datetime import date, datetime
from pathlib import Path

import psycopg
import pytest
from psycopg import errors, sql

from src.ingestion.load_nasa_power import CACHE_DIR as NASA_CACHE_DIR
from src.ingestion.load_plots import DATA_DIR, connect
from src.pipeline import run_pipeline

pytestmark = pytest.mark.integration

SEASON_WINDOWS = (
    ("20150901", "20160831"),
    ("20160901", "20170831"),
    ("20170901", "20180831"),
    ("20180901", "20190831"),
    ("20200901", "20210831"),
    ("20210901", "20220831"),
)


def _has_nasa_cache():
    return all((NASA_CACHE_DIR / f"eschikon_{s}_{e}.json").is_file() for s, e in SEASON_WINDOWS)


def _check_prereqs():
    shards = sorted(DATA_DIR.glob("*.parquet"))
    if not shards:
        pytest.skip(f"Local FIP Parquet shards missing in {DATA_DIR}")
    try:
        with connect(dbname="postgres") as conn:
            conn.execute("SELECT 1")
    except psycopg.OperationalError as exc:
        pytest.skip(f"PostgreSQL is not reachable: {exc}")


@pytest.fixture(scope="module")
def temp_db():
    _check_prereqs()
    dbname = f"wheat_test_{uuid.uuid4().hex[:10]}"
    with connect(dbname="postgres") as admin:
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(dbname)))
    try:
        yield dbname
    finally:
        with connect(dbname="postgres") as admin:
            admin.execute(
                sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(dbname))
            )


def _table_counts(conn):
    return {
        "source": conn.execute("SELECT count(*) FROM ops.source").fetchone()[0],
        "site": conn.execute("SELECT count(*) FROM curated.site").fetchone()[0],
        "plot": conn.execute("SELECT count(*) FROM curated.plot").fetchone()[0],
        "image": conn.execute("SELECT count(*) FROM curated.image").fetchone()[0],
        "trait": conn.execute("SELECT count(*) FROM curated.trait").fetchone()[0],
        "weather_daily": conn.execute("SELECT count(*) FROM curated.weather_daily").fetchone()[0],
    }


def _assert_rejected(conn, exc_type, query, params=None):
    with pytest.raises(exc_type):
        with conn.transaction():
            conn.execute(query, params or ())


def test_full_pipeline_idempotent_and_constraints(temp_db):
    has_nasa = _has_nasa_cache()

    # 1. Build from empty database (never call network: skip NASA if cache missing)
    run_pipeline(dbname=temp_db, skip_nasa_power=not has_nasa)

    expected_sources = 2 if has_nasa else 1
    expected_weather = 28483 + (13146 if has_nasa else 0)
    expected_runs_per_pass = 5 if has_nasa else 4

    with connect(dbname=temp_db) as conn:
        counts_1 = _table_counts(conn)
        assert counts_1 == {
            "source": expected_sources,
            "site": 1,
            "plot": 4058,
            "image": 151150,
            "trait": 389202,
            "weather_daily": expected_weather,
        }
        assert conn.execute("SELECT count(*) FROM curated.trait WHERE right(trait_name, 5) = '_blue'").fetchone()[0] == 0
        assert conn.execute("SELECT count(*) FROM ops.quarantine").fetchone()[0] == 0
        assert conn.execute("SELECT count(*) FROM curated.weather_daily WHERE n_obs = 0 AND value IS NOT NULL").fetchone()[0] == 0
        assert conn.execute("SELECT count(*) FROM curated.weather_daily WHERE source_id = 'hf_fip1' AND is_complete AND n_obs <> 24").fetchone()[0] == 0

    # 2. Second run must insert 0 rows across all curated & source tables
    run_pipeline(dbname=temp_db, skip_nasa_power=not has_nasa)

    with connect(dbname=temp_db) as conn:
        counts_2 = _table_counts(conn)
        assert counts_2 == counts_1
        runs = conn.execute(
            "SELECT job, status, rows_inserted FROM ops.ingestion_run ORDER BY run_id"
        ).fetchall()
        assert len(runs) == 2 * expected_runs_per_pass
        assert all(status == "succeeded" for _, status, _ in runs)
        assert all(ins == 0 for _, _, ins in runs[expected_runs_per_pass:])  # second pass inserted 0 everywhere

        # 3. Verify key constraints reject bad rows (each inside rolled-back tx)
        plot_id, source_id, plot_uid = conn.execute(
            "SELECT plot_id, source_id, source_plot_uid FROM curated.plot LIMIT 1"
        ).fetchone()
        img_uri = conn.execute("SELECT object_uri FROM curated.image LIMIT 1").fetchone()[0]

        # ops.ingestion_run invalid status
        _assert_rejected(
            conn,
            errors.CheckViolation,
            "INSERT INTO ops.ingestion_run (source_id, job, status) VALUES (%s, 'x', 'bad')",
            (source_id,),
        )
        # curated.site out-of-range latitude
        _assert_rejected(
            conn,
            errors.CheckViolation,
            "INSERT INTO curated.site (site_id, latitude, longitude) VALUES ('bad', 95.0, 8.0)",
        )
        # curated.plot duplicate (source_id, source_plot_uid)
        _assert_rejected(
            conn,
            errors.UniqueViolation,
            "INSERT INTO curated.plot (source_id, source_plot_uid, site_id, season, yearsite_uid, "
            "sowing_date, harvest_date, genotype_id, is_check_genotype, spatial_check, hf_split) "
            "VALUES (%s, %s, 'eschikon', 2021, 'FPWW032', '2020-10-01', '2021-07-01', 'g', false, false, 'train')",
            (source_id, plot_uid),
        )
        # curated.plot harvest_date <= sowing_date
        _assert_rejected(
            conn,
            errors.CheckViolation,
            "INSERT INTO curated.plot (source_id, source_plot_uid, site_id, season, yearsite_uid, "
            "sowing_date, harvest_date, genotype_id, is_check_genotype, spatial_check, hf_split) "
            "VALUES (%s, 'BAD_DATE', 'eschikon', 2021, 'FPWW032', '2021-07-01', '2021-07-01', 'g', false, false, 'train')",
            (source_id,),
        )
        # curated.plot invalid hf_split
        _assert_rejected(
            conn,
            errors.CheckViolation,
            "INSERT INTO curated.plot (source_id, source_plot_uid, site_id, season, yearsite_uid, "
            "sowing_date, harvest_date, genotype_id, is_check_genotype, spatial_check, hf_split) "
            "VALUES (%s, 'BAD_SPLIT', 'eschikon', 2021, 'FPWW032', '2020-10-01', '2021-07-01', 'g', false, false, 'unknown')",
            (source_id,),
        )
        # curated.image duplicate object_uri
        _assert_rejected(
            conn,
            errors.UniqueViolation,
            "INSERT INTO curated.image (plot_id, source_id, captured_at, object_uri) VALUES (%s, %s, %s, %s)",
            (plot_id, source_id, datetime(2021, 5, 1, 12, 0), img_uri),
        )
        # curated.image local_path without checksum_sha256
        _assert_rejected(
            conn,
            errors.CheckViolation,
            "INSERT INTO curated.image (plot_id, source_id, captured_at, object_uri, local_path) "
            "VALUES (%s, %s, %s, 'https://example.org/no_sha.png', 'local.png')",
            (plot_id, source_id, datetime(2021, 5, 1, 12, 0)),
        )
        # curated.image invalid checksum_sha256 format
        _assert_rejected(
            conn,
            errors.CheckViolation,
            "INSERT INTO curated.image (plot_id, source_id, captured_at, object_uri, local_path, checksum_sha256) "
            "VALUES (%s, %s, %s, 'https://example.org/bad_sha.png', 'local.png', 'not-a-sha')",
            (plot_id, source_id, datetime(2021, 5, 1, 12, 0)),
        )
        # curated.trait *_blue disallowed
        _assert_rejected(
            conn,
            errors.CheckViolation,
            "INSERT INTO curated.trait (plot_id, source_id, trait_name, observed_at, value, unit, method_id) "
            "VALUES (%s, %s, 'yield_blue', '2021-07-29', 7.0, 't ha^{-1}', 381)",
            (plot_id, source_id),
        )
        # curated.trait NaN disallowed
        _assert_rejected(
            conn,
            errors.CheckViolation,
            "INSERT INTO curated.trait (plot_id, source_id, trait_name, observed_at, value, unit, method_id) "
            "VALUES (%s, %s, 'height', '2021-05-01', 'NaN', 'm', 302)",
            (plot_id, source_id),
        )
        # curated.trait canopy_cover > 1 disallowed
        _assert_rejected(
            conn,
            errors.CheckViolation,
            "INSERT INTO curated.trait (plot_id, source_id, trait_name, observed_at, value, unit, method_id) "
            "VALUES (%s, %s, 'canopy_cover', '2021-05-01', 1.2, 'fraction', 323)",
            (plot_id, source_id),
        )
        # curated.trait negative yield disallowed
        _assert_rejected(
            conn,
            errors.CheckViolation,
            "INSERT INTO curated.trait (plot_id, source_id, trait_name, observed_at, value, unit, method_id) "
            "VALUES (%s, %s, 'yield_adjusted', '2021-07-29', -0.5, 't ha^{-1}', 381)",
            (plot_id, source_id),
        )
        # curated.trait UNIQUE NULLS NOT DISTINCT
        with conn.transaction():
            conn.execute(
                "INSERT INTO curated.trait (plot_id, source_id, trait_name, observed_at, obs_seq, value, unit, method_id) "
                "VALUES (%s, %s, 'heading', NULL, 1, 1300.0, 'deg C d', 314)",
                (plot_id, source_id),
            )
            with pytest.raises(errors.UniqueViolation):
                with conn.transaction():
                    conn.execute(
                        "INSERT INTO curated.trait (plot_id, source_id, trait_name, observed_at, obs_seq, value, unit, method_id) "
                        "VALUES (%s, %s, 'heading', NULL, 1, 1300.0, 'deg C d', 314)",
                        (plot_id, source_id),
                    )
            raise psycopg.Rollback()
        # curated.weather_daily duplicate PK
        _assert_rejected(
            conn,
            errors.UniqueViolation,
            "INSERT INTO curated.weather_daily (source_id, grid_id, site_id, date, variable, value, unit, n_obs, is_complete) "
            "VALUES (%s, 'eschikon_local_station', 'eschikon', %s, 'air_temp_200cm_mean', 10.0, 'degC', 24, true)",
            (source_id, date(2021, 5, 1)),
        )
        # curated.weather_daily is_complete=true with NULL value
        _assert_rejected(
            conn,
            errors.CheckViolation,
            "INSERT INTO curated.weather_daily (source_id, grid_id, site_id, date, variable, value, unit, n_obs, is_complete) "
            "VALUES (%s, 'tmp_grid', 'eschikon', '2099-01-01', 'v', NULL, 'degC', 24, true)",
            (source_id,),
        )
        # curated.weather_daily negative n_obs
        _assert_rejected(
            conn,
            errors.CheckViolation,
            "INSERT INTO curated.weather_daily (source_id, grid_id, site_id, date, variable, value, unit, n_obs, is_complete) "
            "VALUES (%s, 'tmp_grid', 'eschikon', '2099-01-01', 'v', 1.0, 'degC', -1, false)",
            (source_id,),
        )
        # ml.prediction requires exactly one of image_id / plot_id
        with conn.transaction():
            conn.execute(
                "INSERT INTO ml.model_registry (model_version, task, artifact_uri, training_data_version) "
                "VALUES ('m_test', 'yield', 'local://x', 'v1')"
            )
            with pytest.raises(errors.CheckViolation):
                with conn.transaction():
                    conn.execute(
                        "INSERT INTO ml.prediction (image_id, plot_id, model_version, value) "
                        "VALUES (NULL, NULL, 'm_test', '{}'::jsonb)"
                    )
            raise psycopg.Rollback()
