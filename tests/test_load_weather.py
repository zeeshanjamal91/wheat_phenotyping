"""Offline unit tests for src.ingestion.load_weather (no DB, no network)."""
from datetime import date, time

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from src.ingestion.load_weather import (
    IRRADIANCE_WM2_TO_MJ_M2_DAY,
    _check_overlaps_and_build_daily,
    collect_and_verify_variable,
    series_digest,
)


def _mk_hourly(d, vals):
    dates = pa.array([d] * len(vals), type=pa.date32())
    times = pa.array([time(h, 0) for h in range(len(vals))], type=pa.time32("s"))
    values = pa.array(vals, type=pa.float32())
    return dates, times, values


def test_series_digest_canonicalizes_nan_null_and_neg_zero():
    d1, t1, v1 = _mk_hourly(date(2021, 5, 1), [1.0, float("nan"), -0.0])
    d2, t2, v2 = _mk_hourly(date(2021, 5, 1), [1.0, None, 0.0])
    assert series_digest(d1, t1, v1) == series_digest(d2, t2, v2)

    _, _, v3 = _mk_hourly(date(2021, 5, 1), [1.0, 2.0, 0.0])
    assert series_digest(d1, t1, v1) != series_digest(d3 := d2, t2, v3)


def test_daily_aggregation_complete_incomplete_empty_and_irradiance():
    # Day 1: 24 valid hours; Day 2: 23 valid + 1 null (incomplete); rest of season: empty (NULL, never 0)
    d1, t1, v1 = _mk_hourly(date(2020, 9, 1), [float(h) for h in range(24)])
    d2, t2, v2 = _mk_hourly(date(2020, 9, 2), [10.0] * 23 + [None])
    ref = {
        2021: (
            pa.concat_arrays([d1, d2]),
            pa.concat_arrays([t1, t2]),
            pa.concat_arrays([v1, v2]),
        )
    }

    temp_specs = (
        ("t_mean", "mean", "degC", 1.0),
        ("t_min", "min", "degC", 1.0),
        ("t_max", "max", "degC", 1.0),
    )
    rows, st = _check_overlaps_and_build_daily("temperature_air_200cm", temp_specs, ref)
    assert st["days"] == 365
    assert st["complete_days"] == 1
    assert st["incomplete_days"] == 1
    assert st["empty_days"] == 363
    assert len(rows) == 365 * 3

    by_key = {(r[3], r[4]): r for r in rows}
    assert by_key[(date(2020, 9, 1), "t_mean")][5] == pytest.approx(11.5)
    assert by_key[(date(2020, 9, 1), "t_min")][5] == pytest.approx(0.0)
    assert by_key[(date(2020, 9, 1), "t_max")][5] == pytest.approx(23.0)
    assert by_key[(date(2020, 9, 1), "t_mean")][7] == 24
    assert by_key[(date(2020, 9, 1), "t_mean")][8] is True

    assert by_key[(date(2020, 9, 2), "t_mean")][5] == pytest.approx(10.0)
    assert by_key[(date(2020, 9, 2), "t_mean")][7] == 23
    assert by_key[(date(2020, 9, 2), "t_mean")][8] is False

    # Empty day must have value=None, NEVER 0
    assert by_key[(date(2020, 9, 3), "t_mean")][5] is None
    assert by_key[(date(2020, 9, 3), "t_mean")][7] == 0
    assert by_key[(date(2020, 9, 3), "t_mean")][8] is False

    # Irradiance conversion: mean W/m2 * 0.0864
    irr_specs = (("solar_irradiance_mj_m2_day", "mean", "MJ/m^2/day", IRRADIANCE_WM2_TO_MJ_M2_DAY),)
    irr_rows, _ = _check_overlaps_and_build_daily("irradiance_solar_200cm", irr_specs, ref)
    assert irr_rows[0][5] == pytest.approx(11.5 * 0.0864)


def test_cross_year_overlapping_timestamp_conflict_raises():
    d1, t1, v1 = _mk_hourly(date(2017, 8, 31), [15.0, 16.0])
    d2, t2, v2 = _mk_hourly(date(2017, 8, 31), [15.0, 99.0])  # conflicts on hour 1
    ref = {2017: (d1, t1, v1), 2018: (d2, t2, v2)}
    with pytest.raises(ValueError, match="weather conflict"):
        _check_overlaps_and_build_daily(
            "temperature_air_200cm", (("t_mean", "mean", "degC", 1.0),), ref
        )


def test_within_year_plot_series_mismatch_raises(tmp_path):
    shard = tmp_path / "train-00000-of-00001.parquet"
    d = [date(2021, 5, 1), date(2021, 5, 1)]
    t = [time(0, 0), time(1, 0)]
    tbl = pa.table(
        {
            "plot_uid": pa.array(["P1", "P2"]),
            "harvest_year": pa.array([2021, 2021], type=pa.uint16()),
            "temperature_air_200cm_dates": pa.array([d, d], type=pa.list_(pa.date32())),
            "temperature_air_200cm_times": pa.array([t, t], type=pa.list_(pa.time32("s"))),
            "temperature_air_200cm_values": pa.array(
                [[10.0, 11.0], [10.0, 12.5]], type=pa.list_(pa.float32())
            ),
        }
    )
    pq.write_table(tbl, shard)
    with pytest.raises(ValueError, match="weather series mismatch"):
        collect_and_verify_variable([shard], "temperature_air_200cm")
