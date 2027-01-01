Short version: [MONDAY.md](MONDAY.md).

# Stack 2 lab checklist (one page)

First Stack 2 visit. Ladder details: [BRING_UP_RUNBOOK.md](BRING_UP_RUNBOOK.md). Hardware behaviour is unverified until logged. Keep a person present at the red stop; nothing runs without their go.

Stack 1 fallback (steps H and X): `git clone -b stack1 https://github.com/Sebastianr8243/scorbot-er4u-stack1`.

## 1. Pick the driver path first (no swap is the default)

`--transport auto` tries `device_file` (Intelitek's ERUSB driver) first, so **no driver change is needed**. Consider WinUSB (`--transport pyusb`) only if the device name is missing (section 4).

Driver package notes (`Driver/ERUSB.inf`, `ERUSB.sys` from private repo, desk-read, not run):
- `USB\VID_09F1&PID_0007`, service `ERUSB` (demand start), `System32\drivers\ERUSB.sys`, class `"Intelitek USB robot controllers"`, 2009, x64.
- Plain WDM (no KMDF). Read 2026-10-31 (`docs/protocol/LEDGER.md` PL30 to PL32): dispatch routines wait up to 5 s then return `STATUS_TIMEOUT` (0 bytes). Our request is never pending, so `CancelSynchronousIo` or `CancelIoEx` cannot end it sooner. On the lab PC on 2026-11-12 this did NOT hold: a write-free read returned at once (10 empty reads, link error) while probe read 200 of 200 replies (16 ms median gap). Do not plan around a 5 s wait. Whether a stop from another thread waits behind a blocked read, and whether a blocked read can be cancelled, stays open and is moot unless a read is ever seen to block. Unverified on the arm.

## 2. Lab-PC prep (before touching the arm)

- Plug in the controller. In Device Manager, record the driver, `Hardware Ids` (`VID_09F1&PID_0007`), and Details -> `Inf name` (`oemNN.inf`).
- Close SCORBASE and all vendor tools (single controller owner only).
- Keep the terminal focused (never minimise or lock screen).
- Put real runs in `logs\`, simulated in `rehearsal\` (never mix; keep 2026-10-06 logs).
- Save `pnputil /enum-drivers` output to a file before any driver change.

## 3. First contact order

1. Red stop within reach, base secured, arm path clear, jaws empty.
2. `probe --transport auto --online --reads 200 --log logs\probe-reads.jsonl` (connect pulses motors briefly; stay clear). Expect ~16 to 25 ms gaps and `None` count 0 (non-zero means missing echoed ID).
3. If probe passes, run in order with operator at red stop (stop on first FAIL; unverified until logged):
   1. Home: `& $vpy scripts\arm.py --transport device_file` (LED check, press Enter), then `& $vpy scripts\arm.py --report logs\<run>.jsonl` (PASS/FAIL; lag 45-50 warns of little margin before ~51 drop).
   2. Jog: `& $vpy scripts\arm.py --transport device_file --jog`, then `--report` (one line per `jog_step`: expected/measured counts per motor and `ok`).
   3. Direction check: keep the vendor model (no measuring); note on the [record sheet](LAB_RECORD_SHEET.md) whether +1 degree matches the vendor model for each joint.
   4. Home 3 more times; log each lag max.
   5. Stream: `& $vpy scripts\arm.py --transport device_file --stream --acknowledge-supervised-motion`.
   6. Stream-start twitch (PL138 fix, unverified on the arm): the stream check above prints `Other motor travel`. Pass: under 5 counts (before the fix the shoulder twitched 23 to 55 counts at each stream start).
   7. Trail: `& $vpy scripts\follow_report.py logs\<run>.controller.jsonl`. Write each joint's `trail` and `% of the lead allowance` on the record sheet. Desk logs at 25% read about 7%; over 50% means the lead check is close to faulting a healthy arm, so report it before raising speed.
   8. Wrist and several joints at 25% (from #325, desk only so far): `--stream --speed 25 --pose pitch=20`, then `--pose roll=45`, then `--pose base=10,shoulder=10,elbow=10`, each with `--acknowledge-supervised-motion`. Raise to 50% only after all three pass.
   9. Calibration D1 to D3 ([PHYSICAL_CALIBRATION.md](PHYSICAL_CALIBRATION.md) "Vendor math to test at the bench"): counts after three Homes, link angles after Home, counts per degree with signs. D6 (wrist mixing) only after step 8 passes.
   10. SCORBASE wrist and gripper capture, last: close every Stack 2 script first (one controller owner), then [USB_CAPTURE.md](USB_CAPTURE.md) recipe A with a wrist pitch jog, a roll jog, gripper open and close in place of the base jog. Keep the `.pcapng` local (Intelitek traffic is not committed).
4. Stream only after the ladder passes and vendor Home sets encoder zero. Travel uses the vendor limits (USBC.dll EncLimit / ROB_4u.INI, unmeasured; no extra default cap; optional `--travel-cap-deg` adds a bound). The 5 degree jog ceiling and stream lead/step/speed limits still apply.

Any fault latches the session: create a new instance; do not force-close.

## 3a. Stack 2 command menu (run any, in any order)

Run from repo root in PowerShell (`$vpy` = `.\.venv\Scripts\python.exe`). Keep red stop in reach (Ctrl+C is not an emergency stop). Drop `--transport device_file` and add `--simulate` for no-arm rehearsal.

No motion:

```powershell
& $vpy scripts\read_timeout_check.py --online                                          # T: one read, no write
& $vpy -m scorbot.transport.probe --transport auto --online --reads 200 --log logs\probe.jsonl   # P: 200 reads
& $vpy scripts\follow_report.py logs\<run>.controller.jsonl                            # read a run's controller log
```

Start, Home, 1-degree jogs, streaming (`scripts/arm.py`; details in [BRING_UP_RUNBOOK.md](BRING_UP_RUNBOOK.md)):

```powershell
& $vpy scripts\arm.py --transport device_file                  # Home (real arm, Intelitek's driver)
& $vpy scripts\arm.py --report logs\<run>.jsonl                # Home, jog steps and stream trials, one PASS/FAIL; lag max (45-50 warning)
& $vpy scripts\arm.py --transport device_file --jog            # Home, then base, shoulder, elbow +1 degree and back (one Enter each)
& $vpy scripts\arm.py --transport device_file --stream --acknowledge-supervised-motion   # Home, then streaming check (HOME_OK, STREAM)
& $vpy scripts\arm.py --simulate --jog --stream                # no arm
```

`examples/bench_gripper.py` and `examples/policy_loop.py` were removed in #290. Run gripper/policy through LeRobot (`lerobot-record` / `lerobot-teleoperate`): [plugins/lerobot_robot_scorbot/README.md](../../plugins/lerobot_robot_scorbot/README.md) (`PolicyArm` clamp + gripper handoff).

## 3b. Pass and fail, written before the visit

Run `scorbot.transport.probe`, section 3 order, then `& $vpy scripts\lab_summary.py logs\*.jsonl --sheet`. Stop at the first fail. Rows marked "no motion" command nothing; others need a go each time.

| Step | What | Pass | Fail means |
|---|---|---|---|
| H | Stack 1 health (stack1 repo): home, `where`, `speed 20`, `by 2 0 0`, `open`, `close` (moves; `docs/lab/RUN_THE_ARM.md`, "Python API (arm server)"). Tape-mark each joint after Home | Home OK; 2 mm move within 0.2 mm; gripper moves finish | Arm/controller unhealthy today; skip Stack 2 |
| S | Microswitches: press each with screwdriver, arm off (no motion) | IN byte 5: base 1, shoulder 2, elbow 4, pitch 8, roll 16, one at a time | `vendor_home.py` bit map wrong; stop |
| T | Timeout before Stack 2 connect: `python scripts/read_timeout_check.py --online` (no motion) | Since 2026-11-12: `FINDING` line, exit 4 (returns at once; PL30/PL31 ~5 s wait did not hold). Run probe next | Hang or multi-second block: no Stack 2 motion; log time. "answered": retry T once; second answer = unasked controller packet, log and stop |
| P | Stack 2 probe, 200 reads (connect pulses motors) | 200 of 200 reads; median gap 14 to 25 ms; no `None` echo; worst lag <= 60; `repeats` <= 4 (old 10-in-a-row gripper stop withdrawn #72, PL27). Expect `repeats` ~1/4 of replies and lag climbing to ~46 then dropping (seen 2026-10-06, PL06, PL07). Log both | Pacing/echo mismatch; log and stop |
| X | Hand-over: after H, Stack 1 `by 20 0 0` (go), close Stack 1, run P with `--log` (probe sends no motion) | After the Stack 2 handshake, some joint still reads hundreds of counts from 0 (`5A` kept the vendor zero) | All counts near 0: reset re-zeroes, losing vendor Home; log counts |
| G | After H, S, T, P pass + go, jaws empty: `python scripts/arm.py --transport device_file --jog` (vendor Home, then base, shoulder, elbow +1 degree and back, Enter each) | Home passes; the gripper visibly opens and closes fully (Home gives no error for a slow gripper: like the vendor's it carries on and zeroes where it is); joints within ~2 degrees of H tape marks (eye/phone level). Log 3 gripper travels (sets per-arm minimum stroke, PL29) | Note error number. Gripper still moving when its drive ends = wrong gripper zero: stop, do not raise the limit. Off mark = wrong zero: no streaming |

## 3c. Numbers to write down for LeRobot

Fills priors in [docs/LEROBOT_CHAIN.md](../LEROBOT_CHAIN.md) section 5 (moves need a go each time).

| Number | How |
|---|---|
| Streaming period (LeRobot frame budget) | P gives idle gap; streaming period = `host_monotonic_ns` of step records in `scripts/arm.py --stream` log |
| Direction per joint (vendor model) | `& $vpy scripts\arm.py --transport device_file --jog`, then `--report` (`jog_step` expected vs measured); note +1 degree direction per joint, no measuring (moves) |
| Stream lag, overshoot, settle | After G: `scripts/arm.py --transport device_file --stream --acknowledge-supervised-motion`, then `scripts/follow_report.py` on controller log (moves) |
| Repeatability (proxy) | Run `scripts/arm.py --transport device_file --stream --acknowledge-supervised-motion` three times; compare settled counts and H tape marks (moves) |
| Gripper move time and travel | From `scripts/arm.py` Home log (`logs/arm-real-*.jsonl`): first setpoint to stall time and counts travelled |
| Stack 1 action rate | After H (stack1 repo): `examples/arm_latency.py --speed 20`, then `--speed 50` (moves) |

## 3d. Next visit (first January 2027 run sheet)

Run one line at a time in PowerShell from the repo root. Close SCORBASE first (one controller owner). Teach pendant on Auto (or bypass plug in), base secured, arm path clear, jaws empty, shoulder off its switch, console focused.

The red physical stop is the only emergency stop. A person must be at it for every step that moves the arm. `scripts/arm.py` and `scripts/keys.py` wait for Enter at the LED check before Home (type `n` then Enter to cancel).

Nothing has run on the real arm since 2026-12-11. On 2026-12-11, Home passed about 2 of 3 runs (failed in about 1 run in 3): a pause in our program soon after a `47` (clear queue) command was followed by the controller replaying about 45 old messages (error 201). Later changes removed the host stall (#306) and stop Home cleanly with error 576 (#324), both **unverified on the arm**.

LeRobot comes after this section, in 3e, and only when every step here has passed.

0. **Record the commit and close SCORBASE.** Record the short hash on the [record sheet](LAB_RECORD_SHEET.md) (row 17).
   ```powershell
   git rev-parse --short HEAD
   git status --short
   ```
   Pass: commit hash written down, `git status --short` prints nothing, SCORBASE and other vendor tools closed.
   Stop: `git status --short` is not empty, or SCORBASE is still open.

1. **Rehearse with `--simulate`** (no USB, no arm moves; writes to `rehearsal\`, never `logs\`). Press Enter at each prompt.
   ```powershell
   .\.venv\Scripts\python.exe scripts\arm.py --simulate --jog --stream --logs rehearsal
   ```
   Pass: prints `SIMULATED:` lines, `Ready. Counts:`, jog lines, `Trial result: PASSED. Final counts from Home: ...`, and `Log: rehearsal\arm-simulated-<time>.jsonl` (exit 0).
   Stop: `SIMULATED STOPPED`, any error, or non-zero exit.

2. **Home 10 times**, checking each log with `--report`. Replace `<time>` with the timestamp printed by `Log: logs\arm-real-<time>.jsonl`.
   ```powershell
   .\.venv\Scripts\python.exe scripts\arm.py --transport device_file
   .\.venv\Scripts\python.exe scripts\arm.py --report logs\arm-real-<time>.jsonl
   ```
   Pass: 10 of 10 runs print `Ready. Counts:`, exit 0, and `--report` prints `Home: complete ...`, `Lag max <N> of 51 (margin <M>)`, `CLEARs <N>, longest gap to next write <X> ms`, and `Verdict: PASS`. Note: lag 45 to 50 prints a `warning:` line without failing; longest gap over 20 ms fails. Write down every lag max (record sheet row 18).
   Stop: on any single failure (`REAL STOPPED`, error 201, error 576, error 561, or `Verdict: FAIL`), stop at once, do not run step 4, and keep the log. Run step 3 on the logs so far.

3. **Check for replay across the Home logs.**
   ```powershell
   .\.venv\Scripts\python.exe scripts\replay_check.py logs\arm-real-*.jsonl
   ```
   Pass: every log says `Home completed`, `0 followed by a pause` and `0 replays` (exit 0).
   Stop: do not go on to step 4 if any log has a pause or a replay. Pauses, with or without a replay: write the numbers down, then repeat steps 2 and 3 once with `--steady` added to the Home command (off by default, untried on the arm). Go on to step 4 only if those ten Homes pass with no pauses and no replays.

4. **Jog 1 degree (only if step 2 passed 10 of 10).** Runs Home, then `base`, `shoulder`, and `elbow` +1 degree and back at speed 1% (press Enter before each joint).
   ```powershell
   .\.venv\Scripts\python.exe scripts\arm.py --transport device_file --jog
   .\.venv\Scripts\python.exe scripts\arm.py --report logs\arm-real-<time>.jsonl
   ```
   Pass: `arm.py` prints `<joint> +1 degree.` and `<joint> back.` for all three joints (exit 0); `--report` prints `Verdict: PASS` and every `Jog <joint> <leg>:` line says `ok` (counts within 20 of the vendor target). Record whether +1 degree matches the vendor model (rows 11, 19). Passed 6 of 6 legs on 2026-12-11.
   Stop: any `FAILED` jog line, `REAL STOPPED`, or `Verdict: FAIL`. Keep the log.

5. **Keyboard control (`scripts/keys.py`).** Run in an interactive Windows console and keep it focused. Press Enter at the LED prompt to Home (starts at 20% speed). Confirm **jaws are EMPTY**.
   ```powershell
   .\.venv\Scripts\python.exe scripts\keys.py --transport device_file
   ```
   Do in order: hold `1` (+ counts) or `Q` (- counts) for one short base jog, release the key, press `Space`, press `G` (open gripper, vendor speed) and wait, press `H` (close gripper, vendor speed) and wait, then press `Esc`. (Q/W/E jogs and `Esc` passed on 2026-12-11; gripper `G`/`H` is unverified on the arm.)
   Pass: base jog prints `base 20% (<reason>). Counts: ...`, each gripper move prints `gripper (vendor speed). Counts: ...`, and `Esc` disconnects cleanly with `Log: logs\arm-real-<time>.jsonl` (exit 0).
   Stop: any fault, error text, unexpected move, move that keeps going after release or `Space`, or gripper that does not finish. Press the red stop if anything keeps moving. Keep the log.

6. **Base stream and `follow_report.py`.** Runs Home (Enter), then two more Enter prompts (`Did Home look correct, with the travel path clear?` and `Start the supervised stream?`). Defaults: `base`, `+1` degree, `25%` speed, `1.0` s hold.
   ```powershell
   .\.venv\Scripts\python.exe scripts\arm.py --transport device_file --stream --acknowledge-supervised-motion
   .\.venv\Scripts\python.exe scripts\follow_report.py logs\arm-real-<time>.jsonl
   ```
   Pass: `arm.py` prints `Trial result: PASSED. Final counts from Home: ...` (within 5 counts, overshoot at most 20, other-motor travel at most 10; exit 0). `follow_report.py` prints a `base` line ending in `fault none` (exit 0). Write `lag`, `peak`, `overshoot`, `settle`, `trail`, and `% of the lead allowance` on row 20. Base +142 counts and back passed twice on 2026-12-11.
   Stop: `Trial result: FAILED`, `REAL STOPPED`, any `fault` other than `none`, or non-zero exit. Keep the log.

7. **Optional last step: SCORBASE angle/count check** (confirms angle model, #296). After our Home, close every Stack 2 script first (one controller owner), open SCORBASE, and read (rows 15, 16):
   - (a) shoulder angle at Home with sign: model ~+120.28 (SCORBASE may show -120.28); near +-90 = wrong model.
   - (b) shoulder count at Home: 0 expected; anything else is an offset between our Home and the vendor's.
   - (c) shoulder +5 and -5 deg: physical direction and signed count change (+5 deg ~-567 counts; toward -124 deg stops after ~3.7 deg).
   - (d) base +5 deg: signed count change (~-709 counts).
   Pass: all four within a few percent. Close SCORBASE when done.
   Stop: any value off by more than a few percent; record it.

**Bring back:** all logs (`logs\arm-real-*.jsonl`, keeping `rehearsal\` separate), console output from any failure, and the filled [record sheet](LAB_RECORD_SHEET.md). Stack 1 stays the fallback.

## 3e. From single joints to LeRobot (after 3d passes)

Each gate must pass before the next. Same rules as 3d: a person at the red stop, path clear, jaws empty. Every command homes the arm first. All were run in simulation on 2026-12-30; **none has run on the arm**.

1. **One joint at a time**, 25% speed. Run the four lines one by one, then `scripts\follow_report.py` on each log.
   ```powershell
   .\.venv\Scripts\python.exe scripts\arm.py --transport device_file --stream --acknowledge-supervised-motion --motor shoulder --delta -1
   .\.venv\Scripts\python.exe scripts\arm.py --transport device_file --stream --acknowledge-supervised-motion --motor elbow
   .\.venv\Scripts\python.exe scripts\arm.py --transport device_file --stream --acknowledge-supervised-motion --pose "pitch=2"
   .\.venv\Scripts\python.exe scripts\arm.py --transport device_file --stream --acknowledge-supervised-motion --pose "roll=2"
   ```
   Pass: `Trial result: PASSED`, exit 0, and `fault none` for each. Shoulder goes to -1 because only about 3.7 degrees are left the other way.

2. **All five motors together**, 10% speed.
   ```powershell
   .\.venv\Scripts\python.exe scripts\arm.py --transport device_file --stream --acknowledge-supervised-motion --speed 10 --pose "base=2,shoulder=-2,elbow=4,pitch=1,roll=1"
   ```
   Pass: as above, with five motor lines in `follow_report.py`. Other poses can cancel out on a coupled motor and leave it still.

3. **LeRobot drives the arm.** Use the LeRobot venv ([plugin README](../../plugins/lerobot_robot_scorbot/README.md)) and its "Real arm, keyboard teleop" command with `--robot.speed_pct=10`. Tap one joint key at a time, then `o` and `c`. End with Ctrl+C.
   Pass: each joint moves the way its key says and stops on release; the gripper opens and closes; Ctrl+C ends with the motors off. The keys are global: do not type in another window.

4. **Record and replay.** Record 2 short episodes with the README's "Real arm, record with a webcam" command, then replay episode 0.
   Pass: the dataset loads with 2 episodes, and the replay follows the recorded path with no fault. Put the arm path back as it was before replaying.

5. **A trained policy** (a later visit): README, "Train and run a policy". Always pass `--return_to_initial_position=false`.

Stop at any fault, wrong direction, or motion that keeps going. Keep the log.

## 4. If you did swap to WinUSB: get Intelitek's driver back

Restore before leaving the lab PC so Stack 1 / vendor tools work:

1. Open Device Manager -> controller -> Properties -> Driver -> **Roll Back Driver**. If it is greyed out, continue.
2. Run `pnputil /enum-drivers` and find Zadig's package (provider `"libwdi"` or `"WinUSB"`; compare with the file saved in section 2).
3. In an admin PowerShell, run `pnputil /delete-driver oem<N>.inf /uninstall /force`, then unplug and replug the controller.
4. Run `pnputil /add-driver <folder>\ERUSB.inf /install`, where the folder is Intelitek's installed driver files (not in the repo; the lab PC already has them from the vendor install).
5. Verify Device Manager shows `"USB robot controller"` under `"Intelitek USB robot controllers"` with no warning, and confirm with stack1 repo's `tools/usbc_home`. Do not run Zadig again.

`RUN_THE_ARM.md` fallback (uninstall device + "remove the driver", replug, Update driver -> Have Disk -> `ERUSB.inf`) also works. The `pnputil` route is unverified on this PC.

## 5. Afterwards

Copy `logs\` off the lab PC. Run `& $vpy scripts\lab_summary.py logs\*.jsonl --sheet` to fill [record sheet](LAB_RECORD_SHEET.md) rows 2 and 10 (fill row 11, direction check, by hand). Record actual cancel-test results, Home lag maxes, and real gap/lag values with dates and log paths, then update [`STATUS.md`](../STATUS.md).
