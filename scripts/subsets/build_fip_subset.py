#!/usr/bin/env python3
"""Step 2.1: Build & download a stratified 200-image FIP 1.0 heading/grain-fill subset.

Design:
- Fixed seed: 20261225 (fully deterministic across runs).
- Uses inner_plot_images paired with alignment_dates (verified against filename regex).
- Deduplicates same-plot duplicate image URLs.
- Strictly excludes capture date 2018-06-06 (GWHD ETHZ_1 overlap).
- 1 image per distinct plot_uid across all 200 images (maximizes plot diversity).
- Stratified across all 6 harvest years (2016, 2017, 2018, 2019, 2021, 2022) and
  2 stage sub-windows: heading (May 20 - Jun 12) and grain_fill (Jun 13 - Jul 10).
- Two strictly plot-disjoint splits:
    * holdout_annot: 80 images (14, 14, 13, 13, 13, 13 by year), 0 check genotypes
    * dev:          120 images (20 per year), 0 plot_uid overlap with holdout_annot
- Hard byte budget: < 500 MB (expected ~222 MB), pre-verified from hf_fip1_tree.json.
- Writes:
    * data/subsets/fip_v1/{dev,holdout_annot}/*.png (gitignored)
    * manifests/fip_subset_v1.csv
    * manifests/fip_subset_v1.json (summary + seed + assertions)
    * manifests/subsets_downloads.jsonl (SHA-256 provenance for every downloaded file)
"""

from __future__ import annotations

import csv
import hashlib
import json
import random
import sys
from collections import Counter, defaultdict
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

import httpx
import polars as pl
from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT))

from src.validation.checks import (
    check_disjoint_plot_uids,
    check_excluded_dates,
    normalize_fip_image_path,
    parse_fip_filename_datetime,
)

SEED = 20261225
HARD_SUBSET_BUDGET_BYTES = 500_000_000  # Strict < 500 MB cap
MAX_SINGLE_IMAGE_BYTES = 10_000_000
EXCLUDED_DATES = {"2018-06-06"}

HOLDOUT_QUOTAS = {2016: 14, 2017: 14, 2018: 13, 2019: 13, 2021: 13, 2022: 13}  # 80 total
DEV_QUOTAS = {2016: 20, 2017: 20, 2018: 20, 2019: 20, 2021: 20, 2022: 20}      # 120 total

PARQUET_DIR = REPO_ROOT / "data" / "raw" / "fip" / "data"
TREE_JSON = REPO_ROOT / "manifests" / "remote_listings" / "hf_fip1_tree.json"
HF_INFO_JSON = REPO_ROOT / "manifests" / "remote_listings" / "hf_fip1_dataset_info.json"
SUBSET_DIR = REPO_ROOT / "data" / "subsets" / "fip_v1"
MANIFEST_CSV = REPO_ROOT / "manifests" / "fip_subset_v1.csv"
MANIFEST_JSON = REPO_ROOT / "manifests" / "fip_subset_v1.json"
DOWNLOADS_JSONL = REPO_ROOT / "manifests" / "subsets_downloads.jsonl"

HEADERS = {"User-Agent": "wheat-phenotyping-step2/1.0 (stratified 200-image subset)"}


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def pick_balanced_plots(
    rng: random.Random,
    candidates_by_plot: dict[str, list[dict[str, Any]]],
    quota: int,
    *,
    exclude_plots: set[str],
    exclude_checks: bool,
) -> list[dict[str, Any]]:
    """Select `quota` distinct plots balanced ~50/50 between heading & grain_fill."""
    avail_plots = sorted(
        pid
        for pid, imgs in candidates_by_plot.items()
        if pid not in exclude_plots and (not exclude_checks or not imgs[0]["is_check_genotype"])
    )
    if len(avail_plots) < quota:
        raise RuntimeError(f"Insufficient candidate plots: need {quota}, have {len(avail_plots)}")

    # Separate plots by whether they have heading, grain_fill, or both
    both_p = [pid for pid in avail_plots if any(x["stage_window"] == "heading" for x in candidates_by_plot[pid]) and any(x["stage_window"] == "grain_fill" for x in candidates_by_plot[pid])]
    head_only = [pid for pid in avail_plots if pid not in both_p and any(x["stage_window"] == "heading" for x in candidates_by_plot[pid])]
    gf_only = [pid for pid in avail_plots if pid not in both_p and any(x["stage_window"] == "grain_fill" for x in candidates_by_plot[pid])]
    rng.shuffle(both_p)
    rng.shuffle(head_only)
    rng.shuffle(gf_only)

    target_head = quota // 2
    target_gf = quota - target_head

    picked: list[dict[str, Any]] = []
    used_p: set[str] = set()

    def take_stage(stage: str, need: int, preferred: list[str], fallback: list[str]) -> None:
        got = 0
        for pool in (preferred, fallback):
            for pid in pool:
                if got >= need:
                    return
                if pid in used_p:
                    continue
                opts = [x for x in candidates_by_plot[pid] if x["stage_window"] == stage]
                if not opts:
                    continue
                opts_sorted = sorted(opts, key=lambda r: (r["capture_date"], r["hf_path"]))
                chosen = rng.choice(opts_sorted)
                picked.append(chosen)
                used_p.add(pid)
                got += 1

    take_stage("heading", target_head, head_only, both_p)
    take_stage("grain_fill", target_gf, gf_only, both_p)

    # Top up if one stage fell short
    if len(picked) < quota:
        rem = [pid for pid in avail_plots if pid not in used_p]
        rng.shuffle(rem)
        for pid in rem:
            if len(picked) >= quota:
                break
            opts_sorted = sorted(candidates_by_plot[pid], key=lambda r: (r["capture_date"], r["hf_path"]))
            picked.append(rng.choice(opts_sorted))
            used_p.add(pid)

    return picked


def download_with_sha(
    client: httpx.Client,
    url: str,
    dest: Path,
    expected_size: int,
) -> tuple[int, str, str]:
    """Stream download with atomic write and exact SHA-256 verification."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and dest.stat().st_size == expected_size:
        return expected_size, sha256_file(dest), utc_now()
    if expected_size > MAX_SINGLE_IMAGE_BYTES:
        raise RuntimeError(f"Single image too large: {expected_size:,} B for {url}")

    tmp = dest.with_suffix(dest.suffix + ".part")
    h = hashlib.sha256()
    written = 0
    try:
        with client.stream("GET", url, follow_redirects=True) as resp:
            resp.raise_for_status()
            with tmp.open("wb") as f:
                for chunk in resp.iter_bytes(chunk_size=1024 * 128):
                    written += len(chunk)
                    if written > MAX_SINGLE_IMAGE_BYTES:
                        raise RuntimeError(f"Aborted oversized stream ({written:,} B): {url}")
                    h.update(chunk)
                    f.write(chunk)
        tmp.replace(dest)
    except Exception:
        if tmp.exists():
            tmp.unlink()
        raise
    return written, h.hexdigest(), utc_now()


def main() -> int:
    rng = random.Random(SEED)

    # Load exact remote PNG sizes from pre-fetched HF tree
    tree_items = json.loads(TREE_JSON.read_text(encoding="utf-8"))["items"]
    size_map = {
        x["path"]: int(x.get("size") or 0)
        for x in tree_items
        if x.get("type") == "file" and x.get("path", "").endswith(".png")
    }
    hf_sha = json.loads(HF_INFO_JSON.read_text(encoding="utf-8"))["data"].get("sha", "main")
    version_tag = f"hf-sha:{hf_sha[:12]}"

    pq_files = sorted(PARQUET_DIR.glob("*.parquet"))
    # Pass 1: find all 7 check genotype_ids (spatial_check == 1 anywhere)
    check_genotypes: set[str] = set()
    for pf in pq_files:
        dfc = pl.read_parquet(pf, columns=["genotype_id", "spatial_check"])
        for g, sc in dfc.iter_rows():
            if sc is not None and int(sc) > 0 and g is not None:
                check_genotypes.add(str(g))
        del dfc

    # Pass 2: collect heading & grain-fill candidates per year and plot_uid
    candidates: dict[int, dict[str, list[dict[str, Any]]]] = defaultdict(lambda: defaultdict(list))
    for pf in pq_files:
        split_name = pf.name.split("-")[0]
        df = pl.read_parquet(
            pf,
            columns=[
                "plot_uid",
                "yearsite_uid",
                "harvest_year",
                "sowing_date",
                "harvest_date",
                "genotype_id",
                "spatial_check",
                "inner_plot_images",
                "alignment_dates",
            ],
        )
        for r in df.iter_rows(named=True):
            hy = int(r["harvest_year"])
            pid = str(r["plot_uid"])
            gid = str(r["genotype_id"])
            sow: date = r["sowing_date"]
            harv: date = r["harvest_date"]
            inner = r["inner_plot_images"] or []
            adts = r["alignment_dates"] or []
            if len(inner) != len(adts):
                raise RuntimeError(f"inner_plot_images != alignment_dates for {pid}")
            is_check_g = gid in check_genotypes

            seen: set[str] = set()
            for ip, adt in zip(inner, adts):
                norm = normalize_fip_image_path(ip)
                if norm in seen:
                    continue
                seen.add(norm)
                iso = adt.isoformat()
                if iso in EXCLUDED_DATES:
                    continue
                fn_dt = parse_fip_filename_datetime(norm)
                if fn_dt.date() != adt:
                    raise RuntimeError(f"Filename date != alignment_date for {norm}")
                if not (date(hy, 5, 20) <= adt <= date(hy, 7, 10)):
                    continue
                if norm not in size_map:
                    continue
                stage_window = "heading" if adt <= date(hy, 6, 12) else "grain_fill"
                candidates[hy][pid].append(
                    {
                        "plot_uid": pid,
                        "yearsite_uid": str(r["yearsite_uid"]),
                        "hf_split": split_name,
                        "harvest_year": hy,
                        "genotype_id": gid,
                        "spatial_check": int(r["spatial_check"] or 0),
                        "is_check_genotype": is_check_g,
                        "stage_window": stage_window,
                        "capture_date": iso,
                        "capture_time": fn_dt.strftime("%H:%M:%S"),
                        "days_after_sowing": (adt - sow).days,
                        "days_before_harvest": (harv - adt).days,
                        "hf_path": norm,
                        "source_url": f"https://huggingface.co/datasets/mikeboss/FIP1/resolve/main/{norm}",
                        "size_bytes": size_map[norm],
                    }
                )
        del df

    # Select holdout_annot first (0 check genotypes, 0 2018-06-06), then plot-disjoint dev
    selected_rows: list[dict[str, Any]] = []
    holdout_plots: set[str] = set()
    for hy in sorted(HOLDOUT_QUOTAS.keys()):
        picks = pick_balanced_plots(
            rng,
            candidates[hy],
            HOLDOUT_QUOTAS[hy],
            exclude_plots=set(),
            exclude_checks=True,
        )
        for p in picks:
            p["subset_role"] = "holdout_annot"
            selected_rows.append(p)
            holdout_plots.add(p["plot_uid"])

    dev_plots: set[str] = set()
    for hy in sorted(DEV_QUOTAS.keys()):
        picks = pick_balanced_plots(
            rng,
            candidates[hy],
            DEV_QUOTAS[hy],
            exclude_plots=holdout_plots,
            exclude_checks=False,
        )
        for p in picks:
            p["subset_role"] = "dev"
            selected_rows.append(p)
            dev_plots.add(p["plot_uid"])

    # Hard pre-download assertions
    disjoint_res = check_disjoint_plot_uids(dev_plots, holdout_plots)
    assert disjoint_res["disjoint"], f"plot_uid overlap detected: {disjoint_res}"
    bad_dates = check_excluded_dates([r["capture_date"] for r in selected_rows], EXCLUDED_DATES)
    assert not bad_dates, f"Excluded capture date found: {bad_dates}"
    assert len({r["hf_path"] for r in selected_rows}) == len(selected_rows), "Duplicate hf_path selected"
    assert sum(1 for r in selected_rows if r["subset_role"] == "holdout_annot" and r["is_check_genotype"]) == 0
    total_planned_bytes = sum(r["size_bytes"] for r in selected_rows)
    print(f"Selected {len(selected_rows)} images ({len(holdout_plots)} holdout_annot + {len(dev_plots)} dev)")
    print(f"Planned download size: {total_planned_bytes:,} B ({total_planned_bytes / 1e6:.2f} MB) | Cap: 500 MB")
    if total_planned_bytes >= HARD_SUBSET_BUDGET_BYTES:
        raise RuntimeError(f"Refusing download: {total_planned_bytes:,} B >= {HARD_SUBSET_BUDGET_BYTES:,} B")

    # Download images & verify PIL metadata + SHA-256
    manifest_entries: list[dict[str, Any]] = []
    with httpx.Client(headers=HEADERS, timeout=120.0) as client:
        for i, row in enumerate(selected_rows, 1):
            role = row["subset_role"]
            fname = Path(row["hf_path"]).name
            dest = SUBSET_DIR / role / f"{row['harvest_year']}_{row['stage_window']}_{fname}"
            nbytes, digest, ts_utc = download_with_sha(client, row["source_url"], dest, row["size_bytes"])
            with Image.open(dest) as im:
                w, h = im.size
                mode = im.mode
            rel_path = str(dest.relative_to(REPO_ROOT))
            row["local_path"] = rel_path
            row["size_bytes"] = nbytes
            row["sha256"] = digest
            row["width"] = w
            row["height"] = h
            row["mode"] = mode
            row["source"] = "hf_fip1"
            row["version"] = version_tag
            row["license"] = "cc-by-4.0"
            row["retrieved_at_utc"] = ts_utc

            manifest_entries.append(
                {
                    "source": "hf_fip1",
                    "subset_role": role,
                    "artifact_name": row["hf_path"],
                    "url": row["source_url"],
                    "version": version_tag,
                    "size_bytes": nbytes,
                    "sha256": digest,
                    "retrieved_at_utc": ts_utc,
                    "license": "cc-by-4.0",
                    "local_path": rel_path,
                    "plot_uid": row["plot_uid"],
                    "capture_date": row["capture_date"],
                }
            )
            if i % 25 == 0 or i == len(selected_rows):
                print(f"  [{i}/{len(selected_rows)}] downloaded & verified ({rel_path})", flush=True)

    # Assert unique SHA-256 across all 200 images
    unique_shas = {r["sha256"] for r in selected_rows}
    assert len(unique_shas) == len(selected_rows), f"Duplicate image SHA-256 detected: {len(unique_shas)}/{len(selected_rows)}"

    # Write CSV manifest
    fieldnames = [
        "subset_role", "plot_uid", "yearsite_uid", "hf_split", "harvest_year",
        "genotype_id", "spatial_check", "is_check_genotype", "stage_window",
        "capture_date", "capture_time", "days_after_sowing", "days_before_harvest",
        "width", "height", "mode", "size_bytes", "sha256",
        "hf_path", "source_url", "local_path", "source", "version", "license", "retrieved_at_utc",
    ]
    MANIFEST_CSV.parent.mkdir(parents=True, exist_ok=True)
    with MANIFEST_CSV.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for row in sorted(selected_rows, key=lambda r: (r["subset_role"], r["harvest_year"], r["plot_uid"])):
            writer.writerow({k: row[k] for k in fieldnames})

    # Write JSONL download manifest
    with DOWNLOADS_JSONL.open("w", encoding="utf-8") as f:
        for ent in sorted(manifest_entries, key=lambda e: e["local_path"]):
            f.write(json.dumps(ent, ensure_ascii=False) + "\n")

    # Summary JSON
    by_role_year = Counter((r["subset_role"], r["harvest_year"]) for r in selected_rows)
    by_role_stage = Counter((r["subset_role"], r["stage_window"]) for r in selected_rows)
    summary = {
        "seed": SEED,
        "source": "hf_fip1",
        "version": version_tag,
        "license": "cc-by-4.0",
        "total_images": len(selected_rows),
        "total_bytes": sum(r["size_bytes"] for r in selected_rows),
        "total_mb": round(sum(r["size_bytes"] for r in selected_rows) / 1e6, 2),
        "excluded_dates": sorted(EXCLUDED_DATES),
        "disjoint_check": disjoint_res,
        "check_genotype_ids_excluded_from_holdout": sorted(check_genotypes),
        "holdout_check_genotype_count": sum(
            1 for r in selected_rows if r["subset_role"] == "holdout_annot" and r["is_check_genotype"]
        ),
        "dev_check_genotype_count": sum(
            1 for r in selected_rows if r["subset_role"] == "dev" and r["is_check_genotype"]
        ),
        "counts_by_role_year": {
            f"{role}_{yr}": cnt for (role, yr), cnt in sorted(by_role_year.items())
        },
        "counts_by_role_stage": {
            f"{role}_{st}": cnt for (role, st), cnt in sorted(by_role_stage.items())
        },
        "unique_sha256_count": len(unique_shas),
    }
    MANIFEST_JSON.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"\nDONE! Wrote {MANIFEST_CSV}, {MANIFEST_JSON}, and {DOWNLOADS_JSONL}")
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
