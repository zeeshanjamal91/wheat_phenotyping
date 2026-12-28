# Wheat Phenotyping Platform (portfolio project, AGPL-3.0)
Spec: docs/SRS.md. Progress: docs/step*_report.md.
Python 3.12 (.venv). PostGIS via Docker on 127.0.0.1:5433. Laptop has 8 GB RAM.

## Fixed decisions
- Target yield_adjusted_value (t/ha, 14% moisture). Cutoffs 20 May, 1 Jun, 15 Jun.
- Evaluate leave-one-harvest-year-out; official HF splits are secondary.
- Exclude the 7 check genotypes from reported metrics. No SoilGrids.
- Never use data dated after a cutoff as a feature.
- Never run the detector on fip_v1/holdout_annot until I say labelling is done.
- Use NASA POWER for all rainfall features; FIP precipitation is unverified.

## Working rules
- One step per session. Run tests before saying a step is done.
- End each step with docs/stepN_report.md (relative links only). Commit, don't push.
- Never invent results. Ask before installing large packages or deploying.
- Step 5b is deferred until I say labelling is done; don't block other steps on it.
