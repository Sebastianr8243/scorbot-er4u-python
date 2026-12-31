# lerobot_robot_scorbot

The ScorBot ER-4U as a LeRobot `Robot`, on Stack 2 (`scorbot.policy_arm.PolicyArm` over `Scorbot.start_stream`). **Real arm OFF by default:** `simulate=false` (the default) is refused with `REAL_ARM_REFUSED` unless `real_arm_confirmed=true` is also set. The real-arm path is **unverified on the arm**. LeRobot's tools connect outside their cleanup and have no stop key; the plugin installs cleanup hooks for an opted-in real session.

Set `--robot.speed_pct` to 1–100% of the vendor `MaxSpeed` (default 25%) to configure the `PolicyArm` stream speed.

Checked 2026-11-01 against `lerobot` 0.6.1 (Python 3.12.2, torch 2.11.0 CPU, `lerobot[dataset]` for `datasets` 4.8.5 and `av` 15.1.0, `ruckig` 0.19.4) with `examples/lerobot_sim_check.py`: LeRobot's plugin loader finds `robot.type=scorbot` and both teleoperators; `make_robot_from_config`, connect, observe, eight small actions and disconnect; the real `lerobot-record` for 2 episodes of 3 s at 10 fps with the scripted teleoperator and no cameras; the dataset reloaded with `LeRobotDataset` (60 frames, `robot_type` `scorbot_sim`, every action within 0.5 degree of the last, the next observation within 0.7 degree of each action); episode 0 replayed through a fresh simulated robot (observations within 0.1 degree of the recorded ones). `lerobot-record` without `--robot.simulate=true` stops with the refusal. That says nothing about the arm, a camera, a person at the keyboard teleoperator, training or `lerobot-eval`.

Re-checked 2026-12-10 against `lerobot` 0.7.0 (Python 3.12, torch 2.15.0 CPU, `datasets` 5.2.0, `av` 15.1.0) with no plugin code change: `examples/lerobot_sim_check.py` passed all six checks with and without `--cameras` (mujoco), and `tests_extra/test_lerobot_scorbot_plugin.py` passed (58 passed, 3 skipped). Same limits as above.

Re-checked 2026-12-12 against `lerobot` 0.7.1, upgraded in place in `lerobot-stack2` (`pip install "lerobot[dataset]==0.7.1"`; torch 2.11.0 CPU, `datasets` 4.8.5 and `huggingface_hub` 1.33.0 kept, `transformers` not installed) with no plugin code change: plugin tests 71 passed with `-n 2` (with `pynput`); `lerobot-teleoperate` (scripted, 5 s at 10 Hz), `lerobot-record` (2 episodes of 3 s, local only) and `lerobot-replay` exited 0; `examples/lerobot_sim_check.py` passed all six checks without cameras. With `--cameras` it passed 1 of 3 runs: the others hit the simulator's 0.5 s reply timeout or a short episode under CPU load, and the 0.7.0 venv failed 3 of 3 the same way on the same code. In 0.7.1 Trackio settings belong to `lerobot-train` only; `lerobot-record` rejects `--trackio.enable=false`. Same limits as above.

## Install and check (a separate venv, never the lab `.venv`)

```powershell
py -3.12 -m venv "$env:USERPROFILE\envs\lerobot-stack2"
& "$env:USERPROFILE\envs\lerobot-stack2\Scripts\python.exe" -m pip install "lerobot[dataset]==0.7.1"
& "$env:USERPROFILE\envs\lerobot-stack2\Scripts\python.exe" -m pip install -e ".[planning]"
& "$env:USERPROFILE\envs\lerobot-stack2\Scripts\python.exe" -m pip install -e plugins/lerobot_robot_scorbot --no-deps   # LeRobot finds lerobot_robot_* by name
& "$env:USERPROFILE\envs\lerobot-stack2\Scripts\python.exe" examples/lerobot_sim_check.py                             # all checks passed, exit 0
```

Without the `dataset` extra, `lerobot.datasets` refuses to import. On Windows set `$env:PYTHONUTF8 = "1"` before calling `lerobot-record` yourself. A `torchcodec` load error is printed and LeRobot falls back to PyAV; it does not matter without cameras.

The keyboard teleoperator needs `pynput` even to be built (`pip install "lerobot[pynput-dep]"` in the same venv; 1.8.2 was used). The letter map and listener integration have automated tests; no person has tried these keys under `lerobot-record`.

## Record your first sim demo

1. From the repository root in PowerShell, use the separate venv installed above. Activate it, install the keyboard extra only if pynput is missing, and enable UTF-8 output:

```powershell
. "$env:USERPROFILE\envs\lerobot-stack2\Scripts\Activate.ps1"
python -m pip install "lerobot[pynput-dep]"   # only if pynput is missing
$env:PYTHONUTF8 = "1"
$env:HF_HUB_OFFLINE = "1"
```

If activation is unavailable, call `python.exe`, `lerobot-record.exe` and `lerobot-replay.exe` under `$env:USERPROFILE\envs\lerobot-stack2\Scripts` by their full quoted paths with `&`. Twin cameras also need the existing MuJoCo installation.

2. Record two 20 s episodes at 10 fps with 5 s to reset between them. Use a fresh dataset root under `rehearsal/` each run. Both cameras are 320x240; images are saved without video encoding and nothing is pushed to the hub. 

```powershell
python -m lerobot_robot_scorbot.record --robot.type=scorbot --robot.simulate=true --teleop.type=scorbot_joint_keys `
  --robot.cameras="{front: {type: scorbot_twin, camera: front, width: 320, height: 240}, wrist: {type: scorbot_twin, camera: wrist, width: 320, height: 240}}" `
  --dataset.repo_id=local/my_first_sim_demo --dataset.root=rehearsal/my_first_sim_demo --dataset.single_task="move the arm" `
  --dataset.push_to_hub=false --dataset.num_episodes=2 --dataset.episode_time_s=20 --dataset.reset_time_s=5 --dataset.fps=10 `
  --dataset.video=false --play_sounds=false
```

Note: LeRobot 0.7 adds `--dataset.streaming_encoding=true` for live video encoding; the command above is checked on 0.6.1.

3. During each episode, hold a joint key from the [Teleoperators table](#teleoperators) to step its target; release to hold. Use t/g for wrist pitch, l/j for wrist roll and o/c to open/close. Letters work with shift held; opposite keys cancel, and o+c holds the gripper. **Keys are global:** pynput hears them in any window, so keep this terminal focused and do not type elsewhere. Right arrow (or n) ends the episode early, left arrow (or r) re-records it, and Esc (or q) stops recording. Releasing Esc also stops the teleoperator's listener; its last target holds. A USB foot pedal that acts as a keyboard (sending those keys) needs no code.

4. After recording exits, reload the local dataset and print its frame count and features. Expect roughly 400 frames if both episodes ran their full length, six state/action values and front/wrist image features. Early endings and slow gripper frames can reduce that count.

```powershell
python -c "from lerobot.datasets.lerobot_dataset import LeRobotDataset; d = LeRobotDataset('local/my_first_sim_demo', root='rehearsal/my_first_sim_demo'); print(d.num_frames, d.features)"
```

Replay episode 0 with the same simulator robot and camera arguments:

```powershell
lerobot-replay --robot.type=scorbot --robot.simulate=true `
  --robot.cameras="{front: {type: scorbot_twin, camera: front, width: 320, height: 240}, wrist: {type: scorbot_twin, camera: wrist, width: 320, height: 240}}" `
  --dataset.repo_id=local/my_first_sim_demo --dataset.root=rehearsal/my_first_sim_demo --dataset.episode=0 --dataset.fps=10 `
  --play_sounds=false
```

5. This is a hand-run recipe, not a completed human trial. No person has tried these keys under `lerobot-record`; which way the real arm turns, physical zero and calibration remain unverified. The twin is a nominal visual model.

## Real-arm switch (unverified on the arm)

Use only after `scripts/arm.py --jog` passes on the arm. Keep a hand on the red physical stop. Connect runs vendor Home, which moves the wrist and closes the gripper.

Set `--robot.calibration_path=calibration/lab-er4u-1.json` to load a validated file for the configured `robot_id`.
Follow rows D1–D3 of the [physical calibration procedure](../../docs/lab/PHYSICAL_CALIBRATION.md) and fit the
file with `scorbot analyze fit-calibration`. With no file, the real arm still connects, reports uncalibrated,
and warns that its joint angles use unmeasured vendor priors. The file supplies the driver’s Home check.
The plugin’s action and observation angles still use the vendor conversion. Simulation reports calibrated.
The recording wrapper logs `calibration_source_sha256` per episode (`none` when no file is loaded).

**Real arm, keyboard teleop** (no recording; letter keys in the teleoperator table below; Ctrl+C ends it and switches the motors off). From the repository root, in the LeRobot venv from step 1 of the sim demo:

```powershell
lerobot-teleoperate --robot.type=scorbot --robot.simulate=false --robot.real_arm_confirmed=true `
  --robot.log_dir=logs/lerobot-real --teleop.type=scorbot_joint_keys --fps=10
```

Checked 2026-12-07 in simulation only (`--robot.simulate=true` with `scorbot_joint_scripted`): `lerobot-teleoperate` ran our robot at a steady 10 Hz. To record instead, use the `lerobot-record` command from the sim demo with the same three robot arguments and a separate real-data root.

Use a single real connection. The plugin registers an `atexit` cleanup before connecting. Any error or Ctrl+C inside `connect`, `get_observation` or `send_action` closes the arm before it propagates; one between calls ends the program, and the `atexit` cleanup closes the arm then. There is deliberately no Ctrl+C handler: stopping from inside one could cut into a command the main thread is sending. Cleanup calls `PolicyArm.close()` (stream end, motors off, disconnect) once per connection and tolerates cleanup errors. `transport` defaults to `auto` (Intelitek's driver first, as `scripts/lab_day.py`). With either real-arm switch absent, no hardware is constructed. Simulator sessions install no process hooks.

These are desk-tested cleanup attempts, **unverified on the arm**; Python cleanup cannot run after forced process termination or power loss, and cannot guarantee motor-off delivery over a failed USB link. The physical stop remains authoritative. There is still no LeRobot stop key.

## Commands (lerobot 0.6 and 0.7)

LeRobot does the recording, the dataset and the cameras; this plugin adds only the robot, its teleoperators and two camera types LeRobot lacks (twin and MJPEG). From the repository root, in the LeRobot venv, after step 1 of the sim demo. Flags are from `lerobot-record` and `lerobot-teleoperate` in lerobot 0.6.1; the sim check runs the same `lerobot-record` flags on 0.7.0.

A USB webcam is LeRobot's own `type: opencv` camera in the robot's `cameras` dict (`OpenCVCameraConfig`: `index_or_path`, `width`, `height`, `fps`, optional `fourcc`, `color_mode`, `rotation`). `lerobot-find-cameras opencv` lists the indexes and saves a test frame from each. LeRobot sets width, height and fps on the device and stops if the webcam refuses them; pick a mode the webcam reports.

Sim, teleoperate (no dataset):

```powershell
lerobot-teleoperate --robot.type=scorbot --robot.simulate=true --teleop.type=scorbot_joint_keys --fps=10
```

Sim, record with the twin cameras: step 2 of the sim demo above.

Real arm, teleoperate with a webcam (read the real-arm switch below first):

```powershell
lerobot-teleoperate --robot.type=scorbot --robot.simulate=false --robot.real_arm_confirmed=true `
  --robot.log_dir=logs/lerobot-real `
  --robot.cameras="{front: {type: opencv, index_or_path: 0, width: 640, height: 480, fps: 30}}" `
  --teleop.type=scorbot_joint_keys --fps=10
```

Real arm, record with a webcam:

```powershell
python -m lerobot_robot_scorbot.record --robot.type=scorbot --robot.simulate=false --robot.real_arm_confirmed=true `
  --robot.log_dir=logs/lerobot-real `
  --robot.cameras="{front: {type: opencv, index_or_path: 0, width: 640, height: 480, fps: 30}}" `
  --teleop.type=scorbot_joint_keys `
  --dataset.repo_id=local/my_first_real_demo --dataset.root=logs/my_first_real_demo --dataset.single_task="move the arm" `
  --dataset.push_to_hub=false --dataset.num_episodes=2 --dataset.episode_time_s=20 --dataset.reset_time_s=5 --dataset.fps=10 `
  --play_sounds=false
```

The webcam commands are unverified: no webcam has been run with this robot.

## Train and run a policy

Run in simulation on 2026-12-30 with lerobot 0.7.1: record, train and run all completed. The policy was trained for only 60 steps, so this shows the commands work, not that the policy does a task. **Never run on the arm.**

Train (needs `pip install "lerobot[training]==0.7.1"`; use `--policy.device=cuda` on an NVIDIA GPU, `mps` on a Mac):

```powershell
lerobot-train --dataset.repo_id=local/my_first_real_demo --dataset.root=logs/my_first_real_demo `
  --policy.type=act --policy.device=cuda --policy.push_to_hub=false --output_dir=outputs/act_first
```

The first training downloads ResNet weights; `--policy.pretrained_backbone_weights=null` skips that (used for the simulated run). LeRobot 0.7.1 has no `--wandb.enable` flag.

Run the policy for 20 s. The cameras must have the names and sizes used for recording:

```powershell
lerobot-rollout --policy.path=outputs/act_first/checkpoints/last/pretrained_model --policy.device=cuda `
  --robot.type=scorbot --robot.simulate=false --robot.real_arm_confirmed=true --robot.speed_pct=10 --robot.log_dir=logs/lerobot-real `
  --robot.cameras="{front: {type: opencv, index_or_path: 0, width: 640, height: 480, fps: 30}}" `
  --strategy.type=base --task="move the arm" --fps=10 --duration=20 `
  --return_to_initial_position=false --play_sounds=false
```

**Keep `--return_to_initial_position=false` on the real arm.** LeRobot's default is true: when the run ends, including on Ctrl+C, it drives the arm back toward its start pose for about 3 more seconds and can move the gripper. With false, it stops commanding and disconnects, which switches the motors off. The red physical stop is the only emergency stop.

## Twin cameras (simulator images)

`type: scorbot_twin` (`sim_cameras.py`, needs `mujoco`; 3.17.0 used) renders the MuJoCo twin (`scorbot/mujoco_twin.py`). On every `get_observation` the robot reads the five joint angles and `gripper.pos` together and poses the twin with exactly those angles (they are already the twin's convention, see "Angle convention"), arm and jaw under one lock (`set_pose`, `set_jaw`, no physics step) and renders the cameras. Each frame shows the pose and jaw opening in the same observation. Frames are `uint8` `(height, width, 3)` RGB, at most 640x480.

```powershell
python -m lerobot_robot_scorbot.record --robot.type=scorbot --robot.simulate=true `
  --robot.cameras="{front: {type: scorbot_twin, camera: front, width: 320, height: 240}, wrist: {type: scorbot_twin, camera: wrist, width: 320, height: 240}}" `
  ...   # the rest as above
```

Checked 2026-11-03 with `examples/lerobot_sim_check.py --cameras` (lerobot 0.6.1, mujoco 3.17.0, Windows 11): 3 episodes of 3 s at 10 fps with both cameras at 160x120, 90 frames reloaded with image features, replayed frame 0 identical to the recorded one. The scene is nominal solids, not CAD and not measured. The jaw now follows the observed `gripper.pos`, from nearly touching at 0 percent to the original plate centres at y = +/-24 mm at 100 percent. The block never moves because the arm is posed, not simulated. Off-screen rendering that fails raises with the reason. Two 160x120 renders took about 30 ms per observation on this laptop in that check.

## WiFi camera (ESP32)

The plugin registers `type: mjpeg` for HTTP multipart JPEG streams, including the
ESP32 CameraWebServer. LeRobot's `opencv` camera cannot read one: its `index_or_path` is an int or a
`Path` (on Windows `http://host/stream` becomes `http:\host\stream`), and it sets and checks width, height
and fps on the device. Add this flag to the simulator record command above:

```powershell
--robot.cameras='{front: {type: mjpeg, url: "http://192.168.4.1:81/stream", width: 320, height: 240, fps: 30}}'
```

Frames are RGB by default (`color_mode: bgr` is also supported). Width and height
resize decoded frames locally; fps describes the requested recording rate and does
not reconfigure the ESP32. `timeout_s` defaults to 2 seconds. The background reader
keeps only the newest frame; missing fresh frames raise a timeout. Tested against a
local synthetic MJPEG server; **unverified on real ESP32 hardware**.

## Recorded action and clamp count

`python -m lerobot_robot_scorbot.record` takes the same arguments as `lerobot-record` and is the command these docs use. `lerobot-record` (0.7.0) writes the teleoperator's action to the dataset, not the one `send_action` returned (LeRobot's own TODO). So `send_action` writes what it sent into the action dict it was given, which LeRobot records after the call: the dataset's action is what the arm was sent, clamped or not. The wrapper refuses to start if LeRobot's default pipelines stop passing that dict through, and after each recorded episode it logs `scorbot: episode N: K clamped frames`, which `scripts/dataset_audit.py --record-log` reads for its clamp check when the dataset has no clamp column. `ScorbotRobot.last_clamped` names the joints the last call sent short of the ask; `clamped_frames` counts such calls since construction. The keyboard and scripted teleoperators return a fresh dict each frame, so writing into it changes nothing they keep. LeRobot's installed files are not changed.

Known limit: the guard (`PolicyArm`, unchanged) keeps the target within 1.5 degrees of the measured joint, and the stream must be able to stop within that at the vendor's acceleration (MaxAccel / 1.5). That caps tracking at about 12 deg/s on the base and 14 deg/s on the shoulder, whatever `step_limit` or `speed_pct` is. In the simulator a 30 deg/s base sweep at 30 fps is clamped on nearly every frame; the dataset then records the slower sent path. Derived from vendor priors and the simulator; **unverified on the arm**.

## Angle convention

One model for observation, action, teleop and twin (#291): the vendor's count/angle conversion read from USBC.dll (`scorbot/vendor_model.py`), in the USNA toolbox's signs (`scorbot/source_model.py`), from absolute encoder counts (vendor Home zeroes them).

| | |
|---|---|
| Units | degrees, absolute (not from home) |
| Joints | `base`; `shoulder`: the upper arm's angle to the horizontal; `elbow`: relative to the upper arm; `pitch`: relative to the forearm; `roll` |
| Home (vendor Home) | base 0, shoulder +120.28 (upper arm 30 degrees back past vertical), elbow -95.02, pitch -88.81, roll 0 |
| Signs | positive shoulder, elbow and pitch lift (toolbox). Base is the vendor's: +1000 base counts read -7.05 degrees |
| Coupling | the elbow motor sets the forearm's angle to the floor and the two wrist motors the gripper's pitch (half their difference) and roll (half their sum). Holding `elbow` while `shoulder` moves turns the elbow motor too; holding `pitch` while the forearm turns moves the wrist motors |
| Limits (vendor ROB_4u window, the guard) | base -132..174, shoulder -31..124, elbow -160..115, pitch -115..113, roll -570..570, plus EncLimit counts. From home only about 3.7 degrees of shoulder are left backward (toward 124) and about 150 forward |
| Scale | counts per degree 141.89 base, 113.51 shoulder and elbow, 27.9 per wrist motor (NoEnc90 / 90) |

The lead (1.5 degrees ahead of the measured joint) and step (0.5 degree per call, or the speed step) limits are in these degrees; a coupled motor's lead is held to 1.5 degrees of its own axis as well, so shoulder and elbow both leading the same way hold the frame. The legacy scale (`Scorbot.preview_jog` / `plan_jog`: shoulder 115 counts per degree, base positive the other way, elbow as the forearm's angle to the floor) and the GUI's 90/-90 home are not used on this path; `preview_jog` and the legacy jog keep their own scale for the Stack 1 callers. Before #291 the dataset values were degrees from home in that legacy scale; no real dataset was recorded in it. All of this is vendor priors: **unverified on the arm** until the lab Scorbase reading (#287).

## Shape

| | |
|---|---|
| Observation | `base.pos`, `shoulder.pos`, `elbow.pos`, `pitch.pos`, `roll.pos`: measured absolute joint degrees ("Angle convention"; vendor prior, uncalibrated, unverified on the arm), plus one `(height, width, 3)` frame per camera. `gripper.pos`: the measured jaw in percent open, `100 x count / RangeEnc` (0 closed, 100 open) |
| Action | the same six keys. `gripper.pos` is binary: below 50 closes, 50 or more opens, missing or not a number holds; a change pauses the stream for the blocking vendor gripper move and restarts it (that frame is slow), and `send_action` returns the value applied, 0 or 100. A fault during the move disconnects. The five joints are an absolute target. `PolicyArm` clamps it: 0.5 degree per call (or, with `step_limit=speed`, what `speed_pct` of the vendor's MaxSpeed covers since the last call, at most 1.5 degrees), both Intelitek travel windows (ROB_4u joint angles and EncLimit absolute counts) after vendor Home, 1.5 degrees ahead of the measured joint; for pitch and roll each, one wrist motor carrying both. Call at least every 0.5 s or the stream holds |
| Config | `simulate` (true for rehearsal; false requires `real_arm_confirmed=true`, default false) (connect runs the vendor Home, which moves the wrist and closes the gripper), `log_dir` (the controller event log, default `rehearsal/lerobot`), `robot_id`, `calibration_path`, `cameras`, plus LeRobot's `id` and `calibration_dir` |
| Name | `scorbot_sim` for simulation, `scorbot` for real sessions; `lerobot-record` writes this as the dataset's `robot_type` (a v3 dataset has no `data_source` field) |

## Teleoperators

| Type | What it does |
|---|---|
| `scorbot_joint_keys` | Letter keys below drive all five joints, including wrist pitch and roll, and o/c drive the gripper. Each loop with a joint key held moves the target by `step_deg` (default and most 0.5), through `scorbot.policy_arm.clamp`, from the target the robot last commanded (`send_action`'s return, read through `robot.commanded_action()`), so releasing the key stops the arm even when the lead limit or a vendor window made the robot command less than was asked; the robot applies both vendor travel windows using its session Home counts, with no teleoperator travel cap. Needs `pynput`. **No person has tried it under `lerobot-record`** |
| `scorbot_joint_scripted` | Walks `--teleop.script="base,shoulder,elbow[,pitch,roll];..."` (absolute degrees; pitch and roll at their home angles when left out; the default walks a degree or two around home, shoulder forward) at `step_deg` per loop, around again. For unattended runs and the check |

| Joint / gripper | Positive / open | Negative / close |
|---|---|---|
| Base | a | d |
| Shoulder | s (back and down: toward the 124 degree limit, about 3.7 degrees away at home) | w (up: forward toward vertical from home) |
| Elbow | k | i |
| Wrist pitch | t | g |
| Wrist roll | l | j |
| Gripper | o (100 percent) | c (0 percent) |

Letters also work with shift held. Duplicate keys count once, opposite joint keys cancel and o+c holds the gripper. Right/left arrows, Esc, n, r and q are left to `lerobot-record`: right/n ends an episode, left/r re-records, Esc/q stops. Unbound keys hold the target. A stopped keyboard listener also holds its last target. Which way the real arm turns is unverified.

Named apart from the Stack 1 teleoperators (`scorbot_keys`, `scorbot_scripted` on `main`) so both plugins can share one venv. The map logic is in `teleop_map.py` and needs no lerobot.

When a vendor window rejects a frame, PolicyArm holds only the joints whose own move it rejects, at their last allowed target, and moves the rest; if joints are rejected only together (the coupled wrist), the whole frame holds. **Action values.** `send_action` converts each action value with `float()` (plain numbers, numpy scalars, 0-d torch tensors), so `lerobot-replay` and policies that hand it tensors move the arm. A NaN or infinite value, or one that is not a single number (a multi-element array), raises `ValueError` naming the key and does not disconnect; before this a NaN or tensor was silently held. A missing key, a bool or a string still holds, as `PolicyArm` decides.

"Shoulder up" is w. How it was decided: at home the upper arm stands at +120.28, 30 degrees back past vertical, and the elbow axis sits 221 mm x sin(shoulder) above the shoulder axis. Lowering the angle toward 90 raises that height (0.86 to 1.0 of 221 mm) and swings the arm forward into the workspace; raising it goes back toward the 124 limit, the direction that froze the #281 sim run. Past 90, w keeps swinging forward and the elbow comes down in front. Every other key is the sign of its joint angle. Roll can exceed 360 degrees when both windows allow it. Zero and signs on our arm remain unverified until the lab check (#287).

## Not done yet

- **The gripper is binary and blocking.** Open or closed only, no width or force; each change stalls the loop for the vendor move plus a stream restart. Unverified on the arm. Teleop: `scorbot_joint_keys` opens with o and closes with c; `scorbot_joint_scripted` takes an optional sixth number per waypoint (0 to 100).
- `examples/lerobot_sim_check.py` was last run against lerobot 0.7.1 with the five joints and the gripper on 2026-12-12: all six checks passed without cameras; with `--cameras` 1 of 3 runs passed (simulator reply timeout under load; 0.7.0 passed 0 of 3 on the same code). On 2026-12-30 it passed with `--cameras` (one run, 0.7.1, on a Mac). Its replay check (0.25 degree between replayed and recorded observations) is tight and failed some runs on simulator timing alone, with or without the gripper.
- Twin block contact (the arm and jaw are posed, not simulated).
- The real-arm path (explicit opt-in, unverified on the arm), real cameras with this robot, and a policy trained on real demos.

## Tests

`tests_extra/test_lerobot_scorbot_plugin.py`: without lerobot it uses stand-in base classes (default refusal, real-arm opt-in patched to the simulator, idempotent cleanup and process hooks, features, a simulated drive, both teleoperator maps, the check's record command); with lerobot importable it also checks registration, `make_robot_from_config`, both teleoperators and twin camera frames. `tests_extra/test_mujoco_twin.py` checks the pure jaw mapping and, with MuJoCo installed, plate separation and holding under physics. See the [teleop requirements](../../docs/requirements/lerobot-teleop.md). Run the repository's full suite in the lab `.venv`: in the lerobot venv, draccus 0.11.6 installs its own top-level `tests` package, which hides this repository's `tests/` (8 modules fail to import there). In the lerobot venv run only these two extra test files.
