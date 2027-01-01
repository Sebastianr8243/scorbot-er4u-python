# Connect queue requirements
Status: baseline v4 2026-12-10

## Goal
Connect shall not leave a backlog in the controller's queue, and Home shall not start on one. On 2026-12-09 the lag
(sent ID minus echoed ID, `pacing.echo_lag`) was 43 to 44 right after connect and stayed flat at 31 ms pacing
(`logs/probe-1209.jsonl`, branch `lab-2026-12-09`); the Home that followed ran at lag 47 to 49 throughout. Desk
fakes only; physical-arm behavior is unverified until a lab run logs it.

Root cause (code reading, 2026-12-09): `libsync.msg_start` sends about 150 handshake messages and `motors_off` 26
more, each at the fixed WRITE 8 ms + READ 5 ms (about 13 ms plus USB). The controller takes one about every 24 ms
(PL117), so the queue grows. `libdef.check` slows to 30 ms only once the lag is already 20 or more, which holds the
lag level and never lowers it. The `47` that `motors_off` sends second did not empty the queue on 12-09: 24 messages
followed it and the lag was 43, so connect cannot rely on a `47` flush.

The same log shows that connect read controller version 14 while Home used version 0. The SCORBASE capture on
controller version 14 now supplies the shoulder pre-pass tail for the version-above-8 branch (PL127).

## Requirements
| ID | Type | Statement | Check |
|---|---|---|---|
| CQ01 | SHALL | Outside vendor Home queue pacing (HP10), `libdef.check` shall start each write at least `CONTROLLER_PERIOD` (35 ms since PL134) after the previous write at any lag, including for `47`. A pending stop skips the pacing wait, which checks for a stop between sleep slices of at most 2 ms. | test: `pytest tests/test_link_pacing.py -k every_message`; `pytest tests/test_vendor_home_libcomm.py -k stop_is_not_held_back` |
| CQ02 | SHALL | Against `FakeLink` at 24 ms, a full `Scorbot.connect()` shall end with lag at most 3, and the lag shall stay at most 3 for 200 idle messages after it. | test: `pytest tests/test_connect_queue.py -k connect_leaves_no_backlog` |
| CQ03 | SHALL | CQ02 shall also hold against a fake that takes one message per received message and at most one per 24 ms, with a `47` that leaves the queue intact. Both 24 ms fakes shall stay at lag at most 3 after ten enable/disable cycles and allow vendor Home to start. | test: `pytest tests/test_connect_queue.py -k "one_per_received or enable_disable_keeps_home_lag_low"` |
| CQ04 | SHALL | The command worker shall refuse vendor Home when its first reply has lag above `pacing.HOME_START_MAX_LAG` (3) or an unreadable echo. The caller shall receive `ScorbotError` naming the lag and log `home_refused`. The refusal shall send neither Home packets nor a stop sequence. | test: `pytest tests/test_connect_queue.py -k home_refuses_backlog` |
| CQ05 | SHALL | `vendor_home(controller_version=None)` shall use the version read at connect, and shall be refused with nothing sent when none was read (changed 2026-12-31; it used 0 before). An explicit version shall be used as passed. `home_start` shall log `controller_version` (used) and `controller_version_read` (from connect). | test: `pytest tests/test_connect_queue.py -k version` |
| CQ06 | SHALL | Recorded goldens and the below-9 non-`0D` Home command sequence (PL10) shall stay the same. The version-14 shoulder pre-pass tail shall match PL127. | test: full `pytest -n 2`, including `tests/test_vendor_home_v14_tail.py` |
| CQ07 | SHALL NOT | Verification shall open a real USB device or move the arm. | `conftest.py` USB guard; fake clocks only |

## Out of scope
- Emptying a backlog that is already there (a `47` flush): unproven on the arm (12-07 says yes, 12-09 says no). CQ04
  refuses instead. The clear probe (`home-replay-pacing:scripts/clear_probe.py`) decides whether a later change adds it.
- The stream's pacing and the vendor DLL path (option B).

## Assumptions
- The controller takes one message about every 24 ms (PL117) and never faster. Unverified at 30 ms from the first
  message.
- The `72` reply reports version 14 (PL123, PL127). The updated version-above-8 port remains unverified on the arm.

## Change log
- 2026-12-09 Baseline from the 12-09 lab logs and the connect code trace.
- 2026-12-09 Baseline v2 after review. CQ01 and CQ03 cover `47` pacing and stop latency, CQ04 checks at worker
  handoff, and CQ05 keeps version 0 as the default.
- 2026-12-09 Baseline v3. CQ05 selects the version read at connect. CQ06 adds the captured
  version-14 shoulder tail while keeping the below-9 golden.
- 2026-12-10 Baseline v4 clarifies CQ01's scope alongside HP10 (PL128).
