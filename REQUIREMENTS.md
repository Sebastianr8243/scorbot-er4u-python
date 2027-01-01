# OpenScorbot requirements
Status: draft (not baselined; the supervisor approves or edits before it becomes baseline v1)

## Goal
Supervised Python control of the Intelitek ScorBot ER-4U through its original Controller-USB, for the lab owner and the agents working with them: connect, read state, home and make small joint moves safely, with every claim about the real arm backed by a bench log. Offline tools, simulators and tests never touch the hardware.

Rows are drawn from the safety invariants in `CONTRIBUTING.md` and the hazards in `design/SAFETY_CASE.md (in git history)`; if a row and `CONTRIBUTING.md` disagree, raise it as a change, do not pick one quietly. `pytest` below means `python -m pytest` in the project environment (`uv sync --locked --extra windows --extra test --extra planning`).

## Requirements

### Must never happen
| ID | Type | Statement | Check |
|---|---|---|---|
| R01 | SHALL NOT | A test, simulator or CI run opens USB or moves the arm. Importing the SDK loads no USB module. | test: `pytest tests/test_simulated.py -k test_import_loads_no_usb_and_leaves_sys_path_alone`. Partial: no test-time guard blocks a deliberate USB call, so also review: a reader checks any new test or script for `connect()` without `--simulate` |
| R02 | SHALL NOT | Any code, doc or name calls `disable()` or `request_stop()` an emergency stop. | test: `pytest tests/test_software_stop.py -k not_an_emergency_stop` |
| R03 | SHALL NOT | The SDK sends motion after any fault has latched the session. | test: `pytest tests/test_simulated.py -k test_every_fault_kind_latches_the_session` |
| R04 | SHALL NOT | `jog_joint` moves a wrist joint, and the wrist roll is never jogged. The only wrist moves are the approved exceptions in `CONTRIBUTING.md` (the vendor home). | test: `pytest tests/test_arm_control.py -k test_wrist_jog_rejected_without_queuing_motion` |
| R05 | SHALL NOT | A single SDK jog exceeds 5 degrees, or a speed outside 1 to 20 is accepted. | test: `pytest tests/test_arm_control.py -k test_jog_ceiling_cannot_be_raised_past_five_degrees` |
| R06 | SHALL NOT | `home()` runs without `start_position_confirmed=True`, with motors disabled, or with a home-switch byte of 32 or more. | removed 2026-12-31 with `home()`; `vendor_home()` refuses disabled motors and such a switch byte: `pytest tests/test_vendor_home_robot.py -k GateTests` |
| R07 | SHALL NOT | Real and simulated data share one session. | test: `pytest tests/test_session.py -k rejected_in` |
| R08 | SHALL NOT | Calibration is built from vendor-display (SCORBASE) readings. | test: `pytest tests/test_arm_control.py -k test_vendor_display_cannot_validate_calibration` |
| R09 | SHALL NOT | A packet is built or sent whose bytes or sequence the legacy code never sent without a capture or recorded vendor-DLL evidence (`CONTRIBUTING.md`, second invariant). | review: for any change under `openScorbot/` or the vendor-home bytes, a reviewer compares the hash from `scorbot/provenance.py:motion_source_sha256` before and after and reads the cited evidence |
| R10 | SHALL NOT | Intelitek manuals, `USBC.dll`, or its decompiled output are committed. | script: `git ls-files references \| grep -i -E "pdf\|dll"` prints nothing; `git ls-files \| grep -i usbc.dll` prints nothing |
| R11 | SHALL NOT | `USBC.dll` is loaded by any code in this repository (the vendor-DLL tools live in the stack1 repository). | review: `grep -rn "USBC" --include=*.py` shows no loader |
| R25 | SHALL NOT | A stream target leads the arm by more than the jog ceiling (5 degrees) before the session faults. | test: `pytest tests_extra -k stream` (not yet checked that a lead-limit test exists) |
| R26 | SHALL NOT | `scripts/arm.py` offers a jog larger than 1 degree: `--jog` is a fixed +1 degree and back, with no step-size option. | observable: `python scripts\arm.py --simulate --jog --delta 2 --logs rehearsal` refuses with a usage error (exit 2) before connecting and writes no log |

### Must work
| ID | Type | Statement | Check |
|---|---|---|---|
| R12 | SHALL | The no-hardware gate suite passes with no failures in under 2 minutes on the lab PC. | script: `python -m pytest -n 2 tests`; exit 0, failures 0, wall time under 120 s |
| R13 | SHALL | Encoder count differences are taken with the 65535 wrap, so a move across 0/65535 settles. | test: `pytest tests/test_settle_seam.py` |
| R14 | SHALL | The motion code path is fingerprinted into every lab log, so a log shows which code produced it. | test: `pytest tests/test_provenance.py` |
| R15 | SHALL | The shoulder is refused a jog past its joint limit above home. | test: `pytest tests/test_arm_control.py -k test_shoulder_jogs_stop_short_of_the_joint_limit_above_home` |
| R17 | SHALL | Every simulated rehearsal output says SIMULATED. | script: `python scripts\arm.py --simulate --logs rehearsal` prints `SIMULATED:` on its first line (and `SIMULATED STOPPED` on a stop), and its log is named `arm-simulated-*.jsonl` |

### Lab procedure (checked at the bench)
| ID | Type | Statement | Check |
|---|---|---|---|
| R18 | SHALL | The first arm motion by our own code is a 1 degree step, with one person's hand on the physical emergency stop and the arm path clear. | observable: visit B log shows the first `motion` row with `delta` of 1 degree or less, and the lab card records the stop operator's initials |
| R19 | SHALL | The vendor stack is recorded with USBPcap, and the hand-sweep report is read, before our own vendor home runs on the arm. | observable: `lab/VISIT_A_AGENT_CHECKLIST.md (in git history)` steps all ticked, the capture file and `hand_sweep_report.py` output saved under `evidence/ (in git history)` |
| R20 | SHALL | If the hand sweep shows the wrist roll switch narrower than about 750 counts, the supervisor is told before any vendor home. | observable: the report's NOTE line is quoted in the visit record and the supervisor's reply is noted |

### Documentation
| ID | Type | Statement | Check |
|---|---|---|---|
| R21 | SHALL | Every claim about the real arm says "unverified" unless a bench log backs it. | review: a reviewer spot-checks 5 hardware claims in `docs/STATUS.md` and the PR |
| R22 | SHALL | Each piece of work that changes behaviour, evidence, a requirement or a hazard has a report in `reports/ (in git history)`, with its row in `INDEX.md` and `STATUS.md` updated in the same commit. | observable: `git diff --stat origin/main` for the PR lists a new `reports/R (in git history)-*.md`, `reports/INDEX.md (in git history)` and `docs/STATUS.md` |
| R23 | SHALL | A report states what was run and printed; a check that was not run is written as "not run". | review: a reviewer re-runs two commands from the report's Verification table and matches the result |

## Out of scope
- Cartesian or millimetre-target motion on the arm (removed 2026-10-08).
- Autonomous or unattended operation; a controller-independent emergency stop in software.
- Any claim that `disable()` or `request_stop()` stops the arm.
- A GUI front end (the original PyQt GUI was removed in #290).
- A certification claim (ISO 10218, IEC 61508 and similar); `SAFETY_CASE.md` says it is not one.
- Calibrated absolute moves before a validated physical calibration exists.

## Assumptions
- The physical emergency stop is the only authoritative stop (`SAFETY_CASE.md` A3).
- The arm starts near its home pose and the base is secured (A5).
- Exactly one program owns the controller; Intelitek software is closed (A4).
- Manual values and vendor-DLL numbers are priors, not measurements of this arm.
- The legacy bytes are accepted by the controller (one idle run, 2026-09-29).
- The controller's communication-failure motor shutdown exists as the manual says (never observed, HZ-16).

## Open questions
- R12: the gate ran 1011 passed in 67 s on the development PC on 2026-10-13 (`CONTRIBUTING.md` says about 645; stale). Confirm the lab PC is as fast.
- R25: check not run yet. R17, R26: the rewritten checks ran on the simulator 2026-12-09 and passed (first line `SIMULATED: ...`; `--delta 2` gave `unrecognized arguments`, exit 2).

Decided 2026-10-13: "near home" confirmation stays lab procedure; shoulder bound stays as the vendor has it; stream lead rule is its own row (R25), the 5 degree jog rule stays R05.

## Change log
- 2026-10-13 draft written from `CONTRIBUTING.md`, `SAFETY_CASE.md` and `STATUS.md`; no row approved yet.
- 2026-10-13 R24 added after an independent check (it raised the Open questions above); not yet a go.
- 2026-10-13 R25, R26 added; open questions answered as above. Still draft: not yet baselined.
- 2026-10-20 R11 widened to every `tools/usbc_*` tool, with no agent restriction; the hardware switch, typed words and acknowledge flags were removed. `requirements/hardware-gate.md (in git history)` is retired.
- 2026-10-20 R11 lists `usbc_server` (the arm API's DLL session, `docs/requirements/arm-api.md`); approved with the arm API plan.
- 2026-12-10 R11: no loader left here; Stack 1 moved to https://github.com/Sebastianr8243/scorbot-er4u-stack1 (#292).
- 2026-11-05 R16 and R24 removed with the inch home, the pre-home move and the park (issue #189, cut A); R04 no longer names the coupled-move exception.
- 2026-12-09 R17 and R26 rewritten against `scripts/arm.py`: `python -m scorbot.lab` and `examples/bench_joint.py` were removed (2026-12, tool removed). R17's check no longer requires SIMULATED on every status line, only on the first line, on a stop and in the log name, which is what `arm.py` prints.
