#!/usr/bin/env python3
"""Step 1.3: Comprehensive DuckDB/Polars audit of FIP 1.0 Parquet & MIAPPE TSV files.

Answers audit questions 1-7 quantitatively using column projection and a strict
memory cap (suitable for 8 GB RAM machines). Writes structured JSON to
manifests/audit_results_fip.json so every report number is reproducible.
"""

from __future__ import annotations

import json
import sys
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path
from typing import Any

import duckdb
import polars as pl
import pyarrow.parquet as pq

REPO_ROOT = Path(__file__).resolve().parents[2]
FIP_DIR = REPO_ROOT / "data" / "raw" / "fip"
PARQUET_DIR = FIP_DIR / "data"
MIAPPE_DIR = FIP_DIR / "miappe"
OUT_JSON = REPO_ROOT / "manifests" / "audit_results_fip.json"

CORE_COLS = [
    "plot_uid",
    "yearsite_uid",
    "crop_type",
    "experiment_number",
    "plot_number",
    "range",
    "row",
    "lot",
    "latitude",
    "longitude",
    "spatial_check",
    "sowing_date",
    "harvest_date",
    "harvest_year",
    "genotype_id",
]

IMAGE_COLS = ["images", "image_dates", "image_times", "inner_plot_images"]

TIME_SERIES_TRAITS = ["canopy_cover", "height", "spike_count", "senescence"]
SCALAR_TRAITS = ["heading", "height_final", "yield", "yield_adjusted", "protein"]
WEATHER_VARS = [
    "temperature_air_10cm",
    "temperature_air_200cm",
    "temperature_soil_5cm",
    "humidity_air_10cm",
    "humidity_air_200cm",
    "precipitation_200cm",
    "irradiance_solar_200cm",
]


def safe_float(val: Any) -> float | None:
    if val is None:
        return None
    try:
        f = float(val)
        if f != f:  # NaN
            return None
        return f
    except (TypeError, ValueError):
        return None


def summarize_floats(vals: list[float]) -> dict[str, Any]:
    if not vals:
        return {"n": 0}
    s = pl.Series(vals, dtype=pl.Float64)
    return {
        "n": int(s.len()),
        "min": round(float(s.min()), 4),
        "p05": round(float(s.quantile(0.05)), 4),
        "p25": round(float(s.quantile(0.25)), 4),
        "median": round(float(s.median()), 4),
        "mean": round(float(s.mean()), 4),
        "p75": round(float(s.quantile(0.75)), 4),
        "p95": round(float(s.quantile(0.95)), 4),
        "max": round(float(s.max()), 4),
        "std": round(float(s.std()) if len(vals) > 1 else 0.0, 4),
    }


def split_name_from_file(path: Path) -> str:
    return path.name.split("-")[0]


def main() -> int:
    parquet_files = sorted(PARQUET_DIR.glob("*.parquet"))
    if not parquet_files:
        print(f"No parquet files found in {PARQUET_DIR}", file=sys.stderr)
        return 1

    # 1. Inspect actual Parquet schemas (metadata-only, zero row reads)
    schema_ref = pq.read_schema(parquet_files[0])
    schema_info = [
        {"name": f.name, "arrow_type": str(f.type), "nullable": f.nullable}
        for f in schema_ref
    ]
    schema_diffs: list[dict[str, Any]] = []
    file_stats: list[dict[str, Any]] = []
    for pf in parquet_files:
        sc = pq.read_schema(pf)
        md = pq.read_metadata(pf)
        file_stats.append(
            {
                "file": pf.name,
                "split": split_name_from_file(pf),
                "rows": md.num_rows,
                "row_groups": md.num_row_groups,
                "size_bytes": pf.stat().st_size,
            }
        )
        if [(f.name, str(f.type)) for f in sc] != [(f.name, str(f.type)) for f in schema_ref]:
            schema_diffs.append({"file": pf.name, "diff": True})

    # 2. Check DuckDB memory-capped query for core columns across all splits
    con = duckdb.connect()
    con.execute("SET memory_limit='1GB'")
    con.execute("SET threads=2")

    # Build trait meta columns + value/date presence columns
    trait_scalar_cols: list[str] = []
    for t in SCALAR_TRAITS:
        trait_scalar_cols.extend(
            [
                f"{t}_value",
                f"{t}_date",
                f"{t}_blue",
                f"{t}_heritability",
                f"{t}_trait_id",
                f"{t}_trait_name",
                f"{t}_method_id",
                f"{t}_method_name",
                f"{t}_si_unit",
                f"{t}_responsible",
            ]
        )

    ts_meta_cols: list[str] = []
    for t in TIME_SERIES_TRAITS:
        ts_meta_cols.extend(
            [
                f"{t}_trait_id",
                f"{t}_trait_name",
                f"{t}_method_id",
                f"{t}_method_name",
                f"{t}_si_unit",
                f"{t}_responsible",
            ]
        )

    # Read lightweight scalar table with Polars column projection per file
    scalar_frames: list[pl.DataFrame] = []
    img_records_rows = 0
    total_orig_img_refs = 0
    total_inner_img_refs = 0
    unique_inner_img_refs: set[str] = set()
    inner_per_year: Counter[int] = Counter()
    orig_per_year: Counter[int] = Counter()
    inner_by_prefix: Counter[str] = Counter()

    # Date metrics (days before harvest & days after sowing)
    dbh_all: list[int] = []
    das_all: list[int] = []
    img_counts_per_plot: list[int] = []
    inner_counts_per_plot: list[int] = []
    img_dates_distinct_per_plot: list[int] = []
    img_counts_by_year: dict[int, list[int]] = defaultdict(list)
    inner_counts_by_year: dict[int, list[int]] = defaultdict(list)
    dbh_by_year: dict[int, list[int]] = defaultdict(list)
    cutoff_coverage: dict[int, dict[str, int]] = {
        c: {"plots_with_ge1_img": 0, "plots_total_with_harvest": 0, "imgs_before_cutoff": 0}
        for c in [0, 7, 14, 21, 30, 45, 60, 75, 90]
    }
    heading_dbh: list[int] = []
    sow_to_harvest: list[int] = []
    date_window_by_year: dict[int, dict[str, str | None]] = defaultdict(dict)

    # Time series trait presence & lengths
    ts_has_plot: dict[str, list[bool]] = {t: [] for t in TIME_SERIES_TRAITS}
    ts_counts: dict[str, list[int]] = {t: [] for t in TIME_SERIES_TRAITS}
    ts_value_samples: dict[str, list[float]] = {t: [] for t in TIME_SERIES_TRAITS}
    ts_post_harvest_obs: dict[str, int] = {t: 0 for t in TIME_SERIES_TRAITS}
    ts_total_obs: dict[str, int] = {t: 0 for t in TIME_SERIES_TRAITS}
    ts_date_dbh: dict[str, list[int]] = {t: [] for t in TIME_SERIES_TRAITS}

    # Weather summary (extract unique daily series per harvest_year)
    weather_daily_by_year: dict[str, dict[str, dict[str, list[float]]]] = defaultdict(
        lambda: defaultdict(lambda: defaultdict(list))
    )
    weather_time_steps: dict[str, set[str]] = defaultdict(set)
    weather_len_per_plot: dict[str, list[int]] = defaultdict(list)
    weather_non_empty_plots: dict[str, int] = defaultdict(int)
    weather_date_range: dict[str, dict[str, str]] = {}

    for pf in parquet_files:
        split = split_name_from_file(pf)
        # Lightweight scalar read (cast float16 -> float64 on pandas/polars safely)
        df_s = pl.read_parquet(pf, columns=CORE_COLS + trait_scalar_cols + ts_meta_cols)
        df_s = df_s.with_columns(pl.lit(split).alias("_split"), pl.lit(pf.name).alias("_file"))
        scalar_frames.append(df_s)

        # Read image columns only
        df_i = pl.read_parquet(
            pf,
            columns=["plot_uid", "harvest_year", "sowing_date", "harvest_date", "heading_date"] + IMAGE_COLS,
        )
        for row in df_i.iter_rows(named=True):
            hy = int(row["harvest_year"]) if row["harvest_year"] is not None else -1
            sow: date | None = row["sowing_date"]
            harv: date | None = row["harvest_date"]
            head: date | None = row["heading_date"]
            imgs = row["images"] or []
            inner = row["inner_plot_images"] or []
            idates = row["image_dates"] or []

            img_records_rows += 1
            total_orig_img_refs += len(imgs)
            total_inner_img_refs += len(inner)
            orig_per_year[hy] += len(imgs)
            inner_per_year[hy] += len(inner)
            img_counts_per_plot.append(len(imgs))
            inner_counts_per_plot.append(len(inner))
            img_counts_by_year[hy].append(len(imgs))
            inner_counts_by_year[hy].append(len(inner))

            for ip in inner:
                if ip is not None:
                    unique_inner_img_refs.add(ip)
                    parts = ip.split("/")
                    if len(parts) >= 3:
                        inner_by_prefix["/".join(parts[:3])] += 1

            distinct_d = {d for d in idates if d is not None}
            img_dates_distinct_per_plot.append(len(distinct_d))

            if sow and harv:
                sow_to_harvest.append((harv - sow).days)
            if head and harv:
                heading_dbh.append((harv - head).days)

            if idates:
                valid_d = [d for d in idates if d is not None]
                if valid_d:
                    dmin, dmax = min(valid_d).isoformat(), max(valid_d).isoformat()
                    cur = date_window_by_year[hy]
                    if not cur.get("min_img_date") or dmin < cur["min_img_date"]:
                        cur["min_img_date"] = dmin
                    if not cur.get("max_img_date") or dmax > cur["max_img_date"]:
                        cur["max_img_date"] = dmax
                if harv:
                    dbhs = [(harv - d).days for d in valid_d]
                    dbh_all.extend(dbhs)
                    dbh_by_year[hy].extend(dbhs)
                    for c in cutoff_coverage:
                        cutoff_coverage[c]["plots_total_with_harvest"] += 1
                        cnt = sum(1 for x in dbhs if x >= c)
                        cutoff_coverage[c]["imgs_before_cutoff"] += cnt
                        if cnt >= 1:
                            cutoff_coverage[c]["plots_with_ge1_img"] += 1
                if sow:
                    das_all.extend([(d - sow).days for d in valid_d])
        del df_i

        # Time-series traits (read one trait pair at a time to stay tiny in RAM)
        for t in TIME_SERIES_TRAITS:
            dft = pl.read_parquet(pf, columns=["harvest_date", f"{t}_values", f"{t}_dates"])
            for row in dft.iter_rows(named=True):
                vals = row[f"{t}_values"] or []
                dts = row[f"{t}_dates"] or []
                harv = row["harvest_date"]
                valid_pairs = [(v, d) for v, d in zip(vals, dts) if v is not None]
                has_any = len(valid_pairs) > 0
                ts_has_plot[t].append(has_any)
                ts_counts[t].append(len(valid_pairs))
                ts_total_obs[t] += len(valid_pairs)
                for v, d in valid_pairs:
                    fv = safe_float(v)
                    if fv is not None and len(ts_value_samples[t]) < 50000:
                        ts_value_samples[t].append(fv)
                    if harv and d:
                        delta = (harv - d).days
                        ts_date_dbh[t].append(delta)
                        if delta < 0:
                            ts_post_harvest_obs[t] += 1
            del dft

        # Weather variables — read one variable at a time, capture first non-empty per yearsite/year
        for w in WEATHER_VARS:
            dfw = pl.read_parquet(
                pf,
                columns=["harvest_year", "yearsite_uid", f"{w}_values", f"{w}_dates", f"{w}_times"],
            )
            for row in dfw.iter_rows(named=True):
                hy = str(row["harvest_year"])
                vals = row[f"{w}_values"] or []
                dts = row[f"{w}_dates"] or []
                tms = row[f"{w}_times"] or []
                weather_len_per_plot[w].append(len(vals))
                if len(vals) > 0:
                    weather_non_empty_plots[w] += 1
                    # Sample first 5 plots per harvest year for daily aggregation & time step detection
                    if len(weather_time_steps[w]) < 200:
                        for tm in tms[:200]:
                            if tm is not None:
                                weather_time_steps[w].add(str(tm))
                    if dts:
                        dmin = min(d for d in dts if d is not None).isoformat()
                        dmax = max(d for d in dts if d is not None).isoformat()
                        cur = weather_date_range.setdefault(w, {"min": dmin, "max": dmax})
                        if dmin < cur["min"]:
                            cur["min"] = dmin
                        if dmax > cur["max"]:
                            cur["max"] = dmax
                    # Capture daily aggregates for unique year comparison (only store first plot per year if not yet stored)
                    if hy not in weather_daily_by_year[w]:
                        for v, d in zip(vals, dts):
                            fv = safe_float(v)
                            if fv is not None and d is not None:
                                weather_daily_by_year[w][hy][d.isoformat()].append(fv)
            del dfw

    # Combine scalar dataframe across all shards (4,058 rows — tiny!)
    df = pl.concat(scalar_frames, how="vertical_relaxed")
    n_rows = df.height

    # Cast float16 cols to float64 for clean stats
    float16_cols = [c for c, dt in zip(df.columns, df.dtypes) if dt == pl.Float16]
    if float16_cols:
        df = df.with_columns([pl.col(c).cast(pl.Float64) for c in float16_cols])

    # Question 1: Linkage & uniqueness
    n_unique_plot_uid = df["plot_uid"].n_unique()
    dup_plot_uids = (
        df.group_by("plot_uid").len().filter(pl.col("len") > 1).sort("len", descending=True)
    )
    has_sowing = int(df["sowing_date"].is_not_null().sum())
    has_harvest = int(df["harvest_date"].is_not_null().sum())
    has_lat = int(df["latitude"].is_not_null().sum())
    has_lon = int(df["longitude"].is_not_null().sum())
    has_genotype = int(df["genotype_id"].is_not_null().sum())
    has_any_img = sum(1 for c in img_counts_per_plot if c > 0)
    has_any_inner = sum(1 for c in inner_counts_per_plot if c > 0)

    # Check plot_uid overlap with HF tree listing
    hf_tree_path = REPO_ROOT / "manifests" / "remote_listings" / "hf_fip1_tree.json"
    tree_overlap: dict[str, Any] = {}
    if hf_tree_path.exists():
        tree_items = json.loads(hf_tree_path.read_text(encoding="utf-8"))["items"]
        tree_pngs = {x["path"] for x in tree_items if x.get("type") == "file" and x["path"].endswith(".png")}
        # Compare parquet inner_plot_images paths (strip HF resolve URL prefix if present)
        hf_prefix = "https://huggingface.co/datasets/mikeboss/FIP1/resolve/main/"
        norm_parquet = {
            (p[len(hf_prefix):] if p.startswith(hf_prefix) else p).lstrip("/")
            for p in unique_inner_img_refs
        }
        sample_pq = sorted(norm_parquet)[:5]
        sample_tr = sorted(tree_pngs)[:5]
        # Try matching with and without 'data/' prefix
        exact_match = len(norm_parquet & tree_pngs)
        prefixed_pq = {p if p.startswith("data/") else f"data/{p}" for p in norm_parquet}
        prefix_match = len(prefixed_pq & tree_pngs)
        tree_overlap = {
            "parquet_unique_inner_refs": len(norm_parquet),
            "hf_tree_png_count": len(tree_pngs),
            "exact_match_count": exact_match,
            "data_prefixed_match_count": prefix_match,
            "sample_parquet_paths": sample_pq,
            "sample_hf_tree_paths": sample_tr,
            "in_parquet_not_hf_tree": len(prefixed_pq - tree_pngs),
            "in_hf_tree_not_parquet": len(tree_pngs - prefixed_pq),
        }

    # Check MIAPPE join coverage
    miappe_summary: dict[str, Any] = {}
    for tsv_path in sorted(MIAPPE_DIR.glob("*.tsv")):
        mdf = pl.read_csv(tsv_path, separator="\t", ignore_errors=True, infer_schema_length=1000)
        miappe_summary[tsv_path.name] = {
            "rows": mdf.height,
            "cols": mdf.columns,
            "sample_row": mdf.head(1).to_dicts()[0] if mdf.height > 0 else None,
        }
        if tsv_path.name == "observation_unit.tsv":
            ou_col = "obsUnitId" if "obsUnitId" in mdf.columns else next((c for c in mdf.columns if "id" in c.lower()), None)
            if ou_col:
                pq_uids = set(df["plot_uid"].drop_nulls().to_list())
                ou_vals = set(mdf[ou_col].drop_nulls().cast(pl.String).to_list())
                miappe_summary[tsv_path.name]["id_col_checked"] = ou_col
                miappe_summary[tsv_path.name]["unique_ids"] = len(ou_vals)
                miappe_summary[tsv_path.name]["overlap_with_parquet_plot_uid"] = len(pq_uids & ou_vals)

    # Question 2: Seasons & yearsites
    season_summary = (
        df.group_by(["harvest_year", "yearsite_uid", "experiment_number"])
        .agg(
            pl.len().alias("plots"),
            pl.col("plot_uid").n_unique().alias("unique_plots"),
            pl.col("genotype_id").n_unique().alias("unique_genotypes"),
            pl.col("lot").n_unique().alias("unique_lots"),
            pl.col("sowing_date").min().alias("sowing_min"),
            pl.col("sowing_date").max().alias("sowing_max"),
            pl.col("harvest_date").min().alias("harvest_min"),
            pl.col("harvest_date").max().alias("harvest_max"),
            pl.col("yield_value").is_not_null().sum().alias("has_yield"),
            pl.col("yield_adjusted_value").is_not_null().sum().alias("has_yield_adjusted"),
            pl.col("heading_value").is_not_null().sum().alias("has_heading"),
            pl.col("protein_value").is_not_null().sum().alias("has_protein"),
            pl.col("height_final_value").is_not_null().sum().alias("has_height_final"),
            pl.col("spatial_check").is_not_null().sum().alias("non_null_spatial_check"),
            (pl.col("spatial_check") > 0).sum().alias("spatial_check_gt0"),
        )
        .sort(["harvest_year", "yearsite_uid", "experiment_number"])
    )
    season_rows = [
        {k: (v.isoformat() if isinstance(v, date) else v) for k, v in r.items()}
        for r in season_summary.to_dicts()
    ]

    split_summary = (
        df.group_by("_split")
        .agg(
            pl.len().alias("plots"),
            pl.col("harvest_year").unique().sort().alias("years"),
            pl.col("genotype_id").n_unique().alias("unique_genotypes"),
            pl.col("yield_value").is_not_null().sum().alias("has_yield"),
            pl.col("yield_adjusted_value").is_not_null().sum().alias("has_yield_adjusted"),
        )
        .sort("_split")
        .to_dicts()
    )

    # Question 3: Yield metadata & distributions
    yield_audit: dict[str, Any] = {}
    for col in ["yield", "yield_adjusted", "protein", "heading", "height_final"]:
        vals = df[f"{col}_value"].drop_nulls().to_list()
        blues = df[f"{col}_blue"].drop_nulls().to_list()
        h2s = df[f"{col}_heritability"].drop_nulls().to_list()
        meta_unique: dict[str, list[Any]] = {}
        for suf in ["trait_id", "trait_name", "method_id", "method_name", "si_unit", "responsible"]:
            meta_unique[suf] = [
                v for v in df[f"{col}_{suf}"].drop_nulls().unique().to_list()
            ]
        by_year = {}
        for hy in sorted(df["harvest_year"].drop_nulls().unique().to_list()):
            sub = df.filter(pl.col("harvest_year") == hy)[f"{col}_value"].drop_nulls().to_list()
            by_year[str(hy)] = summarize_floats(sub)
        yield_audit[col] = {
            "non_null_value": len(vals),
            "non_null_pct": round(100.0 * len(vals) / n_rows, 2),
            "non_null_date": int(df[f"{col}_date"].is_not_null().sum()),
            "non_null_blue": len(blues),
            "non_null_heritability": len(h2s),
            "metadata": meta_unique,
            "value_stats": summarize_floats(vals),
            "blue_stats": summarize_floats(blues),
            "heritability_stats": summarize_floats(h2s),
            "by_year": by_year,
        }

    # Compare yield_value vs yield_adjusted_value directly on overlapping plots
    both_y = df.filter(
        pl.col("yield_value").is_not_null() & pl.col("yield_adjusted_value").is_not_null()
    )
    if both_y.height > 0:
        diff_y = (both_y["yield_adjusted_value"] - both_y["yield_value"]).to_list()
        corr_y = both_y.select(pl.corr("yield_value", "yield_adjusted_value")).item()
        yield_comparison = {
            "both_non_null": both_y.height,
            "only_yield_value": int(
                df.filter(pl.col("yield_value").is_not_null() & pl.col("yield_adjusted_value").is_null()).height
            ),
            "only_yield_adjusted": int(
                df.filter(pl.col("yield_value").is_null() & pl.col("yield_adjusted_value").is_not_null()).height
            ),
            "pearson_r": round(float(corr_y), 6) if corr_y is not None else None,
            "diff_stats_adj_minus_raw": summarize_floats([float(x) for x in diff_y]),
        }
    else:
        yield_comparison = {"both_non_null": 0}

    # Compare yield_value vs yield_blue
    both_yb = df.filter(pl.col("yield_value").is_not_null() & pl.col("yield_blue").is_not_null())
    if both_yb.height > 0:
        corr_yb = both_yb.select(pl.corr("yield_value", "yield_blue")).item()
        yield_comparison["yield_value_vs_blue_n"] = both_yb.height
        yield_comparison["yield_value_vs_blue_r"] = round(float(corr_yb), 6) if corr_yb is not None else None

    # Time series traits summary
    ts_audit: dict[str, Any] = {}
    for t in TIME_SERIES_TRAITS:
        meta_unique = {
            suf: [v for v in df[f"{t}_{suf}"].drop_nulls().unique().to_list()]
            for suf in ["trait_id", "trait_name", "method_id", "method_name", "si_unit", "responsible"]
        }
        has_n = sum(1 for x in ts_has_plot[t] if x)
        ts_audit[t] = {
            "plots_with_data": has_n,
            "plots_pct": round(100.0 * has_n / n_rows, 2),
            "total_observations": ts_total_obs[t],
            "obs_per_plot_stats": summarize_floats([float(x) for x in ts_counts[t] if x > 0]),
            "value_stats_sample": summarize_floats(ts_value_samples[t]),
            "post_harvest_observations": ts_post_harvest_obs[t],
            "dbh_stats": summarize_floats([float(x) for x in ts_date_dbh[t]]),
            "metadata": meta_unique,
        }

    # Question 5: Coordinates & weather
    coord_stats = {
        "lat_non_null": has_lat,
        "lon_non_null": has_lon,
        "lat_min": float(df["latitude"].min()) if has_lat else None,
        "lat_max": float(df["latitude"].max()) if has_lat else None,
        "lon_min": float(df["longitude"].min()) if has_lon else None,
        "lon_max": float(df["longitude"].max()) if has_lon else None,
        "unique_lat_lon_pairs": int(df.select(["latitude", "longitude"]).drop_nulls().unique().height),
        "unique_lat_lon_rounded_3dp": int(
            df.select(
                pl.col("latitude").round(3), pl.col("longitude").round(3)
            ).drop_nulls().unique().height
        ),
        "lot_centroids": (
            df.group_by(["harvest_year", "lot"])
            .agg(
                pl.len().alias("plots"),
                pl.col("latitude").mean().round(6).alias("lat_mean"),
                pl.col("longitude").mean().round(6).alias("lon_mean"),
            )
            .sort(["harvest_year", "lot"])
            .to_dicts()
        ),
    }

    weather_audit: dict[str, Any] = {}
    for w in WEATHER_VARS:
        # Summarize daily values from captured sample (first plot per harvest year)
        daily_vals: dict[str, float] = {}
        for hy, dmap in weather_daily_by_year[w].items():
            for dt_str, vs in dmap.items():
                if w == "precipitation_200cm":
                    daily_vals[dt_str] = sum(vs)
                else:
                    daily_vals[dt_str] = sum(vs) / len(vs)
        weather_audit[w] = {
            "non_empty_plots": weather_non_empty_plots[w],
            "non_empty_pct": round(100.0 * weather_non_empty_plots[w] / n_rows, 2),
            "len_per_plot_stats": summarize_floats([float(x) for x in weather_len_per_plot[w]]),
            "date_range": weather_date_range.get(w),
            "distinct_times_sample": sorted(weather_time_steps[w])[:30],
            "distinct_times_count_sample": len(weather_time_steps[w]),
            "years_captured": sorted(weather_daily_by_year[w].keys()),
            "sample_daily_days": len(daily_vals),
            "sample_daily_stats": summarize_floats(list(daily_vals.values())),
        }

    # Check if weather series are identical within a harvest year (site-level vs plot-level!)
    # Compare precipitation_200cm & temperature_air_200cm lengths/checksums across plots in same yearsite
    weather_uniqueness_check: dict[str, Any] = {}
    sample_pf = sorted(PARQUET_DIR.glob("train-*.parquet"))[0]
    df_wc = pl.read_parquet(
        sample_pf,
        columns=["yearsite_uid", "harvest_year", "sowing_date", "harvest_date", "temperature_air_200cm_values", "temperature_air_200cm_dates"],
    )
    by_ys_sig: dict[str, set[tuple[int, float, float, str, str]]] = defaultdict(set)
    for row in df_wc.iter_rows(named=True):
        vs = [safe_float(v) for v in (row["temperature_air_200cm_values"] or [])]
        vs = [v for v in vs if v is not None]
        dts = [d for d in (row["temperature_air_200cm_dates"] or []) if d is not None]
        if vs and dts:
            sig = (len(vs), round(vs[0], 3), round(vs[-1], 3), min(dts).isoformat(), max(dts).isoformat())
            by_ys_sig[str(row["yearsite_uid"])].add(sig)
    weather_uniqueness_check = {
        "file_checked": sample_pf.name,
        "signatures_per_yearsite_temp200": {k: len(v) for k, v in sorted(by_ys_sig.items())},
    }

    # Question 7: Check plots & repeated genotypes
    sc_dist = df.group_by("spatial_check").len().sort("spatial_check").to_dicts()
    geno_counts = df.filter(pl.col("genotype_id").is_not_null()).group_by("genotype_id").agg(
        pl.len().alias("plot_rows"),
        pl.col("harvest_year").n_unique().alias("years_present"),
        pl.col("_split").n_unique().alias("splits_present"),
    )
    n_unique_geno = geno_counts.height
    geno_in_multi_plots = int(geno_counts.filter(pl.col("plot_rows") > 1).height)
    geno_in_multi_years = int(geno_counts.filter(pl.col("years_present") > 1).height)
    geno_in_multi_splits = int(geno_counts.filter(pl.col("splits_present") > 1).height)
    top_genos = geno_counts.sort("plot_rows", descending=True).head(15).to_dicts()

    # Check genotype overlap between train and test splits
    split_genos = {
        sp: set(df.filter(pl.col("_split") == sp)["genotype_id"].drop_nulls().to_list())
        for sp in sorted(df["_split"].unique().to_list())
    }
    train_g = split_genos.get("train", set())
    split_geno_overlap = {
        sp: {
            "unique_genotypes": len(gs),
            "overlap_with_train": len(gs & train_g),
            "pct_in_train": round(100.0 * len(gs & train_g) / len(gs), 2) if gs else 0.0,
        }
        for sp, gs in split_genos.items()
    }

    # Check spatial_check=1 genotypes vs harvest years
    check_rows = df.filter(pl.col("spatial_check").is_not_null() & (pl.col("spatial_check") > 0))
    check_summary = {
        "spatial_check_distribution": sc_dist,
        "plots_with_spatial_check_gt0": check_rows.height,
        "check_genotypes_unique": int(check_rows["genotype_id"].n_unique()) if check_rows.height else 0,
        "check_top_genotypes": (
            check_rows.group_by(["spatial_check", "genotype_id"])
            .agg(pl.len().alias("plots"), pl.col("harvest_year").unique().sort().alias("years"))
            .sort("plots", descending=True)
            .head(20)
            .to_dicts()
            if check_rows.height
            else []
        ),
    }

    # Missingness by harvest year for key columns
    key_cols_miss = [
        "plot_uid", "yearsite_uid", "genotype_id", "latitude", "longitude",
        "sowing_date", "harvest_date", "spatial_check",
        "heading_value", "height_final_value", "yield_value", "yield_adjusted_value", "protein_value",
    ]
    missing_overall = {
        c: {
            "non_null": int(df[c].is_not_null().sum()),
            "null": int(df[c].is_null().sum()),
            "non_null_pct": round(100.0 * int(df[c].is_not_null().sum()) / n_rows, 2),
        }
        for c in key_cols_miss
    }

    results: dict[str, Any] = {
        "schema_columns": schema_info,
        "schema_column_count": len(schema_info),
        "schema_diffs_across_shards": schema_diffs,
        "parquet_files": file_stats,
        "totals": {
            "rows": n_rows,
            "unique_plot_uid": n_unique_plot_uid,
            "duplicate_plot_uids": dup_plot_uids.height,
            "duplicate_plot_uid_examples": dup_plot_uids.head(10).to_dicts(),
            "plots_with_sowing_date": has_sowing,
            "plots_with_harvest_date": has_harvest,
            "plots_with_lat_lon": has_lat,
            "plots_with_genotype_id": has_genotype,
            "plots_with_orig_image_refs": has_any_img,
            "plots_with_inner_image_refs": has_any_inner,
            "total_orig_image_refs": total_orig_img_refs,
            "total_inner_image_refs": total_inner_img_refs,
            "unique_inner_image_refs": len(unique_inner_img_refs),
        },
        "hf_tree_overlap": tree_overlap,
        "inner_image_refs_by_year": {str(k): v for k, v in sorted(inner_per_year.items())},
        "orig_image_refs_by_year": {str(k): v for k, v in sorted(orig_per_year.items())},
        "inner_image_refs_by_prefix": dict(inner_by_prefix.most_common()),
        "miappe_summary": miappe_summary,
        "seasons": season_rows,
        "splits": split_summary,
        "missing_overall": missing_overall,
        "scalar_traits": yield_audit,
        "yield_comparison": yield_comparison,
        "time_series_traits": ts_audit,
        "dates": {
            "sowing_to_harvest_days": summarize_floats([float(x) for x in sow_to_harvest]),
            "heading_days_before_harvest": summarize_floats([float(x) for x in heading_dbh]),
            "orig_images_per_plot": summarize_floats([float(x) for x in img_counts_per_plot]),
            "inner_images_per_plot": summarize_floats([float(x) for x in inner_counts_per_plot]),
            "distinct_img_dates_per_plot": summarize_floats([float(x) for x in img_dates_distinct_per_plot]),
            "image_days_before_harvest": summarize_floats([float(x) for x in dbh_all]),
            "image_days_after_sowing": summarize_floats([float(x) for x in das_all]),
            "by_year_inner_imgs_per_plot": {
                str(k): summarize_floats([float(x) for x in v]) for k, v in sorted(inner_counts_by_year.items())
            },
            "by_year_dbh": {
                str(k): summarize_floats([float(x) for x in v]) for k, v in sorted(dbh_by_year.items())
            },
            "by_year_img_date_window": {str(k): v for k, v in sorted(date_window_by_year.items())},
            "cutoff_coverage_days_before_harvest": {str(k): v for k, v in cutoff_coverage.items()},
        },
        "coordinates": coord_stats,
        "weather": weather_audit,
        "weather_uniqueness_check": weather_uniqueness_check,
        "genotypes_and_checks": {
            "unique_genotypes": n_unique_geno,
            "genotypes_in_multiple_plots": geno_in_multi_plots,
            "genotypes_in_multiple_years": geno_in_multi_years,
            "genotypes_in_multiple_splits": geno_in_multi_splits,
            "top_genotypes_by_plot_count": top_genos,
            "split_genotype_overlap_with_train": split_geno_overlap,
            "checks": check_summary,
        },
    }

    OUT_JSON.write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Wrote {OUT_JSON} ({OUT_JSON.stat().st_size:,} B)")
    print(
        f"Summary: rows={n_rows}, unique_plot_uid={n_unique_plot_uid}, "
        f"unique_inner_imgs={len(unique_inner_img_refs)}, "
        f"yield_non_null={yield_audit['yield']['non_null_value']}, "
        f"yield_adj_non_null={yield_audit['yield_adjusted']['non_null_value']}, "
        f"unique_genotypes={n_unique_geno}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
