# Documentation index

**To run the arm: [`lab/RUN_THE_ARM.md`](lab/RUN_THE_ARM.md).** Project summary: [`../README.md`](../README.md). Where things stand: [`STATUS.md`](STATUS.md).

## API and overview

| Doc | Read when |
|---|---|
| [`API.md`](API.md) | Writing a script against `scorbot.bridge.Arm`: calls, units, errors |
| [`STATUS.md`](STATUS.md) | What works and how sure we are |
| [`STACK2_SDK.md`](STACK2_SDK.md) | The experimental own-USB-protocol SDK (`scorbot.Scorbot`); vendor Home ran on the arm once (2026-12-10), nothing else yet |
| [`requirements/home-pacing.md`](requirements/home-pacing.md) | Vendor Home paced at `HomingBuffers` (20); desk fakes only, physical-arm behaviour unverified |
| [`requirements/lerobot-real-arm.md`](requirements/lerobot-real-arm.md) | LeRobot real-arm opt-in, Home gates and fake-only cleanup checks; physical-arm behaviour unverified |
| [`requirements/policy-gripper.md`](requirements/policy-gripper.md) | PolicyArm binary gripper requirements and desk-only checks; physical-arm behaviour unverified |
| [`requirements/lab-online-gate.md`](requirements/lab-online-gate.md) | Explicit lab session mode selection and mocked controller safety checks |
| [`requirements/lab-sheet.md`](requirements/lab-sheet.md) | `lab_summary.py --sheet`: which record-sheet rows the logs fill and how each is checked; simulator logs only |
| [`requirements/lab-day.md`](requirements/lab-day.md) | One-command lab day: velocity jog confirmations, skip/fail rules, dated log index and sheet output; physical-arm behavior unverified |
| [`requirements/g-vendor-jog.md`](requirements/g-vendor-jog.md) | Lab G's DLL-matched 1 degree out/back targets, count checks and stop handling; unverified on the arm |
| [`requirements/streaming.md`](requirements/streaming.md) | Stack 2 streaming: near-home start, vendor-limit travel, deadline hold, step and lead limits, stops, idle hold; built rows and to-build rows, unverified on the arm |
| [`requirements/stream-soak.md`](requirements/stream-soak.md) | Repeatable desk streaming soak, injected feedback/I/O faults and strict no-motion checks; E2, unverified on the arm |
| [`requirements/vendor-limits.md`](requirements/vendor-limits.md) | PolicyArm / LeRobot vendor travel guards and simulator checks; physical zero and signs unverified until lab G/X |

## lab/

| Doc | Read when |
|---|---|
| [`TRAIN_ON_GPU_PC.md`](lab/TRAIN_ON_GPU_PC.md) | Record on the lab PC, train on the GPU PC, copy back and rehearse rollout; hardware unverified |
| [`LAB_PC_SETUP.md`](lab/LAB_PC_SETUP.md) | Four steps to get the lab PC ready before lab day (code, install, vendor folder, doctor); no arm motion |
| [`RUN_THE_ARM.md`](lab/RUN_THE_ARM.md) | Setting up the lab PC and moving the arm through the vendor DLL: probe, connect, jog, Home, point move, errors |
| [`BRING_UP_RUNBOOK.md`](lab/BRING_UP_RUNBOOK.md) | Stack 2 start and check with `scripts/arm.py`: `--simulate`, `--transport device_file`, Home, `--jog`, and `--stream` |
| [`LAB_CHECKLIST.md`](lab/LAB_CHECKLIST.md) | Stack 2 first-visit page: driver path, Windows prep, probe order, restoring Intelitek's driver after a WinUSB swap |
| [`MONDAY.md`](lab/MONDAY.md) | One-page lab-day order: emergency stop, setup, steps H through G, bench trials |
| [`LAB_RECORD_SHEET.md`](lab/LAB_RECORD_SHEET.md) | Numbers the desk cannot settle (parameter folder, zero pose, wrist and base scale, idle creep, gripper stroke): where each is read and a column to write it in |
| [`USB_CAPTURE.md`](lab/USB_CAPTURE.md) | Wireshark/USBPcap capture and comparison with this code's packets |
| [`SOFTWARE_CAPTURE.md`](lab/SOFTWARE_CAPTURE.md) | Lab steps to record the vendor Home from inside its process with the Frida hook, then compare it with the port offline |
| [`PHYSICAL_CALIBRATION.md`](lab/PHYSICAL_CALIBRATION.md) | Measuring joint angles for calibration: file formats, priors, count wrap |
| [`WINDOWS_BENCH_RUN.md`](lab/WINDOWS_BENCH_RUN.md) | The pyusb path on Windows: install, driver check, preflight |

## design/, protocol/, manual/

| Doc | Read when |
|---|---|
| [`design/ARCHITECTURE.md`](design/ARCHITECTURE.md) | Changing module boundaries or adding a backend |
| [`design/TWO_STACKS_AND_AI.md`](design/TWO_STACKS_AND_AI.md) | Choosing between the vendor-DLL stack and our own USB stack, and what each means for an AI/LeRobot goal |
| [`design/STACK2_RESEARCH.md`](design/STACK2_RESEARCH.md) | What is established and what is unknown about driving the controller with our own USB code, after an independent claim check |
| [`protocol/PROTOCOL.md`](protocol/PROTOCOL.md) | Editing packet code, decoding a capture |
| [`protocol/VENDOR_DLL_PROTOCOL.md`](protocol/VENDOR_DLL_PROTOCOL.md) | What the vendor's `USBC.dll` sends (from disassembly) |
| [`protocol/SOURCE_AUDIT.md`](protocol/SOURCE_AUDIT.md) | Where each constant and byte sequence in `scorbot/` comes from (vendor, legacy or ours) |
| [`protocol/BRING_UP_SEQUENCE.md`](protocol/BRING_UP_SEQUENCE.md) | The steps from power-on to a moving arm and how sure we are of each |
| [`protocol/ULPGC_THESIS_FINDINGS.md`](protocol/ULPGC_THESIS_FINDINGS.md) | The 2017 thesis that decoded SCORBASE's USB traffic |
| [`protocol/LAB_COVERAGE.md`](protocol/LAB_COVERAGE.md) | For lab day: DLL packet comparison, ledger rows, evidence and differences for every arm command |
| [`manual/ER4U_MODEL.md`](manual/ER4U_MODEL.md) | Every arm number we use and where it comes from |
| [`manual/HARDWARE_REFERENCE.md`](manual/HARDWARE_REFERENCE.md) | LEDs, limits, manual claims |
| [`manual/`](manual) | The rest of the manual audit (long) |


Travel-bound requirements: [one-limit](requirements/one-limit.md) (vendor windows, optional extra caps).
