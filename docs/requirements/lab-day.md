# One-command lab day requirements
Status: baseline v3 2026-11-12 (issue #236, T's empty-at-once finding); retired 2026-12: `scripts/lab_day.py` and `scripts/bring_up.py` were removed, `scripts/arm.py` replaces step G

## Goal
Run T, S, P and G in order with a dated index for the record sheet. G includes a supervised low-speed
velocity jog per arm axis; physical-arm behavior remains unverified.

## Requirements
| ID | Type | Statement | Check |
|---|---|---|---|
| LD01 | SHALL | With `--velocity-jog`, bring-up jogs base, shoulder and elbow at manual speed +5 then -5, each for 0.3 s with renewal and stop, after the degree jog and before any stream. | removed 2026-12 with `scripts/lab_day.py` and `scripts/bring_up.py` (their tests went with them) |
| LD02 | SHALL | Real velocity jogs require exact JOG per axis; a decline logs and skips that axis. Simulated jogs ask nothing; without the flag there are no velocity jogs. | removed 2026-12 with `scripts/lab_day.py` and `scripts/bring_up.py` (their tests went with them) |
| LD03 | SHALL | G forwards the velocity flag in the selected mode; a day writes flushed UTC start, step and end rows with source labels, options, problems and relative log paths in one dated folder. | removed 2026-12 with `scripts/lab_day.py` and `scripts/bring_up.py` (their tests went with them) |
| LD04 | SHALL | Declining GO skips and continues; failure stops immediately, and so does a finding (LD12). Exit is 1 for failure, otherwise 4 for a finding, otherwise 3 for a declined GO or a skip inside G, otherwise 0; print the sheet command at a normal end. | removed 2026-12 with `scripts/lab_day.py` and `scripts/bring_up.py` (their tests went with them) |
| LD05 | SHALL | The sheet loads each indexed log once, reports missing files and mixed sources, and prints step results and signed velocity counts or skipped/missing jogs. For each axis it uses the last file with a positive-speed end row, pairing that first out row only with the first later negative-speed end row in the same file. | test: `tests_extra/test_lab_sheet.py` (the sheet rows); the index and jog pairing tests were removed 2026-12 with `scripts/lab_day.py` |
| LD06 | SHALL NOT | Implementation or verification opens USB, imports `usb`, changes tests, adds dependencies or changes SDK motion behavior. | review: edited files and simulator-only verification commands |
| LD07 | SHALL | T on WinUSB or in simulation, and S in simulation, record n/a with the printed reason as a problem; n/a does not change the exit code, and a day with only n/a and pass still says all steps passed. | removed 2026-12 with `scripts/lab_day.py` and `scripts/bring_up.py` (their tests went with them) |
| LD08 | SHALL | A velocity jog whose reason after stop is not stop fails bring-up, naming the axis and reason. | removed 2026-12 with `scripts/lab_day.py` and `scripts/bring_up.py` (their tests went with them) |
| LD09 | SHALL | G records a skipped list (empty when none) from step_skipped names in every listed bring-up log and prints SKIPPED inside G when any exist. | removed 2026-12 with `scripts/lab_day.py` and `scripts/bring_up.py` (their tests went with them) |
| LD10 | SHALL | Every started index ends with lab_day_end; KeyboardInterrupt or EOFError at a prompt or in a step records exit 130 and interrupted true, then propagates the interruption. | removed 2026-12 with `scripts/lab_day.py` and `scripts/bring_up.py` (their tests went with them) |
| LD11 | SHALL NOT | The sheet loads an index-listed path whose resolved location is outside the index folder, including parent traversal, absolute paths outside it and symlinks outside it; each refusal reports the index name and listed path as outside the lab-day folder. | test removed 2026-12 with `scripts/lab_day.py`; the refusal is still in `scripts/lab_sheet.py` |

| LD12 | SHALL | `read_timeout_check.py` passes only a TimeoutError in 4 to 6 s (exit 0). A link error from empty reads in under 1 s prints one FINDING line ("driver returned no bytes at once; the link is not proven dead, run the probe") and exits 4; anything else fails (exit 1). T writes nothing to the controller. Lab day records exit 4 from T as result `finding`, stops, exits 4, and prints the probe command and `--from S`. | test: `tests/test_read_timeout_check.py` (pass, out of range, empty at once, slow link error); the lab-day half was removed 2026-12 with `scripts/lab_day.py` |

## Out of scope
- Real arm trials, SDK or protocol changes, new dependencies, git operations.

## Assumptions
- Existing SDK jog handles own the motion safeguards and JSONL motion rows.
- Values from logs are operator leads, not physical-motion or calibration claims.

## Open questions
- None for implementation; velocity jogs remain unverified on the arm.

## Change log
- 2026-11-05 Baseline from the approved issue #166 brief and its existing tests.
- 2026-11-05 v2: the review-fix brief (approved through mission control) approves LD04-LD05 revisions and LD07-LD11 for n/a, early jog endings, skips inside G, interrupts and folder-only index loading.
- 2026-11-12 v3: issue #236 (approved through mission control) adds LD12, T's empty-at-once finding seen on the lab PC, and revises LD04 for exit 4. The issue asked for exit 3; mission control moved it to 4 because lab_day already uses 3 for skips.
- 2026-12-09 Retired with `scripts/lab_day.py` and `scripts/bring_up.py`. LD05 (sheet rows), LD11 and LD12 (`read_timeout_check.py`) still describe live code; the other rows are history.

## Verification (2026-11-05)
| IDs | Result | Evidence |
|---|---|---|
| LD01-LD05, LD07-LD11 | pass | Requested four-file pytest run: 71 passed, 13 subtests passed in 57.33s; tests unchanged. Includes the complete simulated day, n/a results, skipped jog propagation, interrupt end rows, folder traversal refusal and per-file jog pairing. Path resolution also covers absolute paths and symlinks outside the folder by inspection. |
| LD06 | pass | Changes confined to lab scripts and documentation; no USB access or imports, SDK changes, dependencies or git operations. Tests use simulated robots or injected runners. |

Requested Ruff check (`scripts tests tests_extra`): All checks passed!

Physical-arm velocity jogs remain unverified.
