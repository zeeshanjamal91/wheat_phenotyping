# Software Requirements Specification (SRS)
## Wheat Phenotyping and Yield Intelligence Platform
Version 1.1 | 25 December 2026 | Step 1-audited & approved implementation baseline (moved from `Wheat_Phenotyping_Platform_SRS.md`)

> [!IMPORTANT]
> **Approved Baseline Decisions (25 December 2026):**
> - **Project code license**: **GNU AGPL-3.0** (see root [LICENSE](../LICENSE); dataset licenses tracked separately in [license_register.md](license_register.md)).
> - **Head detector**: **Ultralytics YOLO26n** (`ultralytics==8.4.262`, `yolo26n.pt` from `ultralytics/assets v8.4.0`, verified **AGPL-3.0**).
> - **Yield target**: **`yield_adjusted_value`** (`t ha^{-1}`, 14% moisture basis; downscaled to `FPWW024` large-plot area). Do **not** use `yield_blue` as target or feature.
> - **Prediction cutoffs**: Fixed calendar dates **`20 May`**, **`1 June`**, and **`15 June`** of the `harvest_year` (no `harvest_date` leakage at inference time).
> - **Evaluation protocol**: **Leave-one-harvest-year-out (LOYO)** primary; **official Hugging Face splits** (`test_plot`, `test_genotype`, `test_environment`, `test_genotype_environment`) secondary.
> - **Check-plot exclusion**: Exclude **all 7 check genotypes by `genotype_id`** (`369` plots total — not only the `305` rows where `spatial_check == 1`) from reported metrics.
> - **SoilGrids**: **Dropped** (REST API paused; 250 m resolution covers the `192.7 m × 205.5 m` field in ~1–2 pixels). Optionally retain the paper's 2015 lab sample as static `site` metadata only.
> - **GWHD 2021**: **Processed on Kaggle** (10.215 GB zip never downloaded locally); **`ETHZ_1` excluded from training** for FIP transfer evaluation.

## 1. Purpose and scope
Build a reproducible, end-to-end ML and data engineering portfolio product that converts wheat imagery into measurable traits, integrates plot-level observations with environmental data, and supports retrospective yield estimation and researcher exploration. This is a research prototype, not a validated agronomic decision system.

Primary users: crop researchers (inspect traits and predictions), ML engineers (train and evaluate), data engineers (operate and audit ingestion), and reviewers (reproduce results).

### 1.1 Objectives
- Ingest heterogeneous image, tabular, API and raster sources with provenance.
- Detect wheat heads and estimate canopy cover; compare predictions with available labels.
- Build validated, incremental ETL and a relational analytical store.
- Evaluate whether visual and environmental features improve yield prediction.
- Deploy a versioned inference API and dashboard with automated tests and monitoring.

### 1.2 Scope boundaries
MVP: one crop, one central plot dataset, head detection, canopy estimation, weather ingestion, yield baseline, API and dashboard. **ISRIC SoilGrids is dropped** (Step 1 gate: FAIL; paper's 2015 lab sample may be stored as static site metadata only). Full cloud infrastructure, real-time farm sensors, disease diagnosis and autonomous agronomic recommendations are out of scope. No guaranteed physical head density without calibrated image area. No claim that independent datasets represent the same plants.

## 2. Data sources and access
### 2.1 FIP 1.0 — central plot observations
- [Official ETH collection](https://www.research-collection.ethz.ch/items/2c0eef10-3eed-41e2-ab6e-63bfec8af01c)
- [Dataset DOI](https://doi.org/10.3929/ethz-b-000697773)
- [Dataset paper and schema](https://doi.org/10.1093/gigascience/giaf051)
- [Hugging Face extract](https://huggingface.co/datasets/mikeboss/FIP1) (aligned inner plot images; original images separate)
- [Compilation code](https://gitlab.ethz.ch/crop_phenotyping/fip-1.0-dataset)
- Official collection lists CC0 (`10.3929/ethz-b-000697773`); the Hugging Face extract (`mikeboss/FIP1`) and MIAPPE `investigation.tsv` list **CC BY 4.0**. Treat the HF extract safely as **CC BY 4.0** (attribution required).
- **Critical data-integrity warnings (measured in Step 1):**
  - **`image_dates` / `image_times` correspond to `images`, NOT `inner_plot_images`.** On `1,773 / 4,058` plots (`43.69%`), array lengths differ; naive zipping yields `21,966` wrong capture dates. **Always use `alignment_dates` / `alignment_times` verified against the PNG filename regex (`_YYYYMMDD_HHMMSS.png`).**
  - **`latitude` / `longitude` are swapped and projected in `EPSG:3395` (World Mercator meters)**, not WGS84 degrees (`EPSG:4326`). Inverse-project to WGS84 (`47.450644 N, 8.682349 E` center) before spatial joins or NASA POWER requests.
  - Paper Table 1 disagrees with measured Parquet dates for 2017 harvest (`1 d`), 2018 sowing/harvest (`16 d` / `1 d`), and 2022 sowing (`31 d`); see [missingness_report.md](missingness_report.md).
  - `inner_plot_images` contains `1,872` extra same-plot duplicate URLs (`153,022` refs vs `151,150` unique PNGs); deduplicate on `(plot_uid, normalized_image_path)`.
  - `spike_count_values` is **model-derived (YOLOv5)**, not manual ground truth; `canopy_cover_values` is stored as a **0–1 fraction** despite `si_unit = '%'`.
- Required fields: plot_uid, year/site identifier, image date/path, sowing date, yield value/unit/date, coordinates where available; trait values and measurement dates. Map actual column names from the release, not assumptions.
- Download a small subset first; record version, checksums, license, size and acquisition date. Preserve original images and tables.

### 2.2 Global Wheat Head Detection 2021 — detector training
- [Official project](https://www.global-wheat.com/gwhd.html)
- [Zenodo release](https://zenodo.org/record/5092309)
- [Dataset paper](https://doi.org/10.34133/2021/9846158)
- RGB images and bounding boxes; more than 6,000 images and 300,000 heads. Processed on **Kaggle** (do not download the 10.215 GB zip locally). Use source-defined splits and document license from the downloaded release: **Zenodo record `5092309` and the Plant Phenomics paper specify `CC BY 4.0`** (corrected from an earlier draft noting MIT). Retain source domain metadata and **exclude `ETHZ_1`** from training when evaluating transfer to FIP; do not join these images to FIP by date or plot. Train a detector here, then test transfer on manually annotated FIP images (excluding `2018-06-06`).
- **Approved GWHD 2021 training & validation rules (recorded 2026-12-25):**
  1. Use the **official GWHD 2021 splits** (`competition_train.csv`, `competition_val.csv`, `competition_test.csv`), with **`ETHZ_1` removed from `train`** (`747` images / `49,603` boxes).
  2. **Clip the `19` out-of-bounds boxes** (all in `competition_test.csv` / `CIMMYT_3`, `x2 = 1025..1070`) **in converted detector labels only**; preserve `original_annotations/` untouched.
  3. **Exclude the `3` duplicated image filenames** (cross-domain conflicting box counts: `d88963636d49127bda0597ef73f1703e92d6f111caefc44902d5932b8cd3fa94.png` and `1961bcf453d5b2206c428c1c14fe55d1f26f3c655db0a2b6a83094476e8edb5b.png` in `Arvalis_10`/`Arvalis_12`, and `da9846512ff19b8cd7278c8c973f75d36de8c4eb4e593b8285f6821aae1f4203.png` in `CIMMYT_1`/`CIMMYT_3`) **from both training and evaluation**.
  4. The exported **300-image `gwhd_subset_v1` is for smoke tests only** — do not report final detector accuracy from it; train full runs on Kaggle from the verified zip using the rules above.
- Convert boxes to the chosen detector format; validate bounds, image IDs and duplicates. Preserve original annotations.

### 2.3 NASA POWER — weather
- [Daily API documentation](https://power.larc.nasa.gov/docs/services/api/temporal/daily/)
- [API tutorial](https://power.larc.nasa.gov/docs/tutorials/service-data-request/api/)
- Retrieve daily temperature, precipitation and solar radiation for verified site coordinates and growing periods. Example endpoint (replace coordinates and dates):
  https://power.larc.nasa.gov/api/temporal/daily/point?parameters=T2M,T2M_MAX,T2M_MIN,PRECTOTCORR,ALLSKY_SFC_SW_DWN&community=AG&longitude=0&latitude=0&start=20170101&end=20170201&format=JSON
- Store raw response, units, time standard, retrieval time and missing-value flags. Cache by grid cell and date range; weather is not plot-level measurement. Respect API limits and retry with backoff. Prefer existing FIP weather when available; compare rather than silently overwrite.

### 2.4 ISRIC SoilGrids — DROPPED (Step 1 Gate Verdict: FAIL)
- [Documentation and access](https://docs.isric.org/globaldata/soilgrids/)
- Dropped after Step 1 audit: ISRIC's REST API is paused without an ETA, and global 250 m predictions lack meaningful spatial variation over the `192.7 m × 205.5 m` FIP site. Do not ingest SoilGrids rasters or use them as model features. Optionally record the paper's 2015 field soil analysis (Eric Schweizer AG: eutric cambisol, 21% clay, 21% silt, 3.5% OM, pH 6.7) as static site-level metadata.

### 2.5 Additional labels
FIP canopy measurements may be used as trait references, not segmentation masks. Manually annotate a small, stratified FIP subset for canopy masks and head boxes if needed; use an annotation tool, record annotator and review quality. Keep held-out labels separate from training. No fabricated ground truth.

## 3. Feasibility gate
Before committing to yield modeling, verify accessible plot IDs, dates, yield units, coordinates, season coverage and image-to-plot mapping. Produce a data inventory and missingness report. If yield linkage fails, deliver phenotyping and ETL only; if coordinates fail, use documented site-level weather or omit enrichment. If FIP images lack compatible head views, do not force detector transfer; report the limitation.

## 4. Functional requirements
| ID | Requirement | Acceptance criterion |
|---|---|---|
| FR-01 | Register each source and ingest raw artifacts | Manifest contains source, version, checksum, license and timestamp |
| FR-02 | Load image and trait metadata | Each accepted image maps to a valid plot and observation date; rejects logged |
| FR-03 | Fetch weather incrementally | Re-running the same window creates no duplicate rows; failures retry and log |
| FR-04 | *(DROPPED — SoilGrids)* Static site soil note (optional) | SoilGrids 2.0 raster extraction dropped after Step 1 gate (`FAIL`). Optional: store paper's 2015 lab sample as static `site`-level metadata with provenance. |
| FR-05 | Validate and transform data | Schema, uniqueness, ranges and referential integrity checks run before publication |
| FR-06 | Train head detector | Reproducible config, checkpoint, metrics and held-out predictions saved |
| FR-07 | Extract plant traits | Head count and canopy fraction saved with model version and image ID |
| FR-08 | Build yield features | Only information available at the declared prediction cutoff is used |
| FR-09 | Train and evaluate yield models | Baseline and ML results reported on untouched grouped holdout |
| FR-10 | Serve inference | API validates input and returns versioned traits or clear errors |
| FR-11 | Explore results | Dashboard filters plots/seasons and displays images, traits and uncertainty/limitations |
| FR-12 | Orchestrate and monitor | Pipeline run status, row counts, errors and model versions are inspectable |
| FR-13 | Automate delivery | CI runs tests and builds container images; deployment documented |

## 5. Data architecture
Raw (immutable files) → validated staging → curated PostgreSQL/PostGIS → feature tables → training and inference. Store images in filesystem/MinIO, not database blobs. Use Python loaders, Parquet for intermediate tables and SQL transformations. Airflow is a later orchestration layer; begin with a CLI.

### 5.1 Logical schema
- source: source_id PK, name, version, license, URI.
- ingestion_run: run_id PK, source_id FK, started_at, status, checksum, error.
- site: site_id PK, latitude, longitude, coordinate_accuracy, CRS.
- plot: plot_id PK, source_plot_uid, site_id FK, season, sowing_date; unique source and plot UID.
- image: image_id PK, plot_id FK, captured_at, object_uri, checksum, source_id FK.
- trait: trait_id PK, plot_id FK, observed_at, trait_name, value, unit, method.
- weather_daily: grid_id, date, variable, value, unit, source_id; composite unique key.
- soil *(optional static site metadata only — SoilGrids dropped)*: site_id, property, depth_top_cm, depth_bottom_cm, statistic, value, unit, source_id.
- prediction: prediction_id PK, image_id or plot_id FK, model_version, cutoff, value, created_at.
- model_registry: model_version PK, task, artifact_uri, training_data_version, metrics.
- feature_snapshot: plot_id, cutoff, feature_version, features, target (target stored separately from inference inputs).

### 5.2 Integration rules
Join FIP images and traits by documented plot identifier and dates. Join weather by verified site/grid and date; aggregate from sowing to cutoff. Never join GWHD to FIP as if they are the same observations. SoilGrids raster sampling is dropped (no soil raster joins in MVP). Preserve source units, convert explicitly, and track missingness. Keep site-level data distinct from plot-level measurements.

## 6. ML requirements
### 6.1 Head detection
Use **Ultralytics YOLO26n** (`ultralytics==8.4.262`, `yolo26n.pt` `v8.4.0`, project licensed under **AGPL-3.0**; explicitly state the `end2end` / `nms` head setting used and keep it identical across val, test, and later inference). Compare against a simple counting baseline (`train` mean heads/image computed after exclusions). Report precision, recall, mAP50, mAP50-95 and count MAE overall and by source domain (selecting confidence threshold on `val` by lowest count MAE only). Use official GWHD 2021 splits with **`ETHZ_1` removed from `train`**, **clip the `19` `CIMMYT_3` out-of-bounds boxes in converted labels only**, and **exclude the `3` duplicated cross-domain image filenames from training and evaluation**. Use the 300-image local GWHD subset for smoke tests only (full training on Kaggle). Evaluate transfer on independently annotated held-out FIP images (no `2018-06-06` images, no shared `plot_uid` with dev images); do not claim FIP accuracy from GWHD scores or FIP's YOLOv5 `spike_count_values`.

### 6.2 Canopy estimation
Start with a color-threshold baseline, then train a segmentation model if masks are available. Evaluate IoU, Dice and canopy fraction MAE on held-out masks. Report fraction as percentage of image area; physical area requires calibration.

### 6.3 Yield estimation
Target: **`yield_adjusted_value`** (`t ha^{-1}`, 14% moisture basis). Use fixed calendar pre-harvest cutoffs (**`20 May`**, **`1 June`**, **`15 June`** of `harvest_year`) and one record per plot/cutoff. Compare mean baseline, linear regression and gradient-boosted trees. Compare visual-only, weather-only and combined features (SoilGrids dropped; weather disclosed as `n = 6` site-year vectors only — no generalizable weather claim). Report MAE, RMSE, R² and units by season, **excluding all 7 check genotypes by `genotype_id`** (`369` plots) from reported metrics. Primary evaluation: **leave-one-harvest-year-out (LOYO)**; secondary: official HF splits (`test_plot`, `test_genotype`, `test_environment`, `test_genotype_environment`). Fit preprocessing on training data only. Exclude `*_blue`, post-cutoff traits (`height_final`, late `spike_count`), and `harvest_date`. Report sample size and uncertainty; no causal claims.

## 7. Interfaces
- GET /health: service status and model versions.
- POST /phenotype: image upload; returns head count, boxes, canopy fraction and model version.
- POST /yield-predict: validated plot features and cutoff; returns estimate, unit and model version, or insufficient-data error.
- GET /plots and GET /plots/{id}: metadata and observed traits.
- GET /runs: ingestion status (authenticated in deployed environments).
- Dashboard: plot/season filters, image overlay, trait time series, weather, prediction vs actual, data quality and CSV export.

## 8. Non-functional requirements
- Reproducibility: pinned dependencies, random seeds, versioned configs and data manifests.
- Reliability: idempotent loads, atomic writes, retries, resumable batches and quarantine for invalid records.
- Performance: benchmark on documented hardware; target API response under 5 seconds for one supported image on the chosen deployment hardware, subject to baseline measurement.
- Security: secrets in environment variables, upload type/size limits, no public database, least privilege, no secrets in Git.
- Maintainability: modular source adapters, typed interfaces, tests, README and documented runbook.
- Observability: structured logs, run IDs, latency, rejected rows, data drift indicators and model version.
- Cost: local-first; document storage and compute before full downloads; use small samples for development.

## 9. Testing and acceptance
Unit-test parsers, unit conversion, date windows, bbox conversion and feature calculations. Integration-test source adapters with fixtures, database constraints, repeat loads and API contracts. End-to-end test a small reproducible subset from raw ingestion to dashboard. Simulate API failure and malformed records. Verify no split leakage, no future features and no duplicate keys. Record actual metrics rather than inventing pass thresholds; establish model targets after baseline and document them.

## 10. Implementation plan
1. Audit datasets, licenses, storage and linkage; produce data dictionary and feasibility report.
2. Download small FIP and GWHD subsets; create manifests and validation tests.
3. Implement raw/staging/curated loaders and PostgreSQL schema.
4. Integrate NASA weather with caching and retries (SoilGrids dropped; optional static 2015 site soil metadata only).
5. Train detector, evaluate by domain, annotate FIP holdout.
6. Build canopy baseline and optional segmentation model.
7. Construct cutoff-safe features and evaluate yield baselines.
8. Add MLflow tracking, orchestration, API and dashboard.
9. Containerize, add CI, test failure recovery and document deployment.
10. Publish results, limitations, architecture, demo and reproducibility instructions.

## 11. Suggested repository
```text
wheat-intelligence/
  configs/  data/ (gitignored)  manifests/
  src/ingestion/  src/validation/  src/transforms/
  src/vision/  src/features/  src/training/  src/serving/
  sql/  dags/  dashboard/  tests/  docs/
  Dockerfile  compose.yaml  pyproject.toml  README.md
```
Use Python, pandas/Polars, PostgreSQL/PostGIS, Rasterio, PyTorch, scikit-learn, MLflow, FastAPI, Streamlit, Docker and GitHub Actions. Add Airflow, MinIO and DVC only when justified by the workload.

## 12. Definition of done
A reviewer can run a documented small-data pipeline, reproduce the evaluation, inspect provenance, view predictions in the dashboard and see automated test results. Deliver a technical report with data limitations, held-out results, failure cases, model and dataset licenses, and deployment instructions. Distinguish implemented features from planned extensions.

## 13. Risks and decisions
- Dataset linkage and access: audit before architecture commitment; fallback to trait-only product.
- Domain shift: independently label FIP subset and report transfer results.
- Scale: use subsets, streaming and partitioning; do not commit raw images to Git.
- Weather resolution: disclose coarse site-level weather (`n = 6` site-year vectors); avoid false plot-level precision. (SoilGrids dropped after Step 1 audit.)
- Licensing: verify each release and model dependency before publishing artifacts.
- Scope: prioritize one reliable end-to-end path over many unfinished tools.
