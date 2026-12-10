# Vendor Home pacing requirements
Status: baseline v4 2026-12-09 (CQ01)

## Goal
While the vendor Home (order 22) runs, keep the controller's queue near the vendor's `HomingBuffers` (20) the way
the vendor DLL does (PL03): after a reply that shows 20 or more messages in flight, wait half a `PCPeriod` before
the next message instead of the legacy 5 ms. Verify on desk fakes only;
physical-arm behavior is unverified.

"In flight" (the lag) is the last ID sent minus the ID the reply echoes, on the 1..255 ring (`pacing.echo_lag`).

## Requirements
| ID | Type | Statement | Check |
|---|---|---|---|
| HP01 | SHALL | During the vendor Home, after a reply whose lag is at least `pacing.HOMING_BUFFERS` (20), the worker shall wait `pacing.next_read_delay(lag, 20, 0.016)` (8 ms) before asking for the next message, instead of the legacy `READ` (5 ms). | test: `pytest tests/test_vendor_home_libcomm.py -k draining_fake`; `pytest tests/test_vendor_home_robot.py -k records_the_session_home` (the Home asks for it) |
| HP02 | SHALL | Below the limit the wait shall stay the legacy `READ`: pacing never sends faster than today (the vendor waits 1 ms there; ours keeps 5 ms on purpose). | test: `pytest tests/test_vendor_home_libcomm.py -k below_the_limit` |
| HP03 | SHALL | Against a fake controller that drains one message every 16 ms, the whole Home shall complete with the lag never above 20. | test: `pytest tests/test_vendor_home_libcomm.py -k draining_fake` |
| HP04 | SHALL | In that paced run the non-`0D` command sequence shall still equal the lab DLL trace (PL10); `tests/test_vendor_home.py` passes unchanged. | test: same run asserts `non_nop(sent) == FIXTURE["steps"]`; `pytest tests/test_vendor_home.py` |
| HP05 | SHALL | Once the source is aborting or interrupted, or a stop or cancel is set, the worker shall use the legacy `READ` delay after each reply and skip the link pacing gap. When a stop lands during that gap, its next check is after at most one 2 ms sleep slice. | test: `pytest tests/test_vendor_home_libcomm.py -k stop_is_not_held_back` |
| HP06 | SHALL | Orders that share the loop (gripper, outputs, torque, manual, joint move) and a Home source built without `queue_limit` shall pass the legacy `WRITE` and `READ` delays to `set_msg`. HP09 still applies to the gap before a write. | test: `pytest tests/test_vendor_home_libcomm.py -k "without_pace or legacy_delays"` |
| HP07 | Withdrawn | Home abort for lag above 60 messages. | #246 |
| HP09 | SHALL | While no stop is pending, `libdef.check` shall wait at least `pacing.CONTROLLER_PERIOD_S` (30 ms) between write starts for every message from connect onward, including `47`, at any lag and with an unreadable echo. This gap exceeds the measured 24 ms controller cycle (LEDGER PL117, PL126). | test: `pytest tests/test_link_pacing.py`; `pytest tests/test_vendor_home_libcomm.py -k "draining_fake or stop_is_not_held_back"` |
| HP08 | SHALL NOT | Verification shall open a real USB device or move the arm. | script: the full pytest command runs under `conftest.py`'s USB guard; the new tests use fake endpoints and a fake clock |

## Out of scope
- Holding messages back (not sending while "waiting"): the 2026-10-05 stream attempt did that and the reply it
  needed never changed (`scorbot/README.md`). This is a rate limit like the vendor's, not a hard cap.
- The vendor's 1 ms fast wait, the stream's pacing (`start_stream(adaptive_pacing=True)`), and the
  `ManualBuffers` / `Buffers` limits for the other orders.

## Assumptions
- The controller drains one message per `PCPeriod` (16 ms, PL05) and byte 0 echoes the message it is on (PL06,
  PL07). Both unverified while homing (PL92). If it drains slower, lag can still grow.
- At 20 in flight a stop queues behind about 20 messages (about 320 ms at 16 ms each) instead of up to 60
  (about 1 s). Unverified on the arm.

## Open questions
- Whether the real controller's lag while homing is near 20 at all (PL92, lab).

## Change log
- 2026-11-07 Baseline from the task brief.
- 2026-12-03 Baseline v2, owner decision in #246 withdrew HP07 and removed the lag abort expectation from HP03.
- 2026-12-07 HP09 added after three Home runs on the arm overflowed the controller's queue (LEDGER PL117): the
  controller takes one message per 24 ms, not the assumed 16 ms. The draining fake now takes a `47` at once and
  empties its queue, as the arm did.
- 2026-12-09 Baseline v3 updates HP09 to pace from the first write at any lag (CQ01). The lag stayed at 43 to 44
  at about 31 ms per message after connect, and the `47` in motors-off did not clear the queue (LEDGER PL126).
- 2026-12-09 Baseline v4 updates HP05 and HP09 to include stop-aware link pacing for every message.
