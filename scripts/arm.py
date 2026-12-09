"""Start the arm: connect, motors on, one Enter to Home, ready.

    python scripts/arm.py              # real arm, Intelitek's driver
    python scripts/arm.py --simulate   # no arm, no USB
    python scripts/arm.py --jog        # after Home: base, shoulder, elbow +1 degree and back, one Enter each

The red physical stop is the emergency stop. Ctrl+C stops the arm (software only).
"""

import argparse
import math
from datetime import datetime, timezone
from pathlib import Path

from scorbot import Scorbot, SimulatedScorbot, vendor_model, vendor_move

JOG_JOINTS = ("base", "shoulder", "elbow")
JOG_SPEED = 1     # percent; bring_up.py's 1 degree step uses the same


def counts(robot):
    """Signed counts per joint, as the operator should read them (no 65535 for -1)."""
    state = robot.get_state()
    return state.signed_encoder_counts or state.encoder_counts


def jog(robot, joint, ask):
    """Move one joint +1 degree and back to where it started (the vendor planner, speed 1)."""
    ask(f"Press Enter to move {joint} +1 degree and back (Ctrl+C to stop): ")
    start = tuple(robot._vendor_joint_target or vendor_move.home_joints())
    out = list(start)
    out[vendor_model.JOINTS.index(joint)] += math.radians(1)
    robot.move_joint_vendor(tuple(out), speed_percent=JOG_SPEED)
    print(f"{joint} +1 degree. Counts:", counts(robot))
    robot.move_joint_vendor(start, speed_percent=JOG_SPEED)
    print(f"{joint} back. Counts:", counts(robot))


def main(argv=None, ask=input):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--simulate", action="store_true", help="simulated arm, no USB")
    parser.add_argument("--transport", choices=("auto", "device_file", "pyusb"), default="auto")
    parser.add_argument("--jog", action="store_true", help="after Home, 1 degree out and back on base, shoulder, elbow")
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
            print("Controller version (72 reply, unknown if None):", getattr(robot, "controller_version", None))
            robot.enable()
            ask("Hand on the red stop. Press Enter to Home (Ctrl+C to quit): ")
            robot.vendor_home()
            print("Ready. Counts:", counts(robot))
            if args.jog:
                for joint in JOG_JOINTS:
                    jog(robot, joint, ask)
    except (Exception, KeyboardInterrupt) as exc:
        robot.request_stop()
        print(f"{label} STOPPED: {type(exc).__name__}: {exc}")
        print(f"Log: {log}")
        return 1
    print(f"Log: {log}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
