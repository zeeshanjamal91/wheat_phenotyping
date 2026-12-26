"""Step 3, stage 6: load daily FIP weather aggregated from hourly station series.

Run from the repo root:  python -m src.ingestion.load_weather
Safe to re-run: existing (source_id, grid_id, date, variable) rows are unchanged.

Memory & speed:
- Processes one Parquet shard and one sensor variable at a time in small Arrow
  batches (never calls to_pylist() on the nested hourly weather lists).
- Verifies identical hourly series across plots within each harvest year via
  canonical Arrow SHA-256 digests, and checks overlapping timestamps across
  harvest years before inserting anything.
- Emits one row per variable for every day of each harvest season (1 Sep to
  31 Aug), with value=NULL and is_complete=FALSE when n_obs < 24.
- Hourly weather timestamp time zone is UNVERIFIED.
"""
import hashlib
import struct
import time
from collections import defaultdict
from datetime import date, timedelta

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

from src.ingestion.load_plots import SITE_ID, SOURCE_ID, connect, verify_shards

GRID_ID = "eschikon_local_station"
IRRADIANCE_WM2_TO_MJ_M2_DAY = 0.0864
BATCH_SIZE = 32

# (source_prefix, [(daily_variable, agg, unit, scale)])
WEATHER_SPECS = (
    (
        "temperature_air_10cm",
        (
            ("air_temp_10cm_mean", "mean", "degC", 1.0),
            ("air_temp_10cm_min", "min", "degC", 1.0),
            ("air_temp_10cm_max", "max", "degC", 1.0),
        ),
    ),
    (
        "temperature_air_200cm",
        (
            ("air_temp_200cm_mean", "mean", "degC", 1.0),
            ("air_temp_200cm_min", "min", "degC", 1.0),
            ("air_temp_200cm_max", "max", "degC", 1.0),
        ),
    ),
    (
        "temperature_soil_5cm",
        (
            ("soil_temp_5cm_mean", "mean", "degC", 1.0),
            ("soil_temp_5cm_min", "min", "degC", 1.0),
            ("soil_temp_5cm_max", "max", "degC", 1.0),
        ),
    ),
    ("humidity_air_10cm", (("air_rh_10cm_mean", "mean", "%", 1.0),)),
    ("humidity_air_200cm", (("air_rh_200cm_mean", "mean", "%", 1.0),)),
    ("precipitation_200cm", (("precipitation_sum", "sum", "mm/day", 1.0),)),
    (
        "irradiance_solar_200cm",
        (("solar_irradiance_mj_m2_day", "mean", "MJ/m^2/day", IRRADIANCE_WM2_TO_MJ_M2_DAY),),
    ),
)

def _array_raw_bytes(arr, itemsize):
    """Extract exact contiguous bytes for an Arrow primitive array respecting offset."""
    if len(arr) == 0:
        return b""
    buf = arr.buffers()[1]
    if buf is None:
        return b""
    start = arr.offset * itemsize
    return memoryview(buf)[start : start + len(arr) * itemsize].tobytes()


def _canon_int_bytes(arr):
    """Return canonical bytes (validity bitmap-as-u8 + int32 values) with nulls zeroed."""
    i32 = pc.cast(arr, pa.int32())
    valid_u8 = pc.cast(pc.is_valid(i32), pa.uint8())
    filled = pc.fill_null(i32, pa.scalar(0, type=pa.int32()))
    return _array_raw_bytes(valid_u8, 1) + _array_raw_bytes(filled, 4)


def _canon_float_bytes(arr):
    """Return canonical bytes (validity u8 + float32 values) with NaN/Inf->null and -0.0->0.0."""
    f32 = pc.cast(arr, pa.float32())
    is_fin = pc.fill_null(pc.is_finite(f32), False)
    non_nan = pc.if_else(is_fin, f32, pa.scalar(None, type=pa.float32()))
    no_neg_zero = pc.if_else(
        pc.equal(non_nan, pa.scalar(0.0, type=pa.float32())),
        pa.scalar(0.0, type=pa.float32()),
        non_nan,
    )
    valid_u8 = pc.cast(pc.is_valid(no_neg_zero), pa.uint8())
    filled = pc.fill_null(no_neg_zero, pa.scalar(0.0, type=pa.float32()))
    return _array_raw_bytes(valid_u8, 1) + _array_raw_bytes(filled, 4)


def series_digest(dates_arr, times_arr, values_arr):
    """Compute canonical SHA-256 digest of one plot's hourly Arrow arrays."""
    n = len(values_arr)
    if len(dates_arr) != n or len(times_arr) != n:
        raise ValueError(
            f"weather list length mismatch: values={n}, dates={len(dates_arr)}, times={len(times_arr)}"
        )
    h = hashlib.sha256()
    h.update(struct.pack("<q", n))
    h.update(_canon_int_bytes(dates_arr))
    h.update(_canon_int_bytes(times_arr))
    h.update(_canon_float_bytes(values_arr))
    return h.hexdigest()


def _arrow_list_slice(list_arr, row_idx):
    """Zero-copy slice of a single row's child array from an Arrow ListArray/LargeListArray."""
    if not list_arr[row_idx].is_valid:
        return None
    offsets = list_arr.offsets
    start = offsets[row_idx].as_py()
    end = offsets[row_idx + 1].as_py()
    return list_arr.values.slice(start, end - start)


def _season_dates(harvest_year):
    """Return every date in [1 Sep (year-1), 31 Aug year]."""
    start = date(harvest_year - 1, 9, 1)
    end = date(harvest_year, 8, 31)
    days = (end - start).days + 1
    return [start + timedelta(days=i) for i in range(days)]


def _check_overlaps_and_build_daily(source_prefix, specs, ref_series):
    """Check overlapping hourly timestamps across harvest years & aggregate to daily rows.

    ref_series: {harvest_year: (dates_arr, times_arr, values_arr)}
    Returns (daily_rows, stats).
    Raises ValueError on duplicate timestamps within a year or cross-year conflicts.
    """
    # Compare any overlapping (date_int, time_int) across harvest years using Arrow arrays.
    # Build canonicalized float32 value arrays; only ~6 * 8,760 = 52K rows per variable.
    seen_ts = {}  # (date_int, time_int) -> (harvest_year, value_or_None)
    valid_by_date_all = defaultdict(list)

    for hy in sorted(ref_series.keys()):
        dates_arr, times_arr, vals_arr = ref_series[hy]
        d_i32 = pc.cast(dates_arr, pa.int32())
        t_i32 = pc.cast(times_arr, pa.int32())
        if d_i32.null_count > 0 or t_i32.null_count > 0:
            raise ValueError(f"{source_prefix} HY={hy}: null date or time inside hourly weather list")
        f32 = pc.cast(vals_arr, pa.float32())
        is_fin = pc.fill_null(pc.is_finite(f32), False)
        v_clean = pc.if_else(is_fin, f32, pa.scalar(None, type=pa.float32()))

        # Check within-year duplicate timestamps in Arrow (int64 key = date << 32 | time)
        d_i64 = pc.cast(d_i32, pa.int64())
        t_i64 = pc.cast(t_i32, pa.int64())
        ts_keys = pc.add(pc.shift_left(d_i64, 32), t_i64)
        uniq_n = pc.count_distinct(ts_keys).as_py()
        if uniq_n != len(ts_keys):
            raise ValueError(
                f"{source_prefix} HY={hy}: duplicate hourly timestamps ({len(ts_keys)} rows, {uniq_n} unique)"
            )

        # Compact reference series (~8,760 entries/year) — unpack directly from raw Arrow buffers
        # Use explicit is_valid flag bytes (immune to sentinel collisions or float32 rounding).
        n = len(ts_keys)
        v_valid_u8 = pc.cast(pc.is_valid(v_clean), pa.uint8())
        v_fill = pc.fill_null(v_clean, pa.scalar(0.0, type=pa.float32()))
        d_ints = struct.unpack(f"<{n}i", _array_raw_bytes(d_i32, 4))
        v_flts = struct.unpack(f"<{n}f", _array_raw_bytes(v_fill, 4))
        v_ok = _array_raw_bytes(v_valid_u8, 1)
        k_ints = struct.unpack(f"<{n}q", _array_raw_bytes(ts_keys, 8))

        for k, d_int, v_raw, ok in zip(k_ints, d_ints, v_flts, v_ok):
            v_opt = v_raw if ok else None
            prev = seen_ts.get(k)
            if prev is not None:
                prev_hy, prev_v = prev
                if prev_v != v_opt:
                    raise ValueError(
                        f"weather conflict on {source_prefix} overlapping timestamp key={k}: "
                        f"HY={prev_hy} val={prev_v} vs HY={hy} val={v_opt}"
                    )
                continue
            seen_ts[k] = (hy, v_opt)
            if v_opt is not None:
                valid_by_date_all[d_int].append(v_opt)

    # Emit one row per variable for every day of every harvest season (1 Sep to 31 Aug)
    epoch = date(1970, 1, 1)
    season_days = []
    seen_days = set()
    for hy in sorted(ref_series.keys()):
        for d in _season_dates(hy):
            if d not in seen_days:
                seen_days.add(d)
                season_days.append(d)
    season_days.sort()

    daily_rows = []
    complete_days = 0
    incomplete_days = 0
    empty_days = 0
    for d in season_days:
        d_int = (d - epoch).days
        vals = valid_by_date_all.get(d_int, [])
        n_obs = len(vals)
        is_complete = n_obs == 24
        if n_obs == 0:
            empty_days += 1
        elif is_complete:
            complete_days += 1
        else:
            incomplete_days += 1

        for var_name, agg, unit, scale in specs:
            if n_obs == 0:
                out_val = None
            elif agg == "mean":
                out_val = (sum(vals) / n_obs) * scale
            elif agg == "min":
                out_val = min(vals) * scale
            elif agg == "max":
                out_val = max(vals) * scale
            elif agg == "sum":
                out_val = sum(vals) * scale
            else:
                raise ValueError(f"unsupported aggregation: {agg!r}")
            daily_rows.append(
                (SOURCE_ID, GRID_ID, SITE_ID, d, var_name, out_val, unit, n_obs, is_complete)
            )

    stats = {
        "source_prefix": source_prefix,
        "days": len(season_days),
        "complete_days": complete_days,
        "incomplete_days": incomplete_days,
        "empty_days": empty_days,
        "variables": len(specs),
        "rows": len(daily_rows),
    }
    return daily_rows, stats


def collect_and_verify_variable(paths, source_prefix):
    """Scan all shards in small Arrow batches for one weather variable.

    Checks that every plot within a harvest year has an identical hourly series
    using canonical SHA-256 digests without converting nested lists to Python lists.
    Returns (ref_series, plots_checked).
    """
    cols = [
        "plot_uid",
        "harvest_year",
        f"{source_prefix}_dates",
        f"{source_prefix}_times",
        f"{source_prefix}_values",
    ]
    ref_digests = {}  # harvest_year -> (sha256, ref_plot_uid)
    ref_series = {}   # harvest_year -> (dates_arr, times_arr, vals_arr)
    plots_checked = 0

    for path in paths:
        pf = pq.ParquetFile(path)
        for batch in pf.iter_batches(batch_size=BATCH_SIZE, columns=cols):
            hy_col = batch.column(1)
            p_col = batch.column(0)
            d_col = batch.column(2)
            t_col = batch.column(3)
            v_col = batch.column(4)
            for i in range(batch.num_rows):
                hy = hy_col[i].as_py()
                plot_uid = p_col[i].as_py()
                d_arr = _arrow_list_slice(d_col, i)
                t_arr = _arrow_list_slice(t_col, i)
                v_arr = _arrow_list_slice(v_col, i)
                if d_arr is None or t_arr is None or v_arr is None:
                    raise ValueError(
                        f"{source_prefix} HY={hy} plot={plot_uid}: null weather list column"
                    )
                digest = series_digest(d_arr, t_arr, v_arr)
                plots_checked += 1
                if hy not in ref_digests:
                    ref_digests[hy] = (digest, plot_uid)
                    # Store compact independent copies so batch memory can be freed
                    ref_series[hy] = (
                        pa.concat_arrays([d_arr]),
                        pa.concat_arrays([t_arr]),
                        pa.concat_arrays([v_arr]),
                    )
                elif digest != ref_digests[hy][0]:
                    ref_uid = ref_digests[hy][1]
                    raise ValueError(
                        f"weather series mismatch for {source_prefix} in HY={hy}: "
                        f"plot {plot_uid} differs from reference plot {ref_uid}"
                    )
            del batch
    return ref_series, plots_checked


CREATE_TMP_WEATHER = """
CREATE TEMP TABLE tmp_weather (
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

INSERT_WEATHER = """
INSERT INTO curated.weather_daily (
    source_id, grid_id, site_id, date, variable, value, unit, n_obs, is_complete
)
SELECT source_id, grid_id, site_id, date, variable, value, unit, n_obs, is_complete
FROM tmp_weather
ON CONFLICT (source_id, grid_id, date, variable) DO NOTHING
"""


def run_load(conn, paths, run_id):
    all_daily_rows = []
    var_stats = []
    total_series_checked = 0

    for source_prefix, specs in WEATHER_SPECS:
        ref_series, plots_checked = collect_and_verify_variable(paths, source_prefix)
        daily_rows, st = _check_overlaps_and_build_daily(source_prefix, specs, ref_series)
        all_daily_rows.extend(daily_rows)
        var_stats.append(st)
        total_series_checked += plots_checked
        del ref_series

    with conn.transaction(), conn.cursor() as cur:
        cur.execute(CREATE_TMP_WEATHER)
        with cur.copy(
            "COPY tmp_weather (source_id, grid_id, site_id, date, variable, value, unit, n_obs, is_complete) FROM STDIN"
        ) as copy:
            for rec in all_daily_rows:
                copy.write_row(rec)

        cur.execute(INSERT_WEATHER)
        inserted = cur.rowcount

        cur.execute(
            "UPDATE ops.ingestion_run SET status = 'succeeded', finished_at = clock_timestamp(), "
            "rows_read = %s, rows_inserted = %s, rows_rejected = 0 WHERE run_id = %s",
            (len(all_daily_rows), inserted, run_id),
        )

    return {
        "rows_read": len(all_daily_rows),
        "inserted": inserted,
        "series_checked": total_series_checked,
        "var_stats": var_stats,
    }


def main(dbname=None):
    t0 = time.perf_counter()
    paths, _, checksum = verify_shards()

    with connect(dbname=dbname) as conn:
        run_id = conn.execute(
            "INSERT INTO ops.ingestion_run (source_id, job, status, checksum) "
            "VALUES (%s, 'load_weather', 'running', %s) RETURNING run_id",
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

        total_w, inc_w, null_w = conn.execute(
            "SELECT count(*), count(*) FILTER (WHERE NOT is_complete), "
            "count(*) FILTER (WHERE value IS NULL) FROM curated.weather_daily"
        ).fetchone()
        db_bytes = conn.execute("SELECT pg_database_size(current_database())").fetchone()[0]

    elapsed = time.perf_counter() - t0
    print(
        f"run {run_id} ({elapsed:.2f}s): read={stats['rows_read']} "
        f"inserted={stats['inserted']} series_checked={stats['series_checked']}"
    )
    for st in stats["var_stats"]:
        print(
            f"  {st['source_prefix']:24s} days={st['days']} complete={st['complete_days']} "
            f"incomplete={st['incomplete_days']} empty={st['empty_days']} rows={st['rows']}"
        )
    print(
        f"curated.weather_daily total={total_w} incomplete={inc_w} null_value={null_w} "
        f"db_size={db_bytes / (1024 * 1024):.2f} MiB"
    )


if __name__ == "__main__":
    main()
