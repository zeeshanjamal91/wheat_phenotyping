# Data Dictionary (FIP 1.0, NASA POWER & Planned Mappings)

Derived from **actual measured Parquet schemas** (`pyarrow.parquet.read_schema`, verified identical across all 13 shards in `manifests/audit_results_fip.json`), MIAPPE TSVs, and the live NASA POWER API response. **Actual data characteristics take precedence over documentation claims.**

## 1. FIP 1.0 Core Identifiers, Spatial & Design Columns

| Actual Column | Arrow Type | Measured Unit / Format | Documented vs. Measured Meaning | SRS Logical Field |
|---|---|---|---|---|
| `plot_uid` | `string` | e.g. `FPWW0120001` | **Unique PK** (`4,058 / 4,058` distinct, 0 nulls, 0 dups). Matches MIAPPE `obsUnitId` 100%. | `plot.source_plot_uid` |
| `yearsite_uid` | `string` | `FPWW012`..`FPWW033` (7 values) | Experiment-year identifier. Note **2019 has 2 yearsites**: `FPWW024` (large plots) & `FPWW028` (small plots). | `plot.season` (w/ `harvest_year`) |
| `crop_type` | `string` | Winter wheat code | Crop type identifier. | `plot` metadata |
| `experiment_number` | `uint8` | `12, 18, 22, 24, 28, 32, 33` | Numeric suffix of `yearsite_uid`. | `plot` metadata |
| `plot_number` | `int16` | Integer | Plot number within experiment. | `plot` metadata |
| `range`, `row`, `lot` | `uint8` | Integers (`lot` 1..6; 2 lots/year) | Experimental field grid position and rotation lot. | `plot` metadata |
| `latitude` | `float64` | **Meters (`966418.36..966611.04`)** | **DOC BUG / SWAP**: Actually **EPSG:3395 (World Mercator) Easting X** — *not* latitude in degrees! | Transform → `site.longitude` (WGS84) |
| `longitude` | `float64` | **Meters (`5984347.34..5984552.80`)** | **DOC BUG / SWAP**: Actually **EPSG:3395 (World Mercator) Northing Y** — *not* longitude in degrees! | Transform → `site.latitude` (WGS84) |
| `spatial_check` | `int32` | `0` (3,753) or `1` (305) | Binary flag for check/control plots (7 unique genotypes across 2016–2022). | `plot` metadata / leakage flag |
| `sowing_date` | `date32` | ISO date (`2015-10-13`..`2021-10-25`) | 1 constant date per harvest year (6 distinct). 100% populated. **Differs from paper Table 1 in 2018 (`-16 d`) and 2022 (`-31 d`).** | `plot.sowing_date` |
| `harvest_date` | `date32` | ISO date (`2016-07-27`..`2022-07-19`) | 1 constant date per harvest year (6 distinct). 100% populated. **Differs from paper Table 1 in 2017 (`-1 d`) and 2018 (`-1 d`).** (Do NOT leak as feature.) | `plot` metadata |
| `harvest_year` | `uint16` | `2016, 2017, 2018, 2019, 2021, 2022` | 6 harvest years (**2015 & 2020 excluded**). | `plot.season` |
| `genotype_id` | `string` | 64-char SHA-256 hex | Anonymized genotype ID (`904` unique; `391` span multiple years). | `plot` metadata / group key |
| `marker_biallelic_codes` | `list<uint8>` | Biallelic marker array | Genetic markers (public subset only; ~300 GABI-WHEAT genotypes). Not audited in Step 1. | Out of MVP scope |
| `marker_metadata_strings` | `list<string>` | Marker IDs/names | Companion metadata for `marker_biallelic_codes`. | Out of MVP scope |

## 2. FIP 1.0 Image & Alignment Columns

| Actual Column | Arrow Type | Count / Format | Critical Measured Findings | SRS Logical Field |
|---|---|---|---|---|
| `images` | `list<string>` | `160,772` refs total (`23–63`/plot) | Points to original unaligned paths (not in HF repo; require 6.5 TB ETH archive). | N/A |
| `image_dates` | `list<date32>` | `160,772` entries | **Matches `images` ONLY — NOT `inner_plot_images`!** Naive `zip(inner_plot_images, image_dates)` corrupts dates on **1,773 / 4,058 plots (43.69%)**. | Use `alignment_dates` + filename regex! |
| `image_times` | `list<time32[s]>` | `160,772` entries | Matches `images` ONLY. | Use `alignment_times` + filename regex! |
| `inner_plot_images` | `list<string>` | `153,022` refs (`151,150` unique) | **Full HTTPS resolve URLs** (`https://huggingface.co/datasets/mikeboss/FIP1/resolve/main/data/inner_plot_image/...`). 100% match HF tree after stripping URL prefix; **1,843 duplicate URLs** (+1,872 same-plot extra refs, 0 cross-plot). | `image.object_uri` |
| `alignment_dates` | `list<date32>` | Per aligned image | Date array corresponding to `inner_plot_images` (verified exact match check in `audit_results_extras.json`). | `image.captured_at` (date) |
| `alignment_times` | `list<time32[s]>` | Per aligned image | Time array corresponding to `inner_plot_images`. | `image.captured_at` (time) |
| `alignment_initial_date` | `date32` | Single date | Reference alignment orthophoto date. | Provenance |
| `alignment_num_steps` | `list<uint8>` | Integer steps | Homography registration chain length. | Provenance |
| `alignment_plot_soil_polygons` | `list<list<list<float16>>>` | 2D polygon coords | Plot corner polygons across dates. | Provenance |
| `alignment_inner_plot_transform` | `list<list<float16>>` | Homography matrix | Transform to inner-plot cutout. | Provenance |
| `image_inner_plot_transforms` | `list<list<list<float16>>>` | Per-image homography | Transform matrices per image. | Provenance |

> [!CAUTION]
> **Always parse capture timestamp from the PNG filename** (`FPWWxxxxxxx_RGB1_YYYYMMDD_HHMMSS.png`) and cross-check against `alignment_dates` — **never** zip `inner_plot_images` with `image_dates`.

## 3. FIP 1.0 Longitudinal (Time-Series) Traits

Each trait `T` has: `{T}_values` (`list<float16>`), `{T}_dates` (`list<date32>`), `{T}_trait_id` (`uint8`), `{T}_trait_name` (`string`), `{T}_method_id` (`uint16`), `{T}_method_name` (`string`), `{T}_si_unit` (`string`), `{T}_responsible` (`string`).

| Trait Prefix | `trait_id` | `method_id` / Method Name | Parquet `si_unit` | **Measured Range** | Unit / Quality Warning | SRS Field |
|---|---:|---|---|---|---|---|
| `canopy_cover` | `38` | `323`: FIP image + Zenkel et al. CNN segmentation | **`%`** *(WRONG)* | `0.0001 .. 0.9702` (med `0.2546`) | **UNIT CONFLICT**: `si_unit` & MIAPPE say `%`, but measured values are **0–1 fraction** (matching paper table `(0...1)`). Model-derived reference, not manual masks! | `trait` (`canopy_cover`) |
| `height` | `5` | `302` (TLS, 2016–17) & `304` (remote sensing/drone, 2018–22) | `m` | `-0.0962 .. 1.8779` (med `0.498`) | Method switch between 2017 & 2018; minor negative values (`-0.096 m`) need cleaning. | `trait` (`height`) |
| `spike_count` | `15` | `380`: **Wheat head counts with YOLOv5** | `1` (count) | `0.0 .. 845.5` (med `189.75`) | **Model-derived (YOLOv5), NOT manual ground truth!** `39` obs occur **after harvest** (`dbh = -1 d`). `float16` causes half-integer rounding (`189.75`). | `trait` (`spike_count`, label source caveat) |
| `senescence` | `102` | `353`: Visual canopy greenness scoring | `1` (rating 0–10) | `0.0 .. 10.0` (med `5.0`) | **Missing in 2019, 2021, 2022** (`0` plots); late-season only (`2–30` DBH). | `trait` (`senescence`) |

## 4. FIP 1.0 Scalar / Target Traits

Each trait `T` has: `{T}_value` (`float16`), `{T}_date` (`date32`), `{T}_blue` (`float16`), `{T}_heritability` (`float16`), plus the 6 metadata columns above.

| Trait Prefix | `trait_id` | `method_id` / Method Name | Unit & Basis | Measured Value Range (med) | Non-Null `value` / `blue` | Critical Warning | SRS Field |
|---|---|---|---|---|---:|---|---|
| `heading` | `50` | `314`: BBCH visual rating | `deg C d` (GDD) | `1011.5 .. 1645.0` (`1346.0`) | `2,805` / `3,881` | **Thermal time (GDD)**, not calendar days. `heading_date` is `39–62` DBH. | `trait` (`heading`) |
| `height_final` | `119` | `376`: QMER P-splines | `m` | `0.1403 .. 1.3457` (`0.8506`) | `4,058` / `4,058` | Derived from full-season height curve — **post-cutoff leakage risk** if used in early-season models! | `trait` (`height_final`) |
| `yield` | `8` | `352`: Balance + **14% moisture correction** | **`t ha^{-1}`** | `0.0668 .. 18.6094` (`10.6562`) | `3,873` / `4,046` | **Unadjusted for plot size**: small `1×1.5 m` plots overestimate yield by ~1.51× vs `FPWW024` (`1×5.5 m`)! | Do NOT mix raw across 2019! |
| **`yield_adjusted`** | `8` | `381`: **Downscaled to larger plot size in WW024** | **`t ha^{-1}`** (14% moisture) | `0.0441 .. 12.3047` (`7.1719`) | `3,873` / `4,046` | **Recommended target.** `0.66116 × yield` on all 6 small-plot yearsites; `1.0 × yield` on `FPWW024`. Still inspect extreme low outlier (`0.0441 t/ha`). | **`feature_snapshot.target`** |
| `protein` | `9` | `7`: NIR grain protein | `%` | `1.4004 .. 19.2031` (`12.5469`) | `3,076` / `3,299` | Missing completely in 2017; `min=1.40%` is a clear outlier (p05 = `10.30%`). Post-harvest target only. | `trait` (`protein`) |

> [!IMPORTANT]
> **`*_blue` columns MUST NOT be used as target or features in predictive modeling without strict split awareness**: `yield_blue` is non-null on `4,046` plots (vs `3,873` observed `yield_value`) because SpATS genotype BLUEs pool across replicates and plots, leaking validation/test plot information into training.

## 5. FIP 1.0 Weather Columns (Hourly Site-Level)

Each variable `W` has `{W}_values` (`list<float16>`), `{W}_dates` (`list<date32>`), `{W}_times` (`list<time32[s]>`).
All 7 variables cover **`2015-09-01` to `2022-08-31`**, **hourly** (`8,760` rows/year; `8,784` in leap years; 24 distinct hour stamps). **Identical across all plots within a harvest year** (`6` distinct weather series total — NOT plot-level!).

| Actual Column Prefix | Daily Sample Days & Range | Likely Unit (Inferred / Cross-Checked) | Source (Per Paper) | NASA POWER Analog |
|---|---|---|---|---|
| `temperature_air_10cm` | `2,191` d; `-10.19 .. 26.75` (med `8.82`) | °C (10 cm above grass) | Local station | None (2 m only) |
| `temperature_air_200cm` | `2,191` d; `-10.08 .. 27.11` (med `9.73`) | **°C** (`r = 0.9588` vs `T2M`) | Local station | `T2M`, `T2M_MAX`, `T2M_MIN` |
| `temperature_soil_5cm` | `2,191` d; `-1.57 .. 28.28` (med `11.46`) | °C (5 cm depth) | Local station | None |
| `humidity_air_10cm` | **`1,517` d** *(674 d missing!)*; `49.71 .. 100.0` (med `85.22`) | % (10 cm above grass) | Local station | None |
| `humidity_air_200cm` | `2,191` d; `47.42 .. 100.0` (med `85.19`) | **%** (`r = 0.8388` vs `RH2M`) | Local station | `RH2M` |
| `precipitation_200cm` | `2,191` d; `0.00 .. 68.40` (mean `2.92`) | **mm** (`r = 0.7464` vs `PRECTOTCORR`) | Agrometeo Strickhof (<800 m) | `PRECTOTCORR` (`mm/day`) |
| `irradiance_solar_200cm` | `2,191` d; `7.14 .. 374.70` (med `129.74`) | **W/m²** (`×0.0864` → MJ/m²/d, `r = 0.9480`, mean `23.33` vs NASA `22.49`) | Local station | `ALLSKY_SFC_SW_DWN` (`MJ/m^2/day`) |

*(Note: Paper notes missing local-station gaps were filled from Strickhof <800 m and MeteoSwiss Zurich Airport 9.5 km. Exact units are **not** stored inside the Parquet weather column names or schema metadata.)*

## 6. NASA POWER Daily API (`v2.10.6`, `community=AG`)

| Parameter | Unit (from JSON `parameters`) | Time Standard | Fill Value | Missing in Test Window (92 d) | SRS Field |
|---|---|---|---|---:|---|
| `T2M`, `T2M_MAX`, `T2M_MIN` | `C` | `LST` | `-999.0` | `0` | `weather_daily` |
| `RH2M` | `%` | `LST` | `-999.0` | `0` | `weather_daily` |
| `PRECTOTCORR` | `mm/day` | `LST` | `-999.0` | `0` | `weather_daily` |
| `ALLSKY_SFC_SW_DWN` | `MJ/m^2/day` | `LST` | `-999.0` | `0` | `weather_daily` |

Returned geometry for requested `(47.45064 N, 8.68235 E)`: `Point [8.682, 47.451, 566.56]` (grid resolution ~0.5°×0.625° MERRA2 / 1° SYN1DEG).

## 7. GWHD 2021 Schema (Verified via Kaggle Run, `2026-12-25`)

Full validation details in [gwhd_validation_report.md](gwhd_validation_report.md) and `manifests/gwhd_validation_report.json`. Original CSVs preserved verbatim under `data/subsets/gwhd_v1/original_annotations/` (gitignored).

### Annotation CSVs (`competition_train.csv`, `competition_val.csv`, `competition_test.csv`)
Delimiter: **`,` (comma)**. Total: **`6,515` rows**, **`275,468` boxes**, **`125` `no_box` rows**, **`47` domains** (`6,515` PNG images in zip; `3` orphan images not in any CSV).

| Column | Type / Format | Meaning & Measured Caveats |
|---|---|---|
| `image_name` | `string` (SHA-256 hex `.png`) | Image filename (`1024×1024 RGB`). **`3` duplicate IDs across domains** with different box counts: `Arvalis_10`/`Arvalis_12` (`2` in `train`) and `CIMMYT_1`/`CIMMYT_3` (`1` in `test`). |
| `BoxesString` | `string` (`x1 y1 x2 y2;...` or `no_box`) | **`xyxy` pixel coordinates**, semicolon-separated. **`19` invalid boxes** (all in `competition_test.csv` / `CIMMYT_3`, `x2 = 1025..1070` exceeding image width). `0` invalid boxes in `train` and `val`. |
| `domain` | `string` | Source session/site domain (`47` unique). **`ETHZ_1`** = **`747` images / `49,603` boxes** (`competition_train`) — **excluded from training** for FIP transfer evaluation. |

### Domain Metadata CSV (`metadata_dataset.csv`)
Delimiter: **`;` (semicolon)** — *not comma* (`location` values contain commas such as `Maricopa,AZ`). `47` rows.

| Column | Measured Caveats |
|---|---|
| `name` | Case mismatch vs annotation CSVs: **`Ethz_1`** here vs **`ETHZ_1`** in `competition_train.csv`. |
| `country` | e.g. `Switzerland`, `US`, `France`. |
| `location` | **Upstream typo**: `Ethz_1` lists **`Usask`** despite `country = Switzerland`; `Terraref_2` has a leading space (`" Maricopa,AZ"`). Do not trust for coordinates. |
| `development_stage` | e.g. `Filling`, `Ripening`, `Post-flowering`. |

## 8. Yield Column Recommendation

**Use `yield_adjusted_value` (`t ha^{-1}`, 14% moisture basis, `method_id=381`)** as the single target column:
- `yield_value` and `yield_adjusted_value` have **identical non-null coverage (`3,873 / 4,058 = 95.44%`)**.
- On all 6 small-plot yearsites (`1×1.5 m`), `yield_adjusted_value = 0.66116 × yield_value` (min `0.66065`, max `0.66164` due to `float16` quantization), removing the severe **~1.51× plot-size edge-effect bias** against `FPWW024` (`1×5.5 m` combine-harvested, ratio `1.0`).
- Crucial for **2019** (`test_environment` & `test_genotype_environment`), where `FPWW024` raw median is `8.84 t/ha` vs `FPWW028` raw median `13.00 t/ha` (`8.594 t/ha` after adjustment!).
- Do **not** use `yield_blue` as target or feature (cross-plot pooling leaks holdout info). Flag/investigate the extreme low tail (`min = 0.0441 t/ha` adjusted; `0.0668 t/ha` raw) during Step 2/7 validation.
