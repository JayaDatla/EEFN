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

## Ticket 09 — Light-curve and Gaia fusion

The independent stack (A+B) trailed TOI-only on every split. The full stack
(A+B+C) recovered that gap and beat the catalog reference in grouped CV,
while its point estimate fell below the catalog reference at all three
forward cutoffs. Keep both scores out of the app on this evidence.
Catalog features overlap with evidence used for TFOP dispositions. Label
circularity probably explains part of the gain over A+B, and this experiment
cannot establish how much of the gain it explains.

| Protocol | Full minus A+B | A+B minus TOI-only | Full minus catalog |
|---|---:|---:|---:|
| Grouped | 0.0653 [0.0549, 0.0769] | -0.0390 [-0.0549, -0.0234] | 0.0199 [0.0136, 0.0264] |
| 2020 | 0.1076 [0.0827, 0.1335] | -0.0877 [-0.1250, -0.0494] | -0.0018 [-0.0169, 0.0145] |
| 2021 | 0.1328 [0.0946, 0.1725] | -0.1468 [-0.2024, -0.0918] | -0.0196 [-0.0424, 0.0033] |
| 2022 | 0.1567 [0.0899, 0.2278] | -0.2026 [-0.3060, -0.1029] | -0.0370 [-0.0841, 0.0100] |

Brackets give paired 95% TIC-bootstrap intervals for ROC-AUC differences.
The frozen, covered test sets contain 2,268 grouped, 887, 390 and 150 TOIs,
respectively. Removing A increased the point estimate at every forward
cutoff. The paired intervals for those A ablations included zero.

| Protocol | Model | ROC-AUC [95% CI] | PR-AUC [95% CI] | Brier [95% CI] |
|---|---|---:|---:|---:|
| Grouped | TOI-only | 0.9143 [0.9022, 0.9250] | 0.9164 [0.9002, 0.9299] | 0.1125 [0.1044, 0.1212] |
| Grouped | Catalog (C) | 0.9207 [0.9089, 0.9316] | 0.9194 [0.9028, 0.9341] | 0.1073 [0.0991, 0.1159] |
| Grouped | A+B | 0.8753 [0.8602, 0.8893] | 0.8825 [0.8631, 0.9004] | 0.1422 [0.1342, 0.1505] |
| Grouped | A+B+C | 0.9406 [0.9308, 0.9495] | 0.9410 [0.9259, 0.9542] | 0.0941 [0.0865, 0.1020] |
| Grouped | B+C | 0.9276 [0.9165, 0.9383] | 0.9266 [0.9105, 0.9415] | 0.1033 [0.0951, 0.1116] |
| Grouped | A+C | 0.9344 [0.9242, 0.9437] | 0.9343 [0.9195, 0.9480] | 0.0996 [0.0923, 0.1077] |
| Grouped | A+B (drop C) | 0.8753 [0.8602, 0.8893] | 0.8825 [0.8631, 0.9004] | 0.1422 [0.1342, 0.1505] |
| 2020 | TOI-only | 0.7858 [0.7551, 0.8172] | 0.8049 [0.7652, 0.8431] | 0.2066 [0.1874, 0.2264] |
| 2020 | Catalog (C) | 0.8076 [0.7779, 0.8355] | 0.8123 [0.7709, 0.8522] | 0.1858 [0.1682, 0.2043] |
| 2020 | A+B | 0.6981 [0.6636, 0.7330] | 0.7327 [0.6878, 0.7766] | 0.2256 [0.2125, 0.2389] |
| 2020 | A+B+C | 0.8058 [0.7774, 0.8343] | 0.8128 [0.7723, 0.8518] | 0.1823 [0.1681, 0.1967] |
| 2020 | B+C | 0.8165 [0.7874, 0.8437] | 0.8253 [0.7861, 0.8628] | 0.1772 [0.1641, 0.1915] |
| 2020 | A+C | 0.7998 [0.7708, 0.8289] | 0.7998 [0.7584, 0.8411] | 0.1851 [0.1706, 0.1999] |
| 2020 | A+B (drop C) | 0.6981 [0.6636, 0.7330] | 0.7327 [0.6878, 0.7766] | 0.2256 [0.2125, 0.2389] |
| 2021 | TOI-only | 0.8404 [0.7954, 0.8802] | 0.9123 [0.8796, 0.9411] | 0.1957 [0.1661, 0.2253] |
| 2021 | Catalog (C) | 0.8460 [0.7998, 0.8875] | 0.9031 [0.8588, 0.9418] | 0.1747 [0.1465, 0.2077] |
| 2021 | A+B | 0.6936 [0.6343, 0.7502] | 0.7994 [0.7413, 0.8556] | 0.2432 [0.2159, 0.2694] |
| 2021 | A+B+C | 0.8264 [0.7775, 0.8709] | 0.8811 [0.8324, 0.9285] | 0.1787 [0.1537, 0.2063] |
| 2021 | B+C | 0.8350 [0.7855, 0.8809] | 0.8868 [0.8368, 0.9300] | 0.1720 [0.1461, 0.2010] |
| 2021 | A+C | 0.8280 [0.7808, 0.8693] | 0.8837 [0.8363, 0.9311] | 0.1818 [0.1560, 0.2108] |
| 2021 | A+B (drop C) | 0.6936 [0.6343, 0.7502] | 0.7994 [0.7413, 0.8556] | 0.2432 [0.2159, 0.2694] |
| 2022 | TOI-only | 0.8492 [0.7687, 0.9201] | 0.9233 [0.8714, 0.9654] | 0.1536 [0.1175, 0.1907] |
| 2022 | Catalog (C) | 0.8404 [0.7647, 0.9068] | 0.9284 [0.8821, 0.9648] | 0.1710 [0.1274, 0.2174] |
| 2022 | A+B | 0.6466 [0.5476, 0.7468] | 0.8219 [0.7458, 0.8948] | 0.2623 [0.2164, 0.3074] |
| 2022 | A+B+C | 0.8034 [0.7198, 0.8811] | 0.8911 [0.8197, 0.9531] | 0.1876 [0.1458, 0.2316] |
| 2022 | B+C | 0.8307 [0.7477, 0.9077] | 0.9145 [0.8550, 0.9619] | 0.1717 [0.1314, 0.2143] |
| 2022 | A+C | 0.8031 [0.7222, 0.8768] | 0.9045 [0.8435, 0.9546] | 0.1854 [0.1447, 0.2289] |
| 2022 | A+B (drop C) | 0.6466 [0.5476, 0.7468] | 0.8219 [0.7458, 0.8948] | 0.2623 [0.2164, 0.3074] |

Each branch produces inner out-of-fold scores for the regularized logistic
stack. Outer test TICs stay outside both fits. Intervals on the absolute
metrics resample the covered test TICs. These remain retrospective archive
comparisons on the subset with usable light curves.
[Fusion report](../../backend/app/ml/vet/fusion_report.json)

## Ticket 10 — Calibration and abstention

Sigmoid met the forward calibration gate for A+B. Neither method met it
for A+B+C. In the 2020 full-stack test, sigmoid lowered Brier from 0.1971
to 0.1963 and increased ECE from 0.0656 to 0.0677. Isotonic worsened both
metrics for both stacks at that cutoff. Retain raw scores as the full-stack
reference. The experimental deployment recommendation from Ticket 09 stands.

| Protocol | Stack | Raw Brier / ECE | Isotonic Brier / ECE | Sigmoid Brier / ECE |
|---|---|---:|---:|---:|
| Grouped | A+B | 0.1442 / 0.0341 | 0.1439 / 0.0176 | 0.1435 / 0.0258 |
| Grouped | A+B+C | 0.0959 / 0.0271 | 0.0956 / 0.0074 | 0.0953 / 0.0141 |
| 2020 | A+B | 0.2359 / 0.0977 | 0.2437 / 0.1022 | 0.2304 / 0.0744 |
| 2020 | A+B+C | 0.1971 / 0.0656 | 0.2056 / 0.0896 | 0.1964 / 0.0677 |
| 2021 | A+B | 0.2693 / 0.2599 | 0.2355 / 0.1727 | 0.2227 / 0.1552 |
| 2021 | A+B+C | 0.1882 / 0.1881 | 0.1595 / 0.0946 | 0.1562 / 0.0894 |
| 2022 | A+B | 0.3013 / 0.3048 | 0.2173 / 0.1246 | 0.1971 / 0.1134 |
| 2022 | A+B+C | 0.2319 / 0.2450 | 0.1650 / 0.0654 | 0.1560 / 0.0471 |

Each entry below gives the share abstained and the accuracy among answered
cases. Bands are fixed before evaluation. An abstention band can lower
answered accuracy on some cohorts, including A+B on the 2022 split at
0.35–0.65.

| Protocol | Score | No band | 0.40–0.60 | 0.35–0.65 | 0.25–0.75 |
|---|---|---:|---:|---:|---:|
| Grouped | A+B sigmoid | 0.0% / 78.8% | 15.5% / 83.2% | 22.4% / 85.6% | 37.7% / 89.3% |
| Grouped | A+B+C raw | 0.0% / 86.7% | 8.6% / 89.8% | 11.9% / 90.9% | 22.1% / 93.5% |
| 2020 | A+B sigmoid | 0.0% / 62.1% | 21.1% / 64.3% | 33.8% / 67.3% | 68.0% / 77.8% |
| 2020 | A+B+C raw | 0.0% / 69.9% | 19.4% / 73.7% | 29.9% / 75.9% | 50.5% / 80.0% |
| 2021 | A+B sigmoid | 0.0% / 69.0% | 15.1% / 71.0% | 21.3% / 71.3% | 35.9% / 73.6% |
| 2021 | A+B+C raw | 0.0% / 75.6% | 11.0% / 74.4% | 17.4% / 76.1% | 32.8% / 79.4% |
| 2022 | A+B sigmoid | 0.0% / 75.3% | 19.3% / 74.4% | 30.7% / 73.1% | 46.0% / 81.5% |
| 2022 | A+B+C raw | 0.0% / 68.0% | 11.3% / 69.2% | 16.7% / 70.4% | 36.7% / 71.6% |

The matched raw control uses the same stack as each calibrator. The stack
fits without the calibration TICs. Calibration then uses their held-out
predictions, with a training-side holdout from the latest TOI dates on
forward tests. Counts, 10-bin reliability data, all three score variants
and A–F grade-band false-positive fractions are in the report.
[Calibration report](../../backend/app/ml/vet/calibration_report.json)

## Ticket 11 — Explanation stability

LightGBM provides TreeSHAP contributions for each branch. The explanation
propagates them through the branch probability links and the logistic stack
to reconstruct the raw fusion score. The branch share is its sum of absolute
feature contributions divided by the total across all branches.

| Stack | Median Spearman rho | Middle 50% | Mean shared top-five features |
|---|---:|---:|---:|
| Light curve + Gaia | 0.586 | 0.488–0.694 | 2.94 |
| Full stack | 0.641 | 0.570–0.698 | 3.03 |

Two independent TIC-bootstrap refits were compared on the same 452 held-out
TOIs from the first frozen grouped fold. The rankings showed partial agreement
and the typical row shared three top-five features for both stacks. Local
attributions describe the fitted models' associations. Catalog features
can reflect previous human vetting, and a large attribution does not establish
a physical cause. [Stability report](../../backend/app/ml/vet/explanation_stability_report.json)

## Remaining gates

The requester closed Ticket 12 without shipping either fusion score. The
independent stack missed its baseline gate in Ticket 09.

For Ticket 13, the research-only light curve + Gaia stack and its sigmoid
calibrator are frozen. The policy fixes the 0.50 classification threshold
and the 0.35–0.65 unsure band, and requires evidence provenance dated by
the freeze. The cohort registration predates the model freeze. A future
report must distinguish outcomes documented after this freeze when drawing
prospective conclusions. Analysis awaits April 2027 and at least 60 resolved
TOIs. [Frozen scoring policy](../../backend/app/ml/vet/prospective_fusion_policy.json)
