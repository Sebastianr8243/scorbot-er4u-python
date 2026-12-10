# The LeRobot chain on Stack 2

**As of 2026-11-08, branch `stack2`.** A desk review of LeRobot -> plugin -> `PolicyArm` -> stream -> USB -> Intelitek controller, read from the code and from LeRobot 0.6.1's source in its own venv. Nothing in this chain has run on the arm; every arm number below is unverified until a dated bench log backs it. Status levels are the E-scale in [`STATUS.md`](STATUS.md).

```mermaid
flowchart LR
    L["LeRobot loop<br/>lerobot-record, 30 fps default"] --> P["plugin ScorbotRobot<br/>dict of .pos degrees"]
    P --> A["PolicyArm<br/>clamp per call"]
    A --> S["Stream / StreamCore<br/>Ruckig, 24 ms period"]
    S --> U["Scorbot USB worker<br/>auto (device_file) or pyusb"]
    U --> C["Intelitek controller<br/>own servo loop"]
```

## 1. Each link

| Link | One job | Interface | Plug-in point | Rate and latency (desk numbers) | Proof today |
|---|---|---|---|---|---|
| LeRobot loop (`lerobot_record.py`) | Every frame: `get_observation()`, teleop or policy action, `send_action()`, write the frame, sleep to the frame period | `Robot` ABC (`lerobot/robots/robot.py`): features, connect, observe, act, disconnect | Official | `--dataset.fps` (default 30, so 33 ms a frame); logs a warning and runs slow when a frame overruns, never skips the arm call | lerobot 0.6.1 itself |
| Plugin (`plugins/lerobot_robot_scorbot`) | Map `base.pos`, `shoulder.pos`, `elbow.pos`, `pitch.pos`, `roll.pos` and a binary `gripper.pos` to `PolicyArm`; refuse the real arm without explicit opt-in (`simulate=false`, `real_arm_confirmed=true`) | `RobotConfig.register_subclass("scorbot")`, package named `lerobot_robot_*` so `register_third_party_plugins` imports it | Official: the third-party route `register_third_party_plugins` scans for; `so101_follower` is built in but uses the same `Robot` ABC and feature dict | Adds nothing measurable; one `observe()` per `get_observation`, one `act()` per `send_action` | Sim, 2026-11-03 with the gripper (`examples/lerobot_sim_check.py`: record, reload, replay); real-arm opt-in tests (`tests_extra/test_lerobot_scorbot_plugin.py`) |
| `PolicyArm` (`scorbot/policy_arm.py`) | The one safety clamp: step per call, both vendor travel windows, lead margin; homes with the vendor Home (`vendor_home`) on connect | `connect / observe / act / close`, absolute joint degrees (vendor model in toolbox signs, #291) | Ours (simplest: no LeRobot types) | Each `observe()` waits for a reply newer than the last one read (`packet.snapshot(after_index=...)`); `get_observation()` usually finds one already there after LeRobot's frame sleep. Since #110, `act()` clamps against the reading of the `observe()` just before it, used once and only if it is under `MAX_REUSE_AGE_S` old (ours: two stream periods, 48 ms); otherwise it reads a fresh one. A fast policy or teleop pays one controller wait per frame, not two (the second used to cost up to one 24 ms stream period); a policy whose inference takes longer than 48 ms pays the fresh read, so its lead clamp never uses an old position. Desk proof 2026-11-03: unit tests with a 24 ms simulated reply delay (`tests_extra/test_policy_arm.py`). Unverified on the arm | Unit tests (file last changed 2026-11-03, #110; speed mode #77 merged 2026-11-02); sim 2026-11-01 |
| Stream (`scorbot/streaming.py`, `stream_control.py`) | Starts near home (within 20 counts, resume exempt) and at rest; smooths the latest target into one setpoint per period, jerk-limited (Ruckig); holds after 0.5 s with no target; faults on lead over limit, controller error word or vendor travel/pose window | `start_stream(...)` -> `set_target(counts)`; any thread | Ours | Period 24 ms (vendor `PCPeriod x USBCPeriod`, a prior); a new target is used at the next period, so 0 to 24 ms plus Ruckig's ramp | Unit tests (streaming parts A #179, B #181 and C #182 merged; `tests/test_streaming_b.py`, `tests/test_stream_built_rows.py`); sim 2026-11-01 (`examples/policy_arm_speed_sim.py`, removed in #290) |
| USB worker and transport (`scorbot/robot.py`, `scorbot/transport/`) | One message out, one reply in, per period; legacy order 21 sends three (or five with wrist) absolute setpoints | `--transport auto` (Intelitek's ERUSB driver first, lab default) or `pyusb` (WinUSB) | Ours | Reply gap expected 14 to 25 ms (lab checklist step P); a silent controller costs about 5 s per read on ERUSB (ledger PL31) | Connect and idle read: E4 (2026-09-29); legacy home failed after 4.2 s (2026-10-06); vendor-home port E3 on the fake |
| Intelitek controller | Closes the position loop on each motor | Setpoints in encoder counts | Vendor | Unknown on this arm | Stack 1 vendor Home, 2026-10-20 (E4, through the DLL, not this chain) |

**Compared with `so101_follower`:** its `send_action` writes `Goal_Position` straight to the Feetech servos and lets each servo's own PID smooth; an optional `max_relative_target` clamps each goal against a fresh `Present_Position` read. Ours does the same three things in different places: `PolicyArm.clamp` is our `max_relative_target`, and Ruckig in the stream plays the servo's role because the controller only takes setpoints. The SO-101 reads its bus once per observation and once more only when the clamp is on; we read once per frame when `send_action` follows within 48 ms (#110: `act()` reuses the reading `get_observation()` just made), else twice.

## 2. Action format, smoothing, speed ceiling

- **Action:** a dict of absolute joint targets, `base.pos`, `shoulder.pos`, `elbow.pos`, `pitch.pos`, `roll.pos`, in degrees from this session's home (vendor counts-per-degree prior, uncalibrated), plus a binary `gripper.pos` (section 3). `so101_follower` uses the same shape plus `wrist_flex`, `wrist_roll` and `gripper.pos` (0 to 100).
- **What LeRobot stores:** `lerobot-record` writes the action it *asked for*, not what `send_action` returned (its own TODO at the `send_action` call). Our teleoperators limit each step, but only the robot knows the session Home and applies the vendor travel windows and measured lead margin; stored teleoperator or policy actions can differ from what the arm got. Since #280 the plugin's `send_action` writes what it sent back into that dict, which lerobot 0.7 records after the call, so the stored action is the sent one; `python -m lerobot_robot_scorbot.record` logs clamped frames per episode and refuses to start if LeRobot stops passing the same dict.
- **Smoothing happens twice:** `PolicyArm.clamp` limits each call's step (a hard per-frame cut), then `StreamCore` runs Ruckig every 24 ms with velocity `speed_pct` x MaxSpeed, acceleration and jerk from the vendor's jog profile. Action chunks from a policy arrive as one target per frame; nothing interpolates between frames except Ruckig.
- **Travel:** after this connection's vendor Home, PolicyArm accepts only absolute counts inside the Intelitek EncLimit box whose `vendor_model.counts_to_joints` angles also fit ROB_4u.INI [Limits]. Frames outside either window hold the previous target. No PolicyArm or teleoperator degree cap remains. Zero and signs on our arm are unverified until lab G/X.

Speed ceiling, degrees per second, with the vendor priors (MaxSpeed 6500 counts/s; base 141.9 and shoulder or elbow 113.5 counts per degree from `scorbot/nominal.py`). The arm gets the lower of PolicyArm's step and the stream's velocity limit. All desk arithmetic, unverified:

| Step mode | `speed_pct` | 10 fps | 30 fps |
|---|---|---|---|
| fixed (default): 0.5 degree per call | 25 | 5 | base 11.5, shoulder and elbow 14.3 (stream limit; the step alone would allow 15) |
| fixed | 100 | 5 | 15 |
| speed (#77): MaxSpeed x pct x time since the last call, at most 1.5 degrees per call | 25 | base 11.5, shoulder and elbow 14.3 | same |
| speed | 100 | 15 (1.5 degree per call cap) | base 45, shoulder and elbow 45 (cap; MaxSpeed alone would allow 45.8 and 57.3) |

Two more limits apply on the arm: the target never leads the measured joint by more than 1.5 degrees (so a lagging arm slows the command), and below 2 calls a second the stream holds. If the reply wait in `act()` (section 1) plus cameras push a frame past 33 ms, LeRobot runs slower than 30 fps; the fixed step then loses speed with every slow frame, while the speed mode's step grows with the time since the last call, so its speed survives a slow loop.

## 3. The gripper gap

Closed on the simulator (#112) with the binary pick below: `PolicyArm.set_gripper` and the plugin's `gripper.pos`. The observation is the measured jaw, `100 x count / RangeEnc` (the `GetJaw` percent: 2857 counts is 57 %). The action thresholds at 50; an unchanged or non-numeric value moves nothing; a change pauses the stream, runs the vendor gripper move and restarts the stream, and `send_action` returns the value applied (0 or 100). The no-op compares with the last value applied, not the measured jaw, so a jaw stopped by an object is not re-commanded every frame. A fault during the move disconnects (motors off). Unverified on the arm: no bench log exists, and the length of the slow frame there is unknown.

What stood in the way, before #112: `PolicyArm` drove `limits.ARM_MOTORS` only. Three things:

1. `Scorbot.move_gripper` is refused while a stream runs (`_refuse_if_streaming`), and the stream carries arm slots only.
2. Fixed (#96): the gripper needs a **vendor** Home in the session, and `PolicyArm.connect` used to run the **legacy** `home(start_position_confirmed=True)` (the routine that failed on the arm on 2026-10-06, and one that clears `_gripper_homed`). It now runs `vendor_home` (no typed confirmations since 2026-12-05; the red stop is the safety), which leaves `_gripper_homed` set. On the simulator only; unverified on the arm.
3. The vendor gripper move is a blocking S-curve to fully open (5000 counts) or closed (0), no force limit, of unknown duration on this arm.

Simplest close (pick): a binary `gripper.pos` (0 closed, 100 open, threshold at 50, like the SO-101's 0 to 100 range). On a change, `PolicyArm` closes the stream to rest, calls `open_gripper` or `close_gripper`, and starts a new stream (exempt from the near-home start rule as a resume, ST02, #179). Cost: the LeRobot loop stalls for the gripper move plus a stream restart, which `lerobot-record` logs as a slow frame. The continuous alternative (a gripper slot inside the stream) needs the gripper's setpoint message inside order 21, which no capture shows; not worth it before the arm has streamed at all.

## 4. Stack 1 vs Stack 2 behind LeRobot

They are not behind the same plugin today: Stack 1 has its own, `lerobot_robot_scorbot_stack1` (relative xyz in mm plus gripper, over Stack 1's `Arm` API; Stack 1 now lives in https://github.com/Sebastianr8243/scorbot-er4u-stack1). Datasets from the two are not interchangeable.

| | Stack 1 plugin (vendor DLL) | Stack 2 plugin (this chain) |
|---|---|---|
| Effort to a first real LeRobot run | Low: built, has `allow_real`, gripper and cameras included | Medium (code built; only vendor Home has run on the arm, 2026-12-10): real-arm opt-in (`simulate=false`, `real_arm_confirmed=true`), vendor travel limits, binary gripper (#112) and cleanup hooks built; unverified on the arm until lab steps pass |
| Risk | Lower: the vendor plans each move inside a measured box; but each frame is one blocking point move (no new target mid-move), so motion is stop-and-go | Higher: streaming, its period and its stop sequence have never run on the arm; first trials are one motor, about a degree |
| Proof | Vendor Home E4 (2026-10-20); arm API E3 (desk run on the lab DLL, fake controller); plugin sim and FakeArm with lerobot 0.6.1 (2026-10-28) | Plugin sim with lerobot 0.6.1 (2026-11-01, E2); USB connect E4, legacy home failed (2026-10-06), vendor Home E4 (2026-12-10, once) |
| Fits | Chunked "go there" actions, slow demos | Continuous joint control at a steady rate, which is what VLA policies expect |

**Pick for the first real-arm LeRobot runs: Stack 1, pending the lab.** Both stacks have homed this arm once (Stack 1 2026-10-20, Stack 2 2026-12-10) and neither has run a move after Home; Stack 1's plugin needs no code change to try. **Pick for the long term: Stack 2, pending the lab.** It is the one that can follow a policy's targets continuously without the vendor DLL; it becomes the first choice once step G passes and one supervised `scripts/arm.py --transport device_file --stream` trial follows within its lead limit.

## 5. Measurements the lab should record

Each one fills a number this page only has as a prior. Order follows the lab checklist; none adds motion beyond steps already planned there except where marked.

| Measurement | How | Gives it |
|---|---|---|
| Streaming period (sets the LeRobot frame budget) | Step P gives the idle reply gap (median and worst); the period that counts is the one while streaming, from the `scripts/arm.py --stream` log below | The probe's timing line; the `host_monotonic_ns` of the step records in the `scripts/arm.py --stream` log |
| Counts per degree and direction, per joint | After Home: a 1 degree jog per joint (`scripts/arm.py --transport device_file --jog`), read the angle with a phone level | The counts `scripts/arm.py --jog` prints after each +1 degree, divided by the phone-level angle |
| Stream lag (encoder vs command) | After G, operator go: one supervised `scripts/arm.py --transport device_file --stream --acknowledge-supervised-motion` trial (moves) | `scripts/follow_report.py` (#80) on the controller log: worst lag vs the lead limit, peak speed vs MaxSpeed, overshoot, settle time |
| Replay repeatability (proxy) | `lerobot-replay` is unverified on the arm until lab checks pass (the plugin requires explicit opt-in: `simulate=false`, `real_arm_confirmed=true`). Proxy: run `scripts/arm.py --transport device_file --stream` three times; compare the settled counts at the end of each leg, and the tape marks from step H (moves) | The `measured` counts in each log's last step records; `scripts/follow_report.py` gives each settle time |
| Gripper move time and travel | Step G's three gripper drives: time from first setpoint to stall, and counts travelled | The `scripts/arm.py` log (`logs/arm-real-*.jsonl`); sets how long a gripper action stalls the LeRobot loop |
| Stack 1 action rate (the first-run pick) | After H, in the stack1 repo: `examples/arm_latency.py --speed 20`, then 50 (moves, up and down in z) | Its own `logs/arm-latency-*.jsonl`: calls per second for `where`, `move_by` and the gripper |
