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
