# Arm API requirements
Status: draft 2026-10-20 (plan approved; baseline pending)

## Goal
A Python API (`scorbot.bridge.Arm`) that scripts, and later cameras or a VLA, use to move the ER-4U through the vendor DLL session in `tools/usbc_server`. Every claim about where the arm goes is checked against something other than the code: a grid mat, raw encoder counts, SCORBASE.

## Requirements
| ID | Type | Statement | Check |
|----|------|-----------|-------|
| A01 | SHALL | Distances in the API and on the wire are mm; Teach gets micrometres (`UM_PER_MM` 1000); positions carry the raw encoder, joint and xyz arrays next to x, y, z mm; move and gripper replies also carry `timing_s`, seconds per server step | test: `tests_extra/test_usbc_server.py::ServerTests::test_move_by_teaches_micrometres`, `::test_replies_carry_timing` |
| A02 | SHALL NOT | The server listens on any interface other than 127.0.0.1 | test: `test_usbc_server.py::ServerTests::test_it_listens_on_localhost_only` |
| A03 | SHALL NOT | A move_by step above 50 mm per axis, one that ends further outside the measured box than it starts, a non-finite or non-number value, or an unknown op reaches the DLL; no client line can end the session | test: `test_usbc_server.py::ServerTests::test_bad_steps_are_refused_without_a_dll_call`, `::test_odd_fields_cannot_end_the_session`, `::test_move_by_stays_in_the_box`, `::test_move_by_outside_the_box` |
| A04 | SHALL NOT | An absolute move runs before this session has homed, without a box file, or to a target outside the box (refused, never clipped) | test: `test_usbc_server.py::ServerTests::test_move_to_needs_home_and_box`, `::test_move_to_without_a_box_file_is_refused` |
| A05 | SHALL | A stop request from the client, or the client going away (Ctrl+C), during a move calls Stop; the move reply says it was stopped | test: `test_usbc_server.py::ServerTests::test_a_stop_line_during_a_move_calls_stop`, `::test_vanishing_client_stops_the_arm` |
| A06 | SHALL | Every exit (quit, error, Ctrl+C) ends with Control off and CloseUSBC, unless a DLL call may still be running, in which case serving stops and the operator is told to use the physical stop | test: `test_usbc_server.py::ServerTests::test_it_homes_then_serves_and_quit_ends_with_zero`, `::test_hung_move_call` (shutdown itself: `tests_extra/test_usbc_home.py`) |
| A07 | SHALL | A client that disconnects leaves the homed session for the next client | test: `test_usbc_server.py::ServerTests::test_disconnect_keeps_the_session` |
| A08 | SHALL NOT | Moves or gripper calls are sent while the emergency stop is active | test: `test_usbc_server.py::ServerTests::test_the_emergency_stop_refuses_moves` |
| A09 | SHALL | The characterisation reports the DLL xyz scale per axis, repeatability spread and 3x3 grid error, and records mat readings | test: `tests_extra/test_arm_api.py::CharacteriseTests`; observable: run `examples/arm_characterise.py` on the arm, report in `calibration/` |
| A10 | SHALL | The scripted pick-and-place records success and mat error per run over 10 runs | test: `tests_extra/test_arm_api.py::PickPlaceTests`; observable: `examples/pick_place.py --runs 10` on the arm |
| A11 | SHALL | `move_joints` moves to absolute joint targets in the DLL's joint millidegrees (base, shoulder, elbow, pitch, roll) through `SetJoints` then `MoveJoint` (PL109), with the same bounded call, Stop and reply as `move_by` | test: `test_usbc_server.py::JointTests::test_move_joints_sets_millidegrees_then_moves` |
| A12 | SHALL NOT | A `move_joints` runs before this session has homed, during an emergency stop, with a joint more than `MAX_JOINT_STEP_MDEG` from where `GetCurrentPosition` reads it, or with a value that is not a whole number in 32 bits | test: `test_usbc_server.py::JointTests::test_bad_joint_targets_are_refused_without_a_dll_call` |
| A13 | SHALL | `bridge.Arm.move_joints` and `FakeArm.move_joints` send and model that op; `where()` carries the joint millidegrees | test: `test_arm_api.py::ClientTests::test_move_joints_sends_ints_and_validates`, `::test_fake_move_joints_records_and_updates_where` |
| A14 | SHALL | The LeRobot plugin's `backend="dll"` drives the arm through the server: observations are joint degrees from the joint millidegrees, actions become one `move_joints` each (each joint clamped to `step_limit` degrees from the last reading), the gripper is open or closed (`OpenGripper`/`CloseGripper`), and every exit sends `stop`. `backend="stack2"` (default) is unchanged | test: `tests_extra/test_lerobot_dll_backend.py` |
| A15 | SHALL | Fallback B is runnable from one page: start the server, then LeRobot with `--robot.backend=dll` | observable: `docs/lab/RUN_THE_ARM.md` "Fallback B"; desk run against the DLL on the fake controller |

## Out of scope
- Cameras, vision models, VLA (next track).
- Our own USB protocol replacing the DLL.
- MoveLinear, trajectories, streaming; joint moves only as one absolute `move_joints` point per call (A11).

## Assumptions
- Teach takes micrometres (vendor header, USNA toolbox); unverified on the arm.
- GetCurrentPosition's xyz uses the same unit (`XYZ_UNITS_PER_MM` 1000): true in the DLL's own model (a 10 mm move_by read back as 9,996 units on the fake controller, 2026-10-20); the physical scale is A09's job.
- OpenGripper, CloseGripper and Speed behave as named; names read from the lab build's export table, never called before.

## Open questions
- Does a second DefineVector in one session fail? The server defines once per session, and Teach then overwrites point 1 fine (desk run on the fake controller, 2026-10-20).

## Change log
- 2026-12-08 A11-A15: joint moves through `SetJoints` + `MoveJoint` (millidegrees, decoded in PL109) and a LeRobot `backend="dll"`, so the vendor DLL can stand in for Stack 2 if Stack 2's Home fails on the arm. `SetJoints` leaves the forbidden list.
- 2026-10-20 draft written from the approved plan (`arm side — a measured Python API`).
- 2026-10-20 desk run: the lab USBC.dll build against `tools/usbc_fake` ran Home, move_by twice, gripper close and open, Speed, move_to (refused without a box, then run), reconnect and quit with Control off; no refusals from the DLL.
