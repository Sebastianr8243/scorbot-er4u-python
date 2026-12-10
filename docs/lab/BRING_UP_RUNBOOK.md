# Stack 2 bring-up ladder

Stack 2 is our own USB protocol and has never moved the arm. Hardware behaviour is unverified.
The red physical stop is the only emergency stop. Software stop/disable needs a responsive link.
Connecting energises then releases the motors briefly; the operator must be present and clear of the arm.

## Desk rehearsal (no USB or device access)

Run from the repo root in PowerShell with the shared venv:

```powershell
$env:PYTHONPATH = $PWD
.\.venv\Scripts\python.exe -m scorbot.transport.probe --simulate --latency-ms 1
.\.venv\Scripts\python.exe scripts/arm.py --simulate --jog --stream --logs rehearsal\arm
```

Every simulated line and JSONL row says SIMULATED. DryLink uses the existing Plant's real
64-byte packet replies, including plain status polls. DryScorbot overrides `_open_link()`;
the real `connect()`, handshake and legacy workers run unchanged. The motion ladder then
uses SimulatedScorbot with the same SDK gates. This does not verify hardware acceptance.
`--latency-ms` models dry-link reply availability only, default 0; it does not pace the motion simulator.
Fake latency is never evidence about the controller. The thesis mean of 16.9 ms is one idle capture.

## Lab commands (operator present, supervised only)

Lab-PC prep and the driver restore steps: [LAB_CHECKLIST.md](LAB_CHECKLIST.md).
Close SCORBASE and vendor tools; only one program may own the controller. Secure the base,
start near home, clear the entire arm/wrist path, empty the jaws and put a hand at the red stop.
Keep real runs under `logs`, separate from `rehearsal`. Record a USBPcap capture alongside the log.

```powershell
.\.venv\Scripts\python.exe -m scorbot.transport.probe --transport device_file --online
.\.venv\Scripts\python.exe scripts/arm.py --transport device_file
# After Home passes, add 1-degree jogs and streaming check:
.\.venv\Scripts\python.exe scripts/arm.py --transport device_file --jog --stream --acknowledge-supervised-motion
```

`--transport device_file` selects Intelitek's ERUSB driver; `pyusb` selects WinUSB/libusb; `auto` tries `device_file` and falls back only when the device name is missing. Before Home, `scripts/arm.py` asks you to confirm the MOTORS and POWER LEDs are green, then waits for you to type `HOME` to Home. `--stream` then asks for `HOME_OK` and `STREAM`; on the real arm it also needs `--acknowledge-supervised-motion`. On an error it prints what it probably means and what to do.

## Order and PASS

1. Probe: full `Scorbot.connect()` handshake (motor-on then motor-off), one decoded snapshot.
   Standalone probe prints raw hex, counts and switch bits, then closes.
   `probe --online --reads 200 --log logs\probe-reads.jsonl` also times 200 idle replies (gap min/median/p95/max in ms,
   echo-lag histogram; `None` means the reply echoed no usable ID). It sends nothing beyond the handshake.
2. Connect and enable motors: `scripts/arm.py` connects, enables motors, and asks you to confirm the MOTORS and POWER LEDs are green.
3. HOME: type `HOME` to run `vendor_home` (the vendor's sequence, including wrist and gripper).
4. Optional `--jog`: moves base, shoulder, and elbow +1 degree and back (vendor planner, speed 1), one Enter each.
5. Optional `--stream` (real arm: with `--acknowledge-supervised-motion`): type `HOME_OK`, then `STREAM`, for one motor out and back after Home.
6. Disconnect cleanly at exit. Check the MOTORS LED independently.

## Abort and record

Any exception, refusal, corrupt/stale state, unexpected counts, collision or interrupt aborts the
ladder at once, latches the session, and attempts existing disconnect cleanup. No later move runs.
Use the physical stop for unexpected motion, LED disagreement or a blocked link. Do not retry in
the same session. Inspect the log and capture before starting a new instance. Never raise limits.
For every step write operator initials, arm/controller/driver identity, starting pose, log and
capture paths, before/after counts, switches, LEDs, physical direction/angle, PASS/FAIL and surprise.
JSONL is exclusively created and flushed before action/status output; the final line gives its path.
If a vendor Home packet trace exists, the runner prints how to export it with `usb_trace.py from-log`.
Export the vendor capture with `usb_trace.py export capture.pcapng --device N --out vendor-trace.jsonl`,
then `usb_trace.py compare vendor-trace.jsonl home-trace.jsonl`. Compare only the same data source.
Never mix real and SIMULATED sessions or compare their timing.

## Open unknowns

- ERUSB and `CancelSynchronousIo`: read from the driver (2026-10-31, `docs/protocol/LEDGER.md` PL30 to PL32), a read waits about 5 s inside the driver and the cancel almost certainly cannot end it sooner; `device_file` raises that empty read as a timeout. Unverified on the arm: lab step T measures it.
- What happens when the stream stops? No controller timeout figure exists. Stop is host-side;
  never depend on a controller watchdog to cut power.
- Zadig/WinUSB breaks the Intelitek vendor path until its driver is restored. Prefer ERUSB first.
