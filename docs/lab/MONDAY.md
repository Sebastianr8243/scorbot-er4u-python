# Lab day: what to do, in order

The red emergency stop on the controller is the only real stop.

## Before you start

Which moves have been compared with Intelitek's DLL: [LAB_COVERAGE.md](../protocol/LAB_COVERAGE.md).

- Keep Intelitek's driver (ERUSB); do not run Zadig.
- Close SCORBASE and vendor tools: only one program may own the controller.
- Open PowerShell in the repo root; keep the stop in reach.
- Set the Python path:
  ```powershell
  $vpy = ".\.venv\Scripts\python.exe"
  ```

## Steps

1. **Stack 2 probe and start (moves the arm)**: Jaws empty. (The vendor-DLL health check, old step H, is in the stack1 repo: `git clone -b stack1 https://github.com/Sebastianr8243/scorbot-er4u-stack1`.)
   ```powershell
   & $vpy -m scorbot.transport.probe --transport device_file --online --reads 200 --log logs\probe.jsonl
   & $vpy scripts\arm.py --transport device_file
   ```
   Before Home, `scripts/arm.py` asks you to confirm the MOTORS and POWER LEDs are green, then waits for you to type `HOME` to run vendor Home. On an error it prints what it probably means and what to do. Add `--jog` (+1 degree and back on base, shoulder, elbow, one Enter each) and `--stream` (streaming check: type `HOME_OK`, then `STREAM`; the real arm also needs `--acknowledge-supervised-motion`) after Home passes:
   ```powershell
   & $vpy scripts\arm.py --transport device_file --jog --stream --acknowledge-supervised-motion
   ```
   **Pass:** Probe reads 200 of 200 replies (gap median 14 to 25 ms, no `None` echo, worst lag at most 60, repeats at most 4); Home completes and every joint lines up with its tape mark within about 2 degrees; `--jog` and `--stream` finish cleanly.
   **Stop if:** The gripper does not open and close fully during Home (Home gives no error for it), or a joint off its mark.

2. **LeRobot (moves the arm)**: gripper and policy runs go through LeRobot teleop/recording via [plugins/lerobot_robot_scorbot/README.md](../../plugins/lerobot_robot_scorbot/README.md). The separate `bench_gripper.py` and `policy_loop.py` trials were removed in #290.
   **Pass:** Each run completes, stays inside travel bounds, and creates its log.
   **Stop if:** Unexpected motion, drift, or following error trips.

## After

Summarise the logs:
```powershell
& $vpy scripts\lab_summary.py logs\*.jsonl --sheet
```
Fill [LAB_RECORD_SHEET.md](LAB_RECORD_SHEET.md).

Details for every step: [LAB_CHECKLIST.md](LAB_CHECKLIST.md).
