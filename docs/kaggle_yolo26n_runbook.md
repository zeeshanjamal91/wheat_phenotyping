# Kaggle Runbook: GWHD 2021 YOLO26n Training (Step 5)

This notebook trains **Ultralytics YOLO26n** (`ultralytics==8.4.262`, `AGPL-3.0`) on **GWHD 2021** using one **Kaggle T4 GPU**, with per-epoch checkpoint backups to a **private Hugging Face model repo**.

- **Notebook**: [gwhd_2021_yolo26n_train.ipynb](../notebooks/gwhd_2021_yolo26n_train.ipynb)
- **Model & License**: `ultralytics==8.4.262` (`AGPL-3.0`) + `yolo26n.pt` (`v8.4.0`, `AGPL-3.0`)
- **Dataset & Rules**: GWHD 2021 (`CC BY 4.0`, MD5 `22b4b542c9ae7e056d7fcdeae9ecaed5`) attached as a Kaggle Input dataset (`gwhd_2021.zip` under `/kaggle/input/`, falling back to Zenodo download to `/tmp` if absent); `ETHZ_1` excluded from `train`, 3 duplicated filenames excluded from all splits, 19 `CIMMYT_3` overflow boxes clipped in converted YOLO labels only, `no_box` images kept with empty `.txt` labels.

---

## 1. Prerequisites on Hugging Face & Kaggle

1. **Create a Hugging Face Write Token**:
   - Go to Hugging Face → **Settings → Access Tokens → Create new token** with **`Write`** permission (or fine-grained repo write permission).
   - The notebook will create a **private** model repo (`HF_REPO_ID`, default `zeeshanjamal91/wheat-gwhd-yolo26n` — update `HF_REPO_ID` in Cell 3 to match your HF username).
2. **Add `HF_TOKEN` as a Kaggle Secret**:
   - In Kaggle Notebook editor: **Add-ons → Secrets → Add Secret**.
   - Label: **`HF_TOKEN`**, Value: your HF write token, and toggle it **On** for this notebook.
3. **Notebook Hardware & Settings**:
   - Upload [gwhd_2021_yolo26n_train.ipynb](../notebooks/gwhd_2021_yolo26n_train.ipynb) (**File → Import Notebook**).
   - Attach your Kaggle dataset containing `gwhd_2021.zip` (**Add Input**) so the notebook reads it directly from `/kaggle/input/` without re-downloading 10.2 GB from Zenodo.
   - **Accelerator**: **`GPU T4 x2`** or **`GPU T4`** (notebook uses `device=0`, single T4).
   - **Internet**: **`On`** (required for Hugging Face checkpoint sync and `ultralytics` install).

---

## 2. Phase A — Smoke Test & Resume Verification (`SMOKE_TEST = True`)

Keep `SMOKE_TEST = True` and `FRESH_RUN = False` in Cell 3. Note that `smoke_test/` and `full_run/` use **separate folders** on Hugging Face, and the smoke test **never touches `competition_test.csv`** (it uses a disjoint slice of `competition_val` as its stand-in test set).

1. **Run 1 (interrupt after Epoch 1)**:
   - Click **Run All**.
   - Verify Step 1 prints `HF pre-flight write-read-delete check PASSED.` (aborts before training if token/upload fails).
   - Wait until Epoch 1 completes and logs `[smoke_test]` upload of `last.pt`, `results.csv`, `args.yaml`, and `run_state.json`.
   - Click **Cancel / Stop Session** (interrupt after Epoch 1, before Epoch 2 finishes).
2. **Run 2 (prove HF resume)**:
   - Either **restart the Kaggle session** (wipes `/kaggle/working` and `/tmp`) or manually run `!rm -rf /kaggle/working/runs/gwhd_yolo26n_smoke_test`.
   - Click **Run All** again with `SMOKE_TEST = True`, `FRESH_RUN = False`.
   - Confirm Step 2 prints: `Unfinished run found on HF -> will download last.pt and resume training.`
   - Confirm training resumes at **Epoch 2/2**, completes, runs the val confidence sweep (`lowest val count MAE`), evaluates the stand-in test set, and uploads `smoke_test/outputs/*` to your private HF repo.

---

## 3. Phase B — Full 50-Epoch Training (`SMOKE_TEST = False`)

1. In Cell 3, set **`SMOKE_TEST = False`** and **`FRESH_RUN = False`** (keep `EPOCHS = 50`, `PATIENCE = 10`, `IMGSZ = 1024`, `SEED = 20261225`).
   - Because `full_run/` is separate from `smoke_test/` on HF, the full run will start cleanly from `yolo26n.pt` and **never** resume from smoke-test checkpoints.
2. Click **Save Version → Save & Run All (Commit)** so Kaggle runs in the background (12-hour session limit).
   - If the 12-hour session expires before Epoch 50 / early stopping, start a new run with `SMOKE_TEST = False`, `FRESH_RUN = False`: it will automatically download `full_run/checkpoints/last.pt` from HF and resume.
   - If training finishes (`finished: true`) but evaluation outputs are missing, rerunning with `FRESH_RUN = False` skips training, downloads `best.pt`, and runs evaluation only.
   - To force a brand-new full run from scratch, set `FRESH_RUN = True`.

---

## 4. Bringing Outputs Back to This Repo

1. Download `gwhd_yolo26n_full_run_outputs.zip` from Kaggle's **Output** panel (or from your private HF repo under `full_run/outputs/`).
2. Save locally (gitignored for large weights):
   - Place `best.pt` under `models/gwhd_yolo26n/best.pt` (gitignored).
   - Copy `metrics_summary.json`, `metrics_by_domain.csv`, `test_predictions.csv`, `results.csv`, `args.yaml`, and training curves into `reports/step5_gwhd/` or `manifests/`.
3. Record the actual `end2end` flag, `head_used`, `best_conf_by_val_mae`, `train_mean_count_baseline`, overall & per-domain metrics, and smoke-resume log in `docs/step5_report.md` before proceeding to FIP evaluation.
