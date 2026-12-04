# Project status

**As of 2026-12-03, branch `stack2` (through PR #245).** One page: what works, how well we know it, what is in the way. Old reports: `reports/INDEX.md (in git history)`. Update this page whenever a result changes a row.

**Goal:** our own Python code (Stack 2, no vendor DLL) drives the Intelitek ScorBot ER-4U through its original controller, so LeRobot can record demos and run VLA policies on it as a teaching tool. Decided 2026-10-31.

**In one paragraph:** there are two stacks (map: root `CONTRIBUTING.md`, "Layers"). **Stack 1** drives Intelitek's own `USBC.dll` from Python (`tools/usbc_*`); its vendor Home ran on the real arm on 2026-10-20 (Home OK in 134 s, order 2, 3, 5, 4, 1, 6; log in the private repo). The arm server and Python API (`tools/usbc_server`, `scorbot/bridge.py`) are built on Stack 1 and ran end to end on the lab DLL against a fake controller, but not yet on the arm. **Stack 2** is our own USB protocol (`scorbot.Scorbot`, `openScorbot`) and the main path: its vendor-Home port now sends the lab DLL's commands in the DLL's order on a fake controller, and its whole bring-up passes there, but its one real home attempt (2026-10-06, the older legacy home) failed after 4.2 s. Lab visits on 2026-11-12 and 2026-11-13; the bench logs from those visits are not yet in any repository, so their results below are from issue and PR text only (#236, #237, #239, #244) and stay unverified. Stack 1 is the backup.

2026-11-05 cut B (issue #190): the velocity jog no longer uses the source-model window; every motion path has the one vendor limit. 2026-11-03 desk change: Stack 2 jogs, joint moves, streams and PolicyArm use the vendor limit (USBC.dll EncLimit / ROB_4u.INI), not measured. Vendor Home establishes the required zero; extra travel caps default to None. Requirements: [one-limit](requirements/one-limit.md). No arm run.

## Evidence scale

| Level | Meaning |
|---|---|
| E0 | Idea or note, no design |
| E1 | Designed: a spec or doc exists, no code |
| E2 | Built, with unit tests, no hardware and no outside reference |
| E3 | Checked against an outside reference without the arm (vendor DLL on a fake controller, the ULPGC thesis capture, vendor disassembly) |
| E4 | Ran on the real arm once, result recorded in a log |
| E5 | Ran on the real arm repeatedly and the behaviour is understood |

"Reviewed" is a separate column: yes means two independent reviews found nothing open; it never raises the level. A simulator run is E2, never more.

## Stack 1: vendor DLL (the backup, and the only path that has moved the arm)

| Capability | Level | Reviewed | Proof | What is in the way |
|---|---|---|---|---|
| Vendor Home (`tools/usbc_home`) | E4 | no | 2026-10-20 run log, private repo; lab Par files match `protocol/VENDOR_HOMING_TRACE.md` | Ran once |
| Arm server + Python API (`tools/usbc_server`, `scorbot/bridge.py`) | E3 | no | `tests_extra/test_usbc_server.py`; desk run on the lab DLL build against `tools/usbc_fake`, 2026-10-20 ([`requirements/arm-api.md`](requirements/arm-api.md)) | First lab run; independent review before merge |
| Relative point move (`move_by`, `tools/usbc_move`) | E3 | no | Desk run above (a 10 mm move read back as 9,996 units) | Physical mm scale unmeasured (`examples/arm_characterise.py`) |
| Absolute move (`move_to`) inside the measured box | E3 | no | Desk run above | Absolute Teach never ran on the arm |
| Gripper, speed (`OpenGripper`, `CloseGripper`, `Speed`) | E3 | no | Desk run above; names from the lab DLL's export table | Never ran on the arm |
| Joint jog (`tools/usbc_jog`) | E2 | no (one review) | `tests_extra/` | Axis numbers not confirmed on the arm |
| Characterise, pick-and-place (`examples/`) | E2 | no | `tests_extra/test_arm_api.py` | Needs the arm and a printed mm grid mat |

## Stack 2: own USB protocol (the main path)

| Capability | Level | Reviewed | Proof | What is in the way |
|---|---|---|---|---|
| Connect, handshake, raw state read | E4 | no | `evidence/2026-09-29-idle-capture-handoff.md (in git history)` | Only one idle capture; 2026-11-12: probe read 200 of 200 replies, median gap 16 ms (issue #237 text; log not committed) |
| Legacy home | E4 (failed) | no | `evidence/2026-10-06-lab-logs/ANALYSIS.md (in git history)` | Failed at 4.2 s |
| Vendor-home port (`scorbot/vendor_home.py`) | E3 | no (gripper end changed 2026-10-31; 3 review rounds, the last still open on ledger PL29) | `tests/fixtures/vendor_home_trace05.json` (lab DLL on the fake, command for command), the full Stack 2 bring-up on the pipe fake, [`protocol/LEDGER.md`](protocol/LEDGER.md) | Next lab visit: steps T, S, P, X and G in `lab/LAB_CHECKLIST.md` (`scripts/lab_day.py` runs them). 2026-11-13 lab: failed with error 201, impact flag 0x02 (shoulder) while searching elbow (PR #244 text; log not committed). Issue #246: Stack 2 will copy USBC.dll exactly, no extra checks. |
| Packet codec (`scorbot/transport/`) | E3 | no | `tests/test_transport_codec.py` | Not wired into `Scorbot` |
| Joint jog, streaming, gripper, software stop | E2 | no | `tests/`, `tests_extra/` | Never ran on the arm |
| Streaming soak on the desk fake | E2 | no | 2026-11-09: `scripts/stream_soak.py`, `tests_extra/test_stream_soak.py`, [requirements](requirements/stream-soak.md); replaces PL12's uncommitted scratch stream trial with repeatable fault injection and packet JSONL | All five fault scenarios pass on the desk: reply-age watchdog, repeat tolerance and exact stream hold through recovery/queued motors-off. Fake Home uses a packet clock. Still unverified on the arm |
| Lab G 1 degree out/back (`move_joint_vendor`, `speed_percent=1`) | E3 profile; E2 ladder | no | `tests/test_vendor_move.py`: 26 lab DLL recordings in `dll_lab_move_joint.json`; `tests/test_bring_up.py`: vendor targets, signed coupled motor deltas, exact return and stop aborts ([requirements](requirements/g-vendor-jog.md)) | Unverified on the arm; speed and `total_ms` recorded in each `step_motion` |
| PolicyArm binary gripper (`open_gripper`, `close_gripper`) | E2 | no | `tests_extra/test_policy_arm_gripper.py`: simulator and real SDK workers on desk fake against the existing DLL fixture; [API notes](STACK2_SDK.md#policyarm-binary-gripper-desk-only) | Physical-arm behaviour unverified; the LeRobot plugin exposes it as `gripper.pos` |
| PolicyArm / LeRobot vendor travel guard | E2 | no | `tests_extra/test_policy_vendor_limits.py`; [requirements](requirements/vendor-limits.md), [vendor windows](protocol/VENDOR_DLL_PROTOCOL.md#115-per-axis-limits) | Both Intelitek windows after session vendor Home; whole-frame hold outside either, no policy degree cap. Physical zero and signs unverified until lab G/X |
| Simulator, recording, replay (`scorbot/session/`) | E2 | no | `tests/` ([requirements](requirements/session-recorder-robustness.md)) | Offline only; session recorder refuses states whose `simulated` is missing or not True/False (#228, desk only) |
| LeRobot plugin (`plugins/lerobot_robot_scorbot`) | E2 | no | `examples/lerobot_sim_check.py` against lerobot 0.6.1 in its own venv (2026-11-01: `lerobot-record`, reload, replay), `tests_extra/test_lerobot_scorbot_plugin.py` | Simulator only. The real arm needs a second opt-in (`simulate=false` and `real_arm_confirmed=true`, off by default, added 2026-11-04, [requirements](requirements/lerobot-real-arm.md)); unverified on the arm. Wrist pitch and roll added 2026-11-02; binary `gripper.pos` (0 closed, 100 open) through `PolicyArm.set_gripper`, exercised by `examples/lerobot_sim_check.py` |

## Critical path

```mermaid
flowchart LR
    L["Next lab visit: vendor Home (after #246), then Stack 2 T, S, P, G"] --> J["Stack 2 jog and stream on the arm"]
    J --> R["LeRobot robot wrapper and cameras"]
    R --> D["Record teleop demos"]
    D --> V["Train and run a VLA (PHS GPUs)"]
```

Steps and pass lines: [`lab/LAB_CHECKLIST.md`](lab/LAB_CHECKLIST.md) section 3b. Per-step DLL comparison map: [`protocol/LAB_COVERAGE.md`](protocol/LAB_COVERAGE.md) (#230). What is reversed and what is still open: [`protocol/LEDGER.md`](protocol/LEDGER.md). Stack 1 steps stay in [`lab/RUN_THE_ARM.md`](lab/RUN_THE_ARM.md).

## Owner decisions open

| Decision | Needed before |
|---|---|
| Decided 2026-12-03: the driver layer copies USBC.dll exactly, no checks of our own (issue #246) | Next lab visit |
| Decided 2026-11-08: Intelitek's driver with `--transport auto`; WinUSB only if the probe cannot see the device name | Next lab visit: follow docs/lab/MONDAY.md |
| Installing `lerobot` (new dependency) | The LeRobot wrapper (done in a separate venv for the simulator check; the repo itself still does not depend on it) |
| Decided 2026-11-04: near-home start (every joint within 20 counts of home), shoulder travel = vendor limits with no extra cap, BACKLOG 20 already fixed (`_latch_fault`). Requirements: [streaming](requirements/streaming.md); its picks for Q1 to Q6 accepted 2026-11-04 (ST02 gripper resume written out in #170) | Building the streaming changes (all merged, desk only, not yet tested on the arm: part A #179, near-home and at-rest start, gripper resume only after a clean close; part B #181 setpoints; part C #182 stop and fault paths) |

## Not covered here

The story of each change is in `project/PROJECT_LOG.md (in git history)`; hazards are in `design/SAFETY_CASE.md (in git history)`.
