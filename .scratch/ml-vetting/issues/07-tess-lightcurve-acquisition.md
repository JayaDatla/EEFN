# 07 TESS light curves for the labelled TOIs

Status: open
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

(Fill in when resolved: what you did, the report file paths, the numbers pasted from the report, anything surprising. Then set `Status: resolved` above and update the table in spec.md section 6.)

## Comments

