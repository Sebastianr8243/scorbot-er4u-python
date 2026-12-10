# Run the arm

Drives the arm through Intelitek's own `USBC.dll` (the same calls SCORBASE makes). PowerShell, from the repo root, one line at a time (pasting several lines at once crashed PSReadLine on the lab PC).

## Setup (once per PC)

1. `git pull`
2. Find the folder with `USBC.dll`, `USBC.INI`, `ER4CONF.INI` and `Par\`. If it is only in the SCORBASE install, copy that whole `BIN` folder to `C:\scratch\bin` (never into the repo):
   ```powershell
   Get-ChildItem "C:\Program Files (x86)", "C:\Program Files" -Filter USBC.dll -Recurse -ErrorAction SilentlyContinue
   ```
3. The DLL is 32-bit, so it needs a 32-bit Python next to it. If `C:\scratch\bin\python.exe` is missing:
   ```powershell
   Invoke-WebRequest https://www.python.org/ftp/python/3.13.5/python-3.13.5-embed-win32.zip -OutFile $env:TEMP\py32.zip
   Expand-Archive $env:TEMP\py32.zip -DestinationPath C:\scratch\bin -Force
   ```
4. Variables (every terminal):
   ```powershell
   $bin = "C:\scratch\bin"
   $py = "$bin\python.exe"
   & $py -c "import struct; print(struct.calcsize('P') * 8)"
   ```
   The last line must print `32`.

Close SCORBASE first: only one program can talk to the controller. Teach pendant on Auto (or the bypass plug in).

## Commands

Logs go to `logs\<tool>-<time>.jsonl` by itself (`rehearsal\` when simulated). Add `--output <file>` to name one.

```powershell
# check the DLL loads (no arm)
& $py tools\usbc_home\usbc_home.py --dll-dir $bin --probe

# connect, motors on then off, no motion
& $py tools\usbc_home\usbc_home.py --dll-dir $bin --online --no-home

# jog one axis: 0 base, 1 shoulder, 2 elbow (numbers not yet confirmed on the arm)
# velocity 1 to 100 (percent of top speed, sign = direction), seconds up to 5
& $py tools\usbc_jog\usbc_jog.py --dll-dir $bin --online --axis 0 --velocity 5 --seconds 1

# vendor Home (closes the gripper and moves the wrist too); waits for Enter before the controller is initialised (that energises the motors and homes)
& $py tools\usbc_home\usbc_home.py --dll-dir $bin --online --pause-before-init

# small relative point move in x, y or z, up to 20 mm (needs a Home first)
& $py tools\usbc_move\usbc_move.py --dll-dir $bin --online --axis x --mm 5
```

`--simulate` runs the DLL's own simulation (no arm). It needs the axis ini files (`ER4Ax*.ini`, `ROB_4u.ini`) beside the DLL or it refuses (`init_refused`), and its Home always ends in error 561 (no switches), so use it to check the connection and relative moves; `tools/usbc_fake` rehearses a full session. Press `s` during a run to stop early. The red physical stop is the only emergency stop.

After a jog, the log's `position_delta` says which joint moved and by how many counts. Write the axis mapping down in `logs\NOTES.md`.

### Stack 2 (Python, no DLL)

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

## Python API (arm server)

The server keeps one DLL session open (it homes once) and takes commands from Python scripts. Two terminals.

Terminal 1, 32-bit, leave it running (`s` stops a move; `quit` from a script ends the session):
```powershell
& $py tools\usbc_server\usbc_server.py --dll-dir $bin --online
```

Terminal 2, the repo's normal 64-bit Python (the `.venv` that `uv sync` made). Start both terminals in the repo root: the server and the scripts both use `calibration\arm.json`, relative to where they started.
```powershell
$vpy = ".\.venv\Scripts\python.exe"
& $vpy -m scorbot.bridge where            # position: x y z mm, pitch, roll, encoder counts
& $vpy -m scorbot.bridge speed 20         # percent, start slow
& $vpy -m scorbot.bridge by 10 0 0        # relative move in mm (x y z), at most 50 per axis
& $vpy -m scorbot.bridge close            # gripper (open / close)
& $vpy -m scorbot.bridge teach above_a    # save this spot by name
& $vpy -m scorbot.bridge go above_a       # move back to it (needs the box, below)
& $vpy examples\arm_characterise.py       # measure frame, scale, repeatability, grid (mat under the arm)
& $vpy examples\pick_place.py --runs 10   # needs above_a, at_a, above_b, at_b taught
& $vpy examples\arm_latency.py --speed 20 # how many calls per second the arm gives (moves up and down along z; type go)
```

Ctrl+C in terminal 2 stops a move that is running (the server calls Stop when its client goes away).

In a script: `from scorbot.bridge import Arm`, then `with Arm() as arm: arm.move_by(dz=20)`. Absolute moves (`to`, `go`) are refused until `calibration\arm.json` has a box: `arm_characterise.py` writes it from the points it reached, and `teach` grows it to every taught spot. A script that ends leaves the server homed for the next one.

## Fallback B: the vendor DLL drives the arm

Use this if Stack 2's Home fails on the arm. The vendor DLL's own Home is the proven one.

1. On the lab PC, start the server with the same command shown above and leave it running:
   ```powershell
   & $py tools\usbc_server\usbc_server.py --dll-dir $bin --online
   ```
2. Run LeRobot with `--robot.backend=dll` added to the usual real-arm command from `plugins/lerobot_robot_scorbot/README.md`:
   ```powershell
   lerobot-teleoperate --robot.type=scorbot --robot.simulate=false --robot.real_arm_confirmed=true `
     --robot.log_dir=logs/lerobot-real --teleop.type=scorbot_joint_keys --fps=10 `
     --robot.backend=dll
   ```

What is different: each action is one point move, so the arm moves slower and coarser. The gripper is only fully open or fully closed. It runs on the Windows lab PC only, and the server must stay running.

Stopping: the physical red stop always wins. Ctrl+C in LeRobot sends stop.

Unverified on the arm.

## If it goes wrong

| Symptom | Fix |
|---|---|
| `... is not recognized` on a variable line | It was typed without `$` or pasted with other lines. Redo setup step 4, one line at a time |
| `[WinError 193]`, or the DLL will not load | 64-bit Python. Use the 32-bit one (setup step 3) |
| Error 903 | Control is off. Re-run; the tool turns it on |
| Error 911 | A move is still running. Wait, then re-run |
| Error 561 or a home timeout | Probably the wrist roll switch. Check the wrist, then retry |
| Another program has the controller | Close SCORBASE, power-cycle the controller, retry |
| The DLL cannot find the controller after Zadig was used | Zadig swapped the Intelitek `ERUSB` driver for WinUSB. Device Manager: uninstall the device with "remove the driver", replug; if needed, Update driver → Have Disk → `ERUSB.inf` from the Intelitek driver folder. Do not run Zadig again |
| `no arm server on 127.0.0.1:8765` | Start terminal 1 first and wait for its `serving` line |
| `move_to needs a Home` or `no box file` | Home in this session (`python -m scorbot.bridge home`), run `arm_characterise.py` |

Never commit `USBC.dll`, the ini files, manuals or captures: the repo is public.
