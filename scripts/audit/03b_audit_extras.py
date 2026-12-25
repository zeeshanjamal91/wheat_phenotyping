#!/usr/bin/env python3
"""Step 1.3b: Supplemental exact checks on FIP 1.0 Parquet & MIAPPE tables.

Saves manifests/audit_results_extras.json covering:
- EPSG:3395 (swapped lat/lon) -> WGS84 (EPSG:4326) bounding box & centroid
- Exact inner_plot_images vs HF tree match after stripping URL prefix
- Duplicate inner_plot_images references (same-plot vs cross-plot)
- inner_plot_images vs image_dates length mismatch / alignment_dates check
- Exact yield_adjusted / yield ratio by yearsite_uid
- MIAPPE observation_unit.tsv obsUnitId -> plot_uid join
- Per-yearsite missingness matrix & distinct weather vector count
- Exact split overlap counts for check plots (spatial_check = 1)
"""

from __future__ import annotations

import json
import math
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any

import polars as pl

REPO_ROOT = Path(__file__).resolve().parents[2]
PARQUET_DIR = REPO_ROOT / "data" / "raw" / "fip" / "data"
MIAPPE_DIR = REPO_ROOT / "data" / "raw" / "fip" / "miappe"
TREE_JSON = REPO_ROOT / "manifests" / "remote_listings" / "hf_fip1_tree.json"
OUT_JSON = REPO_ROOT / "manifests" / "audit_results_extras.json"

HF_PREFIX = "https://huggingface.co/datasets/mikeboss/FIP1/resolve/main/"
DATE_RE = re.compile(r"_(\d{8})_\d{6}\.png$")


def epsg3395_to_wgs84(x_easting: float, y_northing: float) -> tuple[float, float]:
    a = 6378137.0
    f = 1.0 / 298.257223563
    e = math.sqrt(2 * f - f * f)
    lon = math.degrees(x_easting / a)
    ts = math.exp(-y_northing / a)
    phi = math.pi / 2 - 2 * math.atan(ts)
    for _ in range(15):
        con = e * math.sin(phi)
        phi_new = math.pi / 2 - 2 * math.atan(ts * ((1 - con) / (1 + con)) ** (e / 2))
        if abs(phi_new - phi) < 1e-12:
            break
        phi = phi_new
    return math.degrees(phi), lon


def main() -> int:
    pq_files = sorted(PARQUET_DIR.glob("*.parquet"))
    ts_traits = ["canopy_cover", "height", "spike_count", "senescence"]

    rows_meta: list[dict[str, Any]] = []
    ref_counts: Counter[str] = Counter()
    ref_plots: dict[str, set[str]] = {}
    len_mismatch_img_dates = 0
    len_mismatch_align_dates = 0
    naive_zip_date_errors = 0
    align_zip_date_errors = 0
    dup_by_yearsite: Counter[str] = Counter()
    dup_extra_by_yearsite: Counter[str] = Counter()

    for pf in pq_files:
        split = pf.name.split("-")[0]
        cols = [
            "plot_uid",
            "yearsite_uid",
            "harvest_year",
            "latitude",
            "longitude",
            "sowing_date",
            "harvest_date",
            "genotype_id",
            "spatial_check",
            "yield_value",
            "yield_adjusted_value",
            "heading_value",
            "height_final_value",
            "protein_value",
            "images",
            "image_dates",
            "inner_plot_images",
            "alignment_dates",
            "temperature_air_200cm_values",
            "temperature_air_200cm_dates",
        ] + [f"{t}_values" for t in ts_traits]
        df = pl.read_parquet(pf, columns=cols)
        for r in df.iter_rows(named=True):
            imgs = r["images"] or []
            dts = r["image_dates"] or []
            inner = r["inner_plot_images"] or []
            adts = r["alignment_dates"] or []
            ys = str(r["yearsite_uid"])

            if len(inner) != len(dts):
                len_mismatch_img_dates += 1
            if len(inner) != len(adts):
                len_mismatch_align_dates += 1

            seen_here: set[str] = set()
            for ip in inner:
                norm = ip[len(HF_PREFIX):] if ip.startswith(HF_PREFIX) else ip
                ref_counts[norm] += 1
                ref_plots.setdefault(norm, set()).add(r["plot_uid"])
                if norm in seen_here:
                    dup_extra_by_yearsite[ys] += 1
                else:
                    seen_here.add(norm)

            for ip, dt in zip(inner, dts):
                m = DATE_RE.search(ip)
                if m and dt:
                    fd = f"{m.group(1)[:4]}-{m.group(1)[4:6]}-{m.group(1)[6:8]}"
                    if fd != dt.isoformat():
                        naive_zip_date_errors += 1

            for ip, dt in zip(inner, adts):
                m = DATE_RE.search(ip)
                if m and dt:
                    fd = f"{m.group(1)[:4]}-{m.group(1)[4:6]}-{m.group(1)[6:8]}"
                    if fd != dt.isoformat():
                        align_zip_date_errors += 1

            t_vals = r["temperature_air_200cm_values"] or []
            t_dts = r["temperature_air_200cm_dates"] or []
            w_sig = (
                len(t_vals),
                str(min(t_dts)) if t_dts else None,
                str(max(t_dts)) if t_dts else None,
                round(float(t_vals[0]), 2) if t_vals else None,
                round(float(t_vals[-1]), 2) if t_vals else None,
            )

            rows_meta.append(
                {
                    "split": split,
                    "plot_uid": r["plot_uid"],
                    "yearsite_uid": ys,
                    "harvest_year": int(r["harvest_year"]),
                    "raw_lat_x": float(r["latitude"]),
                    "raw_lon_y": float(r["longitude"]),
                    "sowing_date": str(r["sowing_date"]),
                    "harvest_date": str(r["harvest_date"]),
                    "genotype_id": r["genotype_id"],
                    "spatial_check": int(r["spatial_check"] or 0),
                    "yield_value": float(r["yield_value"]) if r["yield_value"] is not None else None,
                    "yield_adjusted_value": float(r["yield_adjusted_value"]) if r["yield_adjusted_value"] is not None else None,
                    "has_heading": r["heading_value"] is not None,
                    "has_height_final": r["height_final_value"] is not None,
                    "has_yield": r["yield_value"] is not None,
                    "has_yield_adj": r["yield_adjusted_value"] is not None,
                    "has_protein": r["protein_value"] is not None,
                    "has_canopy": bool(r["canopy_cover_values"]),
                    "has_height": bool(r["height_values"]),
                    "has_spike": bool(r["spike_count_values"]),
                    "has_senescence": bool(r["senescence_values"]),
                    "n_orig_imgs": len(imgs),
                    "n_inner_imgs": len(inner),
                    "w_sig": str(w_sig),
                }
            )
        del df

    mdf = pl.DataFrame(rows_meta)

    # Coordinate conversion
    xmin, xmax = float(mdf["raw_lat_x"].min()), float(mdf["raw_lat_x"].max())
    ymin, ymax = float(mdf["raw_lon_y"].min()), float(mdf["raw_lon_y"].max())
    lat_min, lon_min = epsg3395_to_wgs84(xmin, ymin)
    lat_max, lon_max = epsg3395_to_wgs84(xmax, ymax)
    lat_ctr, lon_ctr = epsg3395_to_wgs84((xmin + xmax) / 2, (ymin + ymax) / 2)

    # Tree overlap
    tree_items = json.loads(TREE_JSON.read_text(encoding="utf-8"))["items"]
    tree_pngs = {x["path"] for x in tree_items if x.get("type") == "file" and x["path"].endswith(".png")}
    pq_pngs = set(ref_counts.keys())
    dups = [(p, c) for p, c in ref_counts.items() if c > 1]
    for p, _ in dups:
        pid = next(iter(ref_plots[p]))
        dup_by_yearsite[pid[:7]] += 1

    # Yield ratio by yearsite
    yr_rows = (
        mdf.filter(pl.col("yield_value").is_not_null() & (pl.col("yield_value") > 0))
        .with_columns((pl.col("yield_adjusted_value") / pl.col("yield_value")).alias("ratio"))
        .group_by(["harvest_year", "yearsite_uid"])
        .agg(
            pl.len().alias("n"),
            pl.col("ratio").min().round(5).alias("ratio_min"),
            pl.col("ratio").median().round(5).alias("ratio_med"),
            pl.col("ratio").max().round(5).alias("ratio_max"),
            pl.col("yield_value").median().round(3).alias("raw_med"),
            pl.col("yield_adjusted_value").median().round(3).alias("adj_med"),
        )
        .sort(["harvest_year", "yearsite_uid"])
        .to_dicts()
    )

    # Missingness by yearsite
    miss_rows = (
        mdf.group_by(["harvest_year", "yearsite_uid"])
        .agg(
            pl.len().alias("plots"),
            (pl.col("spatial_check") > 0).sum().alias("checks"),
            pl.col("n_orig_imgs").sum().alias("orig_img_refs"),
            pl.col("n_inner_imgs").sum().alias("inner_img_refs"),
            pl.col("has_canopy").sum().alias("canopy"),
            pl.col("has_height").sum().alias("height"),
            pl.col("has_spike").sum().alias("spike"),
            pl.col("has_senescence").sum().alias("senescence"),
            pl.col("has_heading").sum().alias("heading"),
            pl.col("has_height_final").sum().alias("height_final"),
            pl.col("has_yield").sum().alias("yield"),
            pl.col("has_protein").sum().alias("protein"),
            pl.col("w_sig").n_unique().alias("distinct_weather_vecs"),
        )
        .sort(["harvest_year", "yearsite_uid"])
        .to_dicts()
    )

    # Check plot counts across splits
    checks_by_split = (
        mdf.group_by(["split", "spatial_check"])
        .len()
        .sort(["split", "spatial_check"])
        .to_dicts()
    )

    # MIAPPE observation_unit.tsv obsUnitId join
    ou = pl.read_csv(MIAPPE_DIR / "observation_unit.tsv", separator="\t")
    pq_uids = set(mdf["plot_uid"].to_list())
    ou_uids = set(ou["obsUnitId"].drop_nulls().to_list())

    results = {
        "coordinates_epsg3395_to_wgs84": {
            "raw_latitude_easting_m_range": [round(xmin, 3), round(xmax, 3)],
            "raw_longitude_northing_m_range": [round(ymin, 3), round(ymax, 3)],
            "field_span_m": [round(xmax - xmin, 2), round(ymax - ymin, 2)],
            "wgs84_lat_range": [round(lat_min, 6), round(lat_max, 6)],
            "wgs84_lon_range": [round(lon_min, 6), round(lon_max, 6)],
            "wgs84_centroid": [round(lat_ctr, 6), round(lon_ctr, 6)],
            "paper_claimed_centroid": [47.449, 8.682],
        },
        "inner_plot_images_verification": {
            "unique_parquet_refs": len(pq_pngs),
            "total_parquet_refs": sum(ref_counts.values()),
            "hf_tree_png_count": len(tree_pngs),
            "matched_after_url_strip": len(pq_pngs & tree_pngs),
            "in_parquet_not_tree": len(pq_pngs - tree_pngs),
            "in_tree_not_parquet": len(tree_pngs - pq_pngs),
            "duplicate_paths": len(dups),
            "extra_duplicate_refs": sum(c - 1 for _, c in dups),
            "same_plot_dups": sum(1 for p, _ in dups if len(ref_plots[p]) == 1),
            "cross_plot_dups": sum(1 for p, _ in dups if len(ref_plots[p]) > 1),
            "duplicate_paths_by_yearsite": dict(sorted(dup_by_yearsite.items())),
            "duplicate_extra_refs_by_yearsite": dict(sorted(dup_extra_by_yearsite.items())),
        },
        "date_array_alignment_audit": {
            "plots_len_inner_ne_image_dates": len_mismatch_img_dates,
            "plots_len_inner_ne_image_dates_pct": round(100.0 * len_mismatch_img_dates / mdf.height, 2),
            "plots_len_inner_ne_alignment_dates": len_mismatch_align_dates,
            "naive_zip_inner_image_dates_errors": naive_zip_date_errors,
            "alignment_dates_vs_filename_errors": align_zip_date_errors,
        },
        "yield_ratio_by_yearsite": yr_rows,
        "missingness_by_yearsite": miss_rows,
        "distinct_weather_vectors_total": int(mdf["w_sig"].n_unique()),
        "checks_by_split": checks_by_split,
        "miappe_obsUnitId_join": {
            "miappe_rows": ou.height,
            "miappe_unique_obsUnitId": len(ou_uids),
            "parquet_unique_plot_uid": len(pq_uids),
            "overlap": len(pq_uids & ou_uids),
        },
    }
    OUT_JSON.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(f"Wrote {OUT_JSON}")
    print(json.dumps(results["date_array_alignment_audit"], indent=2))
    print(json.dumps(results["inner_plot_images_verification"], indent=2))
    print(json.dumps(results["checks_by_split"], indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
