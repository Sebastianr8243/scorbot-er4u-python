# The LeRobot chain on Stack 2

**As of 2026-12-13, branch `main`.** Desk review of LeRobot -> plugin -> `PolicyArm` -> stream -> USB -> Intelitek controller (from code and LeRobot 0.7.1). On the arm, vendor Home passed (2026-12-10, ~2 of 3 on 2026-12-11; error 201 replay fixes #306 and #324 unverified on the arm), 1-degree jogs (base, shoulder, elbow) passed 6 of 6 legs, and a streamed base move (+142 counts and back) passed twice on 2026-12-11; `PolicyArm`, wrist jog, multi-joint streams, gripper, software stop, and the LeRobot plugin remain unverified on the arm. Evidence levels: [`STATUS.md`](STATUS.md).

```mermaid
flowchart LR
    L["LeRobot loop<br/>lerobot-record, 30 fps default"] --> P["plugin ScorbotRobot<br/>dict of .pos degrees"]
    P --> A["PolicyArm<br/>clamp per call"]
    A --> S["Stream / StreamCore<br/>Ruckig, 24 ms period"]
    S --> U["Scorbot USB worker<br/>auto (device_file) or pyusb"]
    U --> C["Intelitek controller<br/>own servo loop"]
```

## 1. Each link

| Link | Job | Interface | Plug-in | Rate and latency (desk numbers) | Proof today |
|---|---|---|---|---|---|
| LeRobot loop (`lerobot_record.py`) | Per frame: `get_observation()`, policy/teleop action, `send_action()`, write frame, sleep to period | `Robot` ABC (`lerobot/robots/robot.py`): features, connect, observe, act, disconnect | Official | `--dataset.fps` (default 30, 33 ms/frame); warns and slows on overrun, never skips arm call | lerobot 0.7.1 |
| Plugin (`plugins/lerobot_robot_scorbot`) | Maps `base.pos`, `shoulder.pos`, `elbow.pos`, `pitch.pos`, `roll.pos`, binary `gripper.pos` to `PolicyArm`; refuses the real arm without explicit opt-in (`simulate=false`, `real_arm_confirmed=true`) | `RobotConfig.register_subclass("scorbot")`, package named `lerobot_robot_*` so `register_third_party_plugins` imports it | Official (`register_third_party_plugins`, same ABC as `so101_follower`) | Negligible; 1 `observe()` per `get_observation`, 1 `act()` per `send_action` | Sim 2026-12-12 against `lerobot` 0.7.1 (#330: `lerobot-teleoperate`, `lerobot-record`, `lerobot-replay`, `examples/lerobot_sim_check.py` without cameras; earlier 0.6.1 on 2026-11-03 and 0.7.0 on 2026-12-10); real-arm opt-in tests (`tests_extra/test_lerobot_scorbot_plugin.py`); unverified on the arm |
| `PolicyArm` (`scorbot/policy_arm.py`) | Safety clamp: step/call, both vendor travel windows, lead margin; runs `vendor_home` on connect | `connect / observe / act / close`, absolute joint degrees (vendor model in toolbox signs, #291) | Ours | `observe()` waits for a new reply (`packet.snapshot(after_index=...)`). Since #110, `act()` reuses it once if under `MAX_REUSE_AGE_S` (48 ms, 2 periods), else reads fresh (the second read used to cost up to one 24 ms stream period; slow policies never clamp on stale state) | Unit tests 2026-11-03 (`tests_extra/test_policy_arm.py`, 24 ms sim delay; #77 2026-11-02); sim 2026-11-01; unverified on the arm |
| Stream (`scorbot/streaming.py`, `stream_control.py`) | Starts near home (within 20 counts, resume exempt) and at rest; jerk-limited Ruckig plans 1 setpoint/period; holds after 0.5 s idle; faults on lead, error word, or vendor travel/pose window | `start_stream(...)` -> `set_target(counts)`; any thread | Ours | 24 ms period (prior `PCPeriod x USBCPeriod`); new target applies next period (0 to 24 ms + Ruckig ramp) | Unit tests (#179, #181, #182; `tests/test_streaming_b.py`, `tests/test_stream_built_rows.py`); streamed base move (+142 counts and back) passed twice on the arm (2026-12-11, `logs/arm-real-20261211T025232.jsonl`, `logs/arm-real-20261211T025719.jsonl`); wrist, multi-joint streams, and software stop unverified on the arm |
| USB worker / transport (`scorbot/robot.py`, `scorbot/transport/`) | 1 message out, 1 reply in per period; legacy order 21 sends three (or five with wrist) absolute setpoints | `--transport auto` (ERUSB default) or `pyusb` (WinUSB) | Ours | Expected gap 14 to 25 ms (step P); silent ERUSB read ~5 s (ledger PL31) | Connect/idle E4 (2026-09-29); the removed legacy Home failed at 4.2 s (2026-10-06); vendor Home passed on `device_file` (2026-12-10, ~2 of 3 on 2026-12-11; #306/#324 unverified on the arm); 1-deg jogs (6 of 6 legs) and base stream (twice, 2026-12-11) E4 |
| Intelitek controller | Closes motor position loops | Encoder-count setpoints | Vendor | Unknown on this arm | Stack 1 vendor Home E4 (2026-10-20, via DLL) |

**Vs `so101_follower`:** SO-101 writes `Goal_Position` to Feetech servos (servo PID smooths), with an optional `max_relative_target` clamp against `Present_Position`. We clamp in `PolicyArm.clamp` and smooth with Ruckig in the stream. SO-101 reads its bus once per observation and once more only when the clamp is on; we read once per frame when `send_action` runs within 48 ms (#110), else twice.

## 2. Action format, smoothing, speed ceiling

- **Action:** absolute target dict (`base.pos`, `shoulder.pos`, `elbow.pos`, `pitch.pos`, `roll.pos` in absolute degrees from the vendor model in toolbox signs (#291), uncalibrated) + binary `gripper.pos` (section 3). (`so101_follower` adds `wrist_flex`, `wrist_roll`, `gripper.pos` 0 to 100.)
- **Stored actions:** `lerobot-record` stores the action it asked for (its own TODO at the `send_action` call), so stored actions can differ from what the arm got. Since #280, `send_action` writes sent values back into the dict so lerobot 0.7 records them; `python -m lerobot_robot_scorbot.record` logs clamped frames per episode and refuses to start if LeRobot stops passing that dict.
- **Double smoothing:** `PolicyArm.clamp` cuts each call's step, then `StreamCore` runs Ruckig every 24 ms (`speed_pct` x MaxSpeed, vendor accel/jerk). Action chunks from a policy arrive as one target per frame; nothing interpolates between frames except Ruckig.
- **Travel:** After session vendor Home, PolicyArm accepts only counts inside Intelitek `EncLimit` whose `vendor_model.counts_to_joints` angles fit `ROB_4u.INI` `[Limits]`. Out-of-bounds frames hold the previous target (no extra degree cap). Zero and signs are unverified until lab G/X.

Speed ceiling (deg/s) from vendor priors (MaxSpeed 6500 counts/s; base 141.9, shoulder/elbow 113.5 counts/deg in `scorbot/nominal.py`). The arm gets the lower of PolicyArm's step and the stream's velocity limit. Desk arithmetic, unverified:

| Step mode | `speed_pct` | 10 fps | 30 fps |
|---|---|---|---|
| `fixed` (default): 0.5 degree/call | 25 | 5 | base 11.5, shoulder and elbow 14.3 (stream limit; step allows 15) |
| `fixed` | 100 | 5 | 15 |
| `speed` (#77): MaxSpeed x pct x dt, max 1.5 degrees/call | 25 | base 11.5, shoulder and elbow 14.3 | same |
| `speed` | 100 | 15 (1.5 degree/call cap) | base 45, shoulder and elbow 45 (cap; MaxSpeed allows 45.8 and 57.3) |

The target never leads the measured joint by more than 1.5 degrees (so a lagging arm slows the command), and below 2 calls/s the stream holds. If `act()` waits (section 1) plus cameras exceed 33 ms, LeRobot then runs slower than 30 fps; `fixed` mode loses speed while `speed` mode scales with elapsed time.

## 3. The gripper gap

Closed on the simulator (#112) using binary `gripper.pos` (`PolicyArm.set_gripper`). Observation: `100 x count / RangeEnc` (`GetJaw`: 2857 counts = 57 %). Action thresholds at 50 (0 closed, 100 open, like SO-101); non-numeric or unchanged values (compared to last applied, not measured jaw, so a jaw stopped by an object is not re-commanded every frame) are no-ops. A change stops the stream to rest, calls `open_gripper` or `close_gripper`, restarts the stream (resume exempt under ST02, #179), and returns 0 or 100. Faults disconnect (motors off). Cost: the loop stalls for the gripper move plus a stream restart, logged by `lerobot-record` as a slow frame. Unverified on the arm; slow-frame duration on hardware is unknown.

Three prior blockers before #112 (`PolicyArm` drove `limits.ARM_MOTORS` only):
1. `Scorbot.move_gripper` is refused while streaming (`_refuse_if_streaming`), and streams hold arm slots only.
2. Fixed (#96): the gripper needs a vendor Home in the session, but `PolicyArm.connect` used the removed legacy Home (failed 2026-10-06, cleared `_gripper_homed`). It now runs `vendor_home` (no typed confirmations since 2026-12-05; the red stop is the safety), which leaves `_gripper_homed` set. Simulator only; unverified on the arm.
3. The vendor gripper move is a blocking S-curve to 5000 or 0 counts, with no force limit and unknown duration on this arm.

The continuous-slot alternative needs a gripper setpoint inside order 21, unseen in captures and not worth building before the arm streams.

## 4. Stack 1 vs Stack 2 behind LeRobot

Separate plugins: Stack 1 uses `lerobot_robot_scorbot_stack1` (relative mm xyz + gripper over Stack 1's `Arm` API, in https://github.com/Sebastianr8243/scorbot-er4u-stack1). Datasets are not interchangeable.

| | Stack 1 plugin (vendor DLL) | Stack 2 plugin (this chain) |
|---|---|---|
| Effort to first real run | Low: built (`allow_real`, gripper, cameras) | Medium: built (`simulate=false`, `real_arm_confirmed=true`, vendor limits, binary gripper #112, cleanup hooks); vendor Home (2026-12-10, ~2 of 3 on 2026-12-11; #306/#324 unverified), 1-deg jogs (6 of 6 legs), and base stream (+142 counts and back, twice, 2026-12-11) passed on the arm; wrist, multi-joint streams, gripper, software stop, and LeRobot remain unverified on the arm |
| Risk | Lower: the vendor plans each move inside a measured box (stop-and-go, no mid-move target update) | Higher: base stream (+142 counts and back) passed twice on 2026-12-11, while wrist, multi-joint streams, gripper, and software stop remain unverified on the arm |
| Proof | Vendor Home E4 (2026-10-20); Arm API E3 (lab DLL on fake); sim + FakeArm with lerobot 0.6.1 (2026-10-28) | Sim with lerobot 0.7.1 (2026-12-12, #330, E2; earlier 0.6.1 on 2026-11-01 and 0.7.0 on 2026-12-10); USB connect E4, the removed legacy Home failed (2026-10-06), vendor Home E4 (2026-12-10, ~2 of 3 on 2026-12-11; #306/#324 unverified on arm), 1-deg jogs (base, shoulder, elbow; 6 of 6 legs) and base stream (+142 counts and back, twice, 2026-12-11) E4 |
| Fits | Chunked point moves, slow demos | Continuous joint control for VLA policies |

**First real-arm pick: Stack 1, pending the lab.** Stack 1 homed once (2026-10-20) without moving after Home; Stack 1 needs no code changes. **Long-term pick: Stack 2, pending the lab.** Stack 2 has passed vendor Home (2026-12-10, ~2 of 3 on 2026-12-11; #306/#324 unverified on the arm), 1-degree jogs on base, shoulder, and elbow (6 of 6 legs), and a streamed base move (+142 counts and back, twice on 2026-12-11). It can follow a policy's targets continuously without the vendor DLL once the remaining arm checks pass (Home fixes, wrist and multi-joint streams, gripper, software stop, and calibration).

## 5. Measurements the lab should record

Each replaces a desk prior (order follows the lab checklist; none adds motion beyond steps already planned there except where marked):

| Measurement | How | Gives it |
|---|---|---|
| Streaming period (LeRobot frame budget) | Step P idle gap (median and worst); true streaming period from `scripts/arm.py --stream` | Probe timing line; `host_monotonic_ns` of stream step records |
| Counts per degree and direction, per joint | After Home: `scripts/arm.py --transport device_file --jog`, measure angle with phone level | Counts `scripts/arm.py --jog` prints per +1 degree divided by phone-level angle |
| Stream lag (encoder vs command) | After G: `scripts/arm.py --transport device_file --stream --acknowledge-supervised-motion` (moves) | `scripts/follow_report.py` (#80) on controller log: worst lag, peak speed vs MaxSpeed, overshoot, settle time |
| Replay repeatability (proxy) | `lerobot-replay` is unverified on the arm until lab checks pass (the plugin requires explicit opt-in: `simulate=false`, `real_arm_confirmed=true`). Run `scripts/arm.py --transport device_file --stream` 3 times; compare settled counts and H tape marks (moves) | `measured` counts in final step records; `scripts/follow_report.py` settle time |
| Gripper move time and travel | Step G's three gripper drives: first setpoint to stall time and counts | The `scripts/arm.py` log (`logs/arm-real-*.jsonl`; sets LeRobot slow-frame duration) |
| Stack 1 action rate (first-run pick) | After H (stack1 repo): `examples/arm_latency.py --speed 20`, then `50` (moves, up and down in z) | Its own `logs/arm-latency-*.jsonl`: calls/s for `where`, `move_by`, gripper |
