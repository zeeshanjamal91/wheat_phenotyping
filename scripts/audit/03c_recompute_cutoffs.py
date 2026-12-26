#!/usr/bin/env python3
"""Part A fix: Recompute cutoff coverage on inner_plot_images + alignment_dates,
compare paper Table 1 sowing/harvest dates vs Parquet, and count 2018-06-06 images.

Uses memory-lean column projection in Polars (safe on 8 GB RAM / ~1 GB free).
Writes manifests/audit_results_cutoffs.json.
"""

from __future__ import annotations

import json
import re
import sys
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path
from typing import Any

import polars as pl

REPO_ROOT = Path(__file__).resolve().parents[2]
PARQUET_DIR = REPO_ROOT / "data" / "raw" / "fip" / "data"
PAPER_XML = REPO_ROOT / "manifests" / "remote_listings" / "fip_paper_fulltext.xml"
OUT_JSON = REPO_ROOT / "manifests" / "audit_results_cutoffs.json"

HF_PREFIX = "https://huggingface.co/datasets/mikeboss/FIP1/resolve/main/"
DATE_RE = re.compile(r"_(\d{8})_\d{6}\.png$")

CALENDAR_CUTOFFS = [(5, 20, "05-20"), (6, 1, "06-01"), (6, 15, "06-15")]
DBH_CUTOFFS = [90, 75, 60, 45, 30, 14, 0]


def parse_paper_table1(xml_path: Path) -> dict[int, dict[str, str]]:
    """Extract sowing and harvest dates from Table 1 of PMC12153353 XML."""
    xml = xml_path.read_text(encoding="utf-8")
    m = re.search(r"<table-wrap[^>]*>.*?Table 1.*?</table>", xml, re.S | re.I)
    if not m:
        return {}
    block = re.sub(r"<[^>]+>", " ", m.group(0))
    block = re.sub(r"\s+", " ", block)
    rows: dict[int, dict[str, str]] = {}
    for yr, sow, harv in re.findall(r"\b(20\d{2})\s+(\d{4}-\d{2}-\d{2})\s+(\d{4}-\d{2}-\d{2})\b", block):
        rows[int(yr)] = {"paper_sowing_date": sow, "paper_harvest_date": harv}
    return rows


def main() -> int:
    pq_files = sorted(PARQUET_DIR.glob("*.parquet"))
    if not pq_files:
        print(f"No parquet files found in {PARQUET_DIR}", file=sys.stderr)
        return 1

    # Accumulators
    plots_by_year: Counter[int] = Counter()
    sow_harv_by_year: dict[int, dict[str, set[str]]] = defaultdict(lambda: {"sow": set(), "harv": set()})
    min_img_date_by_year: dict[int, str] = {}
    max_img_date_by_year: dict[int, str] = {}
    total_dedup_imgs_by_year: Counter[int] = Counter()
    total_raw_refs_by_year: Counter[int] = Counter()
    imgs_on_2018_06_06 = 0
    plots_on_2018_06_06: set[str] = set()
    check_genotypes: set[str] = set()
    check_plots_total = 0

    # Cutoff accumulators: {cutoff_key: {year: {plots_ge1, dedup_imgs, raw_refs}}}
    cal_stats: dict[str, dict[int, dict[str, int]]] = {
        label: defaultdict(lambda: {"plots_total": 0, "plots_with_ge1_img": 0, "dedup_imgs": 0, "raw_refs": 0})
        for _, _, label in CALENDAR_CUTOFFS
    }
    dbh_stats: dict[str, dict[int, dict[str, int]]] = {
        str(c): defaultdict(lambda: {"plots_total": 0, "plots_with_ge1_img": 0, "dedup_imgs": 0, "raw_refs": 0})
        for c in DBH_CUTOFFS
    }

    # Heading / grain-fill pool counts (May 20 .. July 10, excluding 2018-06-06)
    pool_heading_gf_by_year: Counter[int] = Counter()
    plots_heading_gf_by_year: dict[int, set[str]] = defaultdict(set)

    # First pass: collect check genotype_ids (where spatial_check == 1 anywhere)
    for pf in pq_files:
        dfc = pl.read_parquet(pf, columns=["genotype_id", "spatial_check"])
        for g, sc in dfc.iter_rows():
            if sc is not None and int(sc) > 0 and g is not None:
                check_genotypes.add(str(g))
        del dfc

    # Second pass: scan only needed columns
    for pf in pq_files:
        df = pl.read_parquet(
            pf,
            columns=[
                "plot_uid",
                "yearsite_uid",
                "harvest_year",
                "sowing_date",
                "harvest_date",
                "heading_date",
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
                raise RuntimeError(f"Alignment length mismatch for {pid}: {len(inner)} vs {len(adts)}")

            plots_by_year[hy] += 1
            sow_harv_by_year[hy]["sow"].add(sow.isoformat())
            sow_harv_by_year[hy]["harv"].add(harv.isoformat())
            if gid in check_genotypes:
                check_plots_total += 1

            # Deduplicate same-plot image refs while preserving alignment_dates
            dedup_pairs: list[tuple[str, date]] = []
            seen_paths: set[str] = set()
            for ip, adt in zip(inner, adts):
                norm = ip[len(HF_PREFIX):] if ip.startswith(HF_PREFIX) else ip
                m = DATE_RE.search(norm)
                if not m:
                    raise RuntimeError(f"Unexpected image filename: {norm}")
                fn_date = date(int(m.group(1)[:4]), int(m.group(1)[4:6]), int(m.group(1)[6:8]))
                if fn_date != adt:
                    raise RuntimeError(f"Date mismatch on {norm}: filename={fn_date}, alignment_date={adt}")
                total_raw_refs_by_year[hy] += 1
                if norm not in seen_paths:
                    seen_paths.add(norm)
                    dedup_pairs.append((norm, adt))

            total_dedup_imgs_by_year[hy] += len(dedup_pairs)

            for norm, adt in dedup_pairs:
                iso = adt.isoformat()
                if hy not in min_img_date_by_year or iso < min_img_date_by_year[hy]:
                    min_img_date_by_year[hy] = iso
                if hy not in max_img_date_by_year or iso > max_img_date_by_year[hy]:
                    max_img_date_by_year[hy] = iso
                if iso == "2018-06-06":
                    imgs_on_2018_06_06 += 1
                    plots_on_2018_06_06.add(pid)
                if date(hy, 5, 20) <= adt <= date(hy, 7, 10) and iso != "2018-06-06":
                    pool_heading_gf_by_year[hy] += 1
                    plots_heading_gf_by_year[hy].add(pid)

            # Raw counts per cutoff (to contrast raw refs vs deduplicated)
            for month, day, label in CALENDAR_CUTOFFS:
                cut = date(hy, month, day)
                d_cnt = sum(1 for _, adt in dedup_pairs if adt <= cut)
                r_cnt = sum(1 for adt in adts if adt <= cut)
                st = cal_stats[label][hy]
                st["plots_total"] += 1
                st["dedup_imgs"] += d_cnt
                st["raw_refs"] += r_cnt
                if d_cnt >= 1:
                    st["plots_with_ge1_img"] += 1

            for c in DBH_CUTOFFS:
                d_cnt = sum(1 for _, adt in dedup_pairs if (harv - adt).days >= c)
                r_cnt = sum(1 for adt in adts if (harv - adt).days >= c)
                st = dbh_stats[str(c)][hy]
                st["plots_total"] += 1
                st["dedup_imgs"] += d_cnt
                st["raw_refs"] += r_cnt
                if d_cnt >= 1:
                    st["plots_with_ge1_img"] += 1
        del df

    # Compare Paper Table 1 vs Measured Parquet
    paper_t1 = parse_paper_table1(PAPER_XML)
    date_comparison: list[dict[str, Any]] = []
    for hy in sorted(plots_by_year.keys()):
        m_sow = sorted(sow_harv_by_year[hy]["sow"])[0]
        m_harv = sorted(sow_harv_by_year[hy]["harv"])[0]
        p = paper_t1.get(hy, {})
        p_sow = p.get("paper_sowing_date")
        p_harv = p.get("paper_harvest_date")
        sow_diff = (date.fromisoformat(p_sow) - date.fromisoformat(m_sow)).days if p_sow else None
        harv_diff = (date.fromisoformat(p_harv) - date.fromisoformat(m_harv)).days if p_harv else None
        min_img = min_img_date_by_year.get(hy)
        earliest_vs_paper_sow = (
            (date.fromisoformat(min_img) - date.fromisoformat(p_sow)).days if (min_img and p_sow) else None
        )
        date_comparison.append(
            {
                "harvest_year": hy,
                "measured_sowing_date": m_sow,
                "paper_sowing_date": p_sow,
                "sowing_diff_days_paper_minus_measured": sow_diff,
                "measured_harvest_date": m_harv,
                "paper_harvest_date": p_harv,
                "harvest_diff_days_paper_minus_measured": harv_diff,
                "earliest_aligned_image_date": min_img,
                "latest_aligned_image_date": max_img_date_by_year.get(hy),
                "earliest_img_minus_paper_sowing_days": earliest_vs_paper_sow,
            }
        )

    def summarize_cutoffs(stats_map: dict[str, dict[int, dict[str, int]]]) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for key, by_yr in stats_map.items():
            tot = {
                "plots_total": sum(v["plots_total"] for v in by_yr.values()),
                "plots_with_ge1_img": sum(v["plots_with_ge1_img"] for v in by_yr.values()),
                "dedup_imgs": sum(v["dedup_imgs"] for v in by_yr.values()),
                "raw_refs": sum(v["raw_refs"] for v in by_yr.values()),
            }
            tot["plots_covered_pct"] = round(100.0 * tot["plots_with_ge1_img"] / tot["plots_total"], 2)
            out_yr = {}
            for hy in sorted(by_yr.keys()):
                v = dict(by_yr[hy])
                v["plots_covered_pct"] = round(100.0 * v["plots_with_ge1_img"] / v["plots_total"], 2)
                out_yr[str(hy)] = v
            out[key] = {"total": tot, "by_year": out_yr}
        return out

    results = {
        "source_columns_used": ["inner_plot_images", "alignment_dates"],
        "deduplicated_on": "(plot_uid, normalized_image_path)",
        "total_plots": sum(plots_by_year.values()),
        "check_genotype_count": len(check_genotypes),
        "check_genotype_ids": sorted(check_genotypes),
        "plots_belonging_to_7_check_genotypes": check_plots_total,
        "total_dedup_aligned_imgs_by_year": {str(k): v for k, v in sorted(total_dedup_imgs_by_year.items())},
        "total_raw_aligned_refs_by_year": {str(k): v for k, v in sorted(total_raw_refs_by_year.items())},
        "ethz1_2018_06_06_aligned_images": imgs_on_2018_06_06,
        "ethz1_2018_06_06_plots": len(plots_on_2018_06_06),
        "heading_grain_fill_pool_may20_jul10_excl_20180606": {
            str(hy): {"dedup_imgs": pool_heading_gf_by_year[hy], "plots": len(plots_heading_gf_by_year[hy])}
            for hy in sorted(plots_by_year.keys())
        },
        "table1_vs_measured_dates": date_comparison,
        "calendar_cutoffs": summarize_cutoffs(cal_stats),
        "dbh_cutoffs_retrospective": summarize_cutoffs(dbh_stats),
    }
    OUT_JSON.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(f"Wrote {OUT_JSON}")
    print(f"2018-06-06 aligned images: {imgs_on_2018_06_06} across {len(plots_on_2018_06_06)} plots")
    print(f"Plots belonging to {len(check_genotypes)} check genotypes (by genotype_id): {check_plots_total}")
    print("\n=== TABLE 1 VS MEASURED ===")
    for row in date_comparison:
        print(row)
    print("\n=== CALENDAR CUTOFFS (DEDUP ALIGNED IMAGES) ===")
    for label, d in results["calendar_cutoffs"].items():
        print(f"  {label}: TOTAL {d['total']}")
        for hy, v in d["by_year"].items():
            print(f"    {hy}: {v['plots_with_ge1_img']}/{v['plots_total']} ({v['plots_covered_pct']}%), dedup={v['dedup_imgs']}, raw={v['raw_refs']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
