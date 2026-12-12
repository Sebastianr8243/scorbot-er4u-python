# ScorBot ER-4U Python control

Control the Intelitek ScorBot ER-4U (original Controller-USB) from Python with its own USB protocol on Intelitek's driver (`scorbot.Scorbot`), no vendor DLL, plus a LeRobot plugin.

**The red physical stop is the only emergency stop.** Nothing in this repo replaces it.

## Quick start

Follow [START_HERE_WINDOWS.md](START_HERE_WINDOWS.md) for Windows setup with `.venv`. Run these commands from PowerShell in the repo root:

```powershell
.\.venv\Scripts\python.exe scripts\arm.py --simulate   # no arm
.\.venv\Scripts\python.exe -m pytest -n 2 tests        # offline tests, never opens USB
```

The `--simulate` run needs no controller and no USB. You can run it right after setup, before any hardware step.

Real arm (lab PC only):

```powershell
.\.venv\Scripts\python.exe scripts\arm.py --transport device_file
```

The real-arm command uses Intelitek's own Windows USB driver (`--transport device_file`), the one the vendor software installs, so no driver swap with Zadig is needed for it. A WinUSB path (`pyusb`) also exists; see [START_HERE_WINDOWS.md](START_HERE_WINDOWS.md) before changing any driver.

Add `--jog` for 1-degree jogs, or `--stream --acknowledge-supervised-motion` for streamed moves. Prompts in `scripts/arm.py` take Enter to confirm (`n` cancels); the old words like `HOME` still work. Commands and errors: [docs/lab/RUN_THE_ARM.md](docs/lab/RUN_THE_ARM.md). LeRobot plugin: [plugins/lerobot_robot_scorbot/README.md](plugins/lerobot_robot_scorbot/README.md).

## Branches

`main` is the Python driver (formerly `stack2`). The vendor-DLL path (Stack 1) is archived on branch `stack1-archive`, and also kept in its own repository: `git clone -b stack1 https://github.com/Sebastianr8243/scorbot-er4u-stack1`. Newcomers want `main`.

## What works on the real arm

Full status: [docs/STATUS.md](docs/STATUS.md) and [docs/STACK2_SDK.md](docs/STACK2_SDK.md). Dated logs are on branches `lab-2026-12-10` / `lab-2026-12-09`.

| Feature | Real-arm status |
|---|---|
| Vendor Home | First passed 2026-12-10 (`logs/arm-real-20261210T030026.jsonl`); on 2026-12-11 passed about 2 of 3 runs (the failures were the controller re-running about 45 old messages after a USB hiccup near a zero, which it reports as error 201; Home now stops cleanly with error 576 instead (#324), and the host stall that set it off is removed (#306), both unverified on the arm) |
| 1-degree jog (base, shoulder, elbow) | Passed (6 of 6 legs) |
| Streamed base move (+142 counts and back) | Passed twice (`logs/arm-real-20261211T025232.jsonl`, `logs/arm-real-20261211T025719.jsonl`) |
| Keyboard hold-to-jog (`scripts/keys.py`) | Unverified on the arm |
| Wrist jog, Cartesian/IK moves | Not yet |
| LeRobot plugin | Simulation only |

## Compared with SCORBASE and the MATLAB ScorBot Toolbox

| Tool | What it offers |
|---|---|
| SCORBASE | Vendor Windows software, joint and Cartesian moves, teach pendant, own program language, uses the vendor DLL |
| [ScorBot Toolbox for MATLAB](https://github.com/kutzer/ScorbotToolbox) (USNA) | Free, wraps the vendor `USBC.dll` (needs SCORBASE installed), joint and XYZPR moves, simulator, years of classroom use |
| This repo | Own USB protocol on Intelitek's driver (no vendor DLL), Python, LeRobot plugin, JSONL logs; fewer motion modes, early on the arm |

## Terms

- Home: the controller's own homing routine that finds each joint's reference switch; the arm must be homed before jogs.
- Jog: a small relative joint move.
- Stream: the host sends a new setpoint every few milliseconds.
- Counts: encoder counts, the controller's raw joint position units.
- Cartesian or IK moves: moving the gripper to an X, Y, Z point instead of per-joint moves.
- LeRobot: an open-source Python robot learning library; the plugin lets its tools drive this arm, in simulation so far.
- JSONL logs: one JSON object per line; `scripts/arm.py` writes one per session.

## Layout

| Path | What it is |
|---|---|
| `scorbot/`, `openScorbot/` | Python SDK (`scorbot.Scorbot`) and original GPL OpenScorbot code |
| `scripts/arm.py` | Start the arm (`--transport device_file` or `--simulate`), `--jog`, `--stream`; [runbook](docs/lab/BRING_UP_RUNBOOK.md) |
| `scripts/keys.py` | Home, then hold keys to jog base, shoulder and elbow (vendor limits only); [keyboard control](docs/lab/RUN_THE_ARM.md#keyboard-control) |
| `scripts/stream_soak.py`, `scripts/read_timeout_check.py` | Desk-only stream soak ([requirements](docs/requirements/stream-soak.md)) and read-only lab check ([checklist](docs/lab/LAB_CHECKLIST.md)) |
| `plugins/lerobot_robot_scorbot/` | LeRobot plugin ([plugin docs](plugins/lerobot_robot_scorbot/README.md)) |
| `docs/` | Index in [docs/README.md](docs/README.md) |
| `tests/`, `tests_extra/` | Offline tests, never open USB |

## Rules

- Never commit Intelitek files (`USBC.dll`, ini files, manuals, captures). The repo is public.
- Tests and CI never open USB or move the arm.
- Contributor rules: [CONTRIBUTING.md](CONTRIBUTING.md).

## Original project

OpenScorbot by José Luis Pérez Pérez and Yolanda M. Gimeno Rodríguez at the University of La Laguna ([original repo](https://github.com/tidus747/openScorbot)), GPL-3.0 license.
