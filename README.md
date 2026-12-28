# Wheat Phenotyping & Yield Intelligence Platform

Research prototype implementing the baseline in [docs/SRS.md](docs/SRS.md) (v1.1).
Project code is licensed under **GNU AGPL-3.0** ([LICENSE](LICENSE)); dataset licenses are tracked separately in [docs/license_register.md](docs/license_register.md).
**Current status**: Steps 1–4 are complete (data audit, subsets and manifests, PostGIS schema and FIP loaders, NASA POWER weather). Step 5a is complete (YOLO26n head detector trained and evaluated on GWHD 2021). Step 5b (labelling 80 held-out FIP images and testing the detector on them) is pending. The canopy model, yield models, API, and dashboard have not been built yet.

## Documentation & Reports
- [docs/SRS.md](docs/SRS.md) — updated Software Requirements Specification (v1.1)
- [docs/data_inventory.md](docs/data_inventory.md) — sources, versions, remote/downloaded sizes, doc vs. measured discrepancies
- [docs/data_dictionary.md](docs/data_dictionary.md) — actual Parquet/MIAPPE/NASA POWER schema, units, caveats, yield recommendation
- [docs/license_register.md](docs/license_register.md) — project license (AGPL-3.0) + separate dataset licenses & conflicts
- [docs/missingness_report.md](docs/missingness_report.md) — linkage, per-yearsite missingness, Table 1 vs. Parquet dates, aligned cutoffs, check genotypes
- [docs/feasibility_report.md](docs/feasibility_report.md) — PASS / PARTIAL / FAIL verdicts, SRS Section 3 fallbacks, approved decisions
- [docs/kaggle_gwhd_runbook.md](docs/kaggle_gwhd_runbook.md) — step-by-step instructions to run `notebooks/gwhd_2021_audit_and_subset.ipynb` on Kaggle
- [docs/gwhd_validation_report.md](docs/gwhd_validation_report.md) — verified GWHD 2021 validation report from Kaggle run
- [manifests/audit_downloads.jsonl](manifests/audit_downloads.jsonl) — SHA-256 manifest for Step 1 downloads
- [manifests/subsets_downloads.jsonl](manifests/subsets_downloads.jsonl) & [manifests/fip_subset_v1.csv](manifests/fip_subset_v1.csv) — Step 2 200-image FIP subset manifest
- [manifests/gwhd_manifest.jsonl](manifests/gwhd_manifest.jsonl) & [manifests/gwhd_validation_report.json](manifests/gwhd_validation_report.json) — Step 2 300-image GWHD subset manifest & report
- [docs/step2_report.md](docs/step2_report.md), [docs/step3_report.md](docs/step3_report.md), [docs/step4_report.md](docs/step4_report.md), [docs/step5_report.md](docs/step5_report.md) — progress reports for Steps 2–5
- [docs/kaggle_yolo26n_runbook.md](docs/kaggle_yolo26n_runbook.md) — how to run the YOLO26n training notebook on Kaggle
- [reports/step5_gwhd/](reports/step5_gwhd/) — Step 5a metrics, per-image test predictions, and training config (no weights)

## How to Run the Step 1 Audit

### Prerequisites
- Linux x86_64, Python 3.12, [`uv`](https://docs.astral.sh/uv/) (recommended)
- Disk: ~1.5 GB free for cached audit downloads (`data/` is gitignored)
- RAM: runs comfortably within 8 GB RAM (uses DuckDB/Polars column projection)

### 1. Create the virtual environment and install pinned dependencies
```bash
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python -r requirements-audit.txt -r requirements-dev.txt
```

### 2. Run the Step 2 subset & offline validation tests
```bash
# Recompute aligned inner_plot_images cutoffs & Table 1 date comparison (offline)
.venv/bin/python scripts/audit/03c_recompute_cutoffs.py

# Build & download the stratified 200-image FIP subset (< 500 MB; fixed seed 20261225)
.venv/bin/python scripts/subsets/build_fip_subset.py

# Run offline pytest validation suite (no network required)
.venv/bin/pytest -v
```

### 3. Run the Step 1 audit scripts
To **download** metadata, MIAPPE TSVs, FIP Parquet shards (1.376 GB), 18 sample PNGs (21 MB), and run 1 NASA POWER API test call (hard-capped at < 2.0 GB total):
```bash
.venv/bin/python scripts/audit/run_all.py --network
```

To **regenerate tabular audit numbers locally** from cached `data/raw/` (no network required):
```bash
.venv/bin/python scripts/audit/run_all.py
```

### Individual Audit Scripts (`scripts/audit/`)
| Script | Purpose | Output |
|---|---|---|
| `01_inspect_remote.py` | Metadata-only API checks (HF, ETH, Crossref, EPMC, Zenodo, SoilGrids, GitHub licenses) | `manifests/remote_listings/*` |
| `02_fetch_audit_data.py` | Streams ETH metadata, MIAPPE TSVs & FIP Parquet shards (< 2 GB cap) with SHA-256 | `data/raw/fip/`, `manifests/audit_downloads.jsonl` |
| `03_audit_fip_tables.py` | DuckDB/Polars audit of schema, linkage, seasons, yield, dates, weather, checks/genotypes | `manifests/audit_results_fip.json` |
| `03b_audit_extras.py` | CRS inverse projection, URL/date-alignment bug check, duplicate refs, yield ratio, missingness matrix | `manifests/audit_results_extras.json` |
| `04_sample_fip_images.py` | Downloads 18 stratified PNGs (6 years × 3 stages) and extracts PIL metadata | `data/raw/fip/sample_images/`, `manifests/audit_results_images.json` |
| `05_audit_nasa_power.py` | Single NASA POWER daily test call (`2022-05-01`..`2022-07-31`) compared to FIP weather | `data/raw/nasa_power/`, `manifests/audit_results_nasa_power.json` |

> **Never** download the full FIP extract (~170 GB on HF / 6.5 TB on ETH) or the 10.2 GB GWHD zip on this machine during audit steps.
