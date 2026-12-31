# tests_extra/

Tests for code that is off the first-trial path (connect, state, home, small jogs). Moved out of `tests/` on 2026-10-08 so the lab-visit gate (`tests/`) stays small. Same rules as [../tests/README.md](../tests/README.md): never open USB, never move the arm. CI runs this folder too.

```powershell
python -m pytest -n 2 tests tests_extra       # everything
python -m pytest -n 2 tests_extra             # only these
python -m unittest discover -s tests_extra
```

Run from the repo root: these files import helpers as `tests.<name>`.

| Files | Covers |
|---|---|
| `test_stream_soak.py` | Short streaming soak on the pipe plant through `device_file`'s fake API: each late/stale/ImpactDetect/dropped-write/dropped-read fault once, refusal of hardware options, bounded seeded targets, JSONL evidence, fault latching, motors-off attempts and recovery refusal. All five faults must pass; repeated replies may track within the 0.5 s reply timeout. Fake Home is packet-clocked; the short soak must finish within 60 s under parallel pytest. No USB or native handles |
| `test_streaming_core.py`, `test_streaming.py` | The streaming driver (`start_stream`): core against a small arm model, legacy loop against fake endpoints (three or five setpoints), the opt-in wrist stream (both wrist motors followed, their pitch-plus-roll bound, the pitch limit on the streamed wrist, their error words) |
| `test_replay_check.py` | `scripts/replay_check.py` on hand-made Home traces: pauses after a `47`, replayed echoes, logs without call timing |
| `test_gripper.py` | The gripper: legacy `clamp` loop (GUI), `move_gripper` after a vendor Home (order 23) |
| `test_camera_*.py` | Webcam capture and network camera URL forwarding without device property writes |
| `test_setup_lerobot.py` | Separate environment setup, mocked subprocess calls, dry-run, failure summaries and Windows symlink warning |
| `test_mjpeg_camera.py` | LeRobot MJPEG camera registration, RGB/BGR frames, resizing, fresh reads, stream failures and cleanup against loopback HTTP; skips without LeRobot |
| `test_arm_chain.py` | The link chain |
| `test_mujoco_twin.py` | The MuJoCo twin's tool tip, joint spans and pose hold against `arm_chain` and the manual; skips without `mujoco` |
| `test_build_calibration_csv.py`, `test_kinematics.py` | Offline calibration and kinematics tools |
| `test_usbc_peread.py`, `test_usbc_query.py` | Ghidra dump tools |
| `test_usbc_fake.py` | `tools/usbc_fake/pipe_server.py`: the fake arm's switch bands, drives and replies |
| `test_policy_arm.py` | `scorbot/policy_arm.py` on the simulated controller: starts at home, one clamped step, travel beyond the old cap, bad values hold, close twice, act after close refused; with `wrist=True`: pitch and roll signs on the two wrist motors, measured back within a count, an arm-only action never moves the wrist motors, pitch and roll together beyond the old cap (waits for measured count arrival with a delayed worker before reversing), the lead margin with a stuck wrist, the speed step shared on one motor |
| `test_policy_arm_angles.py` | Issue #291's one angle model on the simulator: home reads shoulder +120.28 and the toolbox elbow and pitch, +1000 base counts read -7.05 degrees, the guard edge near shoulder +124, holding the target streams no counts, a shoulder degree is the vendor scale on the shoulder and elbow motors, a coupled motor never leads past the margin, and the teleop's w lifts the upper arm from home |
| `test_policy_arm_step_limit.py` | The opt-in `step_limit="speed"`: `speed_step_deg` (vendor MaxSpeed x speed over the elapsed time, at most the lead margin, time up to the hold timeout), a per-motor step in `clamp`, the lead correction never beating it, PolicyArm wiring with a patched clock; and a frozen copy of the old `clamp` swept against the default path (passes before and after: it guards, it does not test a feature) |
| `test_policy_arm_vendor_home.py` | `PolicyArm.connect` sends the vendor Home, never the legacy one: the same packets byte for byte as a direct `vendor_home`, and the DLL's recorded sequence (`tests/fixtures/vendor_home_trace05.json`), and leaves the gripper homed |
| `test_policy_arm_gripper.py` | Binary PolicyArm gripper: simulated open/close, disconnected/unhomed refusals, stop handoff and failed-move handling, a stop too late for the jaw refusing the resume (near home too), stream restart with targets/speed/wrist preserved; real SDK workers on the desk fake compared to the existing DLL gripper fixture (same commands, endpoints and eight-count ramp tolerance). Physical-arm behaviour unverified; `PolicyArm.jaw()` is the DLL's `GetJaw` whole percent and mm (LEDGER PL101) |
| `test_lerobot_real_path.py` | The plugin's real-arm branch through the real handshake, worker threads, vendor Home, stream and gripper on `DryLink` (no USB): five joints and the jaw reach their targets, the motors end off, and a lost link ends the session. The simulated-robot tests skip `openScorbot`. About 22 s (the stream and gripper run at their real pace) |
| `test_lerobot_scorbot_plugin.py` | `plugins/lerobot_robot_scorbot` without lerobot (stand-in base class): the default real-arm refusal, explicit opt-in and Home gates, real class patched to the simulator, motor-off once across disconnect/atexit, Ctrl+C and exception hooks, cleanup faults, feature dicts, a simulated connect, act, disconnect (needs Ruckig), the two teleoperator maps (keys and scripted walk, step through `clamp`, vendor travel guarded by the robot), the `examples/lerobot_sim_check.py` record command (simulated, local, unattended), a 30 deg/s sweep whose recorded dict equals the sent action with clamps counted, the `record` wrapper against a stand-in `lerobot_record`. With lerobot importable: registration and `make_robot_from_config`; skipped otherwise |
| `test_lab_summary.py` | `scripts/lab_summary.py` on hand-made records: direction, scale against the prior, phone angle, other joints, policy runs, problems and exit code |
| `test_lab_sheet.py` | `scripts/lab_summary.py --sheet` (`scripts/lab_sheet.py`) on simulated jog, gripper, stream and idle logs (the jog and stream rows use the record format of the removed `bench_joint` and `bench_stream`, and the gripper log is a simulated `bench_gripper` record archived in `tests/fixtures/gripper_trial_sim/` before that script was removed in #290; old lab logs still have these formats): each record-sheet row filled or by hand, vendor Home only, phone angle required, idle drift, error words from traced packets, missing and corrupt logs, flagged runs, the SIMULATED banner |

Several of these cover code that is still reachable from `robot.py` (streaming and gripper gates). Before any lab visit, run everything (`tests` and `tests_extra`), not only the gate.

`test_policy_vendor_limits.py` checks vendor base +170 degrees, both travel windows, shoulder headroom, roll beyond 360, coupled angles, session-home offsets and act-before-Home refusal; no USB or physical arm.
