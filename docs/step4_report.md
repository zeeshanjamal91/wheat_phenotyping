# Step 4 Report: NASA POWER Daily Weather Ingestion & Comparison

Report date: **2026-12-27**. Covers Step 4 of [SRS.md](SRS.md) (NASA POWER daily weather for `eschikon`; **SoilGrids dropped**).

## 1. Implementation Summary

- **Loader**: [src/ingestion/load_nasa_power.py](../src/ingestion/load_nasa_power.py)
  - Site: `eschikon` (`47.45064 N, 8.68235 E` from `curated.site`, grid `nasa_power_47.451_8.682`).
  - Parameters: `T2M`, `T2M_MAX`, `T2M_MIN`, `RH2M`, `PRECTOTCORR`, `ALLSKY_SFC_SW_DWN` (`community=AG`, `time-standard=LST`), mapped to `curated.weather_daily` under `source_id = 'nasa_power'` (never overwriting `hf_fip1`).
  - Windows: `1 Sep (season - 1)` to `31 Aug (season)` for all 6 harvest seasons (`2016, 2017, 2018, 2019, 2021, 2022` — `2,191` days total).
  - Caching & validation: raw JSONs cached at `data/raw/nasa_power/eschikon_{start}_{end}.json` and indexed in [manifests/nasa_power_downloads.jsonl](../manifests/nasa_power_downloads.jsonl) (`6` files, `222,052` bytes total). Before reusing any cached file, the loader verifies coordinates, parameters, `time_standard = 'LST'`, date range, and exact SHA-256 against the manifest (raising an error on mismatch rather than silently re-downloading).
  - Fill values: `-999` / `header.fill_value` / non-finite values are converted to `NULL` (`n_obs = 0`, `is_complete = FALSE`).
- **Pipeline CLI**: [src/pipeline.py](../src/pipeline.py) now runs `load_nasa_power` as step `[6/6]` after `load_weather`, with `--skip-nasa-power` to skip it.
- **Tests**:
  - Offline unit tests ([tests/test_load_nasa_power.py](../tests/test_load_nasa_power.py)): retries with backoff (`httpx.MockTransport`), cache hits, SHA-256/metadata mismatch errors, `-999` → `NULL` fill values.
  - Integration test ([tests/test_pipeline_db.py](../tests/test_pipeline_db.py)): skips NASA checks automatically if the local cache is missing (never calls the network); when cached, verifies full pipeline idempotency across all 5 loaders (`41,629` total `curated.weather_daily` rows).

---

## 2. Row Counts, Missing Days, Run Times & DB Size

| Metric | `hf_fip1` (FIP) | `nasa_power` (NASA POWER) | Total |
|---|---:|---:|---:|
| `curated.weather_daily` rows | 28,483 (`13` vars × `2,191` d) | **13,146** (`6` vars × `2,191` d) | **41,629** |
| Missing / `NULL` values (`-999` or empty day) | 674 (`air_rh_10cm_mean` only) | **0** | 674 |
| Incomplete days (`is_complete = FALSE`) | 688 (`air_rh_10cm_mean` only) | **0** | 688 |

| Run ID | Job | Status | Cache Hits / Misses | Rows Read | Rows Inserted | DB Time (s) | Wall Time (s) |
|---:|---|---|---|---:|---:|---:|---:|
| 9 | `load_nasa_power` (run 1) | `succeeded` | `0` hits / `6` misses | 13,146 | **13,146** | 6.78 | 6.87 |
| 10 | `load_nasa_power` (run 2) | `succeeded` | `6` hits / `0` misses | 13,146 | **0** | 0.24 | 0.28 |

- **Database size (`wheat`)**: **`197 MB`** (`207,088,787` bytes; up from `194 MB` in Step 3).

---

## 3. Daily Comparison: NASA POWER vs. FIP (`2015-09-01` – `2022-08-31`)

Comparison uses **only days where both sources are present and complete** (`is_complete = TRUE AND value IS NOT NULL` for both `hf_fip1` and `nasa_power`; `n = 2,191` days across all 6 comparable variables). **Bias is defined as `NASA - FIP`.**

### Overall & Per-Season Metrics (Lag 0)

| Variable (Unit) | Season | `n` | Pearson `r` | Bias (`NASA - FIP`) | MAE |
|---|---|---:|---:|---:|---:|
| **`air_temp_200cm_mean`** (`degC`) | 2016 | 366 | 0.9849 | -0.4474 | 0.9949 |
| | 2017 | 365 | 0.9870 | -0.4776 | 1.1023 |
| | 2018 | 365 | 0.9923 | -0.4725 | 0.8789 |
| | 2019 | 365 | 0.9908 | -0.2531 | 0.8798 |
| | 2021 | 365 | 0.9892 | -0.5486 | 1.0071 |
| | 2022 | 365 | 0.9892 | -0.6981 | 1.0992 |
| | **All** | **2,191** | **0.9888** | **-0.4829** | **0.9937** |
| **`air_temp_200cm_max`** (`degC`) | 2016 | 366 | 0.9714 | -0.5641 | 1.5716 |
| | 2017 | 365 | 0.9802 | -0.6407 | 1.8098 |
| | 2018 | 365 | 0.9864 | -0.8021 | 1.5129 |
| | 2019 | 365 | 0.9788 | -0.4867 | 1.5622 |
| | 2021 | 365 | 0.9812 | -0.7261 | 1.4415 |
| | 2022 | 365 | 0.9871 | -0.9228 | 1.4169 |
| | **All** | **2,191** | **0.9810** | **-0.6904** | **1.5525** |
| **`air_temp_200cm_min`** (`degC`) | 2016 | 366 | 0.9603 | -0.4811 | 1.4318 |
| | 2017 | 365 | 0.9728 | -0.4207 | 1.4276 |
| | 2018 | 365 | 0.9770 | -0.3146 | 1.3275 |
| | 2019 | 365 | 0.9748 | -0.2148 | 1.3674 |
| | 2021 | 365 | 0.9707 | -0.6244 | 1.5385 |
| | 2022 | 365 | 0.9694 | -0.5332 | 1.4999 |
| | **All** | **2,191** | **0.9710** | **-0.4315** | **1.4321** |
| **`air_rh_200cm_mean`** (`%`) | 2016 | 366 | 0.6383 | -1.0652 | 5.5705 |
| | 2017 | 365 | 0.6547 | -1.4065 | 6.2284 |
| | 2018 | 365 | 0.8000 | +1.1820 | 6.0977 |
| | 2019 | 365 | 0.7513 | -1.4812 | 6.1127 |
| | 2021 | 365 | 0.7510 | -1.8358 | 6.2042 |
| | 2022 | 365 | 0.8109 | +0.2734 | 6.3717 |
| | **All** | **2,191** | **0.7400** | **-0.7224** | **6.0973** |
| **`precipitation_sum`** (`mm/day`) | 2016 | 366 | 0.8775 | +0.1044 | 2.1658 |
| | 2017 | 365 | 0.6703 | +1.4622 | 2.3812 |
| | 2018 | 365 | 0.7625 | +1.0898 | 1.9772 |
| | 2019 | 365 | 0.8034 | +0.5638 | 2.0634 |
| | 2021 | 365 | 0.7455 | +0.7826 | 2.4650 |
| | 2022 | 365 | 0.7756 | +0.7897 | 1.7407 |
| | **All** | **2,191** | **0.7781** | **+0.7984** | **2.1322** |
| **`solar_irradiance_mj_m2_day`** (`MJ/m^2/day`) | 2016 | 366 | 0.9791 | -0.5878 | 1.3376 |
| | 2017 | 365 | 0.9850 | -0.4618 | 1.2737 |
| | 2018 | 365 | 0.9877 | -0.3642 | 1.3320 |
| | 2019 | 365 | 0.9841 | -0.3974 | 1.3976 |
| | 2021 | 365 | 0.9804 | -0.2176 | 1.4020 |
| | 2022 | 365 | 0.9851 | -0.2186 | 1.2823 |
| | **All** | **2,191** | **0.9834** | **-0.3747** | **1.3376** |

---

## 4. Lag Correlation Check (`-1`, `0`, `+1` Day)

Because the time zone of FIP's hourly weather timestamps is **`UNVERIFIED`**, we test Pearson correlation of `NASA(date + lag)` against `FIP(date)` across all complete days (`n = 2,189` at lags `-1`/`+1`, `n = 2,191` at lag `0`):

| Variable | Lag `-1` day (`r`) | Lag `0` day (`r`) | Lag `+1` day (`r`) | Peak |
|---|---:|---:|---:|---|
| `air_temp_200cm_mean` | 0.9550 | **0.9888** | 0.9551 | **Lag 0** |
| `air_temp_200cm_max` | 0.9243 | **0.9810** | 0.9288 | **Lag 0** |
| `air_temp_200cm_min` | 0.9442 | **0.9710** | 0.9296 | **Lag 0** |
| `air_rh_200cm_mean` | 0.6211 | **0.7400** | 0.5438 | **Lag 0** |
| `precipitation_sum` | 0.2645 | **0.7781** | 0.3210 | **Lag 0** |
| `solar_irradiance_mj_m2_day` | 0.7884 | **0.9834** | 0.8057 | **Lag 0** |

**Finding**: Every variable peaks sharply at **lag `0`** (most decisively `precipitation_sum` `0.778` vs `0.265`/`0.321` and `solar_irradiance_mj_m2_day` `0.983` vs `0.788`/`0.806`), showing **no 1-day boundary shift** against NASA POWER `LST`.

---

## 5. Growing-Season Aggregates (`sowing_date` to `15 June`)

| Season | Window (`sowing_date`..`06-15`) | Days | Mean Temp (`degC`) FIP / NASA (`NASA-FIP`) | Total Precip (`mm`) FIP / NASA (`NASA-FIP`) | Total Solar Rad (`MJ/m^2`) FIP / NASA (`NASA-FIP`) |
|---:|---|---:|---|---|---|
| 2016 | `2015-10-13`..`2016-06-15` | 247 | `6.76` / `6.20` (`-0.56`) | `1,082.7` / `1,017.8` (`-64.9`) | `2,392.7` / `2,272.8` (`-120.0`) |
| 2017 | `2016-11-01`..`2017-06-15` | 227 | `6.01` / `5.35` (`-0.67`) | `393.0` / `749.5` (`+356.6`) | `2,541.9` / `2,432.0` (`-109.9`) |
| 2018 | `2017-10-17`..`2018-06-15` | 242 | `6.56` / `6.07` (`-0.49`) | `593.4` / `926.9` (`+333.5`) | `2,399.3` / `2,390.9` (`-8.4`) |
| 2019 | `2018-10-17`..`2019-06-15` | 242 | `6.06` / `5.64` (`-0.42`) | `722.1` / `873.3` (`+151.2`) | `2,427.7` / `2,395.5` (`-32.1`) |
| 2021 | `2020-10-21`..`2021-06-15` | 238 | `5.86` / `5.05` (`-0.81`) | `747.8` / `826.0` (`+78.3`) | `2,497.6` / `2,433.6` (`-64.0`) |
| 2022 | `2021-10-25`..`2022-06-15` | 234 | `6.79` / `5.89` (`-0.90`) | `522.3` / `650.1` (`+127.8`) | `2,611.3` / `2,587.7` (`-23.7`) |

**Key observation**: Temperature (`r = 0.989`) and solar radiation (`r = 0.983`) agree closely, with NASA POWER ~`0.48 degC` cooler (consistent with a coarse MERRA-2 grid cell at `566.6 m` vs local station). Precipitation diverges substantially in 2017 (`+356.6 mm` sowing-to-June-15) and 2018 (`+333.5 mm`). This comparison alone does **not** establish which source is correct; however, Section 6 identifies an 87-day near-zero precipitation anomaly in FIP during Jan–Mar 2017 that warrants caution when using FIP precipitation.

---

## 6. Precipitation Diagnostics: Per-Season, Per-Month & Zero-Run Checks

All metrics below are computed from complete `precipitation_sum` rows in `curated.weather_daily` (`n = 2,191` days per source across all 6 seasons, `1 Sep`–`31 Aug`). Wet day threshold: `>= 0.1 mm/day` (dry day: `< 0.1 mm/day`). Overall totals:
- **FIP (`hf_fip1`)**: **`6,401.7 mm`** | `987` wet days (`>= 0.1 mm`) | `728` days `>= 1.0 mm` | `1,198` exact-zero days (`0.0 mm`)
- **NASA POWER (`nasa_power`)**: **`8,151.0 mm`** | `1,510` wet days (`>= 0.1 mm`) | `1,053` days `>= 1.0 mm` | `303` exact-zero days (`0.0 mm`)

### Per-Season Summary (`1 Sep` – `31 Aug`)

| Season | Days | FIP mm | NASA mm | `NASA - FIP` | Wet `>=0.1` (FIP / NASA) | Wet `>=1.0` (FIP / NASA) | Zero Days (FIP / NASA) | FIP Longest Dry (`<0.1`) | NASA Longest Dry (`<0.1`) |
|---:|---:|---:|---:|---:|---:|---:|---:|---|---|
| 2016 | 366 | 1,530.7 | 1,568.8 | +38.2 | 185 / 260 | 140 / 194 | 180 / 42 | 12 d (`2015-10-30`..`2015-11-10`) | 8 d (`2015-09-25`..`2015-10-02`) |
| 2017 | 365 | 776.2 | 1,309.8 | **+533.7** | **127 / 250** | 91 / 166 | 237 / 43 | **50 d** (`2017-01-17`..`2017-03-07`) | 12 d (`2016-11-29`..`2016-12-10`) |
| 2018 | 365 | 910.2 | 1,307.9 | +397.8 | 166 / 281 | 121 / 186 | 198 / 37 | 14 d (`2018-06-14`..`2018-06-27`) | 10 d (`2017-10-10`..`2017-10-19`) |
| 2019 | 365 | 1,085.5 | 1,291.2 | +205.8 | 168 / 240 | 123 / 160 | 196 / 57 | 16 d (`2019-02-13`..`2019-02-28`) | 12 d (`2018-10-12`..`2018-10-23`) |
| 2021 | 365 | 1,301.8 | 1,587.4 | +285.6 | 178 / 258 | 137 / 191 | 186 / 53 | 15 d (`2020-09-08`..`2020-09-22`) | 7 d (`2020-09-12`..`2020-09-18`) |
| 2022 | 365 | 797.5 | 1,085.7 | +288.2 | 163 / 221 | 116 / 156 | 201 / 71 | 15 d (`2022-02-27`..`2022-03-13`) | 15 d (`2022-02-27`..`2022-03-13`) |

### Zero-Run & Repeated-Value Diagnostics in FIP

1. **87-day near-zero anomaly in Jan–Mar 2017 (`2016-12-29` – `2017-03-25`)**:
   - Across these 87 days, FIP records **`0.7 mm` total** (`0.5 mm` on `2017-01-16` and `0.2 mm` on `2017-03-08`; `0.0 mm` on all other 85 days), consisting of three consecutive long zero runs: **`18 d`** (`2016-12-29`..`2017-01-15`), **`50 d`** (`2017-01-17`..`2017-03-07`), and **`17 d`** (`2017-03-09`..`2017-03-25`).
   - Over the same 87 days, NASA POWER records **`301.4 mm`** (`53.8 mm`, `164.9 mm`, and `74.7 mm` in those three windows), including 7 days `>= 10 mm/day` (e.g., `2017-01-31`: `29.52 mm`, `2017-03-09`: `35.18 mm`).
   - Cross-checking FIP's own 200 cm sensors on those 7 days shows high relative humidity (`90.8%–99.7%`), low solar radiation (`1.47–5.74 MJ/m^2/day`), and above-freezing temperatures (`3.22–7.87 degC`). This pattern is consistent with an undocumented gauge/gap-fill outage stored as `0.0 mm` rather than `NULL` (though unconfirmed without original Agrometeo/MeteoSwiss logs).
2. **Other zero runs (`>= 10` days)**: Outside Jan–Mar 2017, FIP has 20 zero runs of `10–16` days where NASA POWER totals only `0.1–10.4 mm` (consistent with normal dry spells or light drizzle).
3. **Non-zero consecutive repeated values**: Only 20 short `2–3` day runs of `0.2`, `0.4`, `1.2`, or `2.2 mm/day` occur across all 6 seasons (consistent with `0.2 mm` tipping-bucket quantization, not stuck non-zero fill values).
4. **Interpretation caveat**: Neither source is proven ground truth by this comparison alone—gridded reanalysis products like NASA POWER systematically produce more light-rain wet days than point gauges (`1,510` vs `987` wet days overall), while FIP's `2017-01`–`2017-03` zero runs indicate likely missing/zeroed station data.

### Per-Season & Month Comparison (`1 Sep` – `31 Aug`, Wet `>= 0.1 mm/day`, Dry `< 0.1 mm/day`)

| Season | Month | FIP mm | NASA mm | `NASA - FIP` | FIP Wet | NASA Wet | FIP Zero Days | FIP Max Dry | NASA Max Dry |
|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 2016 | 2015-09 | 46.2 | 98.0 | +51.8 | 14 | 20 | 16 | 7 d | 6 d |
| 2016 | 2015-10 | 54.0 | 68.9 | +14.9 | 11 | 19 | 20 | 9 d | 2 d |
| 2016 | 2015-11 | 95.4 | 87.7 | -7.7 | 14 | 19 | 16 | 10 d | 3 d |
| 2016 | 2015-12 | 16.2 | 29.2 | +13.0 | 11 | 9 | 20 | 7 d | 6 d |
| 2016 | 2016-01 | 213.4 | 171.8 | -41.6 | 20 | 25 | 11 | 5 d | 4 d |
| 2016 | 2016-02 | 113.8 | 133.3 | +19.5 | 22 | 27 | 7 | 2 d | 1 d |
| 2016 | 2016-03 | 60.3 | 68.7 | +8.4 | 13 | 21 | 17 | 9 d | 4 d |
| 2016 | 2016-04 | 150.4 | 143.8 | -6.6 | 18 | 23 | 12 | 4 d | 3 d |
| 2016 | 2016-05 | 250.6 | 217.3 | -33.3 | 16 | 24 | 15 | 8 d | 3 d |
| 2016 | 2016-06 | 244.0 | 241.4 | -2.5 | 23 | 26 | 7 | 3 d | 2 d |
| 2016 | 2016-07 | 190.4 | 188.7 | -1.7 | 11 | 25 | 20 | 8 d | 2 d |
| 2016 | 2016-08 | 96.0 | 120.0 | +24.0 | 12 | 22 | 19 | 6 d | 6 d |
| 2017 | 2016-09 | 50.8 | 75.4 | +24.6 | 3 | 17 | 27 | 12 d | 5 d |
| 2017 | 2016-10 | 60.0 | 70.2 | +10.2 | 16 | 22 | 15 | 6 d | 5 d |
| 2017 | 2016-11 | 128.8 | 102.7 | -26.1 | 17 | 22 | 13 | 4 d | 2 d |
| 2017 | 2016-12 | 8.6 | 6.9 | -1.7 | 13 | 10 | 18 | 6 d | 10 d |
| 2017 | **2017-01** | **0.5** | 95.5 | **+95.1** | **1** | 21 | 30 | **15 d** | 4 d |
| 2017 | **2017-02** | **0.0** | 81.0 | **+81.0** | **0** | 19 | **28** | **28 d** | 5 d |
| 2017 | **2017-03** | **10.7** | 125.2 | **+114.6** | **2** | 18 | 28 | **22 d** | 6 d |
| 2017 | 2017-04 | 106.8 | 138.1 | +31.3 | 13 | 23 | 17 | 10 d | 3 d |
| 2017 | 2017-05 | 84.4 | 121.4 | +37.0 | 15 | 24 | 16 | 10 d | 2 d |
| 2017 | 2017-06 | 78.8 | 162.3 | +83.5 | 13 | 23 | 17 | 9 d | 3 d |
| 2017 | 2017-07 | 151.0 | 174.2 | +23.2 | 20 | 26 | 11 | 5 d | 3 d |
| 2017 | 2017-08 | 95.8 | 156.8 | +60.9 | 14 | 25 | 17 | 5 d | 2 d |
| 2018 | 2017-09 | 105.8 | 141.6 | +35.8 | 18 | 27 | 12 | 4 d | 1 d |
| 2018 | 2017-10 | 48.8 | 88.7 | +39.9 | 12 | 17 | 19 | 10 d | 10 d |
| 2018 | 2017-11 | 104.2 | 128.6 | +24.4 | 17 | 23 | 13 | 4 d | 3 d |
| 2018 | 2017-12 | 96.3 | 150.3 | +54.0 | 23 | 26 | 8 | 2 d | 2 d |
| 2018 | 2018-01 | 120.4 | 182.7 | +62.3 | 13 | 27 | 18 | 9 d | 2 d |
| 2018 | 2018-02 | 47.8 | 71.4 | +23.6 | 14 | 21 | 14 | 8 d | 2 d |
| 2018 | 2018-03 | 55.7 | 99.0 | +43.3 | 18 | 27 | 12 | 4 d | 2 d |
| 2018 | 2018-04 | 29.2 | 34.7 | +5.5 | 6 | 19 | 24 | 10 d | 6 d |
| 2018 | 2018-05 | 84.0 | 120.1 | +36.1 | 15 | 29 | 16 | 7 d | 1 d |
| 2018 | 2018-06 | 37.8 | 110.8 | +73.0 | 8 | 21 | 22 | 14 d | 3 d |
| 2018 | 2018-07 | 55.8 | 60.3 | +4.5 | 8 | 19 | 23 | 9 d | 3 d |
| 2018 | 2018-08 | 124.4 | 119.7 | -4.7 | 14 | 25 | 17 | 6 d | 2 d |
| 2019 | 2018-09 | 71.4 | 85.6 | +14.2 | 11 | 17 | 19 | 6 d | 5 d |
| 2019 | 2018-10 | 59.2 | 79.3 | +20.1 | 6 | 14 | 25 | 14 d | 12 d |
| 2019 | 2018-11 | 17.2 | 28.6 | +11.4 | 14 | 22 | 16 | 6 d | 3 d |
| 2019 | 2018-12 | 159.4 | 183.0 | +23.6 | 21 | 22 | 10 | 4 d | 4 d |
| 2019 | 2019-01 | 69.8 | 118.8 | +49.0 | 21 | 25 | 10 | 7 d | 3 d |
| 2019 | 2019-02 | 42.6 | 48.6 | +6.0 | 11 | 12 | 17 | 16 d | 9 d |
| 2019 | 2019-03 | 72.5 | 93.5 | +21.0 | 16 | 20 | 14 | 6 d | 5 d |
| 2019 | 2019-04 | 59.6 | 82.3 | +22.7 | 14 | 21 | 16 | 8 d | 5 d |
| 2019 | 2019-05 | 171.6 | 190.4 | +18.8 | 18 | 23 | 13 | 5 d | 2 d |
| 2019 | 2019-06 | 109.8 | 103.2 | -6.6 | 9 | 20 | 21 | 8 d | 3 d |
| 2019 | 2019-07 | 130.8 | 124.1 | -6.7 | 14 | 20 | 17 | 6 d | 4 d |
| 2019 | 2019-08 | 121.6 | 153.9 | +32.3 | 13 | 24 | 18 | 8 d | 3 d |
| 2021 | 2020-09 | 35.9 | 94.6 | +58.7 | 8 | 17 | 22 | 15 d | 7 d |
| 2021 | 2020-10 | 177.0 | 145.0 | -32.0 | 19 | 27 | 12 | 4 d | 2 d |
| 2021 | 2020-11 | 40.9 | 31.2 | -9.7 | 6 | 13 | 24 | 11 d | 6 d |
| 2021 | 2020-12 | 137.9 | 108.9 | -29.0 | 18 | 25 | 13 | 5 d | 3 d |
| 2021 | 2021-01 | 107.0 | 199.2 | +92.2 | 17 | 25 | 14 | 5 d | 3 d |
| 2021 | 2021-02 | 55.0 | 61.6 | +6.6 | 13 | 16 | 15 | 10 d | 6 d |
| 2021 | 2021-03 | 60.5 | 74.2 | +13.7 | 14 | 18 | 16 | 6 d | 4 d |
| 2021 | 2021-04 | 36.0 | 45.8 | +9.8 | 8 | 19 | 22 | 15 d | 5 d |
| 2021 | 2021-05 | 153.2 | 180.7 | +27.5 | 20 | 25 | 11 | 5 d | 4 d |
| 2021 | 2021-06 | 169.4 | 220.3 | +51.0 | 17 | 25 | 13 | 8 d | 4 d |
| 2021 | 2021-07 | 243.8 | 281.8 | +38.0 | 23 | 24 | 8 | 5 d | 5 d |
| 2021 | 2021-08 | 85.2 | 144.2 | +59.0 | 15 | 24 | 16 | 7 d | 4 d |
| 2022 | 2021-09 | 45.4 | 71.3 | +25.9 | 9 | 16 | 21 | 9 d | 8 d |
| 2022 | 2021-10 | 27.0 | 50.8 | +23.8 | 14 | 15 | 17 | 4 d | 7 d |
| 2022 | 2021-11 | 28.2 | 69.0 | +40.8 | 18 | 23 | 12 | 3 d | 3 d |
| 2022 | 2021-12 | 124.8 | 132.2 | +7.4 | 19 | 20 | 12 | 8 d | 10 d |
| 2022 | 2022-01 | 49.4 | 54.5 | +5.1 | 11 | 18 | 20 | 8 d | 6 d |
| 2022 | 2022-02 | 60.0 | 99.4 | +39.4 | 20 | 22 | 8 | 2 d | 2 d |
| 2022 | 2022-03 | 18.5 | 21.5 | +3.0 | 5 | 7 | 25 | 13 d | 13 d |
| 2022 | 2022-04 | 117.4 | 101.3 | -16.1 | 14 | 17 | 16 | 8 d | 7 d |
| 2022 | 2022-05 | 70.6 | 98.8 | +28.3 | 13 | 25 | 18 | 6 d | 2 d |
| 2022 | 2022-06 | 126.4 | 152.7 | +26.3 | 19 | 24 | 11 | 5 d | 3 d |
| 2022 | 2022-07 | 44.6 | 79.0 | +34.4 | 9 | 18 | 22 | 14 d | 6 d |
| 2022 | 2022-08 | 85.2 | 155.1 | +69.9 | 12 | 16 | 19 | 8 d | 6 d |

---

## 7. Test Results (`pytest`)

- **Default offline suite** (`.venv/bin/pytest -v`): **`41 passed, 1 deselected in 2.25s`** (includes 4 new offline tests in [test_load_nasa_power.py](../tests/test_load_nasa_power.py)).
- **Full-dataset integration suite** (`.venv/bin/pytest -v -m integration`, zero network — uses cached NASA JSONs): **`1 passed, 41 deselected in 170.51s (0:02:50)`** (`source = 2`, `weather_daily = 41,629`, 10 runs across 2 passes with 0 rows inserted on pass 2).

## 8. `UNVERIFIED` Items

- **FIP precipitation `2016-12-29`–`2017-03-25` zero-run cause**: suspected station/gauge outage stored as `0.0 mm`, `UNVERIFIED` without original Agrometeo/MeteoSwiss station logs.

- **FIP hourly weather timestamp time zone**: remains `UNVERIFIED` in source metadata, though lag-0 correlation peaking across all 6 variables indicates no full-day shift relative to NASA POWER `LST`.
- **Exact NASA POWER API terms-of-use webpage text**: not separately archived.

## 9. Follow-ups (2026-12-28)

- **Link test**: added [tests/test_doc_links.py](../tests/test_doc_links.py). It fails if `README.md` or any `docs/*.md` file contains a `file:` or VS Code link, an absolute path, or a relative link whose target does not exist. All current docs pass.
- **Precipitation check**: Section 6 was recomputed from `curated.weather_daily`. The overall totals, all 6 season rows, all 72 month rows, and the `2016-12-29`..`2017-03-25` totals (`0.7 mm` FIP vs. `301.4 mm` NASA) match. The cause of the FIP zero run is still `UNVERIFIED`.
- **Tests**: `63 passed, 1 deselected` offline; `1 passed, 63 deselected in 149.38s` integration.
