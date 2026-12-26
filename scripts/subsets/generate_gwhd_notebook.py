#!/usr/bin/env python3
"""Helper to emit notebooks/gwhd_2021_audit_and_subset.ipynb cleanly as valid nbformat 4.5."""

from __future__ import annotations

import json
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
OUT_NB = REPO_ROOT / "notebooks" / "gwhd_2021_audit_and_subset.ipynb"


def md_cell(text: str, cid: str) -> dict:
    return {
        "cell_type": "markdown",
        "id": cid,
        "metadata": {},
        "source": [line + "\n" for line in text.splitlines()],
    }


def code_cell(code: str, cid: str) -> dict:
    return {
        "cell_type": "code",
        "execution_count": None,
        "id": cid,
        "metadata": {},
        "outputs": [],
        "source": [line + "\n" for line in code.splitlines()],
    }


cells = [
    md_cell(
        """# GWHD 2021: Download, MD5 Verify, Schema Audit, Validation & Stratified Subset (Step 2)

**Purpose:** Run on **Kaggle** (with Internet enabled) so the **10.215 GB** `gwhd_2021.zip` never hits your local laptop.

**Guarantees:**
- Streams `gwhd_2021.zip` into `/tmp/gwhd_2021.zip` (temporary storage, not `/kaggle/working`).
- Verifies exact MD5 checksum: **`22b4b542c9ae7e056d7fcdeae9ecaed5`**.
- Reads the **real CSV schema** dynamically (no assumed column names).
- Confirms **`ETHZ_1`** (and any other `ETHZ*` domains) and **excludes `ETHZ_1` from the training subset**.
- Preserves **original annotations verbatim** under `original_annotations/`.
- Validates bounding boxes, image IDs, CSV-to-zip linkage, and duplicates.
- Saves `gwhd_manifest.jsonl`, `gwhd_validation_report.{json,md}`, original CSVs, and a small stratified subset (~300 images) zipped as `/kaggle/working/gwhd_step2_output.zip`.

**License note:** Zenodo record `5092309` specifies **CC BY 4.0**. Also inspect any internal `LICENSE`/`README` extracted in Cell 4.""",
        "c01-intro",
    ),
    code_cell(
        """import csv
import hashlib
import io
import json
import os
import random
import re
import shutil
import zipfile
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import requests
from PIL import Image

# --- Configuration ---
ZENODO_URL = "https://zenodo.org/api/records/5092309/files/gwhd_2021.zip/content"
EXPECTED_SIZE_BYTES = 10_215_190_132
EXPECTED_MD5 = "22b4b542c9ae7e056d7fcdeae9ecaed5"
SOURCE_VERSION = "zenodo:5092309 v1.0 (2021-07-12)"
SOURCE_LICENSE = "CC-BY-4.0"

TMP_ZIP = Path("/tmp/gwhd_2021.zip")
OUT_DIR = Path("/kaggle/working/gwhd_output")
ORIG_ANNOT_DIR = OUT_DIR / "original_annotations"
SUBSET_DIR = OUT_DIR / "gwhd_subset_v1"
OUT_ZIP = Path("/kaggle/working/gwhd_step2_output.zip")

SEED = 20261225
TARGET_SUBSET_IMAGES = 300  # non-ETHZ_1 stratified sample for Step 5 dev
EXCLUDED_TRAIN_DOMAINS = {"ETHZ_1"}
CLEANUP_TMP_ZIP_AT_END = True

for d in (OUT_DIR, ORIG_ANNOT_DIR, SUBSET_DIR / "images"):
    d.mkdir(parents=True, exist_ok=True)

print("Disk space check:")
os.system("df -h /tmp /kaggle/working")""",
        "c02-config",
    ),
    md_cell(
        "## Step 1: Stream `gwhd_2021.zip` to `/tmp` & Verify Exact MD5",
        "c03-dl-md",
    ),
    code_cell(
        """def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()

def compute_hashes(path: Path, chunk_size: int = 8 * 1024 * 1024) -> tuple[str, str]:
    md5 = hashlib.md5()
    sha256 = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            buf = f.read(chunk_size)
            if not buf:
                break
            md5.update(buf)
            sha256.update(buf)
    return md5.hexdigest(), sha256.hexdigest()

download_started_utc = utc_now()
if TMP_ZIP.exists() and TMP_ZIP.stat().st_size == EXPECTED_SIZE_BYTES:
    print(f"Found existing {TMP_ZIP} ({TMP_ZIP.stat().st_size:,} B), verifying MD5...")
else:
    print(f"Streaming {ZENODO_URL} -> {TMP_ZIP} ...")
    with requests.get(ZENODO_URL, stream=True, timeout=120) as r:
        r.raise_for_status()
        total = int(r.headers.get("content-length") or EXPECTED_SIZE_BYTES)
        done = 0
        next_log = 10
        with TMP_ZIP.open("wb") as f:
            for chunk in r.iter_content(chunk_size=4 * 1024 * 1024):
                if not chunk:
                    continue
                f.write(chunk)
                done += len(chunk)
                pct = int(100 * done / total)
                if pct >= next_log:
                    print(f"  {pct:3d}% ({done / 1e9:.2f} / {total / 1e9:.2f} GB)", flush=True)
                    next_log += 10

download_finished_utc = utc_now()
actual_size = TMP_ZIP.stat().st_size
actual_md5, actual_sha256 = compute_hashes(TMP_ZIP)
print(f"Size:   {actual_size:,} B (expected {EXPECTED_SIZE_BYTES:,} B)")
print(f"MD5:    {actual_md5} (expected {EXPECTED_MD5})")
print(f"SHA256: {actual_sha256}")
assert actual_size == EXPECTED_SIZE_BYTES, f"Size mismatch: {actual_size} != {EXPECTED_SIZE_BYTES}"
assert actual_md5 == EXPECTED_MD5, f"MD5 MISMATCH: {actual_md5} != {EXPECTED_MD5}"
print("MD5 CHECK PASSED.")""",
        "c04-dl",
    ),
    md_cell(
        "## Step 2: Inspect Archive Layout & Extract Original CSVs / README / LICENSE Verbatim",
        "c05-zip-md",
    ),
    code_cell(
        """zf = zipfile.ZipFile(TMP_ZIP, "r")
members = zf.infolist()
img_exts = {".png", ".jpg", ".jpeg", ".tif", ".tiff"}
csv_members = []
doc_members = []
zip_images = {}  # basename -> ZipInfo

for info in members:
    if info.is_dir():
        continue
    low = info.filename.lower()
    ext = Path(low).suffix
    if ext == ".csv":
        csv_members.append(info)
    elif any(k in Path(low).name for k in ("readme", "license", "licence", "copying", ".txt", ".md")):
        doc_members.append(info)
    elif ext in img_exts:
        zip_images[Path(info.filename).name] = info

print(f"Total non-dir members: {sum(1 for m in members if not m.is_dir())}")
print(f"Image files in zip: {len(zip_images)}")
print("CSV files in zip:")
for m in csv_members:
    print(f"  - {m.filename} ({m.file_size:,} B)")
print("Doc/license files in zip:")
for m in doc_members:
    print(f"  - {m.filename} ({m.file_size:,} B)")

# Extract CSVs and docs verbatim (preserving original filenames safely)
extracted_meta = []
for m in csv_members + doc_members:
    dest = ORIG_ANNOT_DIR / m.filename.replace("/", "__")
    data = zf.read(m.filename)
    dest.write_bytes(data)
    extracted_meta.append({
        "zip_member": m.filename,
        "local_rel_path": str(dest.relative_to(OUT_DIR)),
        "size_bytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
    })

print("\\n--- Internal README / LICENSE previews ---")
for m in doc_members:
    txt = zf.read(m.filename).decode("utf-8", errors="replace")
    print(f"\\n[{m.filename}] ({len(txt)} chars):")
    print(txt[:1500])

print("\\n--- Actual CSV schemas (auto-detecting delimiter) ---")
dfs = {}
metadata_dfs = {}
for m in csv_members:
    csv_path = ORIG_ANNOT_DIR / m.filename.replace("/", "__")
    # Sniff header line: metadata_dataset.csv in GWHD 2021 is semicolon-delimited (';')
    # and contains commas inside location strings like 'Maricopa,AZ'.
    with csv_path.open("r", encoding="utf-8", errors="replace") as f:
        first_line = f.readline()
    sep = ";" if first_line.count(";") > first_line.count(",") else ","
    df = pd.read_csv(csv_path, sep=sep)
    if Path(m.filename).name.lower() == "metadata_dataset.csv":
        metadata_dfs[m.filename] = df
        print(f"\\n[{m.filename}] (metadata table, sep={sep!r}) shape={df.shape}")
    else:
        dfs[m.filename] = df
        print(f"\\n[{m.filename}] (annotation table, sep={sep!r}) shape={df.shape}")
    print("  columns:", list(df.columns))
    print(df.head(3).to_string())""",
        "c06-inspect-zip",
    ),
    md_cell(
        "## Step 3: Parse Real Schema, Confirm `ETHZ_1`, Validate Boxes, Image IDs & Duplicates",
        "c07-val-md",
    ),
    code_cell(
        """# Dynamically map columns from real CSVs (never silently assume names!)
def detect_col(cols, candidates):
    low_map = {c.lower(): c for c in cols}
    for cand in candidates:
        if cand in low_map:
            return low_map[cand]
    for c in cols:
        cl = c.lower()
        if any(cand in cl for cand in candidates):
            return c
    return None

def parse_boxes_string(val):
    '''Parse GWHD-style BoxesString like "x1 y1 x2 y2;x1 y1 x2 y2" or "no_box".'''
    if pd.isna(val):
        return []
    s = str(val).strip()
    if not s or s.lower() in {"no_box", "nobox", "none", "[]"}:
        return []
    boxes = []
    # Match semicolons (GWHD 2021 standard)
    for part in s.split(";"):
        part = part.strip()
        if not part:
            continue
        nums = [float(x) for x in re.split(r"[\\s,\\[\\]]+", part) if x]
        if len(nums) == 4:
            boxes.append(nums)
        else:
            boxes.append(nums)  # kept so validator flags malformed count
    return boxes

# Collect per-CSV reports & normalized rows for subsetting
all_records = []  # one dict per image row across competition CSVs
csv_reports = {}
domain_summary = defaultdict(lambda: {"rows": 0, "unique_images": set(), "boxes": 0, "no_box_images": 0, "splits": set()})

for csv_name, df in dfs.items():
    cols = list(df.columns)
    img_col = detect_col(cols, ["image_name", "image_id", "filename", "image"])
    dom_col = detect_col(cols, ["domain", "source", "session"])
    boxes_str_col = detect_col(cols, ["boxesstring", "boxes_string", "boxes"])
    bbox_col = detect_col(cols, ["bbox"])

    split_tag = Path(csv_name).stem
    print(f"\\nAnalyzing {csv_name}: img_col={img_col}, dom_col={dom_col}, boxes_str_col={boxes_str_col}, bbox_col={bbox_col}")

    rep = {
        "rows": int(len(df)),
        "columns": cols,
        "detected_columns": {"img": img_col, "domain": dom_col, "boxes_string": boxes_str_col, "bbox": bbox_col},
        "duplicate_rows_exact": int(df.duplicated().sum()),
        "duplicate_image_ids": 0,
        "missing_in_zip": 0,
        "missing_in_zip_examples": [],
        "total_boxes": 0,
        "invalid_boxes": 0,
        "invalid_box_reasons": Counter(),
        "duplicate_image_boxes": 0,
        "no_box_rows": 0,
        "domains": {},
    }

    if img_col is None:
        csv_reports[csv_name] = rep
        continue

    # Check image existence & image dimensions on a sample per CSV (up to 50 images + any outlier)
    seen_img_ids = set()
    img_dims_cache = {}

    def get_img_size(img_name: str):
        base = Path(str(img_name)).name
        if base in img_dims_cache:
            return img_dims_cache[base]
        info = zip_images.get(base)
        if info is None:
            return None
        with zf.open(info.filename) as f:
            with Image.open(f) as im:
                sz = im.size  # (W, H)
        img_dims_cache[base] = sz
        return sz

    # Heuristic: detect xyxy vs xywh from first 500 valid boxes if using BoxesString
    box_fmt = "unknown"
    if boxes_str_col is not None:
        sample_boxes = []
        for raw_b in df[boxes_str_col].head(200):
            sample_boxes.extend([b for b in parse_boxes_string(raw_b) if len(b) == 4])
            if len(sample_boxes) >= 300:
                break
        if sample_boxes:
            gt_count = sum(1 for a, b, c, d in sample_boxes if c > a and d > b)
            x2_max = max(c for _, _, c, _ in sample_boxes)
            y2_max = max(d for _, _, _, d in sample_boxes)
            box_fmt = "xyxy" if (gt_count / len(sample_boxes) > 0.9 and x2_max <= 1030 and y2_max <= 1030) else "xywh"
    elif bbox_col is not None:
        box_fmt = "xywh"
    rep["detected_bbox_format"] = box_fmt
    print(f"  Detected bbox format: {box_fmt}")

    # Assume 1024x1024 for fast full-table check; verify exact PIL size on sample + out-of-bounds
    DEFAULT_W, DEFAULT_H = 1024, 1024
    pil_checked = 0

    for idx, row in df.iterrows():
        raw_img = str(row[img_col])
        base_img = Path(raw_img).name
        dom = str(row[dom_col]) if dom_col is not None else "UNKNOWN"
        if base_img in seen_img_ids:
            rep["duplicate_image_ids"] += 1
        seen_img_ids.add(base_img)

        in_zip = base_img in zip_images
        if not in_zip:
            rep["missing_in_zip"] += 1
            if len(rep["missing_in_zip_examples"]) < 10:
                rep["missing_in_zip_examples"].append(base_img)

        w, h = DEFAULT_W, DEFAULT_H
        if in_zip and pil_checked < 40:
            sz = get_img_size(base_img)
            if sz:
                w, h = sz
                pil_checked += 1

        if boxes_str_col is not None:
            bxs = parse_boxes_string(row[boxes_str_col])
        elif bbox_col is not None:
            val = row[bbox_col]
            if isinstance(val, str):
                bxs = [json.loads(val)] if val.strip().startswith("[") else parse_boxes_string(val)
            else:
                bxs = []
        else:
            bxs = []

        if not bxs:
            rep["no_box_rows"] += 1
            domain_summary[dom]["no_box_images"] += 1

        seen_b = set()
        for bx in bxs:
            rep["total_boxes"] += 1
            if len(bx) != 4:
                rep["invalid_boxes"] += 1
                rep["invalid_box_reasons"]["not_4_coords"] += 1
                continue
            bt = tuple(round(float(v), 3) for v in bx)
            if bt in seen_b:
                rep["duplicate_image_boxes"] += 1
            seen_b.add(bt)
            a, b, c, d = bx
            if box_fmt == "xyxy":
                if c <= a or d <= b:
                    rep["invalid_boxes"] += 1
                    rep["invalid_box_reasons"]["non_positive_area"] += 1
                elif a < 0 or b < 0:
                    rep["invalid_boxes"] += 1
                    rep["invalid_box_reasons"]["negative_coord"] += 1
                elif c > w or d > h:
                    # Re-check actual image size if available
                    actual_sz = get_img_size(base_img) if in_zip else None
                    aw, ah = actual_sz if actual_sz else (w, h)
                    if c > aw or d > ah:
                        rep["invalid_boxes"] += 1
                        rep["invalid_box_reasons"]["exceeds_image_bounds"] += 1
            else:  # xywh
                if c <= 0 or d <= 0:
                    rep["invalid_boxes"] += 1
                    rep["invalid_box_reasons"]["non_positive_wh"] += 1
                elif a < 0 or b < 0:
                    rep["invalid_boxes"] += 1
                    rep["invalid_box_reasons"]["negative_coord"] += 1
                elif a + c > w or b + d > h:
                    actual_sz = get_img_size(base_img) if in_zip else None
                    aw, ah = actual_sz if actual_sz else (w, h)
                    if a + c > aw or b + d > ah:
                        rep["invalid_boxes"] += 1
                        rep["invalid_box_reasons"]["exceeds_image_bounds"] += 1

        domain_summary[dom]["rows"] += 1
        domain_summary[dom]["unique_images"].add(base_img)
        domain_summary[dom]["boxes"] += len(bxs)
        domain_summary[dom]["splits"].add(split_tag)
        rep["domains"][dom] = rep["domains"].get(dom, 0) + 1

        all_records.append({
            "csv_source": csv_name,
            "split_tag": split_tag,
            "image_name": base_img,
            "domain": dom,
            "in_zip": in_zip,
            "n_boxes": len(bxs),
            "bbox_format": box_fmt,
            "raw_boxes": row[boxes_str_col] if boxes_str_col is not None else (row[bbox_col] if bbox_col is not None else ""),
        })

    rep["invalid_box_reasons"] = dict(rep["invalid_box_reasons"])
    csv_reports[csv_name] = rep
    print(f"  dup_rows={rep['duplicate_rows_exact']}, dup_img_ids={rep['duplicate_image_ids']}, missing_in_zip={rep['missing_in_zip']}, boxes={rep['total_boxes']}, invalid_boxes={rep['invalid_boxes']} ({rep['invalid_box_reasons']})")

# Orphan images in zip (not referenced by any CSV)
all_csv_imgs = {r["image_name"] for r in all_records}
orphan_imgs = sorted(set(zip_images.keys()) - all_csv_imgs)

# ETHZ domain confirmation
ethz_domains = {d: info for d, info in domain_summary.items() if "ethz" in d.lower()}
print(f"\\nOrphan images in zip (not in any CSV): {len(orphan_imgs)}")
print("\\n=== ETHZ DOMAIN CHECK ===")
for d, info in sorted(ethz_domains.items()):
    print(f"  {d}: rows={info['rows']}, unique_images={len(info['unique_images'])}, boxes={info['boxes']}, splits={sorted(info['splits'])}")

print("\\n=== ALL DOMAINS SUMMARY ===")
domain_table = []
for d in sorted(domain_summary.keys()):
    info = domain_summary[d]
    row_d = {
        "domain": d,
        "rows": info["rows"],
        "unique_images": len(info["unique_images"]),
        "boxes": info["boxes"],
        "no_box_images": info["no_box_images"],
        "splits": sorted(info["splits"]),
        "excluded_from_train": d in EXCLUDED_TRAIN_DOMAINS,
    }
    domain_table.append(row_d)
    print(f"  {d:20s} imgs={row_d['unique_images']:4d} boxes={row_d['boxes']:6d} splits={row_d['splits']} excl={row_d['excluded_from_train']}")""",
        "c08-validate",
    ),
    md_cell(
        "## Step 4: Build Small Stratified Subset (`ETHZ_1` Excluded from Training) & Save Manifests",
        "c09-sub-md",
    ),
    code_cell(
        """rng = random.Random(SEED)

# Group unique non-ETHZ_1 images present in zip by domain
pool_by_domain = defaultdict(list)
seen_global = set()
for rec in all_records:
    if not rec["in_zip"]:
        continue
    if rec["domain"] in EXCLUDED_TRAIN_DOMAINS:
        continue
    if rec["image_name"] in seen_global:
        continue
    seen_global.add(rec["image_name"])
    pool_by_domain[rec["domain"]].append(rec)

domains_sorted = sorted(pool_by_domain.keys())
per_domain_base = max(1, TARGET_SUBSET_IMAGES // max(1, len(domains_sorted)))
remainder = max(0, TARGET_SUBSET_IMAGES - per_domain_base * len(domains_sorted))

subset_records = []
for i, dom in enumerate(domains_sorted):
    candidates = sorted(pool_by_domain[dom], key=lambda x: x["image_name"])
    rng.shuffle(candidates)
    k = min(len(candidates), per_domain_base + (1 if i < remainder else 0))
    subset_records.extend(candidates[:k])

# Hard assertion: zero ETHZ_1 in subset
assert all(r["domain"] not in EXCLUDED_TRAIN_DOMAINS for r in subset_records), "ETHZ_1 leaked into subset!"
assert len({r["image_name"] for r in subset_records}) == len(subset_records), "Duplicate image in subset!"

manifest_entries = [
    {
        "source": "gwhd_2021_zenodo",
        "artifact_name": "gwhd_2021.zip",
        "url": ZENODO_URL,
        "version": SOURCE_VERSION,
        "size_bytes": actual_size,
        "md5": actual_md5,
        "sha256": actual_sha256,
        "license": SOURCE_LICENSE,
        "retrieved_at_utc": download_finished_utc,
        "note": "Downloaded to /tmp only (not bundled inside output zip)",
    }
]

subset_csv_rows = []
for rec in sorted(subset_records, key=lambda x: (x["domain"], x["image_name"])):
    info = zip_images[rec["image_name"]]
    img_bytes = zf.read(info.filename)
    dest = SUBSET_DIR / "images" / rec["image_name"]
    dest.write_bytes(img_bytes)
    with Image.open(io.BytesIO(img_bytes)) as im:
        w, h = im.size
        mode = im.mode
    digest = hashlib.sha256(img_bytes).hexdigest()
    md5_hex = hashlib.md5(img_bytes).hexdigest()
    rel = str(dest.relative_to(OUT_DIR))
    row_out = {
        **rec,
        "width": w,
        "height": h,
        "mode": mode,
        "size_bytes": len(img_bytes),
        "sha256": digest,
        "md5": md5_hex,
        "local_rel_path": rel,
        "source": "gwhd_2021_zenodo",
        "version": SOURCE_VERSION,
        "license": SOURCE_LICENSE,
        "retrieved_at_utc": download_finished_utc,
    }
    subset_csv_rows.append(row_out)
    manifest_entries.append({
        "source": "gwhd_2021_zenodo",
        "artifact_name": info.filename,
        "url": ZENODO_URL,
        "version": SOURCE_VERSION,
        "size_bytes": len(img_bytes),
        "md5": md5_hex,
        "sha256": digest,
        "license": SOURCE_LICENSE,
        "retrieved_at_utc": download_finished_utc,
        "local_rel_path": rel,
        "domain": rec["domain"],
    })

subset_df = pd.DataFrame(subset_csv_rows)
subset_df.to_csv(SUBSET_DIR / "gwhd_subset_v1.csv", index=False)

# Save JSONL manifest
with (OUT_DIR / "gwhd_manifest.jsonl").open("w", encoding="utf-8") as f:
    for ent in manifest_entries:
        f.write(json.dumps(ent, ensure_ascii=False) + "\\n")

# Save JSON validation report
validation_report = {
    "source": "gwhd_2021_zenodo",
    "version": SOURCE_VERSION,
    "license_zenodo": SOURCE_LICENSE,
    "download_started_utc": download_started_utc,
    "download_finished_utc": download_finished_utc,
    "zip_size_bytes": actual_size,
    "zip_md5": actual_md5,
    "zip_sha256": actual_sha256,
    "zip_total_images": len(zip_images),
    "orphan_images_in_zip": len(orphan_imgs),
    "extracted_original_files": extracted_meta,
    "csv_reports": csv_reports,
    "domain_table": domain_table,
    "ethz_domains_found": sorted(ethz_domains.keys()),
    "excluded_from_subset": sorted(EXCLUDED_TRAIN_DOMAINS),
    "subset_seed": SEED,
    "subset_image_count": len(subset_csv_rows),
    "subset_bytes": sum(r["size_bytes"] for r in subset_csv_rows),
}
(OUT_DIR / "gwhd_validation_report.json").write_text(
    json.dumps(validation_report, indent=2, ensure_ascii=False), encoding="utf-8"
)

# Save concise Markdown validation report
md_lines = [
    "# GWHD 2021 Validation Report (Kaggle Run)",
    "",
    f"- **Version**: `{SOURCE_VERSION}`",
    f"- **License (Zenodo)**: `{SOURCE_LICENSE}` (inspect `original_annotations/` for internal files)",
    f"- **Zip Size**: `{actual_size:,}` bytes",
    f"- **MD5 Verified**: `{actual_md5}`",
    f"- **SHA-256**: `{actual_sha256}`",
    f"- **Retrieved UTC**: `{download_finished_utc}`",
    f"- **Images in Zip**: `{len(zip_images)}` (`{len(orphan_imgs)}` orphan images not in any CSV)",
    f"- **ETHZ Domains Found**: `{sorted(ethz_domains.keys())}` (excluded from training subset: `{sorted(EXCLUDED_TRAIN_DOMAINS)}`)",
    f"- **Subset Exported**: `{len(subset_csv_rows)}` images (`{sum(r['size_bytes'] for r in subset_csv_rows)/1e6:.2f} MB`, seed `{SEED}`)",
    "",
    "## CSV Validation Summary",
    "| CSV | Rows | Dup Rows | Dup Img IDs | Missing in Zip | Boxes | Invalid Boxes | BBox Format |",
    "|---|---:|---:|---:|---:|---:|---:|---|",
]
for name, rep in csv_reports.items():
    md_lines.append(
        f"| `{name}` | {rep['rows']} | {rep['duplicate_rows_exact']} | {rep['duplicate_image_ids']} | "
        f"{rep['missing_in_zip']} | {rep['total_boxes']} | {rep['invalid_boxes']} | `{rep.get('detected_bbox_format', 'n/a')}` |"
    )
md_lines += [
    "",
    "## Domains",
    "| Domain | Unique Images | Boxes | No-Box Images | Splits | Excluded from Train |",
    "|---|---:|---:|---:|---|---|",
]
for row_d in domain_table:
    md_lines.append(
        f"| `{row_d['domain']}` | {row_d['unique_images']} | {row_d['boxes']} | {row_d['no_box_images']} | "
        f"{', '.join(row_d['splits'])} | {row_d['excluded_from_train']} |"
    )
(OUT_DIR / "gwhd_validation_report.md").write_text("\\n".join(md_lines) + "\\n", encoding="utf-8")

zf.close()

# Zip output folder for easy Kaggle download
if OUT_ZIP.exists():
    OUT_ZIP.unlink()
shutil.make_archive(str(OUT_ZIP.with_suffix("")), "zip", OUT_DIR)
print(f"Saved output archive: {OUT_ZIP} ({OUT_ZIP.stat().st_size / 1e6:.2f} MB)")

if CLEANUP_TMP_ZIP_AT_END and TMP_ZIP.exists():
    TMP_ZIP.unlink()
    print(f"Cleaned up {TMP_ZIP}")""",
        "c10-subset",
    ),
]

nb = {
    "cells": cells,
    "metadata": {
        "kernelspec": {
            "display_name": "Python 3",
            "language": "python",
            "name": "python3",
        },
        "language_info": {
            "name": "python",
            "version": "3.12",
        },
    },
    "nbformat": 4,
    "nbformat_minor": 5,
}

OUT_NB.parent.mkdir(parents=True, exist_ok=True)
OUT_NB.write_text(json.dumps(nb, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
print(f"Wrote {OUT_NB} ({OUT_NB.stat().st_size:,} B, {len(cells)} cells)")
