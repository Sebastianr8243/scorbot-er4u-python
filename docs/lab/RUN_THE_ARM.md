# Run the arm

Stack 2: our own USB protocol on Intelitek's driver, no DLL. PowerShell, from the repo root, one line at a time (pasting several lines at once crashed PSReadLine on the lab PC).

The vendor-DLL fallback (Stack 1) is its own repository: `git clone -b stack1 https://github.com/Sebastianr8243/scorbot-er4u-stack1` (its `docs/lab/RUN_THE_ARM.md`).

Close SCORBASE first: only one program can talk to the controller. Teach pendant on Auto (or the bypass plug in).

## Commands

```powershell
# probe (read-only)
.\.venv\Scripts\python.exe -m scorbot.transport.probe --transport device_file --online --reads 200 --log logs\probe-NAME.jsonl

# Home (real arm, Intelitek's driver)
.\.venv\Scripts\python.exe scripts\arm.py --transport device_file

# Simulated (no arm)
.\.venv\Scripts\python.exe scripts\arm.py --simulate

# After Home: 1-degree jog (+1 degree and back on base, shoulder, elbow) and streaming check
.\.venv\Scripts\python.exe scripts\arm.py --transport device_file --jog --stream --acknowledge-supervised-motion
```

Before Home, `scripts/arm.py` asks you to confirm the MOTORS and POWER LEDs are green and type `HOME`. `--stream` then asks for `HOME_OK` and `STREAM`. On an error it prints what it probably means and what to do. Start Home with the arm as SCORBASE leaves it (shoulder switch off); a Home that starts with the shoulder on its switch stalled on 2026-12-09 and 2026-12-10 (fix pending, unverified).

The red physical stop is the only emergency stop. Ctrl+C in LeRobot sends stop.

## If it goes wrong

| Symptom | Fix |
|---|---|
| Another program has the controller | Close SCORBASE, power-cycle the controller, retry |
| The controller is not found after Zadig was used | Zadig swapped the Intelitek `ERUSB` driver for WinUSB. Device Manager: uninstall the device with "remove the driver", replug; if needed, Update driver → Have Disk → `ERUSB.inf` from the Intelitek driver folder. Do not run Zadig again |

Never commit `USBC.dll`, the ini files, manuals or captures: the repo is public.
