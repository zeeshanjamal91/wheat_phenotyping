# Missingness, Linkage & Split-Leakage Report

All figures measured directly from all 13 FIP 1.0 Parquet shards (`4,058` plot-years), 6 MIAPPE TSVs, and the Hugging Face recursive file tree (`151,150` PNGs). Regenerate via `scripts/audit/03_audit_fip_tables.py` and `scripts/audit/03b_audit_extras.py`.

## 1. Plot Linkage & Key Integrity

| Check | Measured Result | Share |
|---|---:|---:|
| Total Parquet rows (across 6 splits / 13 shards) | `4,058` | 100.00% |
| Unique `plot_uid` | `4,058` | **100.00% (0 duplicates, 0 nulls)** |
| `plot_uid` ↔ MIAPPE `observation_unit.tsv` (`obsUnitId`) | `4,058 / 4,058` | **100.00%** |
| Plots with `inner_plot_images` refs (and `images` refs) | `4,058 / 4,058` | **100.00%** |
| Unique `inner_plot_images` matched to HF PNG tree (URL stripped) | `151,150 / 151,150` | **100.00% (0 missing, 0 orphans)** |
| Plots with `sowing_date` & `harvest_date` | `4,058 / 4,058` | **100.00%** |
| Plots with `latitude` & `longitude` *(swapped EPSG:3395!)* | `4,058 / 4,058` | **100.00%** |
| Plots with `genotype_id` | `4,058 / 4,058` | **100.00%** |
| Plots with `yield_value` & `yield_adjusted_value` | `3,873 / 4,058` | **95.44%** (`185` null) |
| Plots with `height_final_value` | `4,058 / 4,058` | **100.00%** |
| Plots with `heading_value` | `2,805 / 4,058` | **69.12%** (`1,253` null) |
| Plots with `protein_value` | `3,076 / 4,058` | **75.80%** (`982` null) |
| Plots with `canopy_cover_values` (≥1 obs) | `4,058 / 4,058` | **100.00%** (`138,699` obs) |
| Plots with `height_values` (≥1 obs) | `4,058 / 4,058` | **100.00%** (`143,301` obs) |
| Plots with `spike_count_values` (≥1 obs) | `4,033 / 4,058` | **99.38%** (`66,829` obs) |
| Plots with `senescence_values` (≥1 obs) | `2,215 / 4,058` | **54.58%** (`22,688` obs) |

## 2. Per-Yearsite Coverage & Missingness Matrix

| Harvest Year | Yearsite | Plots | Checks (`=1`) | Canopy | Height | Spike | Senesc. | Heading | H. Final | Yield (`raw`/`adj`) | Protein | Distinct Weather Vecs |
|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 2016 | `FPWW012` | 710 | 42 | 710 | 710 | 710 | 703 | 710 | 710 | 710 (100.0%) | 685 (96.5%) | 1 |
| 2017 | `FPWW018` | 756 | 54 | 756 | 756 | 756 | 756 | 377 (49.9%) | 756 | 754 (99.7%) | **0 (0.0%)** | 1 |
| 2018 | `FPWW022` | 756 | 54 | 756 | 756 | 755 | 756 | 369 (48.8%) | 756 | 756 (100.0%) | 674 (89.2%) | 1 |
| 2019 | `FPWW024` *(1×5 m)* | 144 | 12 | 144 | 144 | 124 (86.1%) | **0 (0.0%)** | 71 (49.3%) | 144 | 140 (97.2%) | **36 (25.0%)** | 1 |
| 2019 | `FPWW028` *(1×1.5 m)* | 108 | 8 | 108 | 108 | 104 (96.3%) | **0 (0.0%)** | 106 (98.1%) | 108 | 108 (100.0%) | 108 (100.0%) | 1 |
| 2021 | `FPWW032` | 792 | 77 | 792 | 792 | 792 | **0 (0.0%)** | 453 (57.2%) | 792 | **661 (83.5%)** | 781 (98.6%) | 1 |
| 2022 | `FPWW033` | 792 | 58 | 792 | 792 | 792 | **0 (0.0%)** | 719 (90.8%) | 792 | 744 (93.9%) | 792 (100.0%) | 1 |
| **Total** | **7 yearsites** | **4,058** | **305** | **4,058** | **4,058** | **4,033** | **2,215** | **2,805** | **4,058** | **3,873** | **3,076** | **6 total** |

**Key structural missingness:**
- **`senescence`** is **absent for all 1,836 plots in 2019, 2021, and 2022** — cannot be used in cross-season models covering 2019–2022.
- **`protein`** is **100% missing in 2017** and **75% missing in `FPWW024` (2019)**.
- **`yield` / `yield_adjusted`** has **131 missing plots in 2021 (`16.5%`)** and **48 missing plots in 2022 (`6.1%`)** (including 12 check plots in 2021 and 4 check plots in 2022).
- **`humidity_air_10cm`** weather series covers only **1,517 / 2,191 days** (674 days missing across `2015-09-01`..`2022-08-31`); the other 6 weather variables cover all `2,191` days.

## 3. Data Integrity & Date-Alignment Bugs Found

### A. `inner_plot_images` vs. `image_dates` Length Mismatch
- **`1,773 / 4,058` plots (`43.69%`)** have `len(inner_plot_images) != len(image_dates)`.
- Naive `zip(inner_plot_images, image_dates)` produces **21,966 wrong image dates** (observed shifts of 12–15 days, causing silent **post-cutoff leakage**).
- By contrast, **`len(inner_plot_images) == len(alignment_dates)` on 4,058 / 4,058 plots (0 mismatches)**, and **`alignment_dates` matches the filename timestamp (`_YYYYMMDD_HHMMSS.png`) with 0 errors across all 153,022 references**.

### B. Duplicate `inner_plot_images` References
- Total list references: `153,022` | Unique PNG paths: `151,150` | **Extra duplicate refs: `1,872`** across `1,843` unique paths (**100% same-plot duplicates; 0 cross-plot duplicates**).
- Breakdown by yearsite: `FPWW022` (`161`), `FPWW024` (`34`), `FPWW028` (`49`), `FPWW032` (`1,229`), `FPWW033` (`399`). Deduplicate on `(plot_uid, normalized_image_path)` during Step 3 ETL.

### C. Post-Harvest Observations
- `spike_count`: **39 observations** have `dbh = -1` day (after `harvest_date`).
- `images` / `image_dates`: minimum `dbh = -1` day (occurred in 2017, max image date `2017-07-19` vs harvest `2017-07-18`).
- `canopy_cover`, `height`, `senescence`: **0 post-harvest observations**.

## 4. Image Count & Candidate Pre-Harvest Cutoff Coverage

| Year | Sowing Date | Harvest Date | Cycle (d) | Aligned Imgs/Plot (min / med / max) | Image Window |
|---:|---|---|---:|---|---|
| 2016 | `2015-10-13` | `2016-07-27` | 288 | `26 / 36 / 39` | `2015-11-09` .. `2016-07-21` |
| 2017 | `2016-11-01` | `2017-07-18` | 259 | `9 / 19 / 29` | `2016-11-30` .. `2017-07-19` |
| 2018 | `2017-10-17` | `2018-07-13` | 269 | `12 / 27 / 31` | `2017-12-13` .. `2018-07-02` |
| 2019 | `2018-10-17` | `2019-07-23` | 279 | `20 / 26 / 34` | `2018-10-31` .. `2019-07-18` |
| 2021 | `2020-10-21` | `2021-07-29` | 281 | `56 / 61 / 63` | `2020-11-13` .. `2021-07-26` |
| 2022 | `2021-10-25` | `2022-07-19` | 267 | `36 / 47 / 51` | `2021-11-19` .. `2022-07-18` |

*(Heading occurs at **`39–62` days before harvest**; median **`51` DBH**, IQR `48–55` DBH.)*

### Original Image Coverage at Candidate Cutoffs (Days Before Harvest)

| Cutoff (DBH ≥) | Plots w/ ≥1 Image | Cumulative Original Image Refs | Approximate Phenology |
|---:|---:|---:|---|
| 90 d | `4,058 / 4,058` (100%) | `78,087` | Stem elongation (no heads) |
| 75 d | `4,058 / 4,058` (100%) | `88,980` | Late stem elongation / boot |
| **60 d** | `4,058 / 4,058` (100%) | `101,827` | **Just before heading** (strict early forecast) |
| **45 d** | `4,058 / 4,058` (100%) | `118,050` | **Post-heading / flowering** (heads emerging) |
| **30 d** | `4,058 / 4,058` (100%) | `130,983` | **Grain fill** (heads clear; senescence starts ~30 DBH) |
| **14 d** | `4,058 / 4,058` (100%) | `148,857` | **Pre-harvest maturity** |
| 0 d | `4,058 / 4,058` (100%) | `160,718` | Harvest day (excludes `54` post-harvest images) |

> [!WARNING]
> **Do not define cutoffs using `harvest_date` at real-time inference** (harvest date is only known retrospectively). For strict leak-free deployment, express candidate cutoffs as **calendar date** (e.g., May 15 / June 1 / June 15) or **days after sowing (DAS)** / **thermal time (GDD since sowing)**; report DBH only for retrospective analysis.

## 5. Check Plots, Repeated Genotypes & Split Leakage Risks

- **Check plots (`spatial_check = 1`)**: **`305` plots** across **`7` unique check genotypes**, repeated across 1–4 years:
  - `train`: `285` check plots (`2,645` non-check)
  - `test_environment` (2019): `20` check plots (`170` non-check)
  - `validation`, `test_plot`, `test_genotype`, `test_genotype_environment`: `0` check plots
  - **Subtle risk**: The same 7 check genotypes also appear with `spatial_check = 0` in some years/plots (e.g. `c0d1d3d...`: `90` total rows, `84` flagged `spatial_check=1`, `6` unflagged). Filter by **`genotype_id`**, not just `spatial_check == 1`, when preventing check-genotype leakage!
- **Repeated genotypes**: `904` unique `genotype_id`s:
  - **`867` (`95.9%`)** appear in multiple plots
  - **`391` (`43.3%`)** appear in multiple harvest years
  - **`293` (`32.4%`)** appear in multiple official HF splits
- **Official HF split genotype overlap with `train` (`849` genotypes)**:
  - `test_plot`: **`100.00%`** (`164/164`) — *within-season/seen-genotype only*
  - `test_environment` (2019): **`89.58%`** (`43/48`) — *unseen year, mostly seen genotypes*
  - `validation`: **`88.52%`** (`162/183`) — *seen genotypes/years*
  - `test_genotype`: **`0.00%`** (`0/30`) — *unseen genotypes, seen years*
  - `test_genotype_environment` (2019): **`0.00%`** (`0/30`) — *strictest: unseen genotype AND unseen year*
- **Note**: `test_environment` + `test_genotype_environment` are **100% harvest year 2019** (`252` plots total), which uniquely includes the `1×5 m` combine-harvested `FPWW024` trial — making **`yield_adjusted_value`** mandatory to avoid plot-size bias.
