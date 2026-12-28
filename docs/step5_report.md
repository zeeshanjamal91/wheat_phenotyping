# Step 5 Report: GWHD 2021 Detector Training (`YOLO26n`)

Report date: **2026-12-28**. Covers GWHD 2021 detector training and held-out GWHD evaluation on Kaggle. **FIP zero-shot transfer evaluation and manual annotation of the 80-image FIP holdout set are pending (Step 5b).**

---

## 1. Training Configuration & Provenance

- **Notebook**: [notebooks/gwhd_2021_yolo26n_train.ipynb](../notebooks/gwhd_2021_yolo26n_train.ipynb) (see [kaggle_yolo26n_runbook.md](kaggle_yolo26n_runbook.md))
- **Model & License**: `ultralytics==8.4.262` (`AGPL-3.0`), `yolo26n.pt` (`ultralytics/assets v8.4.0`, `AGPL-3.0`), fused summary: `121` layers, `2,389,735` parameters, `5.4 GFLOPs`
- **Head & Inference Settings**: `end2end_model = false`, **`one-to-many + external NMS (nms=None)`**, `iou = 0.70`, `max_det = 300`, `imgsz = 1024`, `seed = 20261225`
- **Training Run (Kaggle Tesla T4)**:
  - **Epochs**: **`32` of `50`** (early stopping triggered with `patience = 10`; best validation epoch was **Epoch 22** with `mAP50-95 = 0.5153`, `mAP50 = 0.9133`, `val/box_loss = 1.5375`)
  - **Wall time**: `3,244.41 s` (**~`0.90 hours`**)
  - **Artifacts** (local under gitignored `models/gwhd_yolo26n/`): `best.pt` (`5.3 MB`), `args.yaml`, `results.csv`, `metrics_summary.json`, `metrics_by_domain.csv`, `test_predictions.csv`
- **GWHD 2021 Dataset Splits (After Step 2 Exclusions)**:
  - `competition_train`: **`2,906` images**, **`113,961` boxes** (`ETHZ_1` excluded: `747` images; 2 duplicated filenames excluded)
  - `competition_val`: **`1,476` images**, `44,347` boxes (`28` backgrounds)
  - `competition_test`: **`1,380` images**, **`67,342` boxes** (`47` backgrounds; 1 duplicated filename excluded; `19` `CIMMYT_3` out-of-bounds boxes clipped to `[0, 1024]` in converted YOLO labels only)
- **Simple Counting Baseline**: `113,961 / 2,906 =` **`39.2158` heads/image** (computed after exclusions, including `no_box` images in denominator).

---

## 2. Confidence Threshold Tuning (`competition_val` Only)

Confidence threshold was selected strictly on `competition_val` by **lowest val count MAE**:

| `conf` | Val Count MAE |
|---:|---:|
| 0.10 | 14.8537 |
| 0.15 | 7.8360 |
| 0.20 | 4.3692 |
| **0.25** | **`3.0129`** *(selected)* |
| 0.30 | 3.2046 |
| 0.35 | 4.0556 |
| 0.40 | 5.1809 |
| 0.45 | 6.5257 |
| 0.50 | 8.0149 |
| 0.55 | 9.8191 |
| 0.60 | 12.0772 |
| 0.65 | 14.9343 |

- **Selected `best_conf`**: **`0.25`** (val count MAE **`3.0129`** vs. counting baseline MAE **`14.5416`**).

---

## 3. Overall Evaluation Results

### mAP50 / mAP50-95 (Manual Rerun at Default Confidence `0.001`)

Because the original `metrics_summary.json` recorded `val()` at `conf=0.25` (truncating the PR curve), a manual rerun of `eval_model.val(...)` at default confidence was executed and its output is preserved in Cell 13 of [gwhd_2021_yolo26n_train.ipynb](../notebooks/gwhd_2021_yolo26n_train.ipynb) (not stored in `metrics_summary.json`):

| Split | Images | Instances | mAP50 | mAP50-95 | Inference Speed (T4) | Source |
|---|---:|---:|---:|---:|---:|---|
| **`competition_val`** | 1,476 | 44,347 | **0.9132** | **0.5151** | 14.0 ms/img | Notebook Cell 13 (manual rerun) |
| **`competition_test`** | 1,380 | 67,341* | **0.7078** | **0.3058** | 12.9 ms/img | Notebook Cell 13 (manual rerun) |

*\*Ultralytics removed 1 duplicate label in `b5693f35d46830f4f1b35e09f7933f76f234cc641cc8b58dfec7da533231b4ad.png` (`67,341` vs `67,342` in `metrics_by_domain.csv`). The notebook `y13-eval` cell has been patched for future reruns to run `val()` at default confidence automatically.*

### Test Precision, Recall & Count MAE at `best_conf = 0.25` (`OVERALL` Row of `metrics_by_domain.csv`)

| Metric | Value | Source |
|---|---:|---|
| Test Images | 1,380 | `metrics_by_domain.csv` (`OVERALL`) |
| Ground-Truth Heads | 67,342 | `metrics_by_domain.csv` (`OVERALL`) |
| Predicted Heads | 60,697 | `metrics_by_domain.csv` (`OVERALL`) |
| **Precision (`conf=0.25`)** | **0.7266** | `metrics_by_domain.csv` (`OVERALL`) |
| **Recall (`conf=0.25`)** | **0.6549** | `metrics_by_domain.csv` (`OVERALL`) |
| **YOLO26n Count MAE (`conf=0.25`)** | **8.7645** | `metrics_by_domain.csv` (`OVERALL`) |
| **Counting Baseline MAE (`39.2158` heads/img)** | **22.3880** | `metrics_by_domain.csv` (`OVERALL`) |

---

## 4. Per-Domain `competition_test` Breakdown (`conf = 0.25`)

> [!NOTE]
> **Per-domain `mAP50` and `mAP50-95` values below are truncated at `conf = 0.25`** (computed from `test_predictions.csv` filtered at `best_conf = 0.25` rather than default `conf = 0.001`).

| Domain | Images | GT Heads | Pred Heads | Precision | Recall | mAP50 *(conf=0.25)* | mAP50-95 *(conf=0.25)* | Count MAE | Baseline MAE |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **OVERALL** | **1,380** | **67,342** | **60,697** | **0.7266** | **0.6549** | **0.6057** | **0.2543** | **8.7645** | **22.3880** |
| `ARC_1` | 30 | 1,169 | 968 | 0.7159 | 0.5928 | 0.5276 | 0.2275 | 7.5000 | 9.9954 |
| `CIMMYT_1` | 68 | 2,785 | 2,729 | 0.6548 | 0.6417 | 0.5715 | 0.2143 | 4.3235 | 8.6508 |
| `CIMMYT_2` | 77 | 2,771 | **3,203** | 0.6572 | 0.7597 | 0.6900 | 0.2941 | 6.7532 | 9.0606 |
| `CIMMYT_3` | 59 | 1,530 | 1,447 | 0.7284 | 0.6889 | 0.6298 | 0.2799 | 3.2034 | 15.6026 |
| `KSU_1` | 100 | 6,435 | 5,551 | 0.7975 | 0.6880 | 0.6501 | 0.2537 | 9.8800 | 26.2401 |
| `KSU_2` | 100 | 5,302 | 4,820 | 0.7429 | 0.6754 | 0.6228 | 0.2593 | 7.8800 | 15.9533 |
| `KSU_3` | 95 | 5,217 | 4,948 | 0.6793 | 0.6442 | 0.5608 | 0.1799 | 7.9474 | 18.5215 |
| `KSU_4` | 60 | 3,285 | 2,636 | 0.6939 | 0.5568 | 0.4964 | 0.1782 | 13.0167 | 17.7918 |
| `NAU_2` | 100 | 4,918 | **5,202** | 0.8479 | 0.8969 | 0.8758 | 0.4880 | 4.4800 | 15.3466 |
| `NAU_3` | 100 | 4,596 | **5,068** | 0.8007 | 0.8829 | 0.8518 | 0.3824 | 5.4600 | 14.5212 |
| `Terraref_1` | 144 | 3,360 | 1,637 | 0.4655 | 0.2268 | **0.1641** | **0.0553** | 12.5069 | 17.6964 |
| `Terraref_2` | 106 | 1,274 | 392 | 0.4184 | 0.1287 | **0.0827** | **0.0346** | 9.5660 | 27.2117 |
| `UQ_10` | 106 | 8,629 | 8,552 | 0.7044 | 0.6981 | 0.6414 | 0.2619 | 6.6887 | 42.3449 |
| `UQ_11` | 84 | 4,345 | 3,848 | 0.6850 | 0.6067 | 0.5463 | 0.2116 | 8.1786 | 17.9960 |
| `UQ_7` | 17 | 1,335 | **1,430** | 0.7650 | 0.8195 | 0.7741 | 0.3670 | 7.2353 | 39.3137 |
| `UQ_8` | 41 | 4,835 | 4,277 | 0.7138 | 0.6314 | 0.5793 | 0.2446 | 15.9024 | 78.7111 |
| `UQ_9` | 33 | 2,886 | 2,425 | 0.7171 | 0.6026 | 0.5581 | 0.2275 | 14.2121 | 50.0962 |
| `Ukyoto_1` | 60 | 2,670 | 1,564 | 0.8465 | 0.4959 | 0.4754 | 0.2779 | 18.4333 | 22.9046 |

---

## 5. Key Limitations & Pending Work

1. **Weak `Terraref` domains**: Domain shift is severe on `Terraref_1` (`mAP50=0.1641`, `recall=0.2268`) and `Terraref_2` (`mAP50=0.0827`, `recall=0.1287`), where recall drops sharply compared to `NAU_2`/`NAU_3` (`mAP50 > 0.85`).
2. **Net undercount with domain-level overcounting**: Across all `1,380` test images, the detector predicts `60,697` heads vs. `67,342` ground-truth heads — a **net undercount of `9.9%`** (driven largely by `Terraref_1`/`Terraref_2`, `Ukyoto_1`, `KSU_4`, and `UQ_8`/`UQ_9`), **while some domains overcount** (e.g., `CIMMYT_2`: `3,203` vs `2,771`; `NAU_3`: `5,068` vs `4,596`; `NAU_2`: `5,202` vs `4,918`; `UQ_7`: `1,430` vs `1,335`).
3. **FIP transfer evaluation pending (Step 5b)**: Do not claim FIP accuracy from GWHD scores. Next: manually annotate the `80`-image held-out FIP set (`holdout_annot`) and evaluate zero-shot transfer of `best.pt` (`conf = 0.25`, `nms = None`, `iou = 0.70`, `max_det = 300`).
