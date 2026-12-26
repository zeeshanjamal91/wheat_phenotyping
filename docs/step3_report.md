# Step 3 Report: PostgreSQL/PostGIS Schema & Loaders

Report date: **2026-12-26**. Covers schema application and idempotent FIP 1.0 loading for plots, images, traits, and daily weather via a single CLI command (`python -m src.pipeline`). **NASA POWER is deferred to Step 4.**

## 1. Architecture & Build Command

- **Schema**: [sql/001_schema.sql](../sql/001_schema.sql) (PostGIS, schemas `ops`, `curated`, `ml`; **no `soil` table**).
- **Loaders** (one Parquet shard at a time, column-projected, SHA-256 verified against the Step 1 manifest, no downloads):
  - [src/ingestion/load_plots.py](../src/ingestion/load_plots.py)
  - [src/ingestion/load_images.py](../src/ingestion/load_images.py)
  - [src/ingestion/load_traits.py](../src/ingestion/load_traits.py)
  - [src/ingestion/load_weather.py](../src/ingestion/load_weather.py) (Arrow batch SHA-256 verification; zero `to_pylist()` on hourly weather lists)
- **Single build command**: [src/pipeline.py](../src/pipeline.py)
  ```bash
  .venv/bin/python -m src.pipeline                  # builds DB configured in .env
  .venv/bin/python -m src.pipeline --dbname my_db   # overrides target DB name
  ```
  Applies `sql/001_schema.sql`, then runs `load_plots` → `load_images` → `load_traits` → `load_weather` in order, stopping immediately on the first failure. Every loader commits its `ops.ingestion_run` row (`status='running'`) **before** entering the data transaction, so rollbacks never erase failed run records.

---

## 2. Measured Row Counts vs. Expected

### Per Table (`wheat` working database)

| Table | Expected | Measured | Match | Notes |
|---|---:|---:|---|---|
| `ops.source` | 1 | **1** | Exact | `hf_fip1` (`CC-BY-4.0`) |
| `ops.ingestion_run` | 8 | **8** | Exact | 2 runs × 4 loaders (`succeeded`; all 2nd runs inserted `0`) |
| `ops.quarantine` | 0 | **0** | Exact | No invalid rows or checksum mismatches |
| `curated.site` | 1 | **1** | Exact | `eschikon` (WGS84 centroid from inverse-projected EPSG:3395) |
| `curated.plot` | 4,058 | **4,058** | Exact | `6` seasons, `7` yearsites, `305` `spatial_check`, **`369` `is_check_genotype`** |
| `curated.image` | 151,150 | **151,150** | Exact | **`218`** with verified `local_path` + `checksum_sha256` (`18` sample + `200` subset) |
| `curated.trait` | 389,202 | **389,202** | Exact | Long format; **`0` `*_blue` rows**; `max(obs_seq) = 4` |
| `curated.weather_daily` | 28,483 | **28,483** | Exact | `2,191` days (1 Sep–31 Aug across 6 seasons) × `13` variables |
| `ml.model_registry` | 0 | **0** | Exact | Reserved for Steps 5–8 |
| `ml.feature_snapshot` | 0 | **0** | Exact | Reserved for Step 7 |
| `ml.feature_target` | 0 | **0** | Exact | Reserved for Step 7 |
| `ml.prediction` | 0 | **0** | Exact | Reserved for Steps 5–8 |

### Per Trait (`curated.trait`)

| Trait | Expected | Measured | Unit Stored | `obs_seq > 1` Repeats | Time-Series Null Values / Dates |
|---|---:|---:|---|---:|---|
| `canopy_cover` | 138,699 | **138,699** | `fraction` | 1,793 | `0` / `0` |
| `height` | 143,301 | **143,301** | `m` | 1,418 | `0` / `0` |
| `spike_count` | 66,829 | **66,829** | `1` | 1,881 | `0` / `0` |
| `senescence` | 22,688 | **22,688** | `1` | 0 | `0` / `0` |
| `heading` | 2,805 | **2,805** | `deg C d` | 0 | n/a (scalar) |
| `height_final` | 4,058 | **4,058** | `m` | 0 | n/a (scalar) |
| `yield` | 3,873 | **3,873** | `t ha^{-1}` | 0 | n/a (scalar) |
| `yield_adjusted` | 3,873 | **3,873** | `t ha^{-1}` | 0 | n/a (scalar) |
| `protein` | 3,076 | **3,076** | `%` | 0 | n/a (scalar) |
| **Total** | **389,202** | **389,202** | — | **5,092** | **`0` / `0`** |

*(Repeated observations on the same `(plot_id, trait_name, observed_at, method_id)` are sorted ascending by `value` and numbered `obs_seq = 1, 2, ...` deterministically.)*

### Weather Summary (`curated.weather_daily`, station `eschikon_local_station`)

All `28,406` plot-variable hourly series (`4,058 plots × 7 sensors`) passed canonical Arrow SHA-256 identity checks within each harvest year, and all overlapping hourly timestamps across harvest years agreed with **zero conflicts**.

| Variable | Unit | Agg | Days | Complete (`n_obs=24`) | Incomplete (`n_obs<24`) | Empty (`value=NULL`) | Min | Max |
|---|---|---|---:|---:|---:|---:|---:|---:|
| `air_temp_10cm_mean` | `degC` | `mean` | 2,191 | 2,191 | 0 | 0 | -10.187 | 26.751 |
| `air_temp_10cm_min` | `degC` | `min` | 2,191 | 2,191 | 0 | 0 | -14.602 | 19.594 |
| `air_temp_10cm_max` | `degC` | `max` | 2,191 | 2,191 | 0 | 0 | -7.898 | 35.688 |
| `air_temp_200cm_mean` | `degC` | `mean` | 2,191 | 2,191 | 0 | 0 | -10.083 | 27.113 |
| `air_temp_200cm_min` | `degC` | `min` | 2,191 | 2,191 | 0 | 0 | -13.797 | 21.406 |
| `air_temp_200cm_max` | `degC` | `max` | 2,191 | 2,191 | 0 | 0 | -8.602 | 34.906 |
| `soil_temp_5cm_mean` | `degC` | `mean` | 2,191 | 2,191 | 0 | 0 | -1.571 | 28.282 |
| `soil_temp_5cm_min` | `degC` | `min` | 2,191 | 2,191 | 0 | 0 | -2.699 | 24.594 |
| `soil_temp_5cm_max` | `degC` | `max` | 2,191 | 2,191 | 0 | 0 | -0.900 | 34.188 |
| `air_rh_10cm_mean` | `%` | `mean` | 2,191 | 1,503 | **688** (`14` partial + `674` empty) | **674** | 49.712 | 100.000 |
| `air_rh_200cm_mean` | `%` | `mean` | 2,191 | 2,191 | 0 | 0 | 47.415 | 100.000 |
| `precipitation_sum` | `mm/day` | `sum` | 2,191 | 2,191 | 0 | 0 | 0.000 | 68.402 |
| `solar_irradiance_mj_m2_day` | `MJ/m^2/day` | `mean × 0.0864` | 2,191 | 2,191 | 0 | 0 | 0.617 | 32.374 |

*(Every day in 1 Sep–31 Aug of each harvest season has an explicit row; empty days store `value = NULL` and `is_complete = FALSE`, never `0`.)*

---

## 3. Duplicates Collapsed, Null List Elements & Rejects

- **Same-plot duplicate image URLs collapsed**: **`1,872`** (`153,022` raw `inner_plot_images` refs → `151,150` unique rows in `curated.image`; `0` cross-plot duplicates).
- **Null list elements in time-series traits**: **`0` null values** and **`0` null dates** across `canopy_cover`, `height`, `spike_count`, and `senescence`.
- **Rejected / quarantined rows (`ops.quarantine`)**: **`0` rows** across all 8 runs (`0` plot rejects, `0` image timestamp/checksum mismatches, `0` invalid trait values, `0` weather conflicts).
- **Image upsert behavior on run 2**: `inserted = 0`, `updated = 0` (`ON CONFLICT (object_uri) DO UPDATE` triggers only when a newly verified local file exists and differs from stored `local_path`/`checksum_sha256`).

---

## 4. Run Times & Database Size

### `ops.ingestion_run` (`wheat` working database)

| Run ID | Job | Status | Rows Read | Rows Inserted | Rows Rejected | DB Time (s) | Wall Time (s) |
|---:|---|---|---:|---:|---:|---:|---:|
| 1 | `load_plots` | `succeeded` | 4,058 | 4,058 | 0 | 0.64 | — |
| 2 | `load_plots` | `succeeded` | 4,058 | 0 | 0 | 0.34 | — |
| 3 | `load_images` | `succeeded` | 153,022 | 151,150 | 0 | 20.15 | 25.66 |
| 4 | `load_images` | `succeeded` | 153,022 | 0 | 0 | 10.55 | 14.97 |
| 5 | `load_traits` | `succeeded` | 389,202 | 389,202 | 0 | 12.72 | 17.34 |
| 6 | `load_traits` | `succeeded` | 389,202 | 0 | 0 | 5.33 | 10.23 |
| 7 | `load_weather` | `succeeded` | 28,483 | 28,483 | 0 | 28.45 | 33.06 |
| 8 | `load_weather` | `succeeded` | 28,483 | 0 | 0 | 28.06 | 33.62 |

*(Wall time includes `verify_shards()` SHA-256 verification of all 13 Parquet shards; `load_weather` DB time includes full Arrow-batch hash verification across 28,406 hourly series.)*

### PostgreSQL Storage Size

| Object | Size |
|---|---:|
| `curated.trait` | 89 MB |
| `curated.image` | 79 MB |
| `curated.weather_daily` | 6,256 kB |
| `curated.plot` | 1,256 kB |
| `ops.source` | 32 kB |
| `ops.ingestion_run` | 32 kB |
| `curated.site` | 32 kB |
| `ops.quarantine`, `ml.*` (5 tables) | 16 kB each |
| **Total database (`wheat`)** | **194 MB** (`203,918,483` bytes) |

*(Temporary integration test databases were dropped cleanly; only `wheat` exists.)*

---

## 5. Test Results (`pytest`)

### Default offline test suite (excludes `integration` marker via [pytest.ini](../pytest.ini))
Command:
```bash
.venv/bin/pytest -v
```
Output:
```text
============================= test session starts ==============================
platform linux -- Python 3.12.3, pytest-9.2.0, pluggy-1.7.0 -- /home/zeeshan-jamal/Documents/wheat_phenotyping/.venv/bin/python
cachedir: .pytest_cache
rootdir: /home/zeeshan-jamal/Documents/wheat_phenotyping
configfile: pytest.ini
testpaths: tests
plugins: anyio-4.16.0
collecting ... collected 38 items / 1 deselected / 37 selected

tests/test_load_images.py::test_parse_filename_timestamp_valid_and_invalid PASSED [  2%]
tests/test_load_images.py::test_sanitize_json_replaces_nan_and_inf PASSED [  5%]
tests/test_load_images.py::test_verify_local_file_matches_and_flags_mismatch PASSED [  8%]
tests/test_load_images.py::test_load_local_manifest_prefers_later_manifest PASSED [ 10%]
tests/test_load_images.py::test_transform_shard_rows_dedup_mismatch_and_local_hash PASSED [ 13%]
tests/test_load_plots.py::test_coordinates_are_converted PASSED          [ 16%]
tests/test_load_plots.py::test_check_genotype_flags_unflagged_plots_too PASSED [ 18%]
tests/test_load_plots.py::test_bad_rows_are_rejected_with_reasons PASSED [ 21%]
tests/test_load_traits.py::test_normalize_unit_forces_fraction_for_canopy_cover PASSED [ 24%]
tests/test_load_traits.py::test_time_series_obs_seq_sorted_and_null_counted PASSED [ 27%]
tests/test_load_traits.py::test_time_series_quarantines_invalid_values PASSED [ 29%]
tests/test_load_traits.py::test_negative_height_kept_and_negative_yield_quarantined PASSED [ 32%]
tests/test_load_traits.py::test_blue_trait_disallowed PASSED             [ 35%]
tests/test_load_weather.py::test_series_digest_canonicalizes_nan_null_and_neg_zero PASSED [ 37%]
tests/test_load_weather.py::test_daily_aggregation_complete_incomplete_empty_and_irradiance PASSED [ 40%]
tests/test_load_weather.py::test_cross_year_overlapping_timestamp_conflict_raises PASSED [ 43%]
tests/test_load_weather.py::test_within_year_plot_series_mismatch_raises PASSED [ 45%]
tests/test_step2_validation.py::test_plot_uid_uniqueness_valid PASSED    [ 48%]
tests/test_step2_validation.py::test_plot_uid_uniqueness_detects_duplicates_and_nulls PASSED [ 51%]
tests/test_step2_validation.py::test_parse_fip_filename_datetime_from_url_and_path PASSED [ 54%]
tests/test_step2_validation.py::test_parse_fip_filename_datetime_invalid PASSED [ 56%]
tests/test_step2_validation.py::test_find_duplicate_refs_same_and_cross_plot PASSED [ 59%]
tests/test_step2_validation.py::test_epsg3395_to_wgs84_eschikon_centroid PASSED [ 62%]
tests/test_step2_validation.py::test_validate_yield_values_mixed PASSED  [ 64%]
tests/test_step2_validation.py::test_validate_yield_values_clean PASSED  [ 67%]
tests/test_step2_validation.py::test_validate_bbox_bounds[bbox0-xywh-True] PASSED [ 70%]
tests/test_step2_validation.py::test_validate_bbox_bounds[bbox1-xywh-True] PASSED [ 72%]
tests/test_step2_validation.py::test_validate_bbox_bounds[bbox2-xywh-False] PASSED [ 75%]
tests/test_step2_validation.py::test_validate_bbox_bounds[bbox3-xywh-False] PASSED [ 78%]
tests/test_step2_validation.py::test_validate_bbox_bounds[bbox4-xywh-False] PASSED [ 81%]
tests/test_step2_validation.py::test_validate_bbox_bounds[bbox5-xyxy-True] PASSED [ 83%]
tests/test_step2_validation.py::test_validate_bbox_bounds[bbox6-xyxy-False] PASSED [ 86%]
tests/test_step2_validation.py::test_validate_bbox_bounds[bbox7-xyxy-False] PASSED [ 89%]
tests/test_step2_validation.py::test_validate_bbox_bounds[bbox8-xywh-False] PASSED [ 91%]
tests/test_step2_validation.py::test_disjoint_plot_uids_and_excluded_dates PASSED [ 94%]
tests/test_step2_validation.py::test_fip_subset_v1_manifest_invariants PASSED [ 97%]
tests/test_step2_validation.py::test_gwhd_subset_v1_manifest_invariants PASSED [100%]

======================= 37 passed, 1 deselected in 0.38s =======================
```

### Full-dataset integration test (temporary database, built twice, constraints checked, dropped)
Command:
```bash
.venv/bin/pytest -v -m integration
```
Output:
```text
============================= test session starts ==============================
platform linux -- Python 3.12.3, pytest-9.2.0, pluggy-1.7.0 -- /home/zeeshan-jamal/Documents/wheat_phenotyping/.venv/bin/python
cachedir: .pytest_cache
rootdir: /home/zeeshan-jamal/Documents/wheat_phenotyping
configfile: pytest.ini
testpaths: tests
plugins: anyio-4.16.0
collecting ... collected 38 items / 37 deselected / 1 selected

tests/test_pipeline_db.py::test_full_pipeline_idempotent_and_constraints PASSED [100%]

================= 1 passed, 37 deselected in 167.51s (0:02:47) =================
```

*(Skips automatically with a clear message if PostgreSQL is unreachable or `data/raw/fip/data/*.parquet` is missing.)*

---

## 6. `UNVERIFIED` Items

- **Time zone of `curated.image.captured_at`** (filename / `alignment_times` timestamps): **`UNVERIFIED`** (likely CET/CEST local Swiss time, stored as timezone-naive `TIMESTAMP`).
- **Time zone of FIP hourly weather timestamps**: **`UNVERIFIED`** (not documented in Parquet schema; affects day-boundary alignment when comparing against NASA POWER `LST` in Step 4).
- **Exact units for `temperature_air_10cm`, `temperature_soil_5cm`, and `humidity_air_10cm`**: not embedded in Parquet schema; inferred as `degC` / `%` from sensor names and measured ranges (`200 cm` temp, RH, precipitation, and irradiance were cross-checked against NASA POWER in Step 1).
- **`2017-07-19` `spike_count` observations (`39` rows)**: occur 1 day after Parquet `harvest_date` (`2017-07-18`), which disagrees by 1 day with Paper Table 1 (`2017-07-19`). Kept in `curated.trait`; original field logs not inspected (`UNVERIFIED`).
- **2018 & 2022 sowing date authority**: mismatch between Paper Table 1 and Parquet documented in [missingness_report.md](missingness_report.md) (`UNVERIFIED`).
