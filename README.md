# ScorBot ER-4U Python control

Control the Intelitek ScorBot ER-4U arm (original Controller-USB) from Python using our own USB protocol on Intelitek's driver ("Stack 2", `scorbot.Scorbot`), with a LeRobot plugin on top.

**The red physical stop is the only emergency stop.** Nothing in this repo replaces it.

## Quick start

No hardware (install, simulate, and run offline tests):

```powershell
python -m pip install -e ".[dev]"
python scripts/arm.py --simulate      # no arm; type HOME when asked
python -m pytest -n 2 tests           # about 1 minute, never opens USB or moves the arm
```

Real arm (lab PC only):

```powershell
python scripts/arm.py --transport device_file   # LED check, then vendor Home
```

Commands and errors: **[docs/lab/RUN_THE_ARM.md](docs/lab/RUN_THE_ARM.md)**. LeRobot plugin: [plugins/lerobot_robot_scorbot/README.md](plugins/lerobot_robot_scorbot/README.md). The vendor-DLL fallback (Stack 1) lives in its own repository: `git clone -b stack1 https://github.com/Sebastianr8243/scorbot-er4u-stack1`.

## Status

Full table and evidence levels: [docs/STATUS.md](docs/STATUS.md). Hardware claims are "unverified" until a bench log backs them.

- **Stack 2 (`scorbot.Scorbot`)**: Experimental ([docs/STACK2_SDK.md](docs/STACK2_SDK.md)). Vendor Home ran on the real arm once on 2026-12-10 (`logs/arm-real-20261210T030026.jsonl`, branch `lab-2026-12-09`). Jogs and streaming have not run on the arm.

## Layout

| Path | What it is |
|---|---|
| `scorbot/cli.py` | Stack 2 launcher: `scorbot doctor`, `scorbot <group> <task>` |
| `scorbot/`, `openScorbot/` | Stack 2 SDK and original GPL OpenScorbot code (experimental, reference) |
| `tools/usbc_fake/` | Fake controller on a named pipe for vendor-DLL testing (no arm) |
| `examples/` | Offline previews and LeRobot simulation check |
| `scripts/arm.py` | Start the arm (`--transport device_file` or `--simulate`), plus `--jog` and `--stream`; [runbook](docs/lab/BRING_UP_RUNBOOK.md) |
| `scripts/keys.py` | Home, then hold keys to jog base, shoulder and elbow (vendor limits only); [keyboard control](docs/lab/RUN_THE_ARM.md#keyboard-control) |
| `scripts/stream_soak.py` | Desk-only streaming fault soak with packet JSONL and strict PASS/FAIL, E2, unverified on the arm; [requirements](docs/requirements/stream-soak.md) |
| `scripts/read_timeout_check.py` | Lab step T: timed read on Intelitek's driver with nothing written; never moves the arm ([checklist](docs/lab/LAB_CHECKLIST.md)) |
| `scripts/follow_report.py` | Offline lag report per speed from a stream controller log |
| `scripts/dataset_audit.py` | Offline `lerobot-record` dataset audit (time squeeze, action vs next state, clamps, stalls) |
| `scripts/setup_lerobot.py` | Separate LeRobot 0.7.0 setup: `python scripts/setup_lerobot.py --dry-run` previews commands (Python 3.12) |
| `docs/` | Index in [docs/README.md](docs/README.md); protocol and manual notes |
| `tests/`, `tests_extra/` | `unittest` suites, no hardware |

## Rules

- Never commit Intelitek files (`USBC.dll`, ini files, manuals, captures). The repo is public.
- Tests and CI never open USB or move the arm.
- Contributor rules: [CONTRIBUTING.md](CONTRIBUTING.md).

## Original project

OpenScorbot by José Luis Pérez Pérez and Yolanda M. Gimeno Rodríguez at the University of La Laguna ([original repo](https://github.com/tidus747/openScorbot)), GPL-3.0 license.
