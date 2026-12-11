# ML vetting model: spec and rules for the coding agent

Status: open
Owner: the person running the ML work (not the original author of this plan)
Branch to work on: `ml-vetting` (create it from `master`; never commit to `master`, never force-push)

Read this whole file before touching anything. Then pick the lowest-numbered ticket in
`.scratch/ml-vetting/issues/` whose `Status:` is `open` and whose `Blocked by:` tickets are all `resolved`
(workflow in `docs/agents/issue-tracker.md`).

---

## 0. HARD BOUNDARIES: nothing else may be touched

This is the most important section. The rest of EEFN is finished, tested and in use. The ML work is a
**self-contained addition** and must not change how anything else behaves.

### You MAY create or edit only these paths

| Path | For |
|---|---|
| `backend/app/ml/vet/**` | the new model package (new files only) |
| `backend/validation/ml/**` | new training / evaluation / download scripts |
| `backend/tests/test_vet_*.py` | new tests for the above |
| `docs/ml/**` | write-ups and `RESULTS.md` (new directory) |
| `.scratch/ml-vetting/**` | this plan: update ticket `Status:`, append `## Answer` and the progress log |
| `backend/data/ml/**` | downloaded or generated data (gitignored, never committed) |
| `.gitignore` | **append-only**: add the new data directories, nothing else |
| `backend/requirements.txt`, `backend/requirements-dev.txt` | only to add one pinned dependency a ticket truly needs; say why in the progress log |

### You MUST NOT edit (read and import from them if needed)

- `frontend/**` (all of it)
- `backend/app/api/**`, `backend/main.py` (no new endpoints; integration is ticket 12 and is human-only)
- `backend/app/science/**`, especially `flags.py`: its `THRESHOLDS` and `CORE_FLAGS` are **pre-registered** in the frozen prospective snapshot
- `backend/app/ml/prospective/**` (hash-registered snapshot, `MANIFEST.json`): never modify, never train or tune on it, never look at outcomes to choose anything
- existing model artifacts and reports in `backend/app/ml/` (`model_artifacts.pkl`, `model_metrics.json`, `lightcurve_vetter.pkl`, every `*_report.json`): write new files under `backend/app/ml/vet/` instead
- `backend/app/ml/predict.py`, `lightcurve_vetter.py`, `lightcurve_features.py`, `deep_learning_pipeline.py` (import from them; do not change them)
- `backend/app/db/**`, `backend/alembic/**` (no schema or migration changes), `backend/app/pipeline/**`
- the live database `backend/eefn.db` (read-only if you need it; do not write)
- existing scripts in `backend/validation/scripts/` and root `validation/scripts/` (import from them; do not change them)
- `validation/data/validation_dataset.csv` (read-only labelled data)
- `README.md`, `LIMITATIONS.md`, `UPGRADE_PLAN.md`, `docs/*.md` other than `docs/ml/**` (a human merges your results into these)
- `.github/**`, `docker/**`, `docker-compose.yml`
- `reports/**`

If a ticket seems to need a change outside the allowed list, **stop**, write the reason in the ticket under
`## Comments`, set `Status: blocked`, and wait for a human. Do not "just fix it".

### Other rules

- Never push to `master`. Push only the `ml-vetting` branch. Open a pull request; do not merge it.
- Never run `npm run build` while the dev server is running (it corrupts `.next`). You should not need npm at all.
- No network download of more than 100 MB, and no new external service, without a human approval written in the ticket (`## Comments`: `APPROVED by <name> <date>`). Tickets marked `Gate: HUMAN APPROVAL` always need it.
- Never commit data. Downloaded or generated data goes under `backend/data/ml/` (gitignored). Small JSON reports (< 1 MB) go in `backend/app/ml/vet/`.
- New tests must run in CI (Python 3.13) **without network and without the large data**: skip cleanly when the data is absent (`pytest.mark.skipif`).
- Commit messages end with the line the repo uses: `Co-Authored-By: <your agent name> <noreply@anthropic.com>` if you are Claude; otherwise follow your own attribution rules, but never impersonate another author.

---

## 1. Goal

Build a **second-opinion model** that scores whether a TESS candidate (TOI) is more likely a planet candidate
or a false positive, with an honest evaluation. It is an **add-on**: EEFN is a time-saving evidence view
(rule-based catalog checks, sources, change tracking). The model score is shown beside those checks, never
combined with them, never used to rank the queue, and never described as validation.

"Proper" here means: calibrated, validated forward in time, compared against a strong baseline with
confidence intervals, split into an independent-evidence model and a full model so label circularity is
visible, and able to say "unsure". It does **not** mean "as big as possible". A previous CNN trained on little
data scored 64% and lost to gradient boosting on physics features.

## 2. Facts you can rely on (verified in the repo, 2026-12-10)

**Labelled data**: `validation/data/validation_dataset.csv` (repo-root `validation/`, not `backend/validation/`).
2,667 rows, 46 columns, one row per TOI. Label column `tfopwg_disp`:

| Value | Count | Use |
|---|---|---|
| CP, KP | 732 + 591 = 1,323 | positive (1) |
| FP, FA | 1,244 + 100 = 1,344 | negative (0) |

Unresolved PC / APC are **not in this file** and are **never training rows**. Keys: `toi`, `tid` (TIC ID, 2,524
distinct stars), `source_id` (Gaia DR3 host). Date for time splits: `toi_created`. Columns include the TOI table
(`pl_orbper`, `pl_trandurh`, `pl_trandep`, `pl_rade`, `pl_insol`, `pl_eqt`, `st_teff`, `st_rad`, `st_logg`,
`st_dist`), Gaia (`RUWE`, `Teff`, `Rad`, `Dist`, `Mass-Flame`, ...), and 2MASS / Pan-STARRS magnitudes.
Existing feature builder and parameters: `validation/scripts/train_and_serialize_model.py`
(`build_features`, `LGBM_PARAMS`, `DATA_PATH`).

**Existing evaluation code to reuse (import, do not edit)**: `backend/validation/scripts/honest_evaluation.py`
(`TOI_ONLY`, `TIME_CUTOFFS = ["2020-12-31","2021-12-31","2022-12-31"]`, `star_bootstrap`, `metrics`,
`oof_predictions`). It adds `validation/scripts` to `sys.path` itself; do the same.

**Baselines you must be compared against** (sources: `backend/app/ml/honest_evaluation_report.json`,
`model_metrics.json`, `lightcurve_vetter_report.json`, `tess_transfer_report.json`):

| Protocol | Full catalog model | TOI-table-only baseline |
|---|---|---|
| Star-grouped 5-fold CV, ROC-AUC | **0.926** (95% CI 0.916-0.935) | **0.919** |
| Time-forward, train to 2020-12-31 | 0.844 | |
| Time-forward, train to 2021-12-31 | 0.869 | |
| Time-forward, train to 2022-12-31 | 0.875 | |
| Brier, random split | 0.100 | |

Light-curve vetter (Kepler, 205 KOIs from 169 stars): 82.9% accuracy (+/-5.6), macro-F1 0.81; on 50 real TESS
TOIs: 76% agreement, AUC 0.81. Cross-catalog features add only +0.007 AUC over the TOI columns and nothing
time-forward. **Any new model must beat these under the same splits, with a confidence interval that excludes zero.**

**Contamination source data (already collected)**: for the 512 live stars, `backend/data/sky_cache/<tic>/neighbours.json`
(committed to the repository, about 41 MB; refresh with `python backend/validation/scripts/fetch_sky_images.py`, about 35 minutes).
Written by `backend/app/science/sky.py::fetch_neighbours`. Fields: `sources[]` with `source_id, ra, dec, g, parallax,
pmra, pmdec, sep_arcsec, is_target`; `target_source_id` (None if no Gaia source within 3 arcsec); `radius_arcsec`
150; only G < 19; epoch J2016.0. **These cover the 512 live stars, not the 2,524 labelled stars**: ticket 03
downloads the rest.

## 3. Architecture

Three evidence branches, a fusion layer, then calibration and abstention. Each branch is a separate module so
it can be evaluated alone.

| Branch | Inputs | Model | Group |
|---|---|---|---|
| **A. Light curve** | `pl_orbper`, `pl_trandurh`, `pl_trandep` (measurements from the light curve itself); folded global/local views; odd/even depth, secondary eclipse, flatness, implied radius (`lightcurve_features.py`) | Gradient boosting on physics features first. A 1D CNN only if ticket 06's gate is met. | independent of TFOP's catalog reasoning |
| **B. Neighbours and pixels** | Gaia neighbours inside the TESS aperture: counts, magnitude differences, flux-contamination ratios; centroid shift where available | Gradient boosting on engineered features | mostly independent (TFOP also checks neighbours, so treat as partially circular) |
| **C. Catalog** | the existing stellar / Gaia / photometry features (`st_*`, `RUWE`, `Teff`, `Rad`, `Dist`, `pl_rade`, `pl_insol`, `pl_eqt`, 2MASS, Pan-STARRS, disagreement features) | existing LightGBM | **not independent**: TFOP dispositions were partly decided from these |

Fusion (ticket 09) trains **two** models on identical splits and reports both side by side:

1. **Independent model** = A + B. 
2. **Full model** = A + B + C.

If the independent model is close to the full one, the signal is real. If the full model wins only because of
C, that is label circularity and must be reported as such. Then isotonic calibration (ticket 10), a "model is
unsure" band or conformal abstention, and TreeSHAP-style per-branch explanations (ticket 11).

Outputs: calibrated probability, class (planet candidate / eclipsing binary / contaminated by a neighbour /
not transit-like, where labels allow), uncertainty, and top contributing features.

## 4. Evaluation protocol (applies to every ticket)

1. **Splits are frozen in ticket 01** and reused everywhere: star-grouped 5-fold (`StratifiedGroupKFold`,
   group = `tid`, seeds 0-9) and the three time-forward cutoffs. Never create a new split to get a better number.
2. **No tuning on test folds.** Hyperparameters are chosen inside the training part only (nested CV or a later
   validation period). Record the search space in the ticket before running it.
3. **Compare with a paired star-bootstrap** (resample by star, same resamples for both models; reuse
   `star_bootstrap`), 2,000 resamples, 95% CI on the difference in ROC-AUC. A feature or branch is **accepted**
   only if the CI lower bound is above zero under star-grouped CV **and** it is not worse time-forward.
4. **Report everything**: AUC, PR-AUC, Brier, ECE (10 bins), accuracy at 0.5, and the grade-band false-positive
   rates (A >= 0.90, B >= 0.75, C >= 0.50, D >= 0.25, F below). Negative results are results: write them up and
   do not hide them.
5. **Never fabricate or round up numbers.** Every number in `docs/ml/RESULTS.md` is pasted from a JSON report
   that is committed under `backend/app/ml/vet/` (include `git_commit`, `seed`, `n_train`, `n_test`).
6. **Leakage checks**: no feature may use the label, `tfopwg_disp`, `rowupdate`, `release_date` or any column set
   after the disposition. `toi_created` is allowed only to define time splits, not as a feature. Run the shuffled-label
   sanity test (AUC must be ~0.5) in ticket 01.
7. **The frozen prospective snapshot is off-limits** until ticket 13. Do not read its outcomes.

## 5. Tickets (in order)

| # | Ticket | Gate | Blocked by |
|---|---|---|---|
| 01 | Benchmark harness and frozen splits | none | none |
| 02 | Contamination feature code (from cached neighbours) | none | 01 |
| 03 | Download Gaia neighbours for the labelled stars | HUMAN APPROVAL (about 60 MB) | 01 |
| 04 | Contamination experiment (does branch B help?) | none | 02, 03 |
| 05 | Scale up Kepler training data | HUMAN APPROVAL (large download) | 01 |
| 06 | Retrain the light-curve branch on the larger Kepler set | none | 05 |
| 07 | Acquire TESS light curves for the labelled TOIs | HUMAN APPROVAL (tens of GB, to be estimated) | 01 |
| 08 | TESS fine-tune and time-forward evaluation of branch A | none | 06, 07 |
| 09 | Fusion: independent vs full model | none | 04, 08 |
| 10 | Calibration and abstention | none | 09 |
| 11 | Explanations | none | 10 |
| 12 | Integration into the app | **HUMAN ONLY, do not start** | 11 |
| 13 | Prospective evaluation on the frozen snapshot | not before about April 2027 | 12 |

Tickets 02-04 need no big download and can be finished first; if branch B shows no gain, say so and the rest
still proceeds on branch A and C. If a ticket's gate is not met, mark it `blocked`, move to the next unblocked one.

## 6. Progress (the agent updates this table and appends to the log)

| # | Status | Date | By | Report file |
|---|---|---|---|---|
| 01 | resolved | 2026-12-11 | Codex | `backend/app/ml/vet/benchmark_report.json` |
| 02 | resolved | 2026-12-11 | Codex | — |
| 03 | resolved | 2026-12-11 | Codex | `backend/app/ml/vet/neighbours_coverage.json` |
| 04 | resolved | 2026-12-11 | Codex | `backend/app/ml/vet/exp_contamination_report.json` |
| 05 | resolved | 2026-12-11 | Codex | `backend/data/ml/kepler_large/kepler_large_metadata.json` (local) |
| 06 | resolved | 2026-12-11 | Codex | `backend/app/ml/vet/lc_branch_v2_report.json` |
| 07 | resolved | 2026-12-11 | Codex | `backend/app/ml/vet/tess_lc_coverage.json` |
| 08 | resolved | 2026-12-11 | Codex | `backend/app/ml/vet/lc_branch_tess_report.json` |
| 09 | resolved | 2026-12-11 | Codex | `backend/app/ml/vet/fusion_report.json` |
| 10 | resolved | 2026-12-11 | Codex | `backend/app/ml/vet/calibration_report.json` |
| 11 | resolved | 2026-12-11 | Codex | `backend/app/ml/vet/explanation_stability_report.json` |
| 12 | resolved without shipping | 2026-12-11 | Requester | `docs/ml/RESULTS.md` |
| 13 | model and policy frozen, evaluation blocked until 2027-04 and 60 resolved | 2026-12-11 | Codex | `backend/app/ml/vet/prospective_fusion_policy.json` |

### Progress log (append, newest last; never rewrite history)

- 2026-12-10: plan written. Nothing started.
- 2026-12-11: Ticket 01 froze the splits and reproduced both grouped baselines and all three time-forward targets. The shuffled-label check and 11 offline tests passed on Python 3.13.
- 2026-12-11: Ticket 02 implemented the Gaia neighbour features. Nine new offline tests passed, and an in-memory check processed all 512 cached fields.
- 2026-12-11: Ticket 03 recovered exact Gaia DR3 source IDs and downloaded 2,122 missing fields after approval. Verified 100% file coverage and zero downloads on rerun.
- 2026-12-11: Ticket 04 passed the pre-registered gate against both baselines. The grouped Gaia ID overlap and the partly independent nature of the branch are recorded with the results.
- 2026-12-11: Ticket 05 verified 1,380 usable Kepler KOIs from the approved 1,200-star batch. Of these, 220 have catalogue durations under two hours.
- 2026-12-11: Ticket 06 retrained the Kepler light-curve branch and recorded the grouped and duration comparisons. The candidate artifact is available for later TESS evaluation.
- 2026-12-11: Ticket 07 verified 2,289 TESS sectors and covered 2,390 of 2,667 labelled TOIs. The coverage report records the shortfall by label and year.
- 2026-12-11: Ticket 08 completed the three Branch A evaluations and a separate native-cadence comparison. Branch A alone trailed the matched TOI-only baseline overall and under two hours.
- 2026-12-11: Ticket 09 completed nested fusion and ablations. A+B fell below TOI-only and the full stack fell below the catalog reference at each forward cutoff.
- 2026-12-11: Ticket 10 completed held-out calibration and abstention. Sigmoid passed for A+B. Both full-stack calibrators missed the forward gate.
- 2026-12-11: Ticket 11 verified additive TreeSHAP-derived explanations and measured bootstrap rank stability. Ticket 12 remains a human decision, and Ticket 13 remains behind its dependency and prospective timing gate.
- 2026-12-11: The requester closed Ticket 12 without shipping. Ticket 13 froze the research artifact and policy before querying or inspecting outcomes.
