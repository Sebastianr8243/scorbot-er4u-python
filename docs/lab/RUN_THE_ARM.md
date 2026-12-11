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

Before Home, `scripts/arm.py` asks you to confirm the MOTORS and POWER LEDs are green and press Enter. `--stream` then has two more Enter prompts. On an error it prints what it probably means and what to do. Start Home with the arm as SCORBASE leaves it (shoulder switch off). A Home that starts with the shoulder on its switch stalled on 2026-12-09 and 2026-12-10 (fix pending, unverified).

The red physical stop is the only emergency stop. Ctrl+C in LeRobot sends stop.

## Keyboard control

```powershell
.\.venv\Scripts\python.exe scripts\keys.py --transport device_file
```

Use an interactive Windows console. Press Enter at the Home prompt, then keep the console focused. Add `--simulate` for a run without USB. Keyboard control is **unverified on the arm**.

| Key | Action |
|---|---|
| Hold `1` / `Q` | Jog base toward positive / negative counts |
| Hold `2` / `W` | Jog shoulder toward positive / negative counts |
| Hold `3` / `E` | Jog elbow toward positive / negative counts |
| `G` / `H` | Open / close the gripper |
| `+` / `-` | Set the next jog to 1, 2, 5, 10, 20, 30, 50, 75 or 100% (starts at 10%) |
| Space | Stop the current velocity jog |
| Esc | Stop the current velocity jog and disconnect |

Release the jog key to ramp down. Only one joint jog runs at a time. Key repeats renew it, so loss of repeats for 0.6 seconds starts the ramp down even if the release goes to another window. If a release was missed, tap and release that key before starting another jog with it. Wrist pitch and roll are disabled by `jog_joint()`.

## If it goes wrong

| Symptom | Fix |
|---|---|
| Another program has the controller | Close SCORBASE, power-cycle the controller, retry |
| The controller is not found after Zadig was used | Zadig swapped the Intelitek `ERUSB` driver for WinUSB. Device Manager: uninstall the device with "remove the driver", replug; if needed, Update driver → Have Disk → `ERUSB.inf` from the Intelitek driver folder. Do not run Zadig again |

Never commit `USBC.dll`, the ini files, manuals or captures: the repo is public.
