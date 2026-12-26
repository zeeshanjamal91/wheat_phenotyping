# Step 2 Closeout Report (Subsets, Manifests & Validation Tests)

Closeout date: **2026-12-25**. Scope stopped cleanly after Step 2 (no database, ETL, model training, API, dashboard, or manual annotation yet).

## 1. FIP 1.0 Stratified Subset (`data/subsets/fip_v1/`, gitignored)

Generated deterministically by [build_fip_subset.py](../scripts/subsets/build_fip_subset.py) using **seed `20261225`**, `inner_plot_images` paired with `alignment_dates` (verified 0 errors against filename timestamps), deduplicated on `(plot_uid, normalized_image_path)`.

- **Total images**: **`200`** (`1` image per distinct `plot_uid`, `200 / 200` unique SHA-256 checksums)
- **Download size**: **`226,628,830 B` (`226.63 MB`)** — strictly under the `500 MB` Step 2 cap
- **Source / version / license**: `hf_fip1` / `hf-sha:11cdd84bc0ba` / `cc-by-4.0`
- **Role split**: **`holdout_annot` = `80` images** | **`dev` = `120` images**
- **Disjointness check (`plot_uid`)**: **`0` shared `plot_uid`s** (`dev_unique = 120`, `holdout_unique = 80`, `overlap_count = 0`)
- **`2018-06-06` exclusion check (GWHD `ETHZ_1` capture date)**: **`0` images** across the entire 200-image subset (both `dev` and `holdout_annot`)
- **Check-genotype exclusion (`genotype_id`, 7 check genotypes)**: **`0`** check-genotype images in `holdout_annot`; `13` flagged check-genotype images in `dev` (`is_check_genotype` column in CSV)

### Exact Counts by Harvest Year & Stage Window

| Harvest Year | `holdout_annot` (`heading`) | `holdout_annot` (`grain_fill`) | `holdout_annot` Subtotal | `dev` (`heading`) | `dev` (`grain_fill`) | `dev` Subtotal | Total |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 2016 | 7 | 7 | **14** | 10 | 10 | **20** | **34** |
| 2017 | 7 | 7 | **14** | 10 | 10 | **20** | **34** |
| 2018 | 6 | 7 | **13** | 10 | 10 | **20** | **33** |
| 2019 | 6 | 7 | **13** | 10 | 10 | **20** | **33** |
| 2021 | 6 | 7 | **13** | 10 | 10 | **20** | **33** |
| 2022 | 6 | 7 | **13** | 10 | 10 | **20** | **33** |
| **Total** | **38** | **42** | **80** | **60** | **60** | **120** | **200** |

*(Stage windows: `heading` = `20 May`–`12 June`; `grain_fill` = `13 June`–`10 July` of `harvest_year`.)*

---

## 2. GWHD 2021 Validation, Subset & Training Rules

Executed on Kaggle (`gwhd_2021.zip`, `10,215,190,132 B`, MD5 **`22b4b542c9ae7e056d7fcdeae9ecaed5`**, SHA-256 `87649215c9dd413af26d295cbf54f6f245da8d49747a2f13058133ff64b01f68`, Zenodo license **`CC BY 4.0`**, no internal `LICENSE`/`README`). Imported into gitignored `data/subsets/gwhd_v1/` (`300` PNGs, `357,218,425 B`, **`bad_sha = 0`**, `46` non-`ETHZ_1` domains, `0` `ETHZ_1`); original root zip deleted after verification.

- **Confirmed `ETHZ_1`**: `747` images / `49,603` boxes in `competition_train.csv` (spelled `Ethz_1` in `;`-delimited `metadata_dataset.csv`, which also erroneously lists `location = Usask`).
- **Notebook rerun fix**: `generate_gwhd_notebook.py` & `notebooks/gwhd_2021_audit_and_subset.ipynb` patched to auto-detect `sep=';'` for `metadata_dataset.csv` and verified cleanly against all 4 real extracted CSVs.
- **Approved GWHD training rules (for Step 5):**
  1. Use **official GWHD 2021 splits** (`competition_train.csv`, `competition_val.csv`, `competition_test.csv`), with **`ETHZ_1` removed from `train`**.
  2. **Clip the `19` out-of-bounds boxes** (all `CIMMYT_3` in `competition_test.csv`, `x2 = 1025..1070`) **in converted labels only** — never modify `original_annotations/`.
  3. **Exclude the `3` duplicated cross-domain image filenames** from **both training and evaluation**:
     - `d88963636d49127bda0597ef73f1703e92d6f111caefc44902d5932b8cd3fa94.png` (`Arvalis_10` / `Arvalis_12` in `train`)
     - `1961bcf453d5b2206c428c1c14fe55d1f26f3c655db0a2b6a83094476e8edb5b.png` (`Arvalis_10` / `Arvalis_12` in `train`)
     - `da9846512ff19b8cd7278c8c973f75d36de8c4eb4e593b8285f6821aae1f4203.png` (`CIMMYT_1` / `CIMMYT_3` in `test`)
  4. **The local 300-image subset is for smoke tests only** (do not report final detector metrics from it).

---

## 3. Manifest Paths for Every Downloaded File

| Manifest File | Entries | Covers | Fields Recorded |
|---|---:|---|---|
| [manifests/audit_downloads.jsonl](../manifests/audit_downloads.jsonl) | **41** | Step 1 downloads in `data/raw/` (`3` ETH metadata files, `6` MIAPPE TSVs, `13` FIP Parquet shards, `18` sample PNGs, `1` NASA POWER JSON; `1,397,357,212 B`) | `source`, `artifact_name`, `url`, `final_url`, `version`, `size_bytes`, `sha256`, `retrieved_at_utc`, `license_claimed`, `local_path` |
| [manifests/subsets_downloads.jsonl](../manifests/subsets_downloads.jsonl) | **200** | Step 2 FIP subset PNGs in `data/subsets/fip_v1/{dev,holdout_annot}/` (`226,628,830 B`) | `source`, `subset_role`, `artifact_name`, `url`, `version`, `size_bytes`, `sha256`, `retrieved_at_utc`, `license`, `local_path`, `plot_uid`, `capture_date` |
| [manifests/fip_subset_v1.csv](../manifests/fip_subset_v1.csv) | **200** | Tabular index of Step 2 FIP subset with plot/genotype/stage/check flags | `subset_role`, `plot_uid`, `yearsite_uid`, `hf_split`, `harvest_year`, `genotype_id`, `spatial_check`, `is_check_genotype`, `stage_window`, `capture_date`, `capture_time`, `days_after_sowing`, `days_before_harvest`, `width`, `height`, `mode`, `size_bytes`, `sha256`, `hf_path`, `source_url`, `local_path`, `source`, `version`, `license`, `retrieved_at_utc` |
| [manifests/fip_subset_v1.json](../manifests/fip_subset_v1.json) | 1 summary | Seed, quotas, disjointness & check-genotype assertions | summary metadata |
| [manifests/gwhd_manifest.jsonl](../manifests/gwhd_manifest.jsonl) | **301** | `1` entry for `gwhd_2021.zip` (temp on Kaggle) + `300` entries for `data/subsets/gwhd_v1/gwhd_subset_v1/images/*.png` (`357,218,425 B`) | `source`, `artifact_name`, `url`, `version`, `size_bytes`, `md5`, `sha256`, `license`, `retrieved_at_utc`, `local_rel_path`, `domain` |
| [manifests/gwhd_validation_report.json](../manifests/gwhd_validation_report.json) | 1 report | Full GWHD CSV/box/domain validation report (plus [docs/gwhd_validation_report.md](gwhd_validation_report.md)) | counts, hashes, invalid boxes, domains |

*(Note: `data/subsets/gwhd_v1/original_annotations/*.csv` — 4 verbatim CSVs extracted from `gwhd_2021.zip` — have their SHA-256 hashes recorded inside `manifests/gwhd_validation_report.json` under `extracted_original_files`.)*

---

## 4. Offline Validation Test Output (`pytest`)

Command:
```bash
.venv/bin/pytest -v
```

Full verbatim output:
```text
============================= test session starts ==============================
platform linux -- Python 3.12.3, pytest-9.2.0, pluggy-1.7.0 -- /home/zeeshan-jamal/Documents/wheat_phenotyping/.venv/bin/python
cachedir: .pytest_cache
rootdir: /home/zeeshan-jamal/Documents/wheat_phenotyping
configfile: pytest.ini
testpaths: tests
plugins: anyio-4.16.0
collecting ... collected 20 items

tests/test_step2_validation.py::test_plot_uid_uniqueness_valid PASSED    [  5%]
tests/test_step2_validation.py::test_plot_uid_uniqueness_detects_duplicates_and_nulls PASSED [ 10%]
tests/test_step2_validation.py::test_parse_fip_filename_datetime_from_url_and_path PASSED [ 15%]
tests/test_step2_validation.py::test_parse_fip_filename_datetime_invalid PASSED [ 20%]
tests/test_step2_validation.py::test_find_duplicate_refs_same_and_cross_plot PASSED [ 25%]
tests/test_step2_validation.py::test_epsg3395_to_wgs84_eschikon_centroid PASSED [ 30%]
tests/test_step2_validation.py::test_validate_yield_values_mixed PASSED  [ 35%]
tests/test_step2_validation.py::test_validate_yield_values_clean PASSED  [ 40%]
tests/test_step2_validation.py::test_validate_bbox_bounds[bbox0-xywh-True] PASSED [ 45%]
tests/test_step2_validation.py::test_validate_bbox_bounds[bbox1-xywh-True] PASSED [ 50%]
tests/test_step2_validation.py::test_validate_bbox_bounds[bbox2-xywh-False] PASSED [ 55%]
tests/test_step2_validation.py::test_validate_bbox_bounds[bbox3-xywh-False] PASSED [ 60%]
tests/test_step2_validation.py::test_validate_bbox_bounds[bbox4-xywh-False] PASSED [ 65%]
tests/test_step2_validation.py::test_validate_bbox_bounds[bbox5-xyxy-True] PASSED [ 70%]
tests/test_step2_validation.py::test_validate_bbox_bounds[bbox6-xyxy-False] PASSED [ 75%]
tests/test_step2_validation.py::test_validate_bbox_bounds[bbox7-xyxy-False] PASSED [ 80%]
tests/test_step2_validation.py::test_validate_bbox_bounds[bbox8-xywh-False] PASSED [ 85%]
tests/test_step2_validation.py::test_disjoint_plot_uids_and_excluded_dates PASSED [ 90%]
tests/test_step2_validation.py::test_fip_subset_v1_manifest_invariants PASSED [ 95%]
tests/test_step2_validation.py::test_gwhd_subset_v1_manifest_invariants PASSED [100%]

============================== 20 passed in 0.07s ==============================
```

---

## 5. Git Status & Tracked Files Over 10 MB

### `git status -s` (before this closeout report)
```text
 M .gitignore
 M README.md
 D Wheat_Phenotyping_Platform_SRS.md
 M docs/data_dictionary.md
 M docs/data_inventory.md
 M docs/feasibility_report.md
 M docs/license_register.md
 M docs/missingness_report.md
D  manifests/remote_listings/hf_fip1_tree.json
?? LICENSE
?? docs/SRS.md
?? docs/gwhd_validation_report.md
?? docs/kaggle_gwhd_runbook.md
?? manifests/audit_results_cutoffs.json
?? manifests/fip_subset_v1.csv
?? manifests/fip_subset_v1.json
?? manifests/gwhd_manifest.jsonl
?? manifests/gwhd_validation_report.json
?? manifests/subsets_downloads.jsonl
?? notebooks/
?? pytest.ini
?? requirements-dev.txt
?? scripts/audit/03c_recompute_cutoffs.py
?? scripts/subsets/
?? src/
?? tests/
```
*(Plus this newly created `docs/step2_report.md`.)*

### Tracked Files Over 10 MB
**In current `HEAD` (`8f92166`):**
| Size (Bytes) | Path | Notes |
|---:|---|---|
| **`67,873,462`** (`67.9 MB`) | `manifests/remote_listings/hf_fip1_tree.json` | Added to `.gitignore` and **staged for removal** via `git rm --cached`; still in history (`8f92166`) pending history-rewrite approval |
| **`11,017,133`** (`11.0 MB`) | `manifests/remote_listings/hf_fip1_dataset_info.json` | Added to `.gitignore` and **staged for removal** via `git rm --cached`; still in history (`8f92166`) pending history-rewrite approval |

**In current Git index (after `git rm --cached` on both large JSONs):**
- **None** (0 tracked files > 10 MB remain in the index; both JSON files remain locally on disk).

---

## 6. Part B Completeness & Remaining `UNVERIFIED` Items

All Part B items are **complete**:
- FIP 200-image stratified subset (`80` holdout, `120` dev, `226.63 MB`, seed `20261225`, `0` plot overlap, `0` `2018-06-06`, `0` check genotypes in holdout) — **DONE**
- GWHD 2021 Kaggle validation & 300-image smoke-test subset (MD5 verified, `ETHZ_1` excluded, original CSVs preserved, notebook patched) — **DONE**
- Full SHA-256 / MD5 manifests for every downloaded file — **DONE**
- Offline `pytest` suite (`20 passed in 0.07s`) — **DONE**

Remaining items intentionally **`UNVERIFIED`** (deferred to later steps):
- Exact `ultralytics` package version and `yolo26n` weight release/license (verify on install in Step 5).
- GitLab compilation code repo license (`gitlab.ethz.ch/crop_phenotyping/fip-1.0-dataset`).
- Original field logs explaining Paper Table 1 sowing mismatches (`2018`: +16 d; `2022`: +31 d).
- Exact NASA POWER API terms-of-use webpage text.
