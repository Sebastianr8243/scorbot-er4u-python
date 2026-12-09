# Connect queue requirements
Status: baseline v1 2026-12-09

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

A second fault, found in the same log: connect read controller version 14, but every caller runs
`robot.vendor_home()` with the default version 0, so the Home ran the below-9 branch.

## Requirements
| ID | Type | Statement | Check |
|---|---|---|---|
| CQ01 | SHALL | `libdef.check` shall start each write no sooner than `CONTROLLER_PERIOD` (30 ms) after the previous write, at any lag, for every message except a `47`. | test: `pytest tests/test_link_pacing.py -k every_message` |
| CQ02 | SHALL | Against `FakeLink` at 24 ms, a full `Scorbot.connect()` shall end with lag at most 3, and the lag shall stay at most 3 for 200 idle messages after it. Today's code fails this. | test: `pytest tests/test_connect_queue.py -k connect_leaves_no_backlog` |
| CQ03 | SHALL | The same shall hold against a fake that takes one message per message received and no faster than one per 24 ms (the 12-09 model), and against a fake whose `47` does not empty the queue. | test: `pytest tests/test_connect_queue.py -k one_per_received` |
| CQ04 | SHALL | `Scorbot.vendor_home` shall refuse to start, with an error that names the lag, when the last reply's lag is above `pacing.HOME_START_MAX_LAG` (3). It shall send nothing in that case. | test: `pytest tests/test_connect_queue.py -k home_refuses_backlog` |
| CQ05 | SHALL | `vendor_home` shall use the controller version that connect read (`robot.controller_version`) when the caller passes none; `None` (never read) keeps 0. `home_start` shall log the version used. | test: `pytest tests/test_connect_queue.py -k version` |
| CQ06 | SHALL | Recorded goldens and the non-`0D` Home command sequence (PL10) shall not change; only timing changes. | test: full `pytest -n 2` |
| CQ07 | SHALL NOT | Verification shall open a real USB device or move the arm. | `conftest.py` USB guard; fake clocks only |

## Out of scope
- Emptying a backlog that is already there (a `47` flush): unproven on the arm (12-07 says yes, 12-09 says no). CQ04
  refuses instead. The clear probe (`home-replay-pacing:scripts/clear_probe.py`) decides whether a later change adds it.
- The stream's pacing and the vendor DLL path (option B).

## Assumptions
- The controller takes one message about every 24 ms (PL117) and never faster. Unverified at 30 ms from the first
  message.
- Version 14 is read correctly from the `72` reply (PL123); the version-above-8 branch has never run on the arm.

## Change log
- 2026-12-09 Baseline from the 12-09 lab logs and the connect code trace.
