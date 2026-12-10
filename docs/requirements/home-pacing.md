# Vendor Home pacing requirements
Status: baseline v5 2026-12-10 (PL128)

## Goal
While vendor Home (order 22) runs, keep the controller's queue near the vendor's `HomingBuffers` (20, PL03).
The Home source retains the vendor-style read delay. The link gives the controller 40 ms between writes once
the target is reached (PL128). Verify on desk fakes only. Physical-arm behavior is unverified.

"In flight" (the lag) is the last ID sent minus the ID the reply echoes, on the 1..255 ring (`pacing.echo_lag`).

## Requirements
| ID | Type | Statement | Check |
|---|---|---|---|
| HP01 | SHALL | During the vendor Home, after a reply whose lag is at least `pacing.HOMING_BUFFERS` (20), the worker shall wait `pacing.next_read_delay(lag, 20, 0.016)` (8 ms) before asking for the next message, instead of the legacy `READ` (5 ms). | test: `pytest tests/test_vendor_home_libcomm.py -k draining_fake`; `pytest tests/test_vendor_home_robot.py -k records_the_session_home` (the Home asks for it) |
| HP02 | SHALL | Below the limit the worker shall still wait the legacy `READ` (5 ms) after each reply. | test: `pytest tests/test_vendor_home_libcomm.py -k below_the_limit` |
| HP03 | SHALL | Against a fake controller that drains one message every 16 ms, the whole Home shall complete with the lag never above 20. | test: `pytest tests/test_vendor_home_libcomm.py -k draining_fake` |
| HP04 | SHALL | In that paced run the non-`0D` command sequence shall still equal the lab DLL trace (PL10); `tests/test_vendor_home.py` passes unchanged. | test: same run asserts `non_nop(sent) == FIXTURE["steps"]`; `pytest tests/test_vendor_home.py` |
| HP05 | SHALL | Once the source is aborting or interrupted, or a stop or cancel is set, the worker shall use the legacy `READ` delay after each reply and skip the link pacing gap. When a stop lands during that gap, its next check is after at most one 2 ms sleep slice. | test: `pytest tests/test_vendor_home_libcomm.py -k stop_is_not_held_back` |
| HP06 | SHALL | Orders that share the loop (gripper, outputs, torque, manual, joint move) and a Home source built without `queue_limit` shall pass the legacy `WRITE` and `READ` delays to `set_msg`. HP09 still applies to the gap before a write. | test: `pytest tests/test_vendor_home_libcomm.py -k "without_pace or legacy_delays"` |
| HP07 | Withdrawn | Home abort for lag above 60 messages. | #246 |
| HP09 | SHALL | While no stop is pending, connect, idle, jogs, stream and other orders without a Home queue target shall keep at least `pacing.CONTROLLER_PERIOD_S` (30 ms) between write starts, including `47`, at any lag and with an unreadable echo (PL126). | test: `pytest tests/test_link_pacing.py tests/test_connect_queue.py` |
| HP10 | SHALL | Vendor Home shall target `pacing.HOMING_BUFFERS` (20) in flight. Below the target the link adds no gap. At or above the target, or with an unreadable echo, it shall allow at least `LINK_DRAIN_PERIOD` (40 ms) between write starts, including time already spent reading and waiting. On 24 ms and 31 ms desk fakes, at least 80% of Home replies shall have lag 15–25, with lag at most 30 and no T/H starvation or queue drops. | test: `pytest tests/test_vendor_home_libcomm.py -k "keeps_the_controller_fed or stop_is_not_held_back"` |
| HP08 | SHALL NOT | Verification shall open a real USB device or move the arm. | script: the full pytest command runs under `conftest.py`'s USB guard; the new tests use fake endpoints and a fake clock |

## Out of scope
- Holding messages back (not sending while "waiting"): the 2026-10-05 stream attempt did that and the reply it
  needed never changed (`scorbot/README.md`). This is a rate limit like the vendor's, not a hard cap.
- The vendor's 1 ms fast wait, the stream's pacing (`start_stream(adaptive_pacing=True)`), and the
  `ManualBuffers` / `Buffers` limits for the other orders.

## Assumptions
- Byte 0 echoes controller progress (PL06, PL07, PL117). The two desk periods use the observed 24 ms and
  approximately 31 ms timings (PL117, PL126). Lag can grow if the controller takes longer than 40 ms per message.
- If a stop queues behind 20 messages, 24–31 ms per message would take roughly 480–620 ms to clear those
  messages. The arm's stop and queue behavior remain unverified under this pacing.

## Open questions
- Whether keeping the real controller's queue near 20 prevents the reported T/H drive stalls (PL128).

## Change log
- 2026-11-07 Baseline from the task brief.
- 2026-12-03 Baseline v2, owner decision in #246 withdrew HP07 and removed the lag abort expectation from HP03.
- 2026-12-07 HP09 added after three Home runs on the arm overflowed the controller's queue (LEDGER PL117): the
  controller takes one message per 24 ms, not the assumed 16 ms. The draining fake now takes a `47` at once and
  empties its queue, as the arm did.
- 2026-12-09 Baseline v3 updates HP09 to pace from the first write at any lag (CQ01). The lag stayed at 43 to 44
  at about 31 ms per message after connect, and the `47` in motors-off did not clear the queue (LEDGER PL126).
- 2026-12-09 Baseline v4 updates HP05 and HP09 to include stop-aware link pacing for every message.
- 2026-12-10 Baseline v5 clarifies the HP02 read delay, scopes HP09 to non-targeted traffic and adds HP10 for
  the Home queue target and 40 ms drain period, as requested in the task brief. CQ04 still gates Home at lag 3.
