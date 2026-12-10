# Lab day: what to do, in order

The red emergency stop on the controller is the only real stop.

## Before you start

Which moves have been compared with Intelitek's DLL: [LAB_COVERAGE.md](../protocol/LAB_COVERAGE.md).

- Keep Intelitek's driver (ERUSB); do not run Zadig.
- Close SCORBASE and vendor tools: only one program may own the controller.
- Open PowerShell in the repo root; keep the stop in reach.
- Set Python paths:
  ```powershell
  $vpy = ".\.venv\Scripts\python.exe"
  $bin = "C:\scratch\bin"
  $py = "$bin\python.exe"
  ```

## Steps

1. **Step H (moves the arm)**: Verifies arm health and vendor Home using the 32-bit vendor DLL server before any Stack 2 connect.
   Terminal 1:
   ```powershell
   & $py tools\usbc_server\usbc_server.py --dll-dir $bin --online
   ```
   Terminal 2:
   ```powershell
   & $vpy -m scorbot.bridge where
   & $vpy -m scorbot.bridge speed 20
   & $vpy -m scorbot.bridge by 2 0 0
   & $vpy -m scorbot.bridge open
   & $vpy -m scorbot.bridge close
   ```
   **Pass:** Home completes, 2 mm move reads back within 0.2 mm, both gripper moves end; put tape across each joint.
   **Stop if:** Arm or controller is not healthy; no Stack 2 at all.

2. **Stack 2 probe and start (moves the arm)**: Close the Stack 1 server first. Jaws empty.
   ```powershell
   & $vpy -m scorbot.transport.probe --transport device_file --online --reads 200 --log logs\probe.jsonl
   & $vpy scripts\arm.py --transport device_file
   ```
   Before Home, `scripts/arm.py` asks you to confirm the MOTORS and POWER LEDs are green, then waits for you to type `HOME` to run vendor Home. On an error it prints what it probably means and what to do. Add `--jog` (+1 degree and back on base, shoulder, elbow, one Enter each) and `--stream` (streaming check: type `HOME_OK`, then `STREAM`; the real arm also needs `--acknowledge-supervised-motion`) after Home passes:
   ```powershell
   & $vpy scripts\arm.py --transport device_file --jog --stream --acknowledge-supervised-motion
   ```
   **Pass:** Probe reads 200 of 200 replies (gap median 14 to 25 ms, no `None` echo, worst lag at most 60, repeats at most 4); Home completes and every joint lines up with its tape mark within about 2 degrees; `--jog` and `--stream` finish cleanly.
   **Stop if:** Error 574 (gripper too slow; do not raise the limit), or a joint off its mark.

3. **Other bench trials and LeRobot (moves the arm)**: Gripper and policy trials, or LeRobot teleop/recording via [plugins/lerobot_robot_scorbot/README.md](../../plugins/lerobot_robot_scorbot/README.md).
   ```powershell
   $L = "--robot-id er4u-lab --arm-label <arm sticker> --controller-label <box sticker> --driver intelitek --operator <initials> --start-pose-note <where it is>".Split(" ")
   & $vpy examples\bench_gripper.py --output logs\gripper.jsonl @L --moves open close --acknowledge-supervised-motion
   & $vpy examples\policy_loop.py   --output logs\policy.jsonl  @L --policy reach:base=2 --steps 20 --acknowledge-supervised-motion
   & $vpy examples\policy_loop.py   --output logs\grip.jsonl    @L --policy reach:base=2 --steps 20 --grip-at 10 --acknowledge-supervised-motion   # stop, jaw open, resume (#209)
   ```
   **Pass:** Each trial completes, stays inside travel bounds, and creates its log. For the last one, the
   `gripper_resume` row in `logs\grip.jsonl` has `within_drift: true`.
   **Stop if:** Unexpected motion, drift, or following error trips.

## After

Summarise the logs:
```powershell
& $vpy scripts\lab_summary.py logs\*.jsonl --sheet
```
Fill [LAB_RECORD_SHEET.md](LAB_RECORD_SHEET.md).

Details for every step: [LAB_CHECKLIST.md](LAB_CHECKLIST.md).
