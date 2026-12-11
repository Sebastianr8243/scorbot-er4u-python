# Lab PC setup (before lab day)

Takes ~15 minutes. Nothing here opens the controller or moves the arm (do not add `--online`). Run PowerShell commands one line at a time.

Check two things first:
- **Internet:** `uv` needs internet once to install the packages (if offline, run steps 1 and 2 on an online PC or transfer the packages).
- **SCORBASE `BIN` folder:** step 3 locates it; do not guess the path.

## 1. Get the code

Download branch `stack2` from the [repository](https://github.com/Sebastianr8243/scorbot-er4u-python) (**Code → Download ZIP**), extract to a writable folder, open in VS Code, and open a PowerShell terminal (**Terminal → New Terminal**):

```powershell
py -3 --version
```

**Pass:** the terminal is in the folder with `pyproject.toml` and `scripts\`. **Stop if:** you cannot find that folder. A missing or old Python is fine; `uv` installs Python 3.13 in step 2. Details: [START_HERE_WINDOWS.md step 1](../../START_HERE_WINDOWS.md#1-get-the-project-and-python).

## 2. Install

Install `uv` once (no admin), reopen the terminal, then sync:

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
uv sync --locked --extra windows --extra test --extra planning
```

**Pass:** `uv sync` succeeds and `.venv` exists. **Stop if:** it fails (usually no internet or a `--locked` mismatch); save the output. Details: [START_HERE_WINDOWS.md step 2](../../START_HERE_WINDOWS.md#2-install-the-python-dependencies).

## 3. Vendor folder and 32-bit Python

Locate `USBC.dll`, `USBC.INI`, `ER4CONF.INI`, and `Par\`:

```powershell
Get-ChildItem "C:\Program Files (x86)", "C:\Program Files" -Filter USBC.dll -Recurse -ErrorAction SilentlyContinue
```

If found only under SCORBASE, copy the `BIN` folder to `C:\scratch\bin` (never into the repo). If `C:\scratch\bin\python.exe` is missing, add 32-bit Python:

```powershell
Invoke-WebRequest https://www.python.org/ftp/python/3.13.5/python-3.13.5-embed-win32.zip -OutFile $env:TEMP\py32.zip
Expand-Archive $env:TEMP\py32.zip -DestinationPath C:\scratch\bin -Force
```

Verify bitness:

```powershell
$bin = "C:\scratch\bin"
$py = "$bin\python.exe"
& $py -c "import struct; print(struct.calcsize('P') * 8)"
```

**Pass:** it prints `32`. **Stop if:** no `USBC.dll` is found or it prints `64`. This is used for Stack 1 (`git clone -b stack1 https://github.com/Sebastianr8243/scorbot-er4u-stack1`, its `docs/lab/RUN_THE_ARM.md`, "Setup (once per PC)", steps 2 and 3).

## 4. Plug in and run doctor

Plug in the ER-4U controller via USB, power it on, close SCORBASE, Intelitek tools, and the old GUI, and keep the red stop in reach:

```powershell
.\.venv\Scripts\scorbot.exe doctor
```

Doctor only reads setup and lists USB; it never opens the controller. **Pass:** Python and package lines are green `[ok]`. On Intelitek's ERUSB driver (lab default), a red USB/libusb line is expected; do not run Zadig. **Stop if:** Python or package lines are red, or `VID_09F1&PID_0007` is missing in Device Manager (check power, cable, port). Details: [START_HERE_WINDOWS.md step 3](../../START_HERE_WINDOWS.md#3-check-that-windows-and-python-see-the-controller) and [WINDOWS_BENCH_RUN.md section 2](WINDOWS_BENCH_RUN.md#2-usb-driver-and-read-only-preflight).

## Done

On lab day, follow [MONDAY.md](MONDAY.md) from "Before you start".
