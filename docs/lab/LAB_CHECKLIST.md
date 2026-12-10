Short version: [MONDAY.md](MONDAY.md).

# Stack 2 lab checklist (one page)

For the first Stack 2 visit. The ladder itself is in [BRING_UP_RUNBOOK.md](BRING_UP_RUNBOOK.md). Everything about the arm here is unverified until a bench log backs it. A person is present, the red stop is in reach, nothing runs without their go.

The vendor-DLL fallback (Stack 1: steps H and X below, the action-rate check) is its own repository: `git clone -b stack1 https://github.com/Sebastianr8243/scorbot-er4u-stack1`.

## 1. Pick the driver path first (no swap is the default)

`--transport auto` tries `device_file` first. That opens Intelitek's own ERUSB driver the way the vendor DLL does, so **no driver change is needed**. Run the probe on the Intelitek driver. Only if it reports the device name missing do you consider WinUSB (`--transport pyusb`), and that is a swap with a cost (section 4).

What the driver package says (`Driver/ERUSB.inf` and `ERUSB.sys` from the private repo, read at the desk, not run):
- Matches `USB\VID_09F1&PID_0007`; service `ERUSB`, demand start, binary `System32\drivers\ERUSB.sys`, class "Intelitek USB robot controllers", 2009 vintage, x64.
- It is a plain WDM driver (no KMDF). Read on 2026-10-31 (`docs/protocol/LEDGER.md` PL30 to PL32): reads and writes are served inside the dispatch routine, which waits up to 5 s for the controller itself and then completes the request with `STATUS_TIMEOUT` and no bytes. Our request is never pending, so neither `CancelSynchronousIo` nor overlapped I/O with `CancelIoEx` can end it sooner. This ~5 s wait is a desk reading and did NOT hold on the lab PC on 2026-11-12: a read with no write returned at once (10 empty reads, link error), while the link worked (probe read 200 of 200 replies, median gap 16 ms). Do not plan around a 5 s wait. Whether a stop from another thread would wait behind a blocked read, and whether a blocked read can be cancelled, stays open and is moot unless a read is ever seen to block. Unverified on the arm.

## 2. Lab-PC prep (before the arm is touched)

- Plug in the controller. Device Manager: note the device's driver, `Hardware Ids` (must be `VID_09F1&PID_0007`) and Details -> `Inf name` (`oemNN.inf`). Write both down.
- Close SCORBASE and every vendor tool. Only one program may own the controller.
- Keep the terminal in front for the whole run; do not minimise it or let the screen lock.
- Use `logs\` for real runs and `rehearsal\` for simulated ones, never mixed. Keep any 2026-10-06 logs.
- Save the output of `pnputil /enum-drivers` to a file before any driver change.

## 3. First contact order

1. Red stop within reach, base secured, arm path clear, jaws empty.
2. `probe --transport auto --online --reads 200 --log logs\probe-reads.jsonl`. Connecting briefly energises then releases the motors, so stay clear. Read the timing line: replies should be ~16 to 25 ms apart; a non-zero `None` count means replies echoed no usable ID.
3. If the probe is sane, run in this order with the operator at the physical stop at every step (stop at the first FAIL; results are unverified until logged):
   1. Home: `& $vpy scripts\arm.py --transport device_file` (LED check, type `HOME` to Home), then `& $vpy scripts\arm.py --report logs\<run>.jsonl` (prints PASS/FAIL; a lag warning at 45-50 means little margin before the ~51 drop).
   2. Jog: `& $vpy scripts\arm.py --transport device_file --jog`, then `--report` on its log. Each leg prints its speed and ms; the log has one `jog_step` row per leg with expected and measured counts per motor and `ok` true/false.
   3. Direction check: calibration stays the vendor model, no measuring. For each joint, note whether +1 degree moved the way the vendor model expects and write it on the [record sheet](LAB_RECORD_SHEET.md).
   4. Home 3 more times, noting each report's lag max.
   5. Only then `& $vpy scripts\arm.py --transport device_file --stream --acknowledge-supervised-motion`.
4. Stream only after the ladder passes and vendor Home establishes the encoder zero. Travel uses the vendor limit (USBC.dll EncLimit / ROB_4u.INI), not measured on our arm; lab, stream and policy examples default to no extra cap. `--travel-cap-deg` can add a positive bound without an imposed ceiling. The 5 degree jog ceiling, stream lead/step and speed limits still apply.

Any fault latches the session. After a fault, build a new instance; do not force-close.

## 3a. Stack 2 command menu (run any, in any order)

The commands below run on their own from the repo root in PowerShell, with `$vpy` the venv's python (`.\.venv\Scripts\python.exe`). Keep the red physical stop in reach (Ctrl+C is not an emergency stop). Use `--simulate` (without `--transport device_file`) to rehearse without hardware.

No motion:

```powershell
& $vpy scripts\read_timeout_check.py --online                                          # T: one read, no write
& $vpy -m scorbot.transport.probe --transport auto --online --reads 200 --log logs\probe.jsonl   # P: 200 reads
& $vpy scripts\follow_report.py logs\<run>.controller.jsonl                            # read a run's controller log
```

Stack 2 start, Home, 1-degree jogs, and streaming (`scripts/arm.py`; confirms MOTORS and POWER LEDs are green before Home, and prints error guidance on failure):

```powershell
& $vpy scripts\arm.py --transport device_file                  # Home (real arm, Intelitek's driver)
& $vpy scripts\arm.py --report logs\<run>.jsonl                # Home PASS/FAIL and lag max (45-50 warning); jog_step rows are in the log
& $vpy scripts\arm.py --transport device_file --jog            # Home, then base, shoulder, elbow +1 degree and back (one Enter each)
& $vpy scripts\arm.py --transport device_file --stream --acknowledge-supervised-motion   # Home, then streaming check (HOME_OK, STREAM)
& $vpy scripts\arm.py --simulate --jog --stream                # no arm
```

The separate gripper and policy bench trials (`examples/bench_gripper.py`, `examples/policy_loop.py`) were removed in #290. Gripper and policy runs on the arm go through LeRobot with the plugin (below), which uses the same `PolicyArm` clamp and gripper handoff.

For recording, datasets, cameras, and teleop, use LeRobot (`lerobot-record` / `lerobot-teleoperate`) with our plugin: [plugins/lerobot_robot_scorbot/README.md](../../plugins/lerobot_robot_scorbot/README.md).

## 3b. Pass and fail, written before the visit

Run `scorbot.transport.probe`, then the section 3 order (Home, `--report`, `--jog`, `--report`, Home 3 more times, then `--stream`). Afterwards run `& $vpy scripts\lab_summary.py logs\*.jsonl --sheet` for the record sheet.

Each step has its pass line fixed now, so the result cannot be argued afterwards. Stop at the first fail and write it down. The rows marked "no motion" command nothing; the rest move the arm and need a go each time.

| Step | What | Pass | Fail means |
|---|---|---|---|
| H | Stack 1 health, from the stack1 repo: its arm server homes once, then `where`, `speed 20`, `by 2 0 0`, `open`, `close` (moves; its `docs/lab/RUN_THE_ARM.md`, section "Python API (arm server)"). After the Home, put a tape mark across each joint | Home OK; the 2 mm move reads back within 0.2 mm; both gripper moves end | The arm or controller is not healthy today; no Stack 2 at all |
| S | Microswitches: press each with a screwdriver, arm off (no motion) | IN byte 5 shows base 1, shoulder 2, elbow 4, pitch 8, roll 16, one at a time | The bit map in `vendor_home.py` is wrong for this arm; stop |
| T | Timeout, before any Stack 2 connect: `python scripts/read_timeout_check.py --online`, one read with no write (no motion) | Since 2026-11-12: a `FINDING` line and exit 4 (reads return at once; the ~5 s wait of ledger PL30/PL31 did not hold). Then run the probe | A hang, or a read that blocks for seconds: no Stack 2 motion this visit, record the time. "answered": run T once more; a second answer means the controller sends unasked, record it and stop |
| P | Stack 2 probe, 200 reads (step 2 above; connect pulses the motors) | 200 of 200 reads; gap median 14 to 25 ms; no `None` echo; worst echo lag at most 60; `repeats` longest at most 4 (write it down: the old 10-in-a-row gripper stop was withdrawn in #72, ledger PL27, so nothing stops on it now). Expect `repeats` count near a quarter of the replies and the lag to climb to about 46 and drop back: the 2026-10-06 log at this same pace shows both (ledger PL06, PL07), so neither is a fail. Write both numbers down | Pacing or echo is not what the desk assumes; record and stop |
| X | Hand-over: after H, move with Stack 1 to a pose off home (`by 20 0 0`, a go), close Stack 1, run P with `--log` (the probe itself sends no motion) | After Stack 2's handshake some joint still reads hundreds of counts from 0: its reset (`5A`) kept the vendor's zero | Every count near 0 after the handshake: the reset re-zeroes the counts, so every Stack 2 connect loses the vendor's Home. Record the counts |
| G | Only if H, S, T and P pass and the operator says go, jaws empty: `python scripts/arm.py --transport device_file --jog` (vendor Home, then base, shoulder, elbow +1 degree and back, one Enter each) | Home completes; each of the three gripper drives ends on a stall within 120 replies; every joint lines up with H's tape mark within about 2 degrees (eye or phone level). Write down the three gripper travels from the log: they set the per-arm minimum stroke (ledger PL29) | Note the error number. 574 "did not stall within the vendor's gripper budget" means the real gripper is slower than the vendor's 120 replies: stop, do not raise the limit at the bench. A joint off its mark: Stack 2's zero is not the vendor's; no streaming |

## 3c. Numbers to write down for LeRobot

These fill the priors in `docs/LEROBOT_CHAIN.md` section 5. Each comes from a step above or a supervised trial after G; the ones marked (moves) need a go each time.

| Number | How |
|---|---|
| Streaming period (the LeRobot frame budget) | P gives the idle gap; the streaming period comes from the `host_monotonic_ns` of the step records in the `scripts/arm.py --stream` log |
| Direction per joint (calibration stays the vendor model) | After Home: `& $vpy scripts\arm.py --transport device_file --jog`, then `--report` on its log (`jog_step` rows show expected and measured counts per motor); note whether +1 degree moved the way the vendor model expects per joint, no measuring (moves) |
| Stream lag, overshoot, settle | After G: `scripts/arm.py --transport device_file --stream --acknowledge-supervised-motion`, then `scripts/follow_report.py` on its controller log (moves) |
| Repeatability (proxy) | Run `scripts/arm.py --transport device_file --stream --acknowledge-supervised-motion` three times; compare the settled counts at the end of each leg, and the tape marks from H (moves) |
| Gripper move time and travel | From the `scripts/arm.py` Home log (`logs/arm-real-*.jsonl`): time from first setpoint to stall, and counts travelled |
| Stack 1 action rate | After H, in the stack1 repo: `examples/arm_latency.py --speed 20`, then `--speed 50` (moves) |

## 3d. Next visit (2026-12-10 run sheet)

One step at a time, in this order. The operator is at the red stop and runs every command; **STOP** after each step, write the result on the [record sheet](LAB_RECORD_SHEET.md), and go on only if it passed. Keep per step: the `arm.py` log it prints (`Log: logs\arm-real-<time>.jsonl`, the controller JSONL), the console output, USBPcap only if asked. Stack 1 (the vendor DLL) stays the fallback.

0. Pin the build: `git rev-parse --short HEAD` and `git status --short` (must be empty). Write the commit on the sheet (row 17).
1. **Scorbase angle and count check** (confirms the angle model, #296). After our Home, close our tools, open Scorbase and read (rows 15, 16):
   - (a) shoulder angle at Home with its sign: model about +120.28 in our sign (Scorbase may show -120.28). Near +-90 means the model is wrong.
   - (b) shoulder count at Home: 0 expected; anything else is an offset between our Home and the vendor's.
   - (c) shoulder +5 and -5 deg: physical direction and signed count change each (model: +5 deg about -567 counts; the jog toward -124 deg stops after about 3.7 deg).
   - (d) base +5 deg: signed count change (model about -709).
   Pass: all four within a few percent of the model. Close Scorbase before step 2. **STOP.**
2. **Home x3.** `& $vpy scripts\arm.py --transport device_file` (LED check, type `HOME`), then `& $vpy scripts\arm.py --report logs\arm-real-<time>.jsonl`. Pass: `Verdict: PASS`; write the `Lag max N of 51` line (45 to 50 is a warning: little margin). Repeat for 3 Homes in all (row 18). Only success so far: lag max 48 of 51, `arm-real-20261210T030026.jsonl`. **STOP** after each.
3. **Jog 1 deg.** `& $vpy scripts\arm.py --transport device_file --jog` (Home, then base, shoulder, elbow +1 deg and back, one Enter each), then `--report` on its log. `--report` checks the Home only; read the legs with `Select-String '"jog_step"' logs\arm-real-<time>.jsonl`: per leg `total_ms`, `expected` and `measured` counts per motor, `ok`. Pass: Home PASS, every `jog_step` `ok` true, measured sign matches expected (base +1 deg about -141 counts). Rows 11, 19. **STOP.**
4. **Short SDK stream.** `& $vpy scripts\arm.py --transport device_file --stream --acknowledge-supervised-motion` (type `HOME`, `HOME_OK`, `STREAM`; default base +1 deg out and back), then `& $vpy scripts\follow_report.py logs\arm-real-<time>.jsonl`. Pass: `Trial result: PASSED`; the follow line shows `fault none` and lag under the lead limit (row 20). **STOP.**
5. **LeRobot smoke, jaw held.** Close every other Stack 2 tool first: the plugin runs the vendor Home and starts its stream on connect. Command: **placeholder until the simulation rehearsal (#298) posts the exact one.** Its shape, from the plugin README: `python -m lerobot_robot_scorbot.record --robot.type=scorbot --robot.simulate=false --robot.real_arm_confirmed=true --robot.log_dir=logs/lerobot-real ... --dataset.root=logs/<smoke> --dataset.num_episodes=1 ... 2>&1 | Tee-Object logs\<smoke>.record.log`. Then `& $vpy scripts\dataset_audit.py logs\<smoke> --record-log logs\<smoke>.record.log`. Keep the controller log in `logs\lerobot-real`, the record log and the dataset folder. Pass: the episode ends without a fault and the audit report has no FAIL (row 21). **STOP.**

Later visits, not today: reconnect count match, a 20-minute timed teleop session, `lerobot-replay` of 3 episodes (rows 12 to 14).

## 4. If you did swap to WinUSB: get Intelitek's driver back

Do this before leaving the lab PC, or Stack 1 (the vendor tools) cannot find the controller.

1. Device Manager -> the controller -> Properties -> Driver -> **Roll Back Driver**. If it is greyed out, continue.
2. Find the WinUSB package: `pnputil /enum-drivers` and look for the entry added by Zadig (provider "libwdi" or "WinUSB"; compare with the file you saved in section 2).
3. Admin PowerShell: `pnputil /delete-driver oem<N>.inf /uninstall /force`, then unplug and replug the controller.
4. Reinstall Intelitek's: `pnputil /add-driver <folder>\ERUSB.inf /install` where the folder is Intelitek's installed driver files (not in the repo; the lab PC already has them from the vendor install).
5. Device Manager shows "USB robot controller" under "Intelitek USB robot controllers" with no warning icon. Confirm with the stack1 repo's `tools/usbc_home` that the vendor path sees the controller. Do not run Zadig again.

The same fallback as `RUN_THE_ARM.md` (uninstall the device with "remove the driver", replug, Update driver -> Have Disk -> `ERUSB.inf`) also works. The `pnputil` route is unverified on this PC.

## 5. Afterwards

Copy `logs\` off the lab PC. Fill the [record sheet](LAB_RECORD_SHEET.md) from `& $vpy scripts\lab_summary.py logs\*.jsonl --sheet` (it fills rows 2 and 10 from the `arm.py` logs; row 11, the direction check, is by hand). Write what actually happened, including the cancel-test result, each Home report's lag max, and the first real gap/lag numbers, as dated values with their log file in the record sheet, and update the rows it changes in [`STATUS.md`](../STATUS.md).
