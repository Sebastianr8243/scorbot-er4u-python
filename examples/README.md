# examples/

Runnable scripts. Four of them are the supervised lab procedures; the rest are offline. Root rules in [../CONTRIBUTING.md](../CONTRIBUTING.md) apply.

A new script gets a row in the table below and in the README's "Scripts and examples" table, in the same PR.

| Script | Talks to the robot? | Notes |
|---|---|---|
| `record_raw_state.py` | Real connect unless `--simulate` | Idle capture, 1-30 s, 0.2-10 Hz. Requires `--acknowledge-connect-handshake`. Each `sample` row carries `raw_hex`, the undecoded reply, for `scripts/vendor_check.py` |
| `bench_joint.py` | **Removed 2026-12; use `scripts/arm.py --jog`.** | Legacy one-home, one-jog bench script |
| `bench_stream.py` | **Removed 2026-12; use `scripts/arm.py --stream`.** | Legacy one-motor streaming trial |
| `bench_gripper.py` | Real connect unless `--simulate` | The first gripper trial: connect, LED check, `ENABLE`, LED check, the vendor Home (`Scorbot.vendor_home`: it moves every axis and closes the gripper; the gripper is refused before it), then `Scorbot.move_gripper` once per `--moves` entry (`open`/`close`, at most 4), asking `GRIP` before each. After the Home it commands no arm joint. Requires `--acknowledge-supervised-motion`. Rows: `gripper_plan`, `before_gripper` and `after_gripper` per move (with `result`: direction, planned and moved counts, `full_travel`). Stopping short is printed, not treated as a failure: an object and the end of travel look the same. No force limit; never run on the arm |
| `policy_loop.py` | Real connect unless `--simulate` | **Added 2026-10-16** as a system that drives the real arm, with the rules that stood in its way dropped. Home, then `--steps` ticks (default 20, 5 Hz) of a policy (`reach:motor=deg,...` or `--policy-file` with `policy(obs)`) returning joint deltas for base, shoulder and elbow. Every delta goes through the pure `clamp`: at most 0.5 degree per tick, within the vendor limit (USBC.dll EncLimit / ROB_4u.INI), not measured (`--travel-cap-deg` optionally adds a positive bound from vendor Home, with no ceiling), and never more than 1.5 degrees ahead of the measured joint. A policy error or `None` holds; three errors in a row end the run and it returns home. Typed words `HOME`, `HOME_OK`, `POLICY`; same preflight, LED checks, recorder and fault handling. Rows: `policy_plan`, `policy_step` (per tick: measured, asked, applied, clamped), `before_policy`, `after_policy` or `policy_failed`. `--grip-at N` (opt-in, 1 to steps-1) runs the LeRobot grasp path before tick N: `PolicyArm`'s stop and gripper call (`stop_stream_and_move_gripper`, the jaw opens because vendor Home leaves it closed), then a stream resumed where the arm is, logged as a `gripper_resume` row (measured counts before the stop, stopped counts, resumed start, offset; issue #209). Never run on the arm; run `scripts/arm.py --transport device_file --jog --stream` first |
| `mujoco_twin_view.py` | No arm | Renders the MuJoCo twin's front and wrist cameras to PNG for one pose. Needs `mujoco` and `pillow` |
| `lerobot_sim_check.py` | No (simulator only) | The proof of `plugins/lerobot_robot_scorbot` against an installed LeRobot, in its own venv: LeRobot's plugin loader finds `robot.type=scorbot` and both teleoperators; connect, observe, act, disconnect; a real `lerobot-record` (2 episodes of 3 s at 10 fps, scripted teleoperator, no cameras, `push_to_hub=false`, `HF_HUB_OFFLINE=1`); the dataset reloaded with `LeRobotDataset` and checked; episode 0 replayed through a fresh simulated robot. Exit 2 without lerobot or the plugin. `--keep DIR` keeps the dataset; `--speed-pct` and `--step-limit` set the robot's (the scripted teleoperator still steps 0.5 degree between small waypoints, with vendor travel guards on the robot, so this proves the wiring, not the speed). `--cameras` adds the MuJoCo twin's `front` and `wrist` cameras (`type: scorbot_twin`, 160x120, needs `mujoco`), records 3 episodes, and also checks the image features, every reloaded frame, and replayed frame 0 against the recorded one. The replay check compares wall-clock timed runs and fails some runs on a loaded machine, on `stack2` before cameras too |
| `policy_arm_speed_sim.py` | No (simulator only) | How fast `PolicyArm` moves with `step_limit` fixed and speed at 25, 50 and 100 percent: fastest commanded step against the vendor's MaxSpeed, fastest measured joint speed, faults; `--twin` feeds the same commands to the MuJoCo twin (peak speed, lag; unvalidated gains). `--hz` sets the call rate. Needs `ruckig`, and `mujoco` for `--twin` |
| `arm_characterise.py` | Yes, through `tools/usbc_server` | **Decision 2026-10-20.** Relative moves only (at most 50 mm): frame and scale (+step on each axis), repeatability (10 returns from alternating sides), 3x3 grid; asks for mat readings; writes `calibration/arm_report-<time>.json` and grows the box in `calibration/arm.json`. Pure helpers `scale`, `spread_mm`, `grid_offsets` |
| `pick_place.py` | Yes, through `tools/usbc_server` | **Decision 2026-10-20.** Pick at A, place at B (odd runs) and back (even runs) between four taught points; one row per run in `logs/pick-place-<time>.jsonl`; success rate and mean mat error |
| `arm_latency.py` | Yes, through `tools/usbc_server` | Added 2026-10-22 for the week-1 speed check. Types `go` first. Moves straight up and back down along z (`--sizes` 2, 5, 10, 20 mm, `--pairs` each, at most 50 mm), times `where`, `move_by` and the gripper at `--speed`; one row per call in `logs/arm-latency-<time>.jsonl`; prints median, worst and calls per second. Pure helpers `run`, `summary` |
| `record_episode.py` | **Removed 2026-12; use `lerobot-record` in [plugins/lerobot_robot_scorbot/README.md](../plugins/lerobot_robot_scorbot/README.md).** | Legacy Stack 1 episode recorder |
| `preview_jog.py` | No | `Scorbot().preview_jog`; prints the plan |
| `kinematics_check.py` | No | Nominal model vs legacy `cIn`; unvalidated geometry banner |

## Rules

The rules and the "Do not" list below are for the legacy `Scorbot` scripts. `arm_characterise.py` and `pick_place.py` are clients of the vendor-DLL arm server (`scorbot.bridge`); their limits are the server's (`docs/requirements/arm-api.md`).

- A lab script and its rehearsal differ only in `robot_class, data_source = SimulatedScorbot, "simulated"` versus `Scorbot, "real"`. Keep it that way: every new prompt, log row or check must run identically under `--simulate`, so `tests/test_simulated.py` can rehearse it. Do not add behavior that branches on simulation beyond that line.
- Every run made without the arm present uses `--simulate`, an output under `rehearsal/` (git-ignored) or a temp dir, and never `logs/`. A command without `--simulate` energises motors.
- Outputs are created with `open("x")` and refused if they exist (`--output` and `<stem>.controller.jsonl`). Do not switch to overwrite.
- Order matters and is load-bearing: preflight (`run_checks`, real only), `SessionWriter.create` (before the controller connects, so a recorder failure happens before the motor-on handshake), then `BestEffortRecorder` after connect. The JSONL row is written before the matching recorder call so a recorder failure never loses primary evidence.
- The operator flow is `HOME`, `HOME_OK`, `MOVE` typed confirmations plus one-key LED checks (`observe_leds`). A wrong or empty typed confirmation declines (exit code 3); a contradictory or unsure required LED check fails the session before sampling or motion (exit code 1). Completed runs exit 0. The LED expectation is never shown before the answer. After-connect checks in both scripts and after-enable checks in the bench script require the expected answers; later checks warn and record the observation. Do not change prompts casually (the two `docs/archive/` files were removed in #49 and are in git history before dab41a0): `docs/archive/design/OPERATOR_UX.md`, `docs/archive/lab/G1_LAB_CHECKLIST.md` and `scripts/review_lab_logs.py` (LED step names `IDLE_LED_STEPS`, `BENCH_LED_STEPS`, `STREAM_LED_STEPS`, `GRIPPER_LED_STEPS`) depend on the text and step names.
- `motion_source_sha256` and the git commit are written into the session row; keep them.
- The 1 degree ceiling here is stricter than the SDK's 5. Do not relax it in the script; there is no measured basis.
- `bench_gripper.py` and `policy_loop.py` still share the legacy confirmation helpers (originally in `bench_joint.py`, removed 2026-12; `scripts/bring_up.py` and `bench_stream.py` were also removed 2026-12). For starting the arm, 1-degree jogs, and streaming checks, use `scripts/arm.py`. `record_raw_state.py` keeps its own flow (different rows, no homing) and shares only `observe_leds`, `reject_example_values` and `termination_as_interrupt`.

## Testing changes

`tests/test_bench_joint.py`, `tests/test_calibration_capture.py`, `tests/test_simulated.py` (full G1 rehearsal, LED mismatch, recorder failure, interrupt during jog) patch `builtins.input` with scripted answers. Extend those when you add a prompt or row. Manual smoke check:

```powershell
python scripts\arm.py --simulate --jog --stream --logs rehearsal
```

## Do not

- Do not add a script that connects without the acknowledgment flag, an `--simulate` path, and a `SessionWriter`.
- Do not add motion beyond one bounded relative jog, the 1-degree stream check in `scripts/arm.py --stream`, the clamped multi-joint policy run in `policy_loop.py` (decision 2026-10-16), its one jaw open with `--grip-at` and the open/close moves of `bench_gripper.py`, or wrist or Cartesian targets. Keep `policy_loop.py`'s 0.5 degree step. Travel defaults to vendor windows only; caller caps are optional. Both stream procedures require vendor Home.
- Do not put lab-specific paths, robot IDs or operator names in defaults.
