# Changelog

New entries go in `changes/<branch>.md` (see `changes/README.md`), not here.

## Unreleased (follow report covers the wrist, 2026-12-14)

- `scripts/follow_report.py` reports the two wrist motors of a wrist stream, so the `--pose pitch=...` and `roll=...` trials of the next lab visit print lag, trail and overshoot. Before, it read only base, shoulder and elbow.

## Unreleased (arm.py --report reads jog steps and streams, 2026-12-14)

- `arm.py --report LOG` also prints one line per `jog_step` (expected vs measured counts per motor, ok) and per stream (how it ended; the `stream_trial` result with overshoot and other-motor travel), plus a failed `session_end`, and its PASS/FAIL covers them; a Home-only log reads as before. `scripts/lab_summary.py` (and the `--sheet` problems) now recognise arm.py logs through the same report instead of calling them unknown.

## Unreleased (LeRobot 0.7.1, 2026-12-12)

- The LeRobot plugin loads optional per-arm calibration, warns when falling back to unmeasured vendor priors, and logs the calibration source hash per episode. Unverified on the arm.
- The LeRobot plugin is checked against lerobot 0.7.1 in simulation (`lerobot-teleoperate`, `lerobot-record` 2 episodes, `lerobot-replay`, `examples/lerobot_sim_check.py`); no plugin code change. The two keyboard-teleop tests now expect steps from home, where the teleop starts since #291 (CI skips them without `pynput`).

## Unreleased (trail time in the follow report; next-visit checklist, 2026-12-12)

- `scripts/follow_report.py` also prints each moving joint's worst trail in seconds and the share of the stream's lead allowance it used (100% faults), so a lab run shows whether `streaming.LEAD_TIME_S` fits. The two real 25% base streams of 2026-12-11 used about 7%.
- `docs/lab/LAB_CHECKLIST.md` adds the next visit's steps: stream-start twitch, trail, wrist and multi-joint trials at 25%, calibration D1 to D3, SCORBASE wrist and gripper capture.
- README: the Home 201 failures are the controller's replay (#324, #306), not a stale reply.

## Unreleased (stream following check scales with speed; wrist and multi-joint trials, 2026-12-12)

- The stream's "arm is not following" check now allows its degree limit plus 0.2 s at the motor's fastest commanded speed over the last 0.2 s (`streaming.LEAD_TIME_S`); at rest it is the degree limit alone. Before, fast streams and the wrist (few counts per degree) faulted only for moving fast: a 60-degree pitch at 50% speed faulted on the simulated arm. A stall mid-move is still caught within about 0.2 s. Unverified on the arm.
- `arm.py --stream --pose base=30,pitch=-10,...` streams several joints, or the wrist, out and back with the same checks as a one-motor trial. Unverified on the arm.

## Unreleased (vendor Home replay stop, 2026-12-11)

- Within 50 messages of a `48` zero, a backward echo jump of at least 20 IDs makes Vendor Home clear the queue, hold all six axes at the detection reply's counts, record `home_replay`, and fail with error 576. Unverified on the arm.

## Unreleased (stream speed and travel)

- Supervised streams accept deltas within the vendor encoder and joint windows and `--speed` from 1 to 100% (default 25%). Keyboard jogging starts at 20%.

## Unreleased (clearer start here guide, 2026-12-11)

- Updated `START_HERE_WINDOWS.md` with `.venv` `arm.py` commands, an early `--simulate` line, consistent Python 3.13 wording, Enter-to-confirm prompts, `device_file` vs. `pyusb` driver scope, and simulation-only LeRobot status.

## Unreleased (plain error messages, 2026-12-11)

- Added `severity` (`refused`, `stopped`, `fault`) and per-severity numbered steps to `scorbot.faults.Guidance`, expanded `guidance_for` to cover vendor Home, move, stream, limit, USB, and stop errors, and wired `scripts/arm.py` and `scripts/keys.py` to print it.

## Unreleased (newcomer README, 2026-12-11)

- Rewrote `README.md` for newcomers with real-arm status, comparison table, and `.venv` commands, and added a Mermaid architecture diagram to `docs/STACK2_SDK.md`.

## Unreleased (smaller offline log tools, 2026-12-11)

- Moved shared `read_rows` into `scorbot.review` (re-exported by `vendor_check` and `usb_trace`) and simplified duplicate log-tool helpers with unchanged CLI flags and output.

## Unreleased (keyboard control, 2026-12-11)

- Add `scripts/keys.py` for Windows. Confirm Home once, then hold a key to jog base, shoulder or elbow, with gripper keys and logged jog outcomes.
- Velocity jogs use the full vendor speed range and limit window. The host duration cap, travel margin and following-error threshold were removed. The renew deadline, controller impact faults and stop paths still apply. Unverified on the arm.

## Unreleased (Enter to confirm in scripts/arm.py, 2026-12-11)

- Each `scripts/arm.py` confirmation now takes Enter; `n` cancels, and closed or piped input never confirms. The old words (`HOME`, `HOME_OK`, `STREAM`) still work in any case. A passing stream trial writes a `stream_trial` row.

## Unreleased (no spin while a motion takes the sequence byte, 2026-12-11)

- `libcomm.execute` sleeps 1 ms between looks for the sequence byte instead of spinning; the spin starved the idle thread before every jog and stream, and the stream start twitched the shoulder up to 55 counts (LEDGER PL138).

## Unreleased (no drain wait after a CLEAR in Home, #304, 2026-12-11)

- `libdef.check` no longer holds the first 4 writes after a queued CLEAR for the 40 ms drain gap because of the stale pre-CLEAR echo; that gap preceded the replay and wrist impact on 766834d (LEDGER PL136).
- Vendor Home polls until the controller has taken a CLEAR before every `48`, as SCORBASE does in all 40 captured cases (LEDGER PL137).

## Unreleased (restore the write-to-read gap after a CLEAR, #304, 2026-12-10)

- `libdef.check` sleeps `sleep(0)` again and reads `TIME_OUT_R` per reply: without them the first Home on bb173a8 got partial reads right after a CLEAR (LEDGER PL135).

## Unreleased (Stack 1 moved to its own repository, #292, 2026-12-10)

- Stack 1 (the vendor-DLL path) now lives in https://github.com/Sebastianr8243/scorbot-er4u-stack1, branch `stack1`, frozen at stack2 2ed4a41; `git clone -b stack1 https://github.com/Sebastianr8243/scorbot-er4u-stack1`. Removed here: `scorbot/bridge.py` (`Arm`, `FakeArm`, `python -m scorbot.bridge`), `scorbot/dll_policy_arm.py` and the LeRobot plugin's `backend="dll"` and `dll_step_deg` (the plugin always uses Stack 2 now), `tools/usbc_server`, `tools/usbc_home`, `tools/usbc_jog`, `tools/usbc_move`, the DLL-driving scripts in `tools/usbc_fake` (`fake_home`, `fake_jog`, `fake_move`, `fake_oracle`, `fake_xyz`), `examples/arm_characterise.py`, `arm_latency.py`, `pick_place.py`, `docs/API.md`, `docs/requirements/arm-api.md`, their tests and the CI FakeArm step.
- Kept: `tests/fixtures` (with their DLL provenance), `tools/usbc_fake/pipe_server.py` (stream soak and its test), `tools/usbc_capture/hook_io.js` (read by `tools/fixtures/hook_log_to_rows.py`; the Home tool it hooks is in the stack1 repo), the evidence under `docs/protocol`. `docs/lab/RUN_THE_ARM.md` and `MONDAY.md` now cover Stack 2 only; the README and `LAB_CHECKLIST.md` point to the stack1 repo. R11: no code here loads `USBC.dll`.

## Unreleased (audit reads the record wrapper's clamp count, #298, 2026-12-10)

- `python -m lerobot_robot_scorbot.record` now logs `scorbot: episode N: K clamped frames` (the episode index LeRobot records under), and `scripts/dataset_audit.py --record-log` judges the clamp share from that line when the dataset has no clamp column (a re-recorded episode's last line counts). Before, the audit always printed clamp `n/a` for our own recordings: a 10 s scripted sim episode had 30 of 100 frames clamped and the audit did not say so. Guard, thresholds and recorded data are unchanged. Simulator only.

## Unreleased (cleanup wave 1, #290, 2026-12-10)

- Removed the MCAP session recorder `scorbot/session/` and the `mcap` dependency (with `lz4` and `zstandard` from the lock). `examples/record_raw_state.py` writes its JSONL only and no longer takes `--session-root`; it now holds its own LED prompts, `reject_example_values` and `termination_as_interrupt`. `scripts/review_lab_logs.py` still flags `recorder_failed` rows in old logs.
- Removed `examples/policy_loop.py`, `examples/bench_gripper.py` and `examples/bench_common.py` with their tests. Gripper and policy runs on the arm go through LeRobot and the plugin (`PolicyArm`). `scripts/lab_sheet.py` still reads old `bench_gripper` logs; its tests use a simulated one archived in `tests/fixtures/gripper_trial_sim/`.
- Moved the seven `scripts/make_*_fixture.py`, `scripts/replay_vendor_home.py` and `scripts/hook_log_to_rows.py` to `tools/fixtures/` (index: `tools/fixtures/README.md`).
- Removed `examples/policy_arm_speed_sim.py`, `examples/kinematics_check.py`, `examples/preview_jog.py` and `scorbot jog preview`. `Scorbot.preview_jog` stays.
- Removed the legacy PyQt GUI (`openScorbot/gui.py`, `main.py`, `open_SCB.ui`, its images, the GUI-only functions at the end of `libdef.py`) and the `gui` extra.
- One source each: `preflight.py` and `cli.py` take the USB ids from `scorbot.robot.VID`/`PID` (`preflight.py` joins the motion fingerprint); the 24 ms planner tick is `pacing.PLANNER_PERIOD_S`, aliased by `streaming.DEFAULT_PERIOD_S`, `vendor_home.PLANNER_TICK_S`, `vendor_move.TICK_SECONDS`, `vendor_gripper.TICK_SECONDS` and `vendor_manual.TICK_S`. Values unchanged. The motion fingerprint changes because `libdef.py`, `robot.py`, `streaming.py` and the vendor modules were edited.

## Unreleased (one angle model on the Stack 2 / LeRobot path, #291, 2026-12-10)

- `PolicyArm`, `DllPolicyArm`, the LeRobot plugin (observation, action, twin cameras) and its teleoperators now use absolute joint degrees from `source_model` (the vendor DLL conversion in toolbox signs, from absolute counts): at home base 0, shoulder +120.28, elbow -95.02, pitch -88.81, roll 0; elbow relative to the upper arm, pitch to the forearm; base in the vendor's sign. Before, they were degrees from home in the legacy jog scale (shoulder 115 counts per degree, base the other way, elbow and pitch to the floor). The stream's lead limit and `follow_report` use the vendor scale. The guard is unchanged; a coupled motor's lead is now held to the lead margin too. `Scorbot._counts_per_degree`, `policy_arm.wrist_degrees` and `wrist_counts` are gone; `preview_jog` keeps the legacy scale for Stack 1. Teleop: w is "shoulder up" (forward toward vertical from home); the default script now moves the shoulder forward. Unverified on the arm (lab #287).

## Unreleased (vendor-window guard holds only the joint at its limit, #286, 2026-12-10)

- When the vendor-window guard refuses a frame, `clamp` holds only the joints whose move alone it refuses and moves the others (before, one shoulder at its window froze base and elbow too, #281). If the rest is still refused (joints that fail only together), the whole frame holds as before. Held joints are reported as clamped. Limits, vendor model, `LEAD_MARGIN_DEG`, `STEP_MAX_DEG` and streaming are unchanged. Simulator and offline tests only; unverified on the arm.

## Unreleased (recorded action is the sent action, #280, 2026-12-10)

- `ScorbotRobot.send_action` writes what it sent into the action dict it was given, so `lerobot-record` 0.7.0 (which records that dict after the call) stores the action the arm was sent, not the teleoperator's ask. It also sets `last_clamped` (joints sent short of the ask) and counts `clamped_frames`. New `python -m lerobot_robot_scorbot.record`: `lerobot-record` plus a per-episode clamp count in the log, refusing to start if LeRobot's default pipelines copy the action. The guard and `LEAD_MARGIN_DEG` are unchanged; the 1.5 degree lead and MaxAccel cap tracking near 12 deg/s (base), so faster teleop is clamped and recorded as sent. Simulator only; unverified on the arm.

## Unreleased (vendor Home diagnosis, 2026-12-10)

- Document the CLEAR replay analysis from the SDK arm log and two SCORBASE captures in PL129, including the gap after CLEAR and counterexamples to a queue-depth or poll-count rule.
- During vendor Home the write after a CLEAR now follows at once (HP11), as SCORBASE does after every CLEAR; our replays all followed a 31-47 ms gap.

## Unreleased (session recorder robustness, 2026-11-06)

- Preserve and retry close metadata after recorder failures, clean up failed session creation, keep recording after periodic fsync failures with a durability note, reject caller-owned `_rec`, contain best-effort close errors with synchronized first-failure reporting, and cache code identity once per process with isolated copies.

## Unreleased (simulator vendor orders, 2026-11-06)

- Simulator vendor joint moves now follow all five arm setpoints on order 23; gripper fault behavior applies only to packets selecting the gripper motor, so digital and analog output writes leave every encoder count unchanged.

## Unreleased (ultra review follow-ups, 2026-11-06)

- A failed log write after a motion (the packet trace of a jog, velocity jog, gripper or vendor joint move, or a command's completion row) now latches a fault instead of escaping as a raw OSError that skipped the post-motion checks (`Scorbot._record_after_motion`, the pattern `_end_stream` already used). A failed `stream_fault` row no longer skips the stream's cleanup.
- Streaming and `PolicyArm.connect` read counts per degree with `_counts_per_degree`, so a robot built with `max_jog_degrees` below 1 can stream.
- `lab_day.gripper_span` skips a log line cut off mid-write, so step G reports bring_up's real failure.
- `scorbot doctor` enumerates USB once (the driver check reuses the preflight rows).

## Unreleased (issue #198, 2026-11-06)

- #198 (ultra review): the LeRobot keyboard teleoperator `scorbot_joint_keys` steps from the target the robot last commanded (`lerobot_robot_scorbot.robot.commanded_action()`, set by `send_action`) instead of its own ever-growing target, so releasing a key stops the arm within a frame (before, with the lead clamp binding, the arm kept moving after release; past the vendor window every joint stayed frozen until the target came back). `ScorbotRobot.send_action` converts each action value with `float()` (numpy scalars, 0-d tensors; a tensor or `numpy.float32` was dropped silently before) and raises `ValueError` for NaN, infinity or a non-scalar; `PolicyArm` is unchanged. Simulator only; never run on the arm.

## Unreleased (issue #199, 2026-11-06)

- #199: `python -m scorbot.bridge stop` prints ok only when the server confirms the stop (new `Arm.stop_confirmed`, 3 s wait); a busy server or no reply is a failure with exit 1. `stop()` is unchanged (fire and forget, used by Ctrl+C). `scorbot doctor` now requires Python 3.12, like `preflight`. Fake server only; never run on the arm.

## Unreleased (issue #197, 2026-11-06)

- #197: the guided lab session (`python -m scorbot.lab`) and `scripts/bring_up.py` home with the vendor Home only. Before, the default session ran the legacy `home()`, which leaves the gripper unhomed, so every jog after it was refused and the session ended failed. Removed `LabSession(vendor_home=...)`, `--vendor-home` (no doc or script still passed it, so it is not kept as a no-op) and `bring_up.py --legacy-home` (nothing on the lab path needs it). `Scorbot.home()` and `openScorbot/setHome.py` stay for other callers. The docs' SDK snippet now shows `vendor_home`.

## Unreleased (issue #190, 2026-11-05)

- #190 cut B, one limit source: the velocity jog window (`scorbot/manual_jog.py`) is the DLL vendor limit only; the source-model `motion_window` / `pose_limit_excess` guard (`_edge`) is gone, so a velocity jog may go to the vendor edge (elbow with the wrist at home: 7373 counts, was 5194). Every other motion path already used `nominal.vendor_limit_problem`. `source_model` limit helpers stay as reference data with no motion caller. Simulator only; never run on the arm.

## Unreleased (issue #189, 2026-11-05)

- #189 cut A, one home: deleted the inch home (`Scorbot.home_inch`, `scorbot/inch_home.py`), the pre-home move (`Scorbot.pre_home_jog`) and the park (`Scorbot.park_at_home`) with their helpers, `--inch-home` and `--coupled-pre-home` in `scorbot.lab`, `bench_joint.py`, `bench_stream.py` and `policy_loop.py`, `LabSession(inch_home=, coupled_pre_home=)` and the lab session's pre-home and park prompts, requirements R16 and R24, and the tests of those. `Scorbot.home()` (legacy) and `openScorbot/setHome.py` stay as the simulator test fixture until the follow-up. Vendor Home and the lab-day path are unchanged. Never run on the arm.

## Unreleased (issue #188, 2026-11-05)

- #188: removed the recording viewers: `python -m scorbot.session` (replay, list, export, compare, plot, view), `scorbot analyze session`, `session/analysis.py`, `plot.py`, `rerun_view.py`, `examples/make_synthetic_session.py`, the `plot` and `viz` extras and matplotlib from `dev`, and the tests of that code. Kept: `SessionWriter`, `BestEffortRecorder`, `schemas.py`, `notes.py` (the writer creates `notes.md`) and `replay.py` (the camera stream check and lab tests read sessions with it). Foxglove opens the `.mcap` directly. No hardware code touched.

## Unreleased (issue #185, 2026-11-05)

- #185: safe shutdown after any failure (SD01-SD07, `docs/requirements/safe-shutdown.md`). A USB error in a legacy jog, the gripper clamp or the stream close attempts motors-off once, reports result 1 and keeps the worker alive; `motors_off` and the gripper cleanup try every exchange even after a failure; any latched fault queues one motors-off, the emergency input also cancels orders already queued (no motors-on after an emergency), `disable()` works while faulted, and Ctrl+C during `connect` after motors-on attempts motors-off. The legacy jog impact stop is unchanged. Fake endpoints only; never run on the arm, physical motor state unverified.

## Unreleased (issue #183, 2026-11-05)

- #183: `test_timed_jog_call_order` counts sends against a simulated clock instead of a 100 ms wall-clock window, fixing a random failure on busy PCs. Test-only; fake DLL only, never run on the arm.

## Unreleased (issue #172, 2026-11-05)

- #172: stream stop rows name the first stop cause, including Abort, caller exceptions and disconnect; mapped the end/fault tests for ST11-ST13, ST15 and ST18. Simulator and fake endpoints only.

## Unreleased (issue #171, 2026-11-05)

- #171: ST09 setpoint steps round toward zero and stay within the current speed limit per period; finished trajectories reach their rounded endpoint within that limit. Added test coverage for ST07-ST10 and a strict velocity assertion in the core tests. Simulator and core tests only; never run on the arm.

## Unreleased (issue #166, 2026-11-05)

- One-command lab day: G adds supervised velocity jogs of base, shoulder and elbow at manual speed 5 for 0.3 s each way (JOG per axis); declining GO skips and continues. One dated `lab-day.jsonl` indexes step results and logs for `lab_summary.py --sheet`, including signed jog counts and skips. Simulator checked only; velocity jogs unverified on the arm.

## Unreleased (branch fix-stream-usb-173-175, 2026-11-05)

- #175: a failed write or partial read on the stream's opening message uses the existing stop and motors-off recovery, restores the last complete reply, and keeps the command worker alive without reusing the opening packet ID. Tested with fake endpoints only; never run on the arm.
- #173: stream and vendor-home recovery return the last packet ID consumed when motors-off fails, including failed writes, partial reads and sequence-byte wraparound. Clean motors-off messages and return values stay unchanged. Tested with fake endpoints only; never run on the arm.

## Unreleased (branch stream-usb-error-169, 2026-11-04)

- #169 / ST14: a USB error mid-stream ends setpoints, attempts stop and motors-off with bounded failures, and reports a latched fault with physical-stop guidance while keeping the command worker alive. Tested with fake endpoints only; never run on the arm.

## Merged to stack2, 2026-11-01 to 2026-11-04

- #170: streams wait for rest and start within 20 counts of home on all five arm motors; only a clean close permits a one-use resume near its final pose for gripper handoffs, with start and refusal rows logged. Tested on the simulator and fakes only.
Desk only: nothing below ran on the arm. Newest first.

- #164 `scorbot.lab`: the guided lab session requires explicit `--simulate` or `--online`; no mode refuses before setup, and real connections require `--online` because connecting energises the motors.
- #161 CI: a pull request that changes only `docs/` or `*.md` passes the four required unit jobs without installing or running the tests; the Ubuntu 3.13 cell still runs `check_docs.py` and the two tests that read Markdown.
- #159 `scorbot` and `python -m scorbot`: a read-only setup doctor with text/JSON output and short commands for existing Stack 2 tools. Arguments and safety gates stay unchanged; Ctrl+C waits for child cleanup. `scorbot record` prints the separate LeRobot simulation command.
- #155 Docs: the lab DLL's count-to-angle and home-offset math checked against `scorbot/vendor_model.py`, ending in the bench measurement list for calibration.
- #154 Docs: `docs/protocol/DLL_ERROR_CODES.md`, every error code the lab DLL raises, and whether Stack 2 handles it.
- #153 Docs: the remaining partial rows in `DLL_COVERAGE.md` settled against the lab DLL.
- #151 Test fix: `RealArmCleanupTests` patches only the plugin's `atexit`, so ruckig's own exit hook no longer makes it flaky (#146).
- #150 Teleop: all five joints and the gripper on letter keys, clear of `lerobot-record`'s arrows; the twin's jaw follows `gripper.pos`.
- #149 Docs: byte-level trace of the lab DLL's velocity jog (`EnterManual`, `MoveManual`, `CloseManual`) for #133.
- #147 Faster CI: `tests_extra` runs once, one install, pip cache, sysmon coverage on Python 3.13.
- #145 Legacy path: golden byte tests for 43 legacy flows, then one jog implementation instead of four (#130).
- #142 Legacy jog: on a count jump, stop at the last trusted counts instead of raising with the move open (#140).
- #141 Faster tests: fake clocks instead of real 60-75 s waits; no product code changed (#135).
- #139 Count frame: a corrupt top byte in a reply never becomes a setpoint, on the SDK stream or the legacy path (#138).
- #137 DLL gaps: `Time`, jaw ramp and `GetJaw`, and queued digital output match the lab `USBC.dll` (#129).
- #136 `lab_summary.py --sheet`: fills the lab record sheet from the logs, row by row.
- #132 Count frame: every count is the controller count over its full 24-bit range.
- #131 Count frame: every legacy setpoint carries the controller count, fixing one-count errors around zero.

## Unreleased (branch move-timing, 2026-10-22)

- `usbc_server` replies to a move carry `timing_s` (read, define, teach, move, settle) and to a gripper call (call, settle); `Position.timing` exposes it and `arm_latency.py` prints the median per step. No change to what the arm does. Tested against the fake DLL only; not run on the arm.

## Unreleased (branch episode-recorder, 2026-10-22)

- `examples/record_episode.py`: key-driven teleoperation that logs two cameras, the arm state and each command to `episodes/<time>/` as plain files; `--fake` rehearses with no hardware under `rehearsal/`. Details in its docstring. Not yet run on the arm or with real cameras; nothing reads the episodes yet.

## Unreleased (branch box-check, 2026-10-22)

- `usbc_server`: with a box that `arm_characterise.py` measured (`"measured": true` in `calibration/arm.json`), `move_by` is refused when the step ends further outside the box than it starts (a step back toward the box is allowed). No box, or a box grown only by `teach`: the 50 mm cap only, so teach-then-characterise still works. Tested against the fake DLL only; not run on the arm.

## Unreleased (branch arm-latency, 2026-10-22)

- `examples/arm_latency.py`: times `where`, `move_by` and the gripper through the arm server (calls per second). Not yet run on the arm.

## Unreleased (branch release-cleanup, 2026-10-22)

- README rewritten around the arm API (`scorbot.bridge.Arm`); the old text is `docs/STACK2_SDK.md`.
- `docs/API.md`: every call, unit, refusal and error.
- `scorbot/` marked experimental except `bridge.py`; `README.md (in git history)` indexes the archive.
- `bridge.py`: type hints and docstrings; `XYZ_UNITS_PER_MM` comment cites the 2026-10-20 reading (9,996 units for a 10 mm step on the fake controller).
- Tests for the `Arm` client against a stand-in server.

## 2026-10-20

- Vendor Home ran on the real arm (134 s). Arm server and Python API merged (PR #29), not yet run on the arm.
