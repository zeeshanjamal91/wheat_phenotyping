# Data Inventory

Audit date: **2026-12-25** (exact UTC fetch timestamps in [audit_downloads.jsonl](../manifests/audit_downloads.jsonl) and `manifests/remote_listings/`).
Raw downloads are stored under `data/` (gitignored). **Total downloaded into `data/`: 1,397,357,212 B (~1.397 GB)** — strictly under the 2.0 GB Step 1 budget.

## 1. Source Overview

| Source | Identifier / URI | Version / Snapshot | Remote Full Size | Downloaded in Step 1 | Access Method | Status |
|---|---|---|---|---|---|---|
| **FIP 1.0 (Official Archive)** | DOI `10.3929/ethz-b-000697773` / ETH `libdrive` (`74XopnjjYZzXGd7`) | Issued `2024-10-18` (collected `2016–2022`) | **6.5 TB** (`eth/mets.xml` `ethz.size`; includes raw `.CR2` + half-scale PNG + cutouts) | **18.6 KB** (`readme.txt`, `license.txt`, `mets.xml`) | ETH DSpace REST API (metadata); full payload via Nextcloud `libdrive` | Metadata verified; **NOT downloaded** |
| **FIP 1.0 (Hugging Face extract)** | `huggingface.co/datasets/mikeboss/FIP1` | HF commit SHA in [audit_downloads.jsonl](../manifests/audit_downloads.jsonl) | **169.87 GB** (`151,150` PNGs = `168.49 GB`; `13` Parquets = `1.376 GB`; `6` TSVs = `0.45 MB`) | **1.397 GB** (all `13` Parquets + `6` MIAPPE TSVs + `18` sample PNGs) | HF REST API + direct HTTPS resolve streaming | Tabular 100% audited; **151,132 PNGs NOT downloaded** |
| **FIP 1.0 (Paper)** | DOI `10.1093/gigascience/giaf051` / PMCID `PMC12153353` | Published `2025-06-11` | 217.6 KB XML | Saved in `manifests/remote_listings/fip_paper_fulltext.xml` | Crossref + Europe PMC REST API | Verified |
| **FIP 1.0 (Compilation code)** | `gitlab.ethz.ch/crop_phenotyping/fip-1.0-dataset` | `UNVERIFIED` | `UNVERIFIED` | 0 B | GitLab API v4 | `UNVERIFIED` (non-JSON response; likely login/redirect) |
| **GWHD 2021** | Zenodo `5092309` / DOI `10.5281/zenodo.5092309` | `v1.0`, published `2021-07-12` | **10.215 GB** (`gwhd_2021.zip`, single archive; MD5 `22b4b542c9ae7e056d7fcdeae9ecaed5`, SHA-256 `87649215...f68`) | **357.22 MB** subset (`300` non-`ETHZ_1` PNGs + `4` original CSVs) via Kaggle; full zip **NOT stored locally** | Kaggle → Zenodo REST API | **Verified on Kaggle** (see [gwhd_validation_report.md](gwhd_validation_report.md)) |
| **NASA POWER Daily** | `power.larc.nasa.gov/api/temporal/daily/point` | API `v2.10.6` (`community=AG`, `MERRA2`/`SYN1DEG`/`POWER`) | On-demand JSON API | **10,141 B** (1 test call: `2022-05-01`..`2022-07-31`, 92 days) | HTTPS GET JSON | Verified |
| **ISRIC SoilGrids 2.0** | `docs.isric.org/globaldata/soilgrids/` | SoilGrids v2.0 (250 m global) | Global rasters (not needed) | **0 B** in `data/` (4 doc HTML pages in `manifests/remote_listings/`) | Docs only (WCS / WebDAV; REST API paused) | **Doc-only audit** (excluded from modeling; see Feasibility Report) |

> [!NOTE]
> `manifests/remote_listings/hf_fip1_tree.json` (~67.9 MB) is cached locally for offline re-auditing and was added to `.gitignore` + untracked via `git rm --cached` on 2026-12-25 (note: it remains in earlier commit `8f92166` on `origin/main` pending user decision on history rewriting).

## 2. FIP 1.0 Downloaded Artifacts (`data/raw/fip/`)

Exact SHA-256 checksums, retrieval UTC timestamps, and URLs are stored in [audit_downloads.jsonl](../manifests/audit_downloads.jsonl).

### Parquet Shards (13 files, 4,058 total plot-year rows, 1,375,668,510 B)

| File | Split | Rows | Row Groups | Size (Bytes) |
|---|---|---:|---:|---:|
| `train-00000-of-00007.parquet` | `train` | 419 | 1 | 207,898,052 |
| `train-00001-of-00007.parquet` | `train` | 419 | 1 | 189,211,287 |
| `train-00002-of-00007.parquet` | `train` | 419 | 1 | 182,674,719 |
| `train-00003-of-00007.parquet` | `train` | 419 | 1 | 114,834,185 |
| `train-00004-of-00007.parquet` | `train` | 418 | 1 | 10,339,036 |
| `train-00005-of-00007.parquet` | `train` | 418 | 1 | 36,758,958 |
| `train-00006-of-00007.parquet` | `train` | 418 | 1 | 30,366,420 |
| `validation-00000-of-00002.parquet` | `validation` | 190 | 1 | 116,556,393 |
| `validation-00001-of-00002.parquet` | `validation` | 190 | 1 | 116,403,834 |
| `test_plot-00000-of-00001.parquet` | `test_plot` | 250 | 1 | 153,525,540 |
| `test_genotype-00000-of-00001.parquet` | `test_genotype` | 246 | 1 | 151,265,501 |
| `test_environment-00000-of-00001.parquet` | `test_environment` | 190 | 1 | 27,529,156 |
| `test_genotype_environment-00000-of-00001.parquet` | `test_genotype_environment` | 62 | 1 | 38,305,429 |

*(Exact total across all 13 shards: `1,375,668,510 B` = `1.376 GB`.)*

**Split row totals (measured):** `train` = 2,930 | `validation` = 380 | `test_plot` = 250 | `test_genotype` = 246 | `test_environment` = 190 | `test_genotype_environment` = 62 → **Total = 4,058 plot-years** (exact match to HF dataset card).

### MIAPPE Metadata (`miappe/`, 6 TSV files, 451.4 KB)

| File | Rows | Role |
|---|---:|---|
| `investigation.tsv` | 1 | Dataset-level description, release date (`26/10/2024`), license (`CC BY 4.0`), MIAPPE `1.1` |
| `study.tsv` | 4 | 4 studies (`FPWWGABI`, `FPWW028`, `TrSpWWLP01`, `FPWW032`); plot dimensions (`1×1.5 m` vs `1×5 m`) |
| `observation_unit.tsv` | 4,058 | Maps `obsUnitId` (= `plot_uid`, 100% match) to `biologicalMaterialId` and `obsUnitType` |
| `biological_material.tsv` | 1,074 | Genotype/material IDs and taxonomy |
| `observed_variable.tsv` | 29 | Trait, method, and unit descriptions across studies |
| `person.tsv` | 28 | Contributors, emails, roles, affiliations |

### ETH Research Collection Metadata (`eth/`, 3 files, 18.6 KB)
- `readme.txt` (610 B): lists archive contents (`raw`, `images`, `inner_plot_image`, `trait_repository_clone`, `MET_repository_clone`, `initial_reference`, `alignment`, `manual_reference`, `plot_shapes`).
- `license.txt` (3,326 B): ETH deposit terms (2017-02-13).
- `mets.xml` (14,683 B): reveals full size **6.5 TB**, Rosetta export flags, CC0 1.0 license, and **`libdrive` URL** hosting actual bulk files.

### Sample Inner-Plot Images (`sample_images/`, 18 PNGs, 21.21 MB)
- Stratified across all **6 harvest years** (2016, 2017, 2018, 2019, 2021, 2022) × **3 growth stages** (`early_canopy`, `heading_flowering`, `grain_fill_maturity`).
- Full list, checksums, and PIL stats in [audit_results_images.json](../manifests/audit_results_images.json).

## 3. Documented vs. Measured Discrepancies

| Item | Documentation Claim | Measured in Audit | Explanation |
|---|---|---|---|
| **Aligned image count** | `eth/mets.xml`: >148,000; Paper & HF README: `153,022` | **151,150 unique PNGs** in HF tree and Parquet (`153,022` total list entries) | **1,843 duplicate URLs** add **1,872 extra same-plot references** (0 cross-plot dups). |
| **FIP `inner_plot_image` file sizes** | Full HF extract ~170 GB | `151,150` PNGs: min `406 KB`, avg `1.11 MB`, max `1.48 MB`, total `168.49 GB` | Confirmed; Parquet shards add `1.376 GB` → total **`169.87 GB`**. |
| **Original `.CR2` / `images/`** | HF README notes original `images` must be fetched from ETH | Not in HF tree; `160,772` original image refs in Parquet | Only available in the 6.5 TB ETH `libdrive` archive. |
| **GWHD 2021 files on Zenodo** | SRS implies metadata/label CSVs may be inspectable | Zenodo has **1 file only**: `gwhd_2021.zip` (`10,215,190,132 B`) | Verified via Kaggle run: 3 comma-delimited annotation CSVs + 1 semicolon-delimited `metadata_dataset.csv`; **no internal `LICENSE`/`README`**. |
| **SoilGrids REST API** | SRS notes REST pause | Confirmed on `docs.isric.org/globaldata/soilgrids/`: *"temporarily pause the service"* with no ETA | Use WCS or WebDAV only if SoilGrids is ever adopted. |
| **Site elevation** | Paper: `556 m a.s.l.`; MIAPPE `study.tsv`: `520 m`; NASA POWER DEM: `566.56 m` | Not stored in Parquet | Minor source mismatch; document which elevation reference is used. |
| **Site coordinates** | Paper: `47.449 N, 8.682 E`; MIAPPE `study.tsv`: `47449, 8682` | Parquet stores **swapped EPSG:3395 meters** → WGS84 center **`47.450644 N, 8.682349 E`** | Critical transform required before PostGIS / NASA POWER joins! |
| **Sowing & harvest dates** | Paper Table 1: 2017 harv `2017-07-19`, 2018 sow/harv `2017-11-02`/`2018-07-14`, 2022 sow `2021-11-25` | Parquet: 2017 harv `2017-07-18` (`-1 d`), 2018 sow/harv `2017-10-17`/`2018-07-13` (`-16 d`/`-1 d`), 2022 sow `2021-10-25` (`-31 d`) | 2022 image exists on `2021-11-19` (6 d *before* Table 1 sowing), strongly indicating a Table 1 typo (`Nov` vs `Oct`). Full table in [missingness_report.md](missingness_report.md). |

## 4. Planned Storage Footprint Estimate (For Step 2 Planning)

- **All 13 FIP Parquet shards (already local)**: `1.38 GB` (contains ALL traits, dates, weather, alignments, markers, and image URLs).
- **100 inner-plot PNGs** (e.g., manual annotation/transfer test set): `~111 MB`.
- **1,000 inner-plot PNGs** (e.g., heading-stage subset): `~1.11 GB`.
- **5,000 inner-plot PNGs**: `~5.57 GB`.
- **Full FIP inner-plot PNGs (`151,150`)**: `168.49 GB` — **exceeds 80 GB free disk**. Never download in full on this machine.
- **GWHD 2021 full zip**: `10.22 GB` zip (+ ~11 GB extracted) — fits on 80 GB free disk if truly needed in Step 2+, or better: use a Kaggle/domain-filtered subset first to keep disk/RAM comfortable.
