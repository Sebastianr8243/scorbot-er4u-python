# Start here on the robot PC

This is the shortest path for a lab PC that may have only VS Code. Git, the old OpenScorbot GUI, and a camera are not needed for the first USB check. If this checkout already has a working `.venv`, skip to step 3.

## 1. Get the project and Python

1. Download the branch ZIP from the [repository](https://github.com/Sebastianr8243/scorbot-er4u-python) (**Code → Download ZIP**) or pull it with Git. Extract to a writable folder and open it in VS Code. (A GitHub ZIP omits the optional Zadig executable from a local bench kit.)
2. Open **Terminal → New Terminal** in VS Code (PowerShell) in the folder with `pyproject.toml` and `scripts/`.
3. Run `py -3 --version`. If Python is missing or older than 3.12, install [Python 3.13 from Python.org](https://www.python.org/downloads/release/python-31315/) for your PC's architecture, then reopen the terminal and recheck. (Python 3.13.5 passed setup on the dev PC.)

## 2. Install the Python dependencies

Neither option accesses USB, changes drivers, or moves the arm. Run once per checkout.

### Option A (recommended): `uv` (exact locked versions)

Install `uv` once (per user, no admin):

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
```

Reopen the terminal, then in the project folder run:

```powershell
uv sync --locked --extra windows --extra test --extra planning
.\.venv\Scripts\python.exe -m unittest discover -s tests
```

`uv sync` installs Python 3.13 (`.python-version`, the first Windows release with a fine-grained monotonic clock) and the locked packages from `uv.lock`; `--locked` refuses to run if `uv.lock` and `pyproject.toml` disagree, instead of picking new versions. `--extra planning` adds Ruckig for `scripts\arm.py --stream` and the LeRobot plugin; Home and `--jog` work without it. Later docs call `.\.venv\Scripts\python.exe ...`. The WinUSB driver step still needs admin once ([docs/lab/WINDOWS_BENCH_RUN.md](docs/lab/WINDOWS_BENCH_RUN.md)).

### Option B: the setup script (pip)

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\setup_windows.ps1
```

This creates or reuses `.venv`, installs the packages (internet needed), and runs the offline tests. If Python is missing, it prints the download page and stops. If setup or tests fail, save the output and do not start a live controller session.

## 3. Check that Windows and Python see the controller

Plug in the **original ER-4U controller** via USB, power it on, close Intelitek software and the old GUI, and keep the red emergency stop within reach. Run the read-only check (never opens the controller or sends commands):

```powershell
.\.venv\Scripts\scorbot.exe doctor
```

(Or `scorbot doctor` if `.venv` is active.) `[ok]` = pass, `[!!]` = warning with fix, `[XX]` = problem to fix before continuing, `[--]` = skipped.

If Python setup failed, run the PowerShell fallback:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\windows_usb_check.ps1
```

This lists Windows devices matching `VID_09F1&PID_0007` and runs the read-only preflight (target: `PASS USB 09F1:0007`).

- **No device listed:** check power, cable, USB port, and **Hardware Ids** in Device Manager.
- **Device listed, preflight fails:** see [the bench USB driver section](docs/lab/WINDOWS_BENCH_RUN.md#2-usb-driver-and-read-only-preflight). Only use [official Zadig](https://zadig.akeo.ie/) for that exact device, and only after recording the current driver; swapping drivers can block Intelitek software.

Once preflight passes, start the arm with `python scripts\arm.py --transport device_file` (rehearse first with `python scripts\arm.py --simulate`). It checks MOTORS and POWER LEDs and waits for `HOME` to run vendor Home. Add `--jog` (+1 degree and back on base, shoulder, elbow) or `--stream --acknowledge-supervised-motion`. Full guide: [docs/lab/RUN_THE_ARM.md](docs/lab/RUN_THE_ARM.md). LeRobot (`lerobot-record` / `lerobot-teleoperate`): [plugins/lerobot_robot_scorbot/README.md](plugins/lerobot_robot_scorbot/README.md). Keep raw logs for review; [physical calibration](docs/lab/PHYSICAL_CALIBRATION.md) comes later.
