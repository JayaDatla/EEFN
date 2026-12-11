# 12 Integration into the app (HUMAN ONLY)

Status: resolved
Type: task
Blocked by: 11
Gate: HUMAN ONLY. Do not start this ticket.
Spec: ../spec.md (read section 0 "HARD BOUNDARIES" first; edit only the allowed paths)

## Why this is locked
Integration touches `backend/app/api/**`, `backend/app/ml/predict.py`, the frontend and the docs, which are all out of bounds for the ML agent. A human decides whether to ship a score at all after reading `docs/ml/RESULTS.md`.

## What the human should decide
- Whether the independent model clears the TOI-only baseline with a CI above zero; if not, do not ship a probability.
- Show the score only as a labelled **second opinion**, beside the rule-based checks, never combined with them and never used to rank the queue (see EEFN's framing in `README.md`).
- Update `LIMITATIONS.md` with the new numbers and caveats.

## Answer

The requester decided on 2026-12-11 to close this ticket without shipping
either fusion score. A+B fell below TOI-only in every frozen protocol.
The models remain research artifacts. The app, queue order, API, and
existing vetting rules retain their current behaviour.
[Fusion results](../../../docs/ml/RESULTS.md)

## Comments

