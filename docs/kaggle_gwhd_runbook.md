# Kaggle Runbook: GWHD 2021 Validation & Subset Export

This notebook avoids downloading the **10.215 GB** `gwhd_2021.zip` onto your local 8 GB RAM / ~80 GB free-disk laptop by running entirely on **Kaggle**.

- **Notebook**: [gwhd_2021_audit_and_subset.ipynb](../notebooks/gwhd_2021_audit_and_subset.ipynb)
- **Source**: Zenodo record `5092309` (`https://zenodo.org/api/records/5092309/files/gwhd_2021.zip/content`)
- **Expected size**: `10,215,190,132` bytes (`10.215 GB`)
- **Expected MD5**: `22b4b542c9ae7e056d7fcdeae9ecaed5`
- **License**: **CC BY 4.0** (verified on Zenodo; notebook also extracts any internal `LICENSE`/`README` verbatim)

## Prerequisites on Kaggle
1. Sign in to [kaggle.com](https://www.kaggle.com/) and ensure your account is phone-verified (**Internet access** in Kaggle Notebooks requires phone verification).
2. Create a new notebook (**Code → New Notebook**), then upload `notebooks/gwhd_2021_audit_and_subset.ipynb` (**File → Import Notebook**).
3. In the right-hand **Notebook options** panel:
   - **Accelerator**: `None` (CPU is fine for Step 2 audit & subsetting)
   - **Internet**: **`On`**
   - Check `/tmp` free space (Kaggle typically provides generous temporary disk outside `/kaggle/working`, which has a 20 GB output limit). The notebook prints `df -h /tmp /kaggle/working` before downloading.

## Running the Notebook
1. Click **Run All** (or run cell-by-cell so you can inspect the real CSV schema printout in Step 3!).
2. What each stage does:
   - **Step 1**: Checks `/tmp` and `/kaggle/working` free disk space.
   - **Step 2**: Streams `gwhd_2021.zip` from Zenodo into `/tmp/gwhd_2021.zip` (temporary storage, not saved in output!) with progress logging.
   - **Step 3**: Computes MD5 and asserts exact match to **`22b4b542c9ae7e056d7fcdeae9ecaed5`** (aborts on mismatch).
   - **Step 4**: Lists zip contents, extracts **all CSVs, README, and LICENSE files verbatim** into `/kaggle/working/gwhd_output/original_annotations/`, auto-detects delimiters (`','` vs `';'`), and prints actual columns and sample rows. *(In `gwhd_2021.zip`, `metadata_dataset.csv` is `;`-delimited and there is no internal `LICENSE`/`README`; notebook was patched on `2026-12-25` to sniff delimiters cleanly for future reruns.)*
   - **Step 5**: Detects the real image ID, domain, and bbox column names (with clear printouts so you can verify them!), confirms **`ETHZ_1`** (and any other `ETHZ*` domains), and counts rows/images/boxes per domain.
   - **Step 6**: Validates bounding boxes (`xywh`/`xyxy`/string box lists — auto-detected from real CSV), non-negative coords, positive area, image bounds (measuring actual image size via PIL on sampled images + validating full metadata), CSV↔zip filename joins, missing/orphan images, duplicate image IDs, and duplicate `(image_id, bbox)` rows.
   - **Step 7**: Builds a small deterministic stratified subset (**seed `20261225`**, target ~300 images across **non-`ETHZ_1` domains** for detector training/val development; **`ETHZ_1` explicitly excluded from `train`**), copies original untouched annotation rows, and writes:
     - `/kaggle/working/gwhd_output/gwhd_manifest.jsonl` (source, version, MD5/SHA-256, license, size, retrieval UTC time)
     - `/kaggle/working/gwhd_output/gwhd_validation_report.json`
     - `/kaggle/working/gwhd_output/gwhd_validation_report.md`
     - `/kaggle/working/gwhd_output/original_annotations/` (untouched CSVs/README/LICENSE)
     - `/kaggle/working/gwhd_output/gwhd_subset_v1/` (images + subset CSV)
   - **Step 8**: Packages `/kaggle/working/gwhd_output/` into `/kaggle/working/gwhd_step2_output.zip` and optionally deletes `/tmp/gwhd_2021.zip`.

## Bringing Results Back to This Repo
1. Download `gwhd_step2_output.zip` from Kaggle's **Output** panel (or save a notebook version and download via Kaggle CLI: `kaggle kernels output <username>/<kernel-slug> -p data/subsets/gwhd_v1`).
2. Extract:
   - Place images/untouched CSVs under **`data/subsets/gwhd_v1/`** (gitignored).
   - Copy `gwhd_manifest.jsonl`, `gwhd_validation_report.json`, and `gwhd_validation_report.md` into **`manifests/`** and **`docs/`**.
3. Never commit raw GWHD images to Git!

> [!NOTE]
> **Completed & Verified (`2026-12-25`)**: The Kaggle run has completed successfully and outputs are imported into `data/subsets/gwhd_v1/` (gitignored), `manifests/gwhd_manifest.jsonl`, `manifests/gwhd_validation_report.json`, and [gwhd_validation_report.md](gwhd_validation_report.md). Resolved checks:
> - **MD5 / SHA-256**: `22b4b542c9ae7e056d7fcdeae9ecaed5` / `87649215c9dd413af26d295cbf54f6f245da8d49747a2f13058133ff64b01f68` (verified).
> - **CSV schema**: 3 comma-delimited annotation CSVs (`image_name, BoxesString, domain`, `xyxy` format) + 1 semicolon-delimited `metadata_dataset.csv` (`name;country;location;development_stage`; contains `Ethz_1` case mismatch and `location = Usask` typo).
> - **`ETHZ_1` domain**: Confirmed **`747` images / `49,603` boxes** in `competition_train.csv` (`0` in exported 300-image subset).
> - **Data issues**: **`19` out-of-bounds boxes** (all `CIMMYT_3` in `competition_test.csv`), **`3` duplicate cross-domain `image_name`s**, **`3` orphan images**.
> - **Internal zip `LICENSE` / `README`**: **None exist** inside `gwhd_2021.zip`; Zenodo `CC BY 4.0` governs.
> - **Notebook patch**: `scripts/subsets/generate_gwhd_notebook.py` and the `.ipynb` now auto-detect `sep=';'` for future reruns (originally Cell 3 raised `ParserError` on line 25 of `metadata_dataset.csv` after all 3 annotation CSVs were already loaded).
>
> **GWHD 2021 Training Rules (Step 5):**
> 1. Use official splits (`competition_train.csv`, `competition_val.csv`, `competition_test.csv`) with **`ETHZ_1` removed from `train`**.
> 2. **Clip the `19` out-of-bounds boxes in converted labels only** (preserve `original_annotations/` untouched).
> 3. **Exclude the `3` duplicated cross-domain image names from both training and evaluation** (`d88963...png`, `1961bc...png` in `Arvalis_10`/`Arvalis_12`; `da9846...png` in `CIMMYT_1`/`CIMMYT_3`).
> 4. The local **300-image subset is for smoke tests only**; run full training on Kaggle.
