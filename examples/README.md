# examples/

Runnable scripts. `record_raw_state.py` is the supervised idle capture; the rest are offline or simulator-only. Root rules in [../CONTRIBUTING.md](../CONTRIBUTING.md) apply.

A new script gets a row in the table below and in the README's "Scripts and examples" table, in the same PR.

| Script | Talks to the robot? | Notes |
|---|---|---|
| `record_raw_state.py` | Real connect unless `--simulate` | Idle capture, 1-30 s, 0.2-10 Hz. Requires `--acknowledge-connect-handshake`. Each `sample` row carries `raw_hex`, the undecoded reply, for `scripts/vendor_check.py`. Writes JSONL only (the MCAP session was removed in #290). Holds its own LED prompts (`observe_leds`), `reject_example_values` and `termination_as_interrupt` |
| `mujoco_twin_view.py` | No arm | Renders the MuJoCo twin's front and wrist cameras to PNG for one pose. Needs `mujoco` and `pillow` |
| `lerobot_sim_check.py` | No (simulator only) | The proof of `plugins/lerobot_robot_scorbot` against an installed LeRobot, in its own venv: LeRobot's plugin loader finds `robot.type=scorbot` and both teleoperators; connect, observe, act, disconnect; a real `lerobot-record` (2 episodes of 3 s at 10 fps, scripted teleoperator, no cameras, `push_to_hub=false`, `HF_HUB_OFFLINE=1`); the dataset reloaded with `LeRobotDataset` and checked; episode 0 replayed through a fresh simulated robot. Exit 2 without lerobot or the plugin. `--keep DIR` keeps the dataset; `--speed-pct` and `--step-limit` set the robot's (the scripted teleoperator still steps 0.5 degree between small waypoints, with vendor travel guards on the robot, so this proves the wiring, not the speed). `--cameras` adds the MuJoCo twin's `front` and `wrist` cameras (`type: scorbot_twin`, 160x120, needs `mujoco`), records 3 episodes, and also checks the image features, every reloaded frame, and replayed frame 0 against the recorded one. The replay check compares wall-clock timed runs and fails some runs on a loaded machine, on `stack2` before cameras too |

## Rules

The rules and the "Do not" list below are for the legacy `Scorbot` scripts.

- A lab script and its rehearsal differ only in `robot_class, data_source = SimulatedScorbot, "simulated"` versus `Scorbot, "real"`. Keep it that way: every new prompt, log row or check must run identically under `--simulate`, so `tests/test_simulated.py` can rehearse it. Do not add behavior that branches on simulation beyond that line.
- Every run made without the arm present uses `--simulate`, an output under `rehearsal/` (git-ignored) or a temp dir, and never `logs/`. A command without `--simulate` energises motors.
- Outputs are created with `open("x")` and refused if they exist (`--output` and `<stem>.controller.jsonl`). Do not switch to overwrite.
- Order matters and is load-bearing: preflight (`run_checks`, real only), then the JSONL output, then the controller connection.
- The operator flow is one-key LED checks (`observe_leds`). A contradictory or unsure after-connect check fails the session before sampling (exit code 1); the after-exit check warns and records the observation. Completed runs exit 0. The LED expectation is never shown before the answer. Do not change prompts casually (the two `docs/archive/` files were removed in #49 and are in git history before dab41a0): `docs/archive/design/OPERATOR_UX.md`, `docs/archive/lab/G1_LAB_CHECKLIST.md` and `scripts/review_lab_logs.py` (LED step names `IDLE_LED_STEPS`, `BENCH_LED_STEPS`, `STREAM_LED_STEPS`, `GRIPPER_LED_STEPS`) depend on the text and step names.
- `motion_source_sha256` and the git commit are written into the session row; keep them.
- `scripts/arm.py --stream` keeps its 1 degree ceiling (stricter than the SDK's 5). Do not relax it; there is no measured basis.

## Testing changes

`tests/test_record_raw_state_prompts.py` (the LED prompts), `tests/test_calibration_capture.py` and `tests/test_simulated.py` (LED mismatch, idle checks) patch `builtins.input` with scripted answers. Extend those when you add a prompt or row. Manual smoke check:

```powershell
python examples\record_raw_state.py --output rehearsal\idle.jsonl --robot-id r --arm-label x --controller-label x --driver none --operator XX --pose-note t --simulate --acknowledge-connect-handshake
```

(answer the LED keys). Review with `scripts/review_lab_logs.py --idle`; the report repeats SIMULATED.

## Do not

- Do not add a script that connects without the acknowledgment flag and an `--simulate` path.
- Do not add motion to these examples; the 1 degree jog and the one-motor stream trial live in `scripts/arm.py`. Travel defaults to vendor windows only; caller caps are optional. Both stream procedures require vendor Home.
- Do not put lab-specific paths, robot IDs or operator names in defaults.
