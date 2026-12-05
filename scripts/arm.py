"""Start the arm: connect, motors on, one Enter to Home, ready.

    python scripts/arm.py              # real arm, Intelitek's driver
    python scripts/arm.py --simulate   # no arm, no USB

The red physical stop is the emergency stop. Ctrl+C stops the arm (software only).
"""

import argparse
from datetime import datetime, timezone
from pathlib import Path

from scorbot import Scorbot, SimulatedScorbot


def counts(robot):
    """Signed counts per joint, as the operator should read them (no 65535 for -1)."""
    state = robot.get_state()
    return state.signed_encoder_counts or state.encoder_counts


def main(argv=None, ask=input):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--simulate", action="store_true", help="simulated arm, no USB")
    parser.add_argument("--transport", choices=("auto", "device_file", "pyusb"), default="auto")
    parser.add_argument("--logs", default="logs", help="folder for the run log")
    args = parser.parse_args(argv)

    label = "SIMULATED" if args.simulate else "REAL"
    log = Path(args.logs) / f"arm-{label.lower()}-{datetime.now(timezone.utc):%Y%m%dT%H%M%S}.jsonl"
    log.parent.mkdir(parents=True, exist_ok=True)
    print(f"{label}: the red physical stop is the emergency stop. Ctrl+C stops the arm.")
    robot = (SimulatedScorbot(log_path=log) if args.simulate
             else Scorbot(log_path=log, transport=args.transport))
    try:
        with robot:
            print("Connected. Counts:", counts(robot))
            robot.enable()
            ask("Hand on the red stop. Press Enter to Home (Ctrl+C to quit): ")
            robot.vendor_home()
            print("Ready. Counts:", counts(robot))
    except (Exception, KeyboardInterrupt) as exc:
        robot.request_stop()
        print(f"{label} STOPPED: {type(exc).__name__}: {exc}")
        print(f"Log: {log}")
        return 1
    print(f"Log: {log}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
