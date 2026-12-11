# 03 Download Gaia neighbours for the labelled stars

Status: resolved
Type: task
Blocked by: 01
Gate: HUMAN APPROVAL (about 60 MB, about 2,000 queries to the ESA Gaia archive)
Spec: ../spec.md (read section 0 "HARD BOUNDARIES" first; edit only the allowed paths)

## Goal
Branch B can only be trained if neighbour data exists for the 2,524 labelled stars. Today it exists only for the 512 live stars.

## Before running: get approval
Write the estimate in Comments (stars still missing, expected size about 25 KB each) and wait for `APPROVED by <name> <date>`.

## Files
- `backend/validation/ml/fetch_neighbours_labelled.py` (new; may import `backend/app/science/sky.py` but must not edit it).
- Output: `backend/data/ml/neighbours/<tid>.json` (gitignored).
- `.gitignore`: append `backend/data/ml/` only.

## Steps
1. List the distinct `tid` and Gaia `source_id` from the labelled CSV. Skip stars already in `backend/data/sky_cache/<tic>/neighbours.json`.
2. For each remaining star, query the ESA Gaia archive TAP (`https://gea.esac.esa.int/tap-server/tap/sync`) for sources brighter than G=19 within 150 arcsec of the **TOI position** with a 30 arcsec margin for proper motion, then identify the target by its Gaia `source_id` (exact identity) instead of "nearest within 3 arcsec". Same JSON layout as `sky.py` plus a `target_source_id` set from the CSV.
3. Resumable (skip files that exist), 3-4 workers, a pause between requests, retries, a log. The ESA service answered in about 10 s per query on 2026-12-10; expect roughly 40-60 minutes in total. Never fake or fill a missing file.
4. Write `backend/app/ml/vet/neighbours_coverage.json`: how many labelled stars have neighbours, how many have a matched target.

## Acceptance
Coverage report shows at least 95% of the labelled stars with a neighbour file; the rest are listed. Re-running downloads nothing.

## Answer

The downloader uses the ESA Gaia Archive's
[`gaiadr3.gaia_source`](https://gea.esac.esa.int/archive/documentation/GDR3/Gaia_archive/chap_datamodel/sec_dm_main_source_catalogue/ssec_dm_gaia_source.html)
table for both steps. For identity recovery it queries integer IDs near each
rounded CSV value. It accepts a unique archive row consistent with the CSV's
G magnitude, parallax where present, and sky position, then keeps the archive's
full integer ID as a string. This recovered 2,520 IDs. All 387 identifiable
target IDs already present in the labelled overlap agreed exactly with that
lookup. Four labelled stars have insufficient CSV evidence for identity
recovery, including two in the download set.

Run `backend/validation/ml/fetch_neighbours_labelled.py --ids-only --workers 4`
first to reproduce the identity checkpoint. Run it again with `--workers 4` to
fetch the missing fields, or with `--coverage-only` to inspect saved files
without network access. Neighbour requests bundle independent cones with
`UNION ALL` and save each completed field atomically. New files retain the full
180 arcsec search radius (150 arcsec plus the specified margin). A source is
marked as the target only when its exact verified Gaia ID is in the cone.
Existing live cache files are reused as they were.

Downloaded all 2,122 missing fields in about 14 minutes using four workers.
The new files contain 273,156 Gaia sources and occupy 65,357,118 bytes.
With 402 reused files, coverage is 2,524 of 2,524 labelled stars (100%).
The fields contain 2,507 matched targets (2,120 new and 387 reused), with
two new fields lacking a verified target. The independent cache check
confirmed the source counts, magnitude and separation cuts, unique source IDs
and exact target flags in every new file. A normal rerun found zero missing
fields and produced the same report. All 28 vetting tests passed offline
on Python 3.13.

See [`neighbours_coverage.json`](../../../backend/app/ml/vet/neighbours_coverage.json)
for counts and the TIC IDs without verified matches. Downloaded data and the
identity checkpoint are gitignored under `backend/data/ml/`.

## Comments

- 2026-12-11 preflight (local files only). The labelled CSV contains 2,667 rows
  across 2,524 distinct TIC IDs. The live cache has 512 neighbour files, of
  which 402 overlap the labelled set (15.93% coverage). There are no supplemental
  files, leaving 2,122 stars missing. The 95% file coverage target requires
  at least 1,996 additional files.
- A full pass would make 2,122 initial TAP queries, plus retries. At the ticket's
  25 KB per field, the estimate is 53.05 MB. Existing neighbour JSON averages
  25.7 KB across all live fields and 26.8 KB across the labelled overlap, which
  projects to about 55–57 MB of saved JSON at the current search size. If a
  180 arcsec query retains the entire margin, uniform source density would
  put the cache-based projection at roughly 79–82 MB. Actual TAP response
  bytes and final file sizes depend on the archive format and field density.
  At the ticket's historical 10 seconds per query, idealized wall time is
  88 minutes with four workers or 118 minutes with three, before pauses and retries.
- All missing stars have TOI coordinates. Two lack a Gaia ID in the CSV. The
  other 2,120 IDs are written in scientific notation. Among 387 overlapping
  fields with both a CSV ID and a cached target ID, only seven agree exactly
  after decimal expansion. The cache uses positional matches, so disagreements
  alone do not establish misidentification. Some values agree only after
  binary-float rounding, which does not establish exact Gaia identity. An
  authoritative integer ID source is needed for the exact-match step.
- Download approval is pending. No requests were made to Gaia.
- APPROVED by Gubs2709 2026-12-11 (requester approval in chat).

