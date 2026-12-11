# ML vetting results

## Ticket 04 — Gaia neighbour features

**Both augmented models passed the Ticket 04 gate.** The grouped paired
confidence intervals for the AUC gains lie above zero, and the point gains
are positive at every frozen time-forward cutoff. Three individual time-forward
intervals include zero, so the evidence for improvement varies by cutoff.

| Frozen protocol | Test TOIs | TOI-only + Branch B versus TOI-only | Full catalog + Branch B versus full catalog | Branch B alone ROC-AUC | Branch B versus chance |
|---|---:|---:|---:|---:|---:|
| Star-grouped CV | 2,667 | +0.012675 [0.005978, 0.019052] | +0.013238 [0.007927, 0.018751] | 0.746833 | +0.246833 [0.227680, 0.265966] |
| Train through 2020-12-31 | 1,097 | +0.003807 [−0.008390, 0.016935] | +0.016553 [0.006378, 0.026631] | 0.619313 | +0.119313 [0.086380, 0.152043] |
| Train through 2021-12-31 | 485 | +0.021739 [0.001303, 0.041319] | +0.028907 [0.012377, 0.045414] | 0.711487 | +0.211487 [0.163939, 0.258600] |
| Train through 2022-12-31 | 224 | +0.013468 [−0.011898, 0.040877] | +0.014872 [−0.006863, 0.039199] | 0.703710 | +0.203710 [0.130697, 0.269928] |

Brackets contain paired 95% confidence intervals from 2,000 bootstrap draws
over TIC groups. The five feature sets used the same fixed LightGBM configuration.
Chance is a constant score of 0.5. The report contains absolute scores, PR-AUC,
Brier score, calibration error, threshold accuracy, grade-band false-positive
rates, and the frozen split and cache hashes.
[Experiment report](../../backend/app/ml/vet/exp_contamination_report.json)

### Standalone signal and limitations

The branch includes target brightness and match availability. The negative
class had a median of 13 neighbours within 63 arcsec, compared with 4 for
the positive class. Median target G magnitudes were 11.181 and 11.600,
respectively. These associations can reflect crowding and how targets were
selected, observed and vetted. TFOP may have used neighbour evidence when
assigning dispositions, so the features provide partly independent evidence.

The frozen splits group by TIC. Five exact Gaia DR3 IDs occur under multiple
TICs, leaving 6–10 grouped test rows per repeat whose exact Gaia ID also occurs
in training. The three time-forward tests contain zero such verified overlaps.
The experiment preserves the pre-registered splits. The cache also combines
402 original fields with 2,122 supplemental fields. The original queries had a
smaller outer radius and 22 of the reused fields hit the 400-source cap.

## Ticket 06 — Retrained Kepler light-curve branch

The retrained LightGBM model had higher headline scores than the historical
vetter. The columns use mean held-out fold metrics from five KIC-grouped folds
repeated ten times. Fold SD describes variation across folds.

| Metric | Historical v1.1 | Retrained v2 |
|---|---:|---:|
| KOIs / KIC stars | 205 / 169 | 1,380 / 1,184 |
| Accuracy (fold SD) | 82.92% (5.64 pp) | 85.77% (1.68 pp) |
| Macro-F1 | 0.8072 | 0.8382 |

The v2 mean out-of-fold probabilities across all ten repeats gave 85.72%
pooled accuracy and 0.8379 macro-F1. The new-cohort KIC bootstrap 95% intervals
were 83.71–87.57% and 0.8147–0.8586, respectively.

### Duration comparison

Each model's duration table uses mean out-of-fold probabilities from five
repeats. Brackets are Wilson 95% intervals over KOIs.

| Transit duration | Historical KOIs | Historical accuracy [95% CI] | Retrained KOIs | Retrained accuracy [95% CI] |
|---|---:|---:|---:|---:|
| Under 2 h | 18 | 77.8% [54.8%, 91.0%] | 220 | 83.6% [78.2%, 87.9%] |
| 2–4 h | 100 | 91.0% [83.8%, 95.2%] | 497 | 86.9% [83.7%, 89.6%] |
| Over 4 h | 87 | 78.2% [68.4%, 85.6%] | 663 | 86.1% [83.3%, 88.5%] |

Under two hours, v2 correctly classified 184 of 220 KOIs and recovered 67 of
81 Planet Transit labels (82.7%). The historical vetter recovered 9 of 10
(90.0%). The higher short-duration accuracy point estimate therefore comes
with a lower planet-recall point estimate and a much larger evaluation sample.

The historical and new cohorts differ in sampling and class mix. The
historical training-star list is unavailable, so the numbers support a
descriptive comparison of Kepler benchmarks. The new batch has no cross-matched
2MASS or Pan-STARRS colours. It fell below the approximately 3,000 labelled stars
required to consider a CNN. The shipped vetter remains in use and v2 is a
candidate for the later TESS evaluation.
[Experiment report](../../backend/app/ml/vet/lc_branch_v2_report.json)

## Ticket 08 — TESS light-curve transfer and fine-tuning

TOI-only had the highest ROC-AUC in every frozen protocol, both overall and
for transits under two hours. Each comparison uses identical covered rows
within a protocol. For time-forward training, the selected product had to be
observed and publicly released by the cutoff.

| Protocol | Test TOIs | TOI-only | Kepler transfer | TESS-only | Kepler then TESS |
|---|---:|---:|---:|---:|---:|
| Grouped CV | 2,268 | 0.9143 | 0.7371 | 0.8439 | 0.8297 |
| Train through 2020 | 887 | 0.7858 | 0.6980 | 0.6756 | 0.7069 |
| Train through 2021 | 390 | 0.8404 | 0.6404 | 0.6854 | 0.6931 |
| Train through 2022 | 150 | 0.8492 | 0.5869 | 0.6318 | 0.6393 |

Grouped TESS-only AUC was 0.0704 below TOI-only, with a paired 95% interval
of [−0.0878, −0.0533]. For the 660 grouped TOIs under two hours, TESS-only
reached 0.7936 versus 0.9275 for TOI-only, a difference of −0.1339
[−0.1673, −0.0992]. Both other Branch A models scored lower in that bin.

On the matched cohort, native two-minute TESS-only features changed grouped
AUC by −0.0164 [−0.0274, −0.0063] overall and −0.0024 [−0.0220, +0.0172]
under two hours. Every short-duration time-forward interval for the cadence
comparison included zero. In grouped CV the direct Kepler transfer had ECE
0.2273 and Brier 0.2730, compared with 0.0347 and 0.1599 for TESS-only.
No calibration fit was performed.

Coverage differed by disposition and creation year. Sector choice and
ephemerides were selected retrospectively, and TFOP dispositions may use the
same light curves. The report includes duration and observed-transit
breakdowns, the paired TIC bootstrap intervals, and the cohort exclusions.
[TESS experiment report](../../backend/app/ml/vet/lc_branch_tess_report.json) · [Coverage report](../../backend/app/ml/vet/tess_lc_coverage.json)
