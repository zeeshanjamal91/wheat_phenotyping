# License Register

Retrieved and verified on **2026-12-25** (UTC metadata timestamps recorded under `manifests/remote_listings/`).
**Project code licensing and third-party dataset licensing are tracked separately below.** Documentation/repository claims are separated from primary license text and metadata records.

## 1. Project Code & Model Dependencies License

| Component | Source / Choice | License | Status / Notes |
|---|---|---|---|
| **This repository (`wheat_phenotyping`)** | Root [LICENSE](../LICENSE) | **GNU AGPL-3.0** | Adopted 2026-12-25 (copyleft, including network/API service obligations under Section 13). Copy of verbatim official AGPL-3.0 text. |
| **Chosen detector: Ultralytics YOLO26n** | `ultralytics/ultralytics` (`LICENSE`) | **AGPL-3.0** (repo verified) | Repo LICENSE verified verbatim GNU AGPL-3.0 (`manifests/remote_listings/license_ultralytics.txt`). Exact **`yolo26n` weight/release availability & package version: `UNVERIFIED`** until `ultralytics` is installed in Step 5. |

> [!NOTE]
> AGPL-3.0 applies to the **project code and Ultralytics dependency**, **not** to the upstream datasets below. Upstream datasets retain their own licenses and attribution requirements (especially **CC BY 4.0** for HF `mikeboss/FIP1` and GWHD 2021).

## 2. Dataset Licenses (Separate from Project Code License)

| Artifact | Source / Version | Stated License | Verification Basis | Commercial / API Use Notes | Conflict Flag |
|---|---|---|---|---|---|
| **FIP 1.0 dataset (official archive)** | ETH Research Collection, DOI `10.3929/ethz-b-000697773` (issued `2024-10-18`, 6.5 TB via `libdrive`) | **CC0 1.0 Universal** (`cc0-1.0`) | DataCite API (`rightsList`), ETH DSpace item metadata (`dc.rights.license`), `eth/mets.xml` | Public domain dedication; no attribution legally required (still cite academically). ETH deposit terms (`eth/license.txt`) state end-user license applies. | **YES — see Conflict #1** |
| **FIP 1.0 paper** | GigaScience, DOI `10.1093/gigascience/giaf051` (PMCID `PMC12153353`) | Paper: **CC BY 4.0**; paper states dataset is **CC0 1.0 Universal** | Crossref API (`license`), Europe PMC (`cc by`), full-text XML (`Reusable` section) | Paper text/figures require attribution (CC BY 4.0); paper asserts underlying data are CC0 1.0. | **YES — see Conflict #1** |
| **FIP 1.0 Hugging Face extract** | `mikeboss/FIP1` (151,150 PNGs + 13 Parquets + 6 MIAPPE TSVs) | **CC BY 4.0** (`cc-by-4.0` in YAML; `CC-BY` in body) | HF API `cardData`, `hf_fip1_README.md` | Requires attribution when redistributing or deriving artifacts. | **YES — see Conflict #1** |
| **FIP 1.0 MIAPPE metadata** | `miappe/investigation.tsv` in `mikeboss/FIP1` | **CC BY 4.0** | Measured file content (`license` column) | Requires attribution. | **YES — see Conflict #1** |
| **FIP 1.0 compilation code** | `gitlab.ethz.ch/crop_phenotyping/fip-1.0-dataset` | **UNVERIFIED** | GitLab API returned non-JSON response (likely login/redirect HTML; not fetched further) | Do not redistribute compilation code without verifying its `LICENSE`. | UNVERIFIED |
| **GWHD 2021 dataset** | Zenodo record `5092309`, DOI `10.5281/zenodo.5092309` (`v1.0`, `2021-07-12`, 10.215 GB zip) | **CC BY 4.0** (`cc-by-4.0`) | Zenodo REST API (`metadata.license`) | Requires attribution, license notice, and indication of changes. **Do not assume MIT.** | **YES — see Conflict #2** |
| **GWHD 2021 paper** | Plant Phenomics, DOI `10.34133/2021/9846158` (also arXiv `2105.07660v2`) | Publisher Vor: **CC BY 4.0** (TDM records also list Elsevier TDM licenses) | Crossref API (`license`) | Attribution required for paper content. arXiv license link not separately parsed (`UNVERIFIED`). | **YES — see Conflict #2** |
| **GWHD 2021 internal zip LICENSE/README** | `gwhd_2021.zip` (checked on Kaggle `2026-12-25`) | **None inside zip** | Verified from extracted zip member list (only 4 CSVs are non-image files) | Zenodo `CC BY 4.0` metadata record is the authoritative license for `gwhd_2021.zip`. | Resolved |
| **NASA POWER Daily API** | `power.larc.nasa.gov/api/temporal/daily/point` (`v2.10.6`, `community=AG`) | **NASA Open Data / Public Domain** (**UNVERIFIED** exact API terms text) | API JSON header (`sources: MERRA2, SYN1DEG, POWER`); full terms page not archived | Generally permissive with source citation; verify `power.larc.nasa.gov` citation/terms policy before publication. | None known |
| **ISRIC SoilGrids 2.0** | `docs.isric.org/globaldata/soilgrids/` (250 m global rasters) | **CC BY 4.0** | ISRIC official docs (`soilgrids_index.html`, `soilgrids_faq_04.html`) | Attribution + citation (Poggio et al., 2021) required. Not downloaded in Step 1. | None |

## 3. Alternative Detector Library Licenses (Reference Only — Not Selected)

| Library | Repository | Verified License | Key Constraint for Portfolio / API / Weights |
|---|---|---|---|
| **Ultralytics (YOLOv5 / YOLOv8 / YOLO11)** | `ultralytics/ultralytics` | **AGPL-3.0** | Strong copyleft **including network SaaS/API use**. Distributing trained weights or hosting an API requires either open-sourcing the full derivative application under AGPL-3.0 or purchasing a commercial license. |
| **YOLOv9** | `WongKinYiu/yolov9` | **GPL-3.0** | Copyleft when distributing modified code/binaries. (Network service use alone does not trigger AGPL clause, unlike Ultralytics, but redistribution triggers GPL-3.0.) |
| **YOLOX** | `Megvii-BaseDetection/YOLOX` | **Apache-2.0** | Permissive; allows commercial/API use with notice/attribution. |
| **RT-DETR** | `lyuwenyu/RT-DETR` | **Apache-2.0** | Permissive; allows commercial/API use with notice/attribution. |
| **Hugging Face `transformers`** | `huggingface/transformers` | **Apache-2.0** | Permissive framework license; **also verify each pretrained checkpoint's individual model-card license** before shipping weights. |
| **`torchvision`** | `pytorch/vision` | **BSD-3-Clause** | Permissive; standard copyright/disclaimer notice required. |

> [!NOTE]
> **Selected detector**: Per project decision (2026-12-25), this project uses **Ultralytics YOLO26n** under **AGPL-3.0** (matching the repo's root `LICENSE`). Verify `ultralytics` package version and `yolo26n` checkpoint license once installed in Step 5.

## 4. Flagged License Conflicts

### Conflict #1 — FIP 1.0: CC0 1.0 Universal vs. CC BY 4.0
- **ETH Research Collection / DataCite (`10.3929/ethz-b-000697773`)** and **GigaScience paper (`Reusable` section)**: **CC0 1.0 Universal** (public domain waiver).
- **Hugging Face extract (`mikeboss/FIP1`)** and **`miappe/investigation.tsv`**: **CC BY 4.0** (attribution required).
- **ETH `license.txt`**: generic repository deposit agreement (dated `2017-02-13`), noting in clause 2.2 that *"the terms of the end user licence also apply."*
- **Recommended safe posture**: Treat the **Hugging Face extract as CC BY 4.0** (the stricter of the two terms) — always provide attribution to Boss, Roth, Kirchgessner (ETH Zurich), the dataset DOI, the paper DOI, and the HF extract, and document any modifications.

### Conflict #2 — GWHD 2021: MIT (SRS) vs. CC BY 4.0 (Zenodo & Paper)
- **[SRS.md](SRS.md)** (v1.0 draft) originally stated *"paper states MIT."* Updated in v1.1 (2026-12-25) to **`CC BY 4.0`**.
- **Zenodo record `5092309` (`v1.0`, `2021-07-12`)**: explicitly specifies **`cc-by-4.0`**.
- **Plant Phenomics paper (`10.34133/2021/9846158`) Crossref record**: lists **`CC BY 4.0`** (for the Version of Record) alongside Elsevier TDM licenses.
- **Recommended safe posture**: **Correct the SRS to `CC BY 4.0`** for GWHD 2021 (unless the internal zip/Kaggle files explicitly state otherwise — verify in Step 2). Attribute David et al. (2021) and all contributing institutions.
