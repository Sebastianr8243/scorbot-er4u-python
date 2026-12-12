# Vendor Home replay requirements

Status: draft

## Requirements

| ID | Type | Statement | Check |
|---|---|---|---|
| HR01 | SHALL | During Home, an echo at least 20 IDs behind the newest observed echo on the 1–255 ring shall trigger the legacy jog stop within 50 messages of the last `48`. The first write shall be `47`, and all stop messages shall hold the six counts from the detection reply. | test: `test_a_replay_after_the_shoulder_zero_holds_before_impact`, `test_replay_stop_bypasses_the_link_pacing_gap`, `test_a_usb_failure_during_replay_stop_leaves_the_hold_unconfirmed` |
| HR02 | SHALL | The replay stop shall end Home with error 576 and log the jump, detection counts, and distance from the last `48`. | test: `test_a_replay_after_the_shoulder_zero_holds_before_impact` |
| HR03 | SHALL NOT | A normal ring wrap, a zero echo, an echo three IDs behind, or any echo jump before the first `48` or more than 50 messages after the last `48` shall trigger the replay stop. Home shall retain its normal command sequence and lag accounting. | test: `test_normal_wrap_zero_and_small_backward_echoes_do_not_stop_home`, `test_a_replay_before_any_zero_does_not_stop_home`, `test_a_replay_51_messages_after_a_zero_does_not_stop_home`, `test_a_whole_home_through_the_source_sends_the_vendors_commands`, `test_the_largest_lag_seen_is_kept` |
| HR04 | SHALL NOT | Verification shall open real USB or move the arm. | review: the scripted replies run through the simulator and the suite runs under the USB guard in `conftest.py` |
| HR05 | SHALL NOT | A failed USB exchange during the replay stop shall report a confirmed hold. | test: `test_a_usb_failure_during_replay_stop_leaves_the_hold_unconfirmed` |

## Scope

Vendor Home, its stop, and its log. The stop requires a responsive controller and link. Arm timing and behavior are unverified.
