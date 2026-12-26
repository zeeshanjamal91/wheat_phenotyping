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

## 4. Sowing/Harvest Date Comparison & Aligned Image Cutoff Coverage

All counts below use **deduplicated `inner_plot_images` paired with `alignment_dates`** (verified 0 errors against filename regex across all `153,022` refs; `151,150` unique PNGs). Regenerate via `scripts/audit/03c_recompute_cutoffs.py` → `manifests/audit_results_cutoffs.json`.

### Paper Table 1 vs. Measured Parquet Dates

| Year | Measured Sowing (Parquet) | Paper Table 1 Sowing | Sowing Diff (Paper − Parquet) | Measured Harvest (Parquet) | Paper Table 1 Harvest | Harvest Diff (Paper − Parquet) | Earliest Aligned Image | Latest Aligned Image |
|---:|---|---|---:|---|---|---:|---|---|
| 2016 | `2015-10-13` | `2015-10-13` | `0 d` | `2016-07-27` | `2016-07-27` | `0 d` | `2015-11-09` | `2016-07-21` |
| 2017 | `2016-11-01` | `2016-11-01` | `0 d` | **`2017-07-18`** | **`2017-07-19`** | **`+1 d`** | `2016-11-30` | `2017-07-19` |
| 2018 | **`2017-10-17`** | **`2017-11-02`** | **`+16 d`** | **`2018-07-13`** | **`2018-07-14`** | **`+1 d`** | `2017-12-13` | `2018-07-02` |
| 2019 | `2018-10-17` | `2018-10-17` | `0 d` | `2019-07-23` | `2019-07-23` | `0 d` | `2018-10-31` | `2019-07-18` |
| 2021 | `2020-10-21` | `2020-10-21` | `0 d` | `2021-07-29` | `2021-07-29` | `0 d` | `2020-11-13` | `2021-07-26` |
| 2022 | **`2021-10-25`** | **`2021-11-25`** | **`+31 d`** | `2022-07-19` | `2022-07-19` | `0 d` | **`2021-11-19`** | `2022-07-18` |

> [!WARNING]
> **2022 sowing mismatch proof**: The earliest aligned 2022 image (`2021-11-19`) is **6 days before** Paper Table 1's sowing date (`2021-11-25`), strongly indicating a month typo (`Nov` vs `Oct`) in Table 1. **2018 sowing** differs by **16 days** (`2017-10-17` Parquet vs `2017-11-02` Table 1) — verify against original field logs if ever available (`UNVERIFIED` which is canonical). **2017 harvest** (`2017-07-19` paper vs `2017-07-18` Parquet) matches the latest image date `2017-07-19`, explaining the apparent `dbh = -1` flag.

### Approved Fixed Calendar Cutoffs (`inner_plot_images` + `alignment_dates`, Deduplicated)

| Year | Total Plots | Dedup Aligned Total | ≤ **20 May** (plots / imgs) | ≤ **1 June** (plots / imgs) | ≤ **15 June** (plots / imgs) |
|---:|---:|---:|---:|---:|---:|
| 2016 | 710 | 25,566 | `710/710` (`100%`) / `19,522` | `710/710` (`100%`) / `20,898` | `710/710` (`100%`) / `22,252` |
| 2017 | 756 | 14,534 | `756/756` (`100%`) / `9,703` | `756/756` (`100%`) / `11,595` | `756/756` (`100%`) / `12,340` |
| 2018 | 756 | 21,105 | `756/756` (`100%`) / `11,641` | `756/756` (`100%`) / `14,626` | `756/756` (`100%`) / `17,195` |
| 2019 | 252 | 6,362 | `252/252` (`100%`) / `5,398` | `252/252` (`100%`) / `5,526` | `252/252` (`100%`) / `5,771` |
| 2021 | 792 | 47,056 | `792/792` (`100%`) / `26,664` | `792/792` (`100%`) / `29,832` | `792/792` (`100%`) / `34,535` |
| 2022 | 792 | 36,527 | `792/792` (`100%`) / `24,248` | `792/792` (`100%`) / `26,239` | `792/792` (`100%`) / `29,057` |
| **Total** | **4,058** | **151,150** | **`4,058/4,058` (`100%`) / `97,176`** | **`4,058/4,058` (`100%`) / `108,716`** | **`4,058/4,058` (`100%`) / `121,150`** |

*(Un-deduplicated raw aligned ref totals: `05-20` = `97,630`, `06-01` = `109,269`, `06-15` = `122,069`. Note **2018-06-06** contains **`736` aligned images across `736` plots** — excluded from FIP detector subsets due to GWHD `ETHZ_1` overlap.)*

### Retrospective DBH Reference (`inner_plot_images` + `alignment_dates`, Deduplicated)

| Cutoff (DBH ≥) | Plots w/ ≥1 Aligned Image | Dedup Aligned Images | Raw Aligned Refs |
|---:|---:|---:|---:|
| 90 d | `4,058 / 4,058` (100%) | `77,144` | `77,144` |
| 75 d | `4,058 / 4,058` (100%) | `86,831` | `87,283` |
| 60 d | `4,058 / 4,058` (100%) | `99,525` | `99,995` |
| 45 d | `4,058 / 4,058` (100%) | `114,676` | `115,229` |
| 30 d | `4,058 / 4,058` (100%) | `126,072` | `127,372` |
| 14 d | `4,058 / 4,058` (100%) | `141,643` | `143,137` |
| 0 d | `4,058 / 4,058` (100%) | `151,120` | `152,992` |

*(Heading occurs at `39–62` DBH, median `51` DBH, IQR `48–55` DBH. DBH is retrospective only; modeling uses fixed calendar cutoffs `20 May`, `1 June`, `15 June`.)*

## 5. Check Plots, Repeated Genotypes & Split Leakage Risks

- **Check plots (`spatial_check = 1`)**: **`305` plots** across **`7` unique check genotypes**, repeated across 1–4 years:
  - `train`: `285` check plots (`2,645` non-check)
  - `test_environment` (2019): `20` check plots (`170` non-check)
  - `validation`, `test_plot`, `test_genotype`, `test_genotype_environment`: `0` check plots
  - **Subtle risk**: The same 7 check genotypes occupy **`369` total plots** (i.e., **`64` extra unflagged plots** beyond the `305` rows where `spatial_check == 1`, e.g. `c0d1d3d...`: `90` total rows, `84` flagged, `6` unflagged). Approved policy: **exclude all 7 check genotypes by `genotype_id` from reported metrics.**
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
