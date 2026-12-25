#!/usr/bin/env python3
"""Step 1.4: Download & inspect a small stratified sample of FIP 1.0 inner-plot PNGs.

Samples ~18 images across all 6 harvest years (2016, 2017, 2018, 2019, 2021, 2022)
and 3 growth stages (early canopy, heading window, late grain-fill/maturity),
verifies exact remote size via hf_fip1_tree.json BEFORE downloading, enforces the
< 2 GB budget, records SHA-256 in manifests/audit_downloads.jsonl, and writes
image dimension/format/size stats to manifests/audit_results_images.json.
"""

from __future__ import annotations

import json
import sys
from collections import defaultdict
from datetime import date
from pathlib import Path
from typing import Any

import httpx
import polars as pl
from PIL import Image

from manifest_utils import REPO_ROOT, current_data_bytes, stream_download

PARQUET_DIR = REPO_ROOT / "data" / "raw" / "fip" / "data"
SAMPLE_DIR = REPO_ROOT / "data" / "raw" / "fip" / "sample_images"
TREE_JSON = REPO_ROOT / "manifests" / "remote_listings" / "hf_fip1_tree.json"
HF_INFO_JSON = REPO_ROOT / "manifests" / "remote_listings" / "hf_fip1_dataset_info.json"
OUT_JSON = REPO_ROOT / "manifests" / "audit_results_images.json"

HEADERS = {"User-Agent": "wheat-phenotyping-audit/1.0 (image sample audit)"}


def main() -> int:
    # Build lookup of exact file sizes from pre-fetched HF tree
    tree_items = json.loads(TREE_JSON.read_text(encoding="utf-8"))["items"]
    size_map = {
        x["path"]: int(x.get("size") or 0)
        for x in tree_items
        if x.get("type") == "file" and x.get("path", "").endswith(".png")
    }
    hf_sha = json.loads(HF_INFO_JSON.read_text(encoding="utf-8"))["data"].get("sha", "main")

    # Gather candidate image paths per harvest year from train shards (lightweight projection)
    candidates: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for pf in sorted(PARQUET_DIR.glob("*.parquet")):
        df = pl.read_parquet(
            pf,
            columns=[
                "plot_uid",
                "harvest_year",
                "yearsite_uid",
                "sowing_date",
                "harvest_date",
                "heading_date",
                "inner_plot_images",
                "image_dates",
            ],
        )
        for row in df.iter_rows(named=True):
            hy = int(row["harvest_year"])
            if len(candidates[hy]) >= 500:
                continue
            imgs = row["inner_plot_images"] or []
            idates = row["image_dates"] or []
            if not imgs or not idates:
                continue
            # Only take first 1-2 plots per year with rich time series
            if len(imgs) < 15:
                continue
            harv: date | None = row["harvest_date"]
            head: date | None = row["heading_date"]
            for img_p, dt in zip(imgs, idates):
                if not img_p or not dt:
                    continue
                norm = img_p.lstrip("/")
                hf_prefix = "https://huggingface.co/datasets/mikeboss/FIP1/resolve/main/"
                if norm.startswith(hf_prefix):
                    norm = norm[len(hf_prefix):]
                hf_path = norm if norm.startswith("data/") else f"data/{norm}"
                if hf_path not in size_map:
                    continue
                dbh = (harv - dt).days if harv else None
                d_from_head = (dt - head).days if head else None
                candidates[hy].append(
                    {
                        "plot_uid": row["plot_uid"],
                        "harvest_year": hy,
                        "yearsite_uid": row["yearsite_uid"],
                        "image_date": dt.isoformat(),
                        "month": dt.month,
                        "days_before_harvest": dbh,
                        "days_from_heading": d_from_head,
                        "hf_path": hf_path,
                        "size_bytes": size_map[hf_path],
                    }
                )
        del df

    # Select 3 images per harvest year: early (Mar/Apr), heading (late May/early Jun), grain-fill/maturity (late Jun/Jul)
    selected: list[dict[str, Any]] = []
    stage_targets = [
        ("early_canopy", lambda x: (x["days_before_harvest"] is not None and 75 <= x["days_before_harvest"] <= 140) or x["month"] in (3, 4)),
        ("heading_flowering", lambda x: (x["days_from_heading"] is not None and 0 <= x["days_from_heading"] <= 14) or (x["days_before_harvest"] is not None and 35 <= x["days_before_harvest"] <= 60)),
        ("grain_fill_maturity", lambda x: (x["days_before_harvest"] is not None and 5 <= x["days_before_harvest"] <= 28) or x["month"] in (6, 7)),
    ]

    used_paths: set[str] = set()
    for hy in sorted(candidates.keys()):
        pool = candidates[hy]
        for stage_name, pred in stage_targets:
            matches = [x for x in pool if pred(x) and x["hf_path"] not in used_paths]
            if not matches:
                # Fallback: pick early/mid/late by sorted image_date
                sorted_pool = [x for x in sorted(pool, key=lambda r: r["image_date"]) if x["hf_path"] not in used_paths]
                if not sorted_pool:
                    continue
                if stage_name == "early_canopy":
                    pick = sorted_pool[len(sorted_pool) // 6]
                elif stage_name == "heading_flowering":
                    pick = sorted_pool[len(sorted_pool) // 2]
                else:
                    pick = sorted_pool[min(len(sorted_pool) - 1, (5 * len(sorted_pool)) // 6)]
            else:
                # Prefer middle of matching range (preferring June for heading)
                matches_sorted = sorted(matches, key=lambda r: r["image_date"])
                pick = matches_sorted[len(matches_sorted) // 2]
            pick = dict(pick)
            pick["stage_bucket"] = stage_name
            selected.append(pick)
            used_paths.add(pick["hf_path"])

    total_sample_bytes = sum(x["size_bytes"] for x in selected)
    print(f"Selected {len(selected)} sample images ({total_sample_bytes / 1e6:.2f} MB total)")
    print(f"Current data/ size before image download: {current_data_bytes() / 1e9:.3f} GB")

    records: list[dict[str, Any]] = []
    with httpx.Client(headers=HEADERS, timeout=120.0) as client:
        for i, item in enumerate(selected, 1):
            fname = f"{item['harvest_year']}_{item['stage_bucket']}_{Path(item['hf_path']).name}"
            dest = SAMPLE_DIR / fname
            url = f"https://huggingface.co/datasets/mikeboss/FIP1/resolve/main/{item['hf_path']}"
            print(f"[{i}/{len(selected)}] {fname} ({item['size_bytes'] / 1e6:.2f} MB) ...", flush=True)
            entry = stream_download(
                client,
                url=url,
                dest=dest,
                source="hf_fip1",
                artifact_name=item["hf_path"],
                version=f"hf-sha:{hf_sha[:12]}",
                license_claimed="cc-by-4.0",
                expected_size=item["size_bytes"],
                max_single_bytes=10_000_000,  # sanity cap 10 MB per PNG
            )
            with Image.open(dest) as im:
                width, height = im.size
                mode = im.mode
                fmt = im.format
                info_keys = sorted(im.info.keys())
            records.append(
                {
                    **item,
                    "local_path": str(dest.relative_to(REPO_ROOT)),
                    "sha256": entry["sha256"],
                    "width": width,
                    "height": height,
                    "aspect_ratio": round(width / height, 4) if height else None,
                    "mode": mode,
                    "format": fmt,
                    "megapixels": round(width * height / 1e6, 3),
                    "png_info_keys": info_keys,
                }
            )

    OUT_JSON.write_text(
        json.dumps(
            {
                "sample_count": len(records),
                "total_sample_bytes": sum(r["size_bytes"] for r in records),
                "images": records,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"Wrote {OUT_JSON}")
    print(f"Final data/ size: {current_data_bytes() / 1e9:.3f} GB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
