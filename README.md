# ScorBot ER-4U Python control

Python control for the Intelitek ScorBot ER-4U arm (original Controller-USB), through our own USB protocol on Intelitek's driver ("Stack 2", `scorbot.Scorbot`), with a LeRobot plugin on top:

```powershell
python scripts/arm.py --simulate                      # no arm; type HOME when asked
python scripts/arm.py --transport device_file         # real arm: LED check, then vendor Home
```

**The red physical stop is the only emergency stop.** Nothing in this repo replaces it.

The vendor-DLL fallback (Stack 1) is its own repository: `git clone -b stack1 https://github.com/Sebastianr8243/scorbot-er4u-stack1`.

## Try it with no hardware

```powershell
python -m pip install -e ".[dev]"
python scripts/arm.py --simulate      # simulated arm, type HOME when asked
python -m pytest -n 2 tests          # about 1 minute, never opens USB or moves the arm
```

## Run the real arm

Lab PC only. One page covers the commands and errors: **[docs/lab/RUN_THE_ARM.md](docs/lab/RUN_THE_ARM.md)**. LeRobot: [plugins/lerobot_robot_scorbot/README.md](plugins/lerobot_robot_scorbot/README.md).

## What works, and how sure we are

Full table with evidence levels: [docs/STATUS.md](docs/STATUS.md).

| | Status |
|---|---|
| Our own USB protocol (`scorbot.Scorbot`, "Stack 2") | Experimental. Its vendor Home ran on the real arm once, 2026-12-10 (`logs/arm-real-20261210T030026.jsonl` on branch `lab-2026-12-09`); jogs and streaming not yet run on the arm. See [docs/STACK2_SDK.md](docs/STACK2_SDK.md) |

Hardware claims are "unverified" until a bench log backs them.

## Layout

| Path | What it is |
|---|---|
| `scorbot/cli.py` | Stack 2 launcher: `scorbot doctor`, `scorbot <group> <task>` |
| `tools/usbc_fake/` | The fake controller on a named pipe the vendor DLL was run against (no arm) |
| `examples/` | Offline previews and the LeRobot simulation check |
| `scorbot/` (rest), `openScorbot/` | Stack 2 and the original GPL OpenScorbot code (experimental, reference) |
| `scripts/arm.py` | Start the arm: `--transport device_file` (real arm, Intelitek's driver) or `--simulate` (no arm); `--jog` and `--stream` after Home; [runbook](docs/lab/BRING_UP_RUNBOOK.md) |
| `scripts/stream_soak.py` | Repeatable desk-only streaming fault soak with packet JSONL and strict PASS/FAIL, E2, unverified on the arm; [requirements](docs/requirements/stream-soak.md) |
| `scripts/read_timeout_check.py` | Lab step T: one read on Intelitek's driver with nothing written, timed; never moves the arm ([checklist](docs/lab/LAB_CHECKLIST.md)) |
| `scripts/follow_report.py` | After a stream on the arm: how far it lagged its target at each speed, from the controller log; reads files only |
| `scripts/dataset_audit.py` | After `lerobot-record`: is the dataset fit for training (time squeeze, action vs next state, clamps, stalls); reads files only |
| `scripts/setup_lerobot.py` | Set up a separate LeRobot 0.7.0 environment: `python scripts/setup_lerobot.py --dry-run` previews the commands; run with Python 3.12 |
| `docs/` | Index in [docs/README.md](docs/README.md); protocol and manual notes |
| `tests/`, `tests_extra/` | `unittest` suites, no hardware |

## Rules

- Never commit Intelitek files: `USBC.dll`, its ini files, manuals, captures. The repo is public.
- Tests and CI never open USB or move the arm.
- Contributor rules: [CONTRIBUTING.md](CONTRIBUTING.md).

## Original project

OpenScorbot was developed by José Luis Pérez Pérez and Yolanda M. Gimeno Rodríguez at the University of La Laguna ([original repo](https://github.com/tidus747/openScorbot)). This repository retains the GPL-3.0 license.
