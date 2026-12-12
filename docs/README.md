# Documentation index

**Run the arm:** [`lab/RUN_THE_ARM.md`](lab/RUN_THE_ARM.md). **Summary:** [`../README.md`](../README.md). **Status:** [`STATUS.md`](STATUS.md).

## API and requirements

| Doc | Read when |
|---|---|
| [`STATUS.md`](STATUS.md) | Checking what works and evidence levels |
| [`STACK2_SDK.md`](STACK2_SDK.md) | Using `scorbot.Scorbot` (vendor Home ran once on 2026-12-10; nothing else yet) |
| [`requirements/home-pacing.md`](requirements/home-pacing.md) | Vendor Home paced at `HomingBuffers` (20); desk fakes only, physical-arm behaviour unverified |
| [`requirements/lerobot-real-arm.md`](requirements/lerobot-real-arm.md) | LeRobot real-arm opt-in, Home gates, fake-only cleanup checks; physical-arm behaviour unverified |
| [`requirements/policy-gripper.md`](requirements/policy-gripper.md) | PolicyArm binary gripper and desk-only checks; physical-arm behaviour unverified |
| [`requirements/lab-sheet.md`](requirements/lab-sheet.md) | `lab_summary.py --sheet` record-sheet rows and checks; simulator logs only |
| [`requirements/lab-day.md`](requirements/lab-day.md) | One-command lab day (retired 2026-12 with `scripts/lab_day.py`); sheet and `read_timeout_check.py` rows still hold |
| [`requirements/g-vendor-jog.md`](requirements/g-vendor-jog.md) | Lab G 1 degree out/back targets (`scripts/arm.py --jog` since 2026-12, no count checks); unverified on the arm |
| [`requirements/streaming.md`](requirements/streaming.md) | Stack 2 streaming (near-home start, vendor limits, deadline hold, step/lead limits, stops, idle hold); unverified on the arm |
| [`requirements/stream-soak.md`](requirements/stream-soak.md) | Desk streaming fault soak and strict no-motion checks; E2, unverified on the arm |
| [`requirements/vendor-limits.md`](requirements/vendor-limits.md) | PolicyArm / LeRobot vendor travel guards, simulator checks; physical zero and signs unverified until lab G/X |
| [`requirements/one-limit.md`](requirements/one-limit.md) | Travel bounds (vendor windows, optional extra caps) |

## lab/

| Doc | Read when |
|---|---|
| [`TRAIN_ON_GPU_PC.md`](lab/TRAIN_ON_GPU_PC.md) | Recording on lab PC, training on GPU PC, rehearsing rollout; hardware unverified |
| [`LAB_PC_SETUP.md`](lab/LAB_PC_SETUP.md) | Pre-lab PC prep (code, install, vendor folder, doctor); no arm motion |
| [`RUN_THE_ARM.md`](lab/RUN_THE_ARM.md) | Running the arm with Stack 2: probe, Home, jog, stream, errors (stack1 repo has vendor-DLL steps) |
| [`BRING_UP_RUNBOOK.md`](lab/BRING_UP_RUNBOOK.md) | Stack 2 start/check with `scripts/arm.py`: `--simulate`, `--transport device_file`, Home, `--jog`, `--stream` |
| [`LAB_CHECKLIST.md`](lab/LAB_CHECKLIST.md) | Stack 2 first-visit checklist: driver path, Windows prep, probe order, restoring Intelitek's driver |
| [`MONDAY.md`](lab/MONDAY.md) | One-page lab-day order: emergency stop, setup, H through G, bench trials |
| [`LAB_RECORD_SHEET.md`](lab/LAB_RECORD_SHEET.md) | Bench unknowns to record (parameter folder, zero pose, wrist/base scale, idle creep, gripper stroke) |
| [`USB_CAPTURE.md`](lab/USB_CAPTURE.md) | Capturing with Wireshark/USBPcap and comparing packets |
| [`SOFTWARE_CAPTURE.md`](lab/SOFTWARE_CAPTURE.md) | Capturing vendor Home via Frida hook and comparing offline |
| [`PHYSICAL_CALIBRATION.md`](lab/PHYSICAL_CALIBRATION.md) | Measuring joint angles for calibration: formats, priors, count wrap |
| [`WINDOWS_BENCH_RUN.md`](lab/WINDOWS_BENCH_RUN.md) | pyusb on Windows: install, driver check, preflight |

## design/, protocol/, manual/

| Doc | Read when |
|---|---|
| [`design/ARCHITECTURE.md`](design/ARCHITECTURE.md) | Changing module boundaries or adding a backend |
| [`design/TWO_STACKS_AND_AI.md`](design/TWO_STACKS_AND_AI.md) | Comparing vendor-DLL vs own USB stack for AI/LeRobot |
| [`design/STACK2_RESEARCH.md`](design/STACK2_RESEARCH.md) | Knowns/unknowns for own USB control after claim check |
| [`protocol/PROTOCOL.md`](protocol/PROTOCOL.md) | Editing packet code or decoding captures |
| [`protocol/VENDOR_DLL_PROTOCOL.md`](protocol/VENDOR_DLL_PROTOCOL.md) | `USBC.dll` commands from disassembly |
| [`protocol/SOURCE_AUDIT.md`](protocol/SOURCE_AUDIT.md) | Origin of constants and byte sequences in `scorbot/` (vendor, legacy, ours) |
| [`protocol/BRING_UP_SEQUENCE.md`](protocol/BRING_UP_SEQUENCE.md) | Power-on to motion steps and confidence |
| [`protocol/ULPGC_THESIS_FINDINGS.md`](protocol/ULPGC_THESIS_FINDINGS.md) | 2017 thesis decoding SCORBASE USB traffic |
| [`protocol/LAB_COVERAGE.md`](protocol/LAB_COVERAGE.md) | DLL packet comparison, ledger rows, and differences per command |
| [`manual/ER4U_MODEL.md`](manual/ER4U_MODEL.md) | Arm numbers and their sources |
| [`manual/HARDWARE_REFERENCE.md`](manual/HARDWARE_REFERENCE.md) | LEDs, limits, manual claims |
| [`manual/`](manual) | Full manual audit |
