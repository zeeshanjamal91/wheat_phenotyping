# Wheat Phenotyping & Yield Intelligence Platform

Research prototype implementing the baseline in [Wheat_Phenotyping_Platform_SRS.md](Wheat_Phenotyping_Platform_SRS.md).
**Current status**: Step 1 complete (dataset, license, storage, linkage audit, data dictionary, and feasibility report). No database, ETL, models, API, or dashboard have been built yet.

## Audit Reports (Step 1)
- [docs/data_inventory.md](docs/data_inventory.md) — sources, versions, remote/downloaded sizes, doc vs. measured discrepancies
- [docs/data_dictionary.md](docs/data_dictionary.md) — actual Parquet/MIAPPE/NASA POWER schema, units, caveats, yield recommendation
- [docs/license_register.md](docs/license_register.md) — per-artifact licenses, flagged conflicts, detector library licenses
- [docs/missingness_report.md](docs/missingness_report.md) — plot linkage, per-season/per-trait completeness, duplicates, check plots, date cutoffs
- [docs/feasibility_report.md](docs/feasibility_report.md) — PASS / PARTIAL / FAIL verdicts & SRS Section 3 fallbacks
- [manifests/audit_downloads.jsonl](manifests/audit_downloads.jsonl) — SHA-256 checksums, sizes, URLs, timestamps for every downloaded file

## How to Run the Step 1 Audit

### Prerequisites
- Linux x86_64, Python 3.12, [`uv`](https://docs.astral.sh/uv/) (recommended)
- Disk: ~1.5 GB free for cached audit downloads (`data/` is gitignored)
- RAM: runs comfortably within 8 GB RAM (uses DuckDB/Polars column projection)

### 1. Create the virtual environment and install pinned dependencies
```bash
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python -r requirements-audit.txt
```

### 2. Run the audit scripts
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
