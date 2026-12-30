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

`--steady` (also on `scripts\keys.py`) turns off Python's garbage collection and, on Windows, raises the program's priority for the session. Use it only if `scripts\replay_check.py` reports pauses after a `47`. Whether it helps is unmeasured.

Before Home, `scripts/arm.py` asks you to confirm the MOTORS and POWER LEDs are green and press Enter. `--stream` then has two more Enter prompts. On an error it prints what it probably means and what to do. Start Home with the arm as SCORBASE leaves it (shoulder switch off). A Home that starts with the shoulder on its switch stalled on 2026-12-09 and 2026-12-10 (fix pending, unverified).

For `--stream`, `--motor` selects base (default), shoulder or elbow. `--delta` sets the signed displacement in degrees (default +1). Both endpoints must fit the vendor encoder and `ROB_4u.INI` joint windows. `--speed PCT` sets 1–100% of the vendor `MaxSpeed` (default 25%) and the run log records the selection. `--travel-cap-deg` adds an optional operator-selected bound. A supervised +1° shoulder stream passed on the arm at the default speed. Larger deltas and speeds are unverified on the arm (PL140).

The red physical stop is the only emergency stop. Ctrl+C in LeRobot sends stop.

## Keyboard control

```powershell
.\.venv\Scripts\python.exe scripts\keys.py --transport device_file
```

Use an interactive Windows console. Press Enter at the Home prompt, then keep the console focused. Add `--simulate` for a run without USB. The Q/W/E jogs and Esc passed on the arm in the PL140 run. The new starting speed was checked in simulation.

| Key | Action |
|---|---|
| Hold `1` / `Q` | Jog base toward positive / negative counts |
| Hold `2` / `W` | Jog shoulder toward positive / negative counts |
| Hold `3` / `E` | Jog elbow toward positive / negative counts |
| `G` / `H` | Open / close the gripper |
| `+` / `-` | Set the next jog to 1, 2, 5, 10, 20, 30, 50, 75 or 100% (starts at 20%) |
| Space | Ramp down a velocity jog or request a gripper stop |
| Esc | Stop as with Space, then disconnect |
| Ctrl+C | Request a stop and disconnect |

The input loop checks the held key's Windows virtual-key code and console focus about every 25 ms. Release that key or leave the console to start ramp-down. Hold the same key continuously to keep jogging within the vendor limits. After focus loss, release and press the key again. The 0.6-second watchdog starts ramp-down if the input loop stalls.

Start the script from the console you intend to use. The focus check uses console focus records and the foreground window. In Windows Terminal, focus records distinguish tabs and panes that share a window. Movement keys pressed during a gripper move are discarded. Wrist pitch and roll are disabled by `jog_joint()`.

## If it goes wrong

When `scripts/arm.py` or a refused move in `scripts/keys.py` prints error guidance, the numbered steps follow three severities:

- **Refused**: nothing moved. Fix the input or state and try again.
- **Stopped**: an operator stop or `Ctrl+C` ended the run. Check that the arm and path are clear, then run again (each run homes first).
- **Fault**: motors are probably off. Use the physical stop if anything is still moving, check the `MOTORS` LED, put the arm back at the start pose per the lab procedure before a new session (connecting turns the motors on at the current pose), then home again.

| Symptom | Fix |
|---|---|
| Another program has the controller | Close SCORBASE, power-cycle the controller, retry |
| The controller is not found after Zadig was used | Zadig swapped the Intelitek `ERUSB` driver for WinUSB. Device Manager: uninstall the device with "remove the driver", replug; if needed, Update driver → Have Disk → `ERUSB.inf` from the Intelitek driver folder. Do not run Zadig again |

Never commit `USBC.dll`, the ini files, manuals or captures: the repo is public.
