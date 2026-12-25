#!/usr/bin/env python3
"""Step 1.2: Download small audit payloads with strict < 2 GB cap and SHA-256 manifest.

Downloads:
- ETH Research Collection metadata files (readme.txt, license.txt, mets.xml) — ~19 KB
- HF mikeboss/FIP1 MIAPPE TSV files (6 files) — ~451 KB
- HF mikeboss/FIP1 Parquet metadata/tabular shards (13 files) — ~1.376 GB
  (Does NOT download the ~168.5 GB PNG image tree or the 10.2 GB GWHD zip.)

Also fetches small metadata checks for GWHD 2021 domain list (global-wheat.com /
arXiv abstract / paper) so overlap identification is grounded in primary sources.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import httpx

from manifest_utils import (
    HARD_BUDGET_BYTES,
    REPO_ROOT,
    current_data_bytes,
    stream_download,
)

DATA_FIP = REPO_ROOT / "data" / "raw" / "fip"
LISTINGS = REPO_ROOT / "manifests" / "remote_listings"

HEADERS = {
    "User-Agent": "wheat-phenotyping-audit/1.0 (step-1 audit downloader)",
}


def main() -> int:
    # 1. Load pre-checked remote listings
    eth_bs = json.loads((LISTINGS / "eth_dspace_bitstreams.json").read_text(encoding="utf-8"))["bitstreams"]
    hf_tree = json.loads((LISTINGS / "hf_fip1_tree.json").read_text(encoding="utf-8"))["items"]
    hf_info = json.loads((LISTINGS / "hf_fip1_dataset_info.json").read_text(encoding="utf-8"))["data"]
    hf_sha = hf_info.get("sha", "main")

    plan: list[dict] = []

    # ETH small bitstreams
    for bs in eth_bs:
        name = bs.get("name", "")
        if name in {"readme.txt", "license.txt", "mets.xml"} and bs.get("content_href"):
            plan.append(
                {
                    "source": "eth_fip1",
                    "artifact_name": f"eth/{name}",
                    "url": bs["content_href"],
                    "dest": DATA_FIP / "eth" / name,
                    "version": "DOI:10.3929/ethz-b-000697773",
                    "license_claimed": "CC0-1.0",
                    "expected_size": int(bs.get("sizeBytes") or 0),
                }
            )

    # HF MIAPPE TSVs and Parquet shards
    for item in hf_tree:
        if item.get("type") != "file":
            continue
        p = item["path"]
        sz = int(item.get("size") or 0)
        if p.startswith("miappe/") and p.endswith(".tsv"):
            plan.append(
                {
                    "source": "hf_fip1",
                    "artifact_name": p,
                    "url": f"https://huggingface.co/datasets/mikeboss/FIP1/resolve/main/{p}",
                    "dest": DATA_FIP / p,
                    "version": f"hf-sha:{hf_sha[:12]}",
                    "license_claimed": "cc-by-4.0",
                    "expected_size": sz,
                }
            )
        elif p.startswith("data/") and p.endswith(".parquet"):
            plan.append(
                {
                    "source": "hf_fip1",
                    "artifact_name": p,
                    "url": f"https://huggingface.co/datasets/mikeboss/FIP1/resolve/main/{p}",
                    "dest": DATA_FIP / p,
                    "version": f"hf-sha:{hf_sha[:12]}",
                    "license_claimed": "cc-by-4.0",
                    "expected_size": sz,
                }
            )

    total_planned = sum(x["expected_size"] for x in plan)
    used_now = current_data_bytes()
    print(f"Planned files: {len(plan)}")
    print(f"Planned download size: {total_planned:,} B ({total_planned / 1e9:.3f} GB)")
    print(f"Current data/ size: {used_now:,} B ({used_now / 1e6:.2f} MB)")
    print(f"Budget cap: {HARD_BUDGET_BYTES:,} B ({HARD_BUDGET_BYTES / 1e9:.3f} GB)")
    if used_now + total_planned >= HARD_BUDGET_BYTES:
        print("ABORT: planned downloads exceed hard 2 GB cap!", file=sys.stderr)
        return 2

    with httpx.Client(headers=HEADERS, timeout=300.0) as client:
        for idx, spec in enumerate(plan, 1):
            print(
                f"[{idx}/{len(plan)}] {spec['artifact_name']} "
                f"({spec['expected_size'] / 1e6:.2f} MB) ...",
                flush=True,
            )
            entry = stream_download(
                client,
                url=spec["url"],
                dest=spec["dest"],
                source=spec["source"],
                artifact_name=spec["artifact_name"],
                version=spec["version"],
                license_claimed=spec["license_claimed"],
                expected_size=spec["expected_size"],
            )
            print(f"    OK sha256={entry['sha256'][:16]}... ({entry['size_bytes']:,} B)", flush=True)

        # Fetch lightweight GWHD 2021 paper / project page HTML/XML for domain names & license claim
        extra_meta = {
            "gwhd_project_page.html": "https://www.global-wheat.com/gwhd.html",
            "gwhd_arxiv_2105_07660.html": "https://arxiv.org/abs/2105.07660",
            "gwhd_github_readme.md": "https://raw.githubusercontent.com/ksnayak/global-wheat-dataset/master/README.md",
        }
        for fname, url in extra_meta.items():
            try:
                r = client.get(url, follow_redirects=True, timeout=30.0)
                if r.status_code == 200:
                    (LISTINGS / fname).write_text(r.text, encoding="utf-8")
                    print(f"[meta] Saved {fname} ({len(r.text):,} chars)")
                else:
                    print(f"[meta] {fname}: HTTP {r.status_code}")
            except Exception as exc:
                print(f"[meta] {fname}: {exc}")

    final_bytes = current_data_bytes()
    print(f"\nDONE. Total data/ size: {final_bytes:,} B ({final_bytes / 1e9:.3f} GB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
