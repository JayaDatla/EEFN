# 05 Scale up the Kepler training set

Status: open
Type: task
Blocked by: 01
Gate: HUMAN APPROVAL (large download, size to be estimated first)
Spec: ../spec.md (read section 0 "HARD BOUNDARIES" first; edit only the allowed paths)

## Goal
The light-curve branch was trained on 205 KOIs. Several thousand labelled KOIs exist. More data is the most credible way to improve branch A.

## Before running: estimate and get approval
Count the labelled KOIs (confirmed + false positive) in the NASA Exoplanet Archive cumulative table, estimate bytes per star by downloading 5 stars and measuring, extrapolate, and write the estimate and disk needed in Comments. Wait for `APPROVED by <name> <date>`.

## Files
`backend/validation/ml/fetch_kepler_large.py` (read `backend/validation/scripts/fetch_real_kepler_dataset.py` first and **import from it, do not edit it**). Output under `backend/data/ml/kepler_large/` (gitignored). Never overwrite `backend/validation/data/real_kepler_training_set.npz` or the existing cache.

## Steps
1. Select KOIs with a clear label: CONFIRMED or FALSE POSITIVE, with the same class mapping used by the existing set (Planet Transit / Eclipsing Binary / Not Transit-Like from the false-positive flags). Record the mapping in a JSON next to the data.
2. Keep star ids (`kepid`) so the CV is grouped by star.
3. Resumable, polite, logged; record failures; never substitute synthetic data for a missing light curve.
4. Write `kepler_large_metadata.json` (counts per class, per duration bin: under 2 h, 2-4 h, over 4 h, because short transits were under-represented: 18 of 205).

## Acceptance
Counts reported; at least 1,000 labelled KOIs or a written explanation why not; short-transit (under 2 h) count reported.

## Answer

(Fill in when resolved: what you did, the report file paths, the numbers pasted from the report, anything surprising. Then set `Status: resolved` above and update the table in spec.md section 6.)

## Comments

- 2026-12-11 preflight. The tracked folded NPZ is 1,303,474 bytes and contains
  116 KOIs (32 planet, 45 eclipsing binary, 39 not transit-like). Its metadata
  has stellar temperature, radius and transit depth, with no `kepid` or raw
  cadences. The later vetter report records 205 KOIs from 169 stars, including
  18 transits under two hours. The corresponding raw and study caches are
  absent from this checkout and the checked local Lightkurve cache paths.
- The live [NASA cumulative KOI table](https://exoplanetarchive.ipac.caltech.edu/docs/PurposeOfKOITable.html)
  returned 2,748 confirmed KOIs and 4,839 false positives, or 7,587 KOIs on
  6,641 distinct KIC IDs. Reusing the existing fetcher's class predicates and
  requiring a positive period and duration, a transit epoch and a KIC ID
  gives 7,350 eligible KOIs on 6,431 stars. Counts are 2,730 planet, 3,416
  eclipsing binary and 1,204 not transit-like. The duration counts are 1,159
  under 2 h, 2,691 from 2–4 h inclusive, and 3,500 over 4 h. These are
  catalogue eligibility counts before checking light-curve availability and quality.
- Used [MAST public object listings](https://outerspace.stsci.edu/spaces/MASTDOCS/pages/183797545/Public%2BAWS%2BData)
  to read the archived long-cadence FITS byte sizes for five distinct KIC
  IDs, chosen in disjoint KIC ranges. No FITS downloads were performed.

  | KIC | Long-cadence files | Total bytes |
  |---|---:|---:|
  | 3342970 | 17 | 7,439,040 |
  | 5287983 | 13 | 5,783,040 |
  | 6032981 | 18 | 7,516,800 |
  | 8180063 | 17 | 7,439,040 |
  | 10797460 | 17 | 7,439,040 |

- At the five-star mean of 7.12 MB per star, an initial 1,200–1,500-star
  acquisition projects to 8.5–10.7 GB of FITS transfer. This leaves room
  for unavailable or unusable curves while aiming for at least 1,000
  usable KOIs. Reserve 12–15 GB if retaining the FITS and stitched arrays.
  The full 6,431-star pool projects to 45.8 GB of FITS transfer, with
  37–48 GB from extrapolating the sample minimum and maximum. That span
  shows sensitivity to the observed sizes in the five-star sample. Reserve about 60 GB
  if keeping originals and derived arrays. Two float64 arrays at up to
  roughly 1.2 MB per star would use up to about 1.8 GB for 1,500 stars
  or 7.7 GB for the full pool. D: had 99.5 GB free and C: had 138.8 GB
  free at preflight. The downloader should count unique KICs so multiple
  KOIs on one star share one download.
- Download approval is pending. The estimates use catalogue and object
  metadata only. No light curves were downloaded or fitted.

