# 13 Prospective evaluation on the frozen snapshot

Status: open
Type: task
Blocked by: 12
Gate: Not before about April 2027 (needs at least 60 resolved TOIs)
Spec: ../spec.md (read section 0 "HARD BOUNDARIES" first; edit only the allowed paths)

## Goal
The only unbiased test: score the 108 unresolved TOIs registered on 2026-10-13 (`backend/app/ml/prospective/MANIFEST.json`, sha256 928b52d1...) with the **final, frozen** model, then compare with their eventual dispositions.

## Rules
- The model, thresholds and bands must be frozen and committed **before** the outcomes are read.
- Use `backend/validation/scripts/prospective_evaluate.py` as the reference for how the flags are evaluated; do not edit it.
- Report the result whatever it is, including that it may be disappointing.

## Answer

(Fill in when resolved: what you did, the report file paths, the numbers pasted from the report, anything surprising. Then set `Status: resolved` above and update the table in spec.md section 6.)

## Comments

