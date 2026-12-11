# 07 TESS light curves for the labelled TOIs

Status: resolved
Type: task
Blocked by: 01
Gate: HUMAN APPROVAL (large download, likely tens of GB, estimate first)
Spec: ../spec.md (read section 0 "HARD BOUNDARIES" first; edit only the allowed paths)

## Goal
Branch A must be tested on TESS, where it is served. Today only 50 TOIs have been checked.

## Before running: estimate and get approval
Query MAST for the SPOC 2-minute light-curve product sizes for 20 random labelled TOIs, extrapolate to all, and write the estimate (GB, hours, disk) in Comments. Wait for `APPROVED by <name> <date>`. The "tens of GB" figure in the spec is an unverified guess.

## Files
`backend/validation/ml/fetch_tess_lc.py` (see `backend/validation/scripts/tess_transfer_check.py` for the existing approach; import, do not edit). Output `backend/data/ml/tess_lc/` (gitignored).

## Steps
1. For each labelled TOI, download the PDCSAP light curve for **one** sector (the one with the most transits covering the ephemeris; document the rule) rather than all sectors, unless the estimate shows room for more.
2. Record which TOIs have no 2-minute SPOC data (do not invent a light curve for them) and why.
3. Resumable, polite, logged.
4. Write `backend/app/ml/vet/tess_lc_coverage.json` (n with data, n without, by label, by year of `toi_created`).

## Acceptance
Coverage report. Note any bias: TOIs without 2-minute data may differ systematically (for example fainter stars) and must be reported, not ignored.

## Answer

Downloaded and verified 2,289 distinct two-minute SPOC products covering
2,390 of 2,667 labelled TOIs (89.61%). The other 277 had no matching
single-sector product. All selected products downloaded successfully.
The download totalled 4,875,560,640 FITS bytes and the gitignored native
cadence arrays occupy 632,530,032 bytes.

Sector selection maximizes complete predicted transit windows within the MAST
observation bounds, breaking ties by longer observation span and earlier
sector. For the 27 TOIs without a published period, only the documented event
can be counted. These files contribute to acquisition coverage. Ticket 08
requires a period to fold a curve. Siblings share identical selected products.
An independent enumeration verified every selected sector.

Coverage was 725/732 CP, 590/591 KP, 982/1,244 FP and 93/100 FA.
By creation year it ranged from 44/69 in 2025 to 4/4 in 2026. The median
TESS magnitude was 10.81645 with data and 10.9415 without data.
See [coverage report](../../../backend/app/ml/vet/tess_lc_coverage.json) for
all year counts and missing TOIs.

## Comments

- 2026-12-11 preflight. The checkout has the saved TESS transfer report
  (50 vetted TOIs and 7 recorded as having no light curve). The transfer
  evaluator's optional cache stores predictions, and its fetcher deletes
  temporary FITS files. Neither that cache nor any reusable TESS cadence
  arrays or FITS files were found in the checkout or the checked local
  MAST and Lightkurve cache locations.
- Sampled 20 labelled TOI rows with Python `random.Random(42).sample` in
  repository CSV order. They represent 20 distinct TICs. The full frozen
  catalogue has 2,667 labelled TOIs on 2,524 TICs. Queried the
  [MAST observation and product metadata](https://mast.stsci.edu/api/v0/_services.html)
  for public, single-sector TESS SPOC 120-second science light curves, and
  the NASA TOI table for transit epochs. Counted each TIC-sector once.
  Nineteen TOIs had matching products (12/12 CP or KP and 7/8 FP or FA).
  The missing sample was TOI 1562.01, TIC 249862365 (FP, Tmag 9.10).
  The small sample gives a planning estimate. The acquisition coverage
  report should check availability by disposition, creation year and Tmag.
- For each available sample, ranked sectors by the number of complete
  predicted transit windows inside the MAST observation start and end
  bounds, using that TOI's epoch, orbital period and duration. Broke ties
  by longer observation span and then earlier sector. The resulting
  19 files total 40,236,480 bytes. Their mean is 2.12 MB including a
  3.96 MB extended-sector product, with a 2.04 MB median and a 1.90 MB
  minimum. The predicted counts use sector bounds and may overcount
  transits lost to cadence gaps and quality cuts.
- Extrapolating the full sample, with zero bytes for the missing product,
  gives **5.08–5.37 GB of FITS transfer** for the one-sector acquisition.
  The lower estimate reuses one sector per TIC and the upper estimate
  allows each sibling TOI to choose its own sector. The empirical
  resampling interval for the per-TOI projection is 4.57–6.14 GB.
  Identical TIC-sector files can be shared. Reserving **10 GB** covers
  the projected FITS, roughly 1–2 GB of native-cadence time and flux
  arrays, temporary files and logs. D: had **98.4 GB free**. At a
  planning rate of 5 MB/s, file transfer takes about 17–18 minutes.
  Budget **0.5–1.5 hours** including product lookups, pauses, parsing
  and retries. TESS download throughput has yet to be measured.
- As a comparison, all 147 matching sector products in the 20-TOI
  sample total 285,364,800 bytes. Acquiring every sector projects to
  roughly **36–38 GB of FITS transfer**, before derived arrays.
  One selected sector per TOI is the current estimate and acquisition
  plan. Retain the selected sector and observation dates for the later
  time-forward evaluation.
- Download approval is pending. Used catalogue and product metadata
  only. No light-curve FITS bodies were requested.
- APPROVED by Gubs2709 2026-12-11 (requester approval in chat for one sector per labelled TOI).

