# Project status

**As of 2026-12-13, branch `main` (formerly `stack2`).** Current status and blockers; old reports are in `reports/INDEX.md (in git history)`. Update this page whenever a result changes a row.

**Goal:** Drive the Intelitek ScorBot ER-4U with our own Python USB code (Stack 2, no vendor DLL) so LeRobot can record demos and run VLA policies for teaching (decided 2026-10-31).

**Overview** (map: `CONTRIBUTING.md`, "Layers"): **Stack 1** (backup, in its own repo) wraps Intelitek's `USBC.dll`; vendor Home passed on the arm on 2026-10-20 (134 s, order 2, 3, 5, 4, 1, 6; log in private repo), and its API ran on a fake controller, not on the arm. **Stack 2** (`scorbot.Scorbot`, `openScorbot`, main path) runs our USB protocol: its vendor-Home port sends the lab DLL's commands in the DLL's order on a fake controller and its whole bring-up passes there, legacy home failed on 2026-10-06 (4.2 s), vendor Home first passed on the arm on 2026-12-10 (~80 s) and passed about 2 of 3 runs on 2026-12-11 (failures were error 201 from the controller replaying about 45 old messages after a USB hiccup near a zero; Home now stops cleanly with error 576 (#324) and the host stall that set it off is removed (#306), both unverified on the arm). On 2026-12-11, 1-degree jogs (base, shoulder, elbow; 6 of 6 legs) and a streamed base move (+142 counts and back, twice) passed on the arm. Wrist jog, gripper, software stop, multi-joint streams, Cartesian/IK moves, and LeRobot remain unverified on the arm.

2026-11-05 cut B (issue #190): velocity jog drops source-model window; all motion paths use the one vendor limit. 2026-11-03 desk change: Stack 2 jogs, joint moves, streams, and PolicyArm use the vendor limit (USBC.dll EncLimit / ROB_4u.INI, unmeasured), vendor Home sets zero, and extra caps default to None ([one-limit](requirements/one-limit.md); no arm run).

Stack 2 vendor Home first completed on the real arm on 2026-12-10 03:00Z (stack2 c525617, `scripts/arm.py`), log `logs/arm-real-20261210T030026.jsonl` on branch `lab-2026-12-09`. On 2026-12-11, 1-degree jogs (base, shoulder, elbow) and two streamed base moves passed (`logs/arm-real-20261211T025232.jsonl`, `logs/arm-real-20261211T025719.jsonl`).

## Evidence scale

| Level | Meaning |
|---|---|
| E0 | Idea or note, no design |
| E1 | Designed: spec or doc exists, no code |
| E2 | Built with unit tests, no hardware or outside reference |
| E3 | Checked against an outside reference without the arm (vendor DLL on fake controller, ULPGC thesis capture, disassembly) |
| E4 | Ran on the real arm once, logged |
| E5 | Ran on the real arm repeatedly and understood |

"Reviewed": two independent reviews found nothing open (never raises level). A simulator run is E2.

## Stack 1: vendor DLL (the backup)

Moved 2026-12-10 (#292), frozen at stack2 2ed4a41: `git clone -b stack1 https://github.com/Sebastianr8243/scorbot-er4u-stack1`. Capability table is in its `docs/STATUS.md`.

## Stack 2: own USB protocol (the main path)

| Capability | Level | Reviewed | Proof | What is in the way |
|---|---|---|---|---|
| Connect, handshake, raw state read | E4 | no | `evidence/2026-09-29-idle-capture-handoff.md (in git history)` | Only one idle capture |
| Legacy home | E4 (failed) | no | `evidence/2026-10-06-lab-logs/ANALYSIS.md (in git history)` | Failed at 4.2 s |
| Vendor-home port (`scorbot/vendor_home.py`) | E4 | no (gripper end changed 2026-10-31; 3 review rounds, last open on PL29) | First passed 2026-12-10 03:00Z, ~80 s (`logs/arm-real-20261210T030026.jsonl`, branch `lab-2026-12-09`, stack2 c525617); passed about 2 of 3 runs on 2026-12-11; `tests/fixtures/vendor_home_trace05.json` (lab DLL on the fake, command for command), [`protocol/LEDGER.md`](protocol/LEDGER.md) | 2026-12-11 error 201 failures were controller replay of ~45 old messages after a USB hiccup near a zero. Home now stops cleanly with error 576 (#324) and the host stall is removed (#306); both fixes unverified on the arm. Start with `python scripts/arm.py --transport device_file` |
| Packet codec (`scorbot/transport/`) | E3 | no | `tests/test_transport_codec.py` | Not wired into `Scorbot` |
| Streaming, keyboard/wrist jog, gripper, software stop | E4 (base stream); E2 (rest) | no | `logs/arm-real-20261211T025232.jsonl`, `logs/arm-real-20261211T025719.jsonl`, `tests/`, `tests_extra/` | Streamed base move (+142 counts and back) passed twice on the arm. Keyboard hold-to-jog (`scripts/keys.py`), wrist jog, multi-joint streams, gripper, software stop, and Cartesian/IK moves remain unverified on the arm |
| Streaming soak on desk fake | E2 | no | 2026-11-09: `scripts/stream_soak.py`, `tests_extra/test_stream_soak.py`, [requirements](requirements/stream-soak.md) (replaces PL12 scratch trial) | 5 desk fault scenarios pass: reply-age watchdog, repeat tolerance, and exact stream hold through recovery/queued motors-off (fake Home packet clock). Unverified on the arm |
| Lab G 1 degree out/back (`move_joint_vendor`, `speed_percent=1`) | E4 (base, shoulder, elbow); E3 profile; E2 ladder | no | Passed 6 of 6 legs on the arm (`scripts/arm.py --jog` base, shoulder, elbow); `tests/test_vendor_move.py` (26 DLL moves in `dll_lab_move_joint.json`); `tests/test_arm_script.py` ([requirements](requirements/g-vendor-jog.md); count checks removed 2026-12) | Base, shoulder, and elbow passed 6 of 6 legs; wrist jog and Cartesian/IK moves not yet run on the arm. `total_ms` logged in `vendor_joint_start` |
| PolicyArm binary gripper (`open_gripper`, `close_gripper`) | E2 | no | `tests_extra/test_policy_arm_gripper.py` (sim + real SDK on desk fake vs DLL fixture; [API notes](STACK2_SDK.md#policyarm-binary-gripper-desk-only)) | Physical-arm behaviour unverified; plugin exposes `gripper.pos` |
| PolicyArm / LeRobot vendor travel guard | E2 | no | `tests_extra/test_policy_vendor_limits.py`; [requirements](requirements/vendor-limits.md), [vendor windows](protocol/VENDOR_DLL_PROTOCOL.md#115-per-axis-limits) | Both Intelitek windows after session vendor Home; whole-frame hold outside either, no policy cap. Physical zero/signs unverified until lab G/X |
| Simulator (`scorbot/simulated.py`) | E2 | no | `tests/` | Offline only. MCAP recorder (`scorbot/session/`) removed in #290; lab records are JSONL |
| LeRobot plugin (`plugins/lerobot_robot_scorbot`) | E2 | no | Checked against `lerobot` 0.7.1 in simulation on 2026-12-12 (#330: `lerobot-teleoperate`, `lerobot-record`, `lerobot-replay`, `examples/lerobot_sim_check.py` without cameras, `tests_extra/test_lerobot_scorbot_plugin.py`; earlier checks: 0.6.1 on 2026-11-01 and 0.7.0 on 2026-12-10) | Simulator only. Real arm needs a second opt-in (`simulate=false` and `real_arm_confirmed=true`, off by default, added 2026-11-04, [requirements](requirements/lerobot-real-arm.md)), unverified on the arm. Wrist pitch/roll added 2026-11-02; binary `gripper.pos` (0 closed, 100 open) via `PolicyArm.set_gripper`, exercised by `examples/lerobot_sim_check.py` |

## Critical path

```mermaid
flowchart LR
    L["Next lab visit, docs/lab/LAB_CHECKLIST.md: verify Home fixes, wrist/multi-joint streams, calibration"] --> J["Complete Stack 2 motion, gripper, and stop checks on the arm"]
    J --> R["LeRobot robot wrapper and cameras"]
    R --> D["Record teleop demos"]
    D --> V["Train and run a VLA (PHS GPUs)"]
```

Steps and pass lines: [`lab/LAB_CHECKLIST.md`](lab/LAB_CHECKLIST.md) section 3b. DLL map: [`protocol/LAB_COVERAGE.md`](protocol/LAB_COVERAGE.md) (#230). Reversed/open items: [`protocol/LEDGER.md`](protocol/LEDGER.md). Stack 1 steps are in the stack1 repo.

## Owner decisions open

| Decision | Needed before |
|---|---|
| Decided 2026-11-08: Intelitek driver with `--transport auto`; WinUSB only if device name is missing | Next lab visit (`docs/lab/MONDAY.md`) |
| Installing `lerobot` (new dependency) | LeRobot wrapper (in separate venv for sim check; repo has no dependency on it) |
| Decided 2026-11-04: near-home start (every joint within 20 counts of home), shoulder = vendor limits with no extra cap, BACKLOG 20 fixed (`_latch_fault`). [Streaming requirements](requirements/streaming.md), its picks for Q1 to Q6 accepted 2026-11-04 (ST02 gripper resume written out in #170) | Base stream (+142 counts and back) passed twice on 2026-12-11; gripper resume, wrist, multi-joint streams, and stop/fault paths remain unverified on the arm (part A #179 near-home and at-rest start, gripper resume only after a clean close; part B #181 setpoints; part C #182 stop and fault paths) |

## Not covered here

Change history: `project/PROJECT_LOG.md (in git history)`. Hazards: `design/SAFETY_CASE.md (in git history)`.
