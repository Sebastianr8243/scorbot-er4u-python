# Stack 2 bring-up ladder

Hardware behaviour is unverified. **The red physical stop is the only emergency stop**; software stop/disable requires a live link. Connecting briefly energises and releases the motors; the operator must be present and clear of the arm.

## Desk rehearsal (no USB or device access)

Run from the repo root in PowerShell:

```powershell
$env:PYTHONPATH = $PWD
.\.venv\Scripts\python.exe -m scorbot.transport.probe --simulate --latency-ms 1
.\.venv\Scripts\python.exe scripts/arm.py --simulate --jog --stream --logs rehearsal\arm
```

All output and JSONL rows are marked `SIMULATED`. `DryLink` uses `Plant`'s 64-byte packet replies (including status polls), `DryScorbot` overrides `_open_link()` so real `connect()`, handshake, and legacy workers run unchanged, and motion uses `SimulatedScorbot` with the same SDK gates. This does not verify hardware acceptance. `--latency-ms` (default `0`) delays dry-link replies only, not the motion simulator. Fake latency is never controller evidence (the thesis `16.9 ms` mean is one idle capture).

## Lab commands (operator present, supervised only)

Complete prep in [LAB_CHECKLIST.md](LAB_CHECKLIST.md) sections 2 and 3 first (close SCORBASE and vendor tools, secure the base, start near home, clear the path, empty the jaws, and keep a hand on the red stop). Log real runs under `logs` (never `rehearsal`) and record a USBPcap capture.

```powershell
.\.venv\Scripts\python.exe -m scorbot.transport.probe --transport device_file --online
.\.venv\Scripts\python.exe scripts/arm.py --transport device_file
# After Home passes, add 1-degree jogs and streaming check:
.\.venv\Scripts\python.exe scripts/arm.py --transport device_file --jog --stream --acknowledge-supervised-motion
```

`--transport device_file` uses Intelitek's ERUSB driver, `pyusb` uses WinUSB/libusb, and `auto` falls back to `pyusb` only when the device name is missing. Before Home, `scripts/arm.py` asks you to confirm the MOTORS and POWER LEDs are green, then waits for you to type `HOME`. `--stream` then asks for `HOME_OK` and `STREAM`; on the real arm it also needs the `--acknowledge-supervised-motion` flag. Errors print the probable cause and what to do.

## Order and PASS

1. **Probe:** Runs `Scorbot.connect()` handshake (motor-on then motor-off) and one snapshot (raw hex, counts, switch bits). Add `--online --reads 200 --log logs\probe-reads.jsonl` to time 200 idle replies (gap min/median/p95/max ms, echo-lag histogram; `None` means no usable echoed ID). The probe sends nothing beyond the handshake.
2. **Connect and enable:** `scripts/arm.py` connects, enables motors, and prompts to confirm green MOTORS and POWER LEDs.
3. **HOME:** Type `HOME` to run `vendor_home` (includes wrist and gripper).
4. **Optional `--jog`:** Moves base, shoulder, and elbow +1 degree and back (vendor planner, speed 1), one Enter each.
5. **Optional `--stream`** (real arm: with `--acknowledge-supervised-motion`): Type `HOME_OK`, then `STREAM` to move one motor out and back.
6. **Disconnect:** Exit cleanly and verify the MOTORS LED independently.

## Abort and record

Any exception, refusal, corrupt/stale state, unexpected counts, collision, or interrupt aborts immediately, latches the session, and attempts disconnect cleanup. No later move runs. Hit the red stop on unexpected motion, LED mismatch, or a blocked link. Do not retry in the same session or raise limits; inspect the log and capture first.

Record operator initials, arm/controller/driver identity, start pose, log and capture paths, before/after counts, switches, LEDs, physical direction/angle, PASS/FAIL, and surprises. JSONL logs are created exclusively and flushed before output (final line prints the path). Never mix or compare real and `SIMULATED` sessions.

Trace comparison tools: `usb_trace.py from-log` (exports vendor Home trace if present), `usb_trace.py export capture.pcapng --device N --out vendor-trace.jsonl`, and `usb_trace.py compare vendor-trace.jsonl home-trace.jsonl` (compare same data source only).

## Open unknowns

- **ERUSB and `CancelSynchronousIo`:** Driver disassembly (2026-10-31, `docs/protocol/LEDGER.md` PL30 to PL32) suggests a ~5 s read wait inside ERUSB that cannot be cancelled sooner (`device_file` raises it as a timeout). Unverified on the arm; lab step T measures this.
- **Stream stop:** No controller timeout is known; stop is host-side. Never rely on a controller watchdog.
- **Driver choice:** Prefer ERUSB first; Zadig/WinUSB breaks Intelitek software until restored.
