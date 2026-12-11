"""Start the arm: connect, motors on, confirm the LEDs, then Home.

    python scripts/arm.py              # real arm, Intelitek's driver
    python scripts/arm.py --simulate   # no arm, no USB
    python scripts/arm.py --jog        # after Home: base, shoulder, elbow +1 degree and back, one Enter each
    python scripts/arm.py --stream --acknowledge-supervised-motion   # after Home: one bounded stream out and back
    python scripts/arm.py --report LOG.jsonl   # health check of a saved Home run log, no USB

Home waits for a typed HOME after you confirm the MOTORS and POWER LEDs are green.

The red physical stop is the emergency stop. Ctrl+C stops the arm (software only).
"""

import argparse
import json
import math
import time
from datetime import datetime, timezone
from importlib.util import find_spec
from pathlib import Path

from scorbot import Scorbot, ScorbotError, SimulatedScorbot, limits, vendor_model, vendor_move
from scorbot.calibration import signed_count_delta
from scorbot.faults import format_guidance, guidance_for
from scorbot.review import format_home_run_report, home_run_report
from scorbot.streaming import DEFAULT_SPEED_FRACTION, MOTORS

JOG_JOINTS = ("base", "shoulder", "elbow")
JOG_SPEED = 1     # percent
ARRIVED_COUNTS = 5
EXIT_DECLINED = 3


class OperatorDeclined(Exception):
    pass


def counts(robot):
    """Signed counts per joint, as the operator should read them (no 65535 for -1)."""
    state = robot.get_state()
    return state.signed_encoder_counts or state.encoder_counts


def jog_leg(robot, joint, leg, start, target):
    """One vendor move, recorded with its speed and time (GV03) and checked motor by motor (GV04)."""
    total_ms = max(1, vendor_move.duration_ms(start, target, speed_percent=JOG_SPEED))
    label = "+1 degree" if leg == "out" else "back"
    print(f"{joint} {label}: speed {JOG_SPEED}, {total_ms} ms")
    before = counts(robot)
    try:
        robot.move_joint_vendor(target, speed_percent=JOG_SPEED)
    except (Exception, KeyboardInterrupt) as exc:   # GV05: the step fails on its own row; the caller stops the run
        robot._record("jog_step", joint=joint, leg=leg, speed_percent=JOG_SPEED, total_ms=total_ms, ok=False,
                      error=f"{type(exc).__name__}: {exc}")
        raise
    after = counts(robot)
    vendor = [vendor_model.joints_to_counts(dict(zip(vendor_model.JOINTS, joints))) for joints in (start, target)]
    expected = {motor: vendor[1].get(motor, 0) - vendor[0].get(motor, 0) for motor in after}
    measured = {motor: after[motor] - before[motor] for motor in after}   # signed counts
    off = {motor: measured[motor] - expected[motor] for motor in after
           if abs(measured[motor] - expected[motor]) > limits.DRIFT_COUNTS}
    robot._record("jog_step", joint=joint, leg=leg, speed_percent=JOG_SPEED, total_ms=total_ms,
                  expected=expected, measured=measured, ok=not off)
    print(f"{joint} {label}. Counts:", after)
    if off:
        raise ScorbotError(f"{joint} {leg}: counts missed the vendor target by more than "
                           f"{limits.DRIFT_COUNTS} on {off} (measured {measured}, expected {expected})")


def jog(robot, joint, ask):
    """Move one joint +1 degree and back to where it started (the vendor planner, speed 1)."""
    ask(f"Press Enter to move {joint} +1 degree and back (Ctrl+C to stop): ")
    start = tuple(robot._vendor_joint_target or vendor_move.home_joints())
    out = list(start)
    out[vendor_model.JOINTS.index(joint)] += math.radians(1)
    jog_leg(robot, joint, "out", start, tuple(out))
    jog_leg(robot, joint, "back", tuple(out), start)


def record_end(robot, outcome, exc=None):
    """Put why the session ended in the log, so a log alone says which check stopped it. Never raises."""
    try:
        robot._record("session_end", outcome=outcome, error=None if exc is None else f"{type(exc).__name__}: {exc}")
    except Exception:
        pass   # the console line below still says it


def answer_for(ask, prompt):
    try:
        return ask(prompt).strip()
    except EOFError:
        return None    # no keyboard (closed or piped input) is never a yes


def confirm(robot, event, ask, prompt, word):
    """Enter (or ``word``, any case) goes on; anything else, or no keyboard, cancels. Logs the answer."""
    answer = answer_for(ask, f"{prompt} Press Enter to go, or type n then Enter to cancel: ")
    confirmed = answer is not None and answer.upper() in ("", word)
    robot._record(event, answer=answer, confirmed=confirmed)
    return answer, confirmed


def follow(stream, motor, target, hold_s):
    """Refresh the target at 10 Hz, allowing up to four seconds to arrive."""
    deadline = time.monotonic() + 4.0
    arrived_at = None
    while True:
        stream.set_target({motor: target})
        now = time.monotonic()
        steps = stream.steps
        if arrived_at is None and steps and abs(steps[-1]["measured"][motor] - target) <= ARRIVED_COUNTS:
            arrived_at = now
        if arrived_at is None:
            if now >= deadline:
                return False
        elif now - arrived_at >= hold_s:
            return True
        time.sleep(0.1)


def stream_check(robot, home, args, target, ask):
    answer, ok = confirm(robot, "stream_home_check", ask, "Did Home look correct, with the travel path clear?",
                         "HOME_OK")
    if not ok:
        raise OperatorDeclined(f"declined after Home (typed {answer!r})")
    motor = args.motor
    print(f"Stream {motor} to {target:+d} counts ({args.delta:+g} degree jog), hold, then return.")
    print("Clear the travel path and keep the physical emergency stop within reach.")
    answer, ok = confirm(robot, "stream_confirm", ask, "Start the supervised stream?", "STREAM")
    if not ok:
        raise OperatorDeclined(f"declined before streaming (typed {answer!r})")

    def from_home(state):
        return {m: signed_count_delta(state.encoder_counts[m], home.encoder_counts[m]) for m in MOTORS}

    initial = from_home(robot.get_state())
    robot._record("stream_pre_check", counts_from_home=initial, tolerance_counts=limits.DRIFT_COUNTS)
    # The stream's own bound (start_stream refuses past it too, and logs it). The old 5 counts is the likely,
    # unconfirmed, end of two 2026-12-11 runs that waited 10-36 s at the prompts with nothing logged.
    if any(abs(value) > limits.DRIFT_COUNTS for value in initial.values()):
        raise ScorbotError(f"Arm moved from Home before the stream: {initial}")
    with robot.start_stream(travel_cap_deg=args.travel_cap_deg, lead_limit_deg=2.0,
                            speed_fraction=DEFAULT_SPEED_FRACTION) as stream:
        reached = follow(stream, motor, target, args.hold_s)
        returned = follow(stream, motor, 0, args.hold_s)
    final = from_home(stream.final_state)
    measured = [step["measured"] for step in stream.steps] + [final]
    low, high = sorted((0, target))
    overshoot = max(max(low - row[motor], row[motor] - high, 0) for row in measured)
    other_motion = max(abs(row[m]) for row in measured for m in MOTORS if m != motor)
    if not reached or not returned or abs(final[motor]) > ARRIVED_COUNTS or overshoot > 20 or other_motion > 10:
        raise ScorbotError(f"Trial result: FAILED. Reached target: {reached}. Returned: {returned}. "
                           f"Final counts: {final}. Overshoot: {overshoot}. Other motor travel: {other_motion}. "
                           "Review the log before retrying.")
    robot._record("stream_trial", passed=True, final_counts_from_home=final, overshoot=overshoot,
                  other_motor_travel=other_motion)
    print(f"Trial result: PASSED. Final counts from Home: {final}.")


def add_session_arguments(parser):
    parser.add_argument("--simulate", action="store_true", help="simulated arm, no USB")
    parser.add_argument("--transport", choices=("auto", "device_file", "pyusb"), default="auto")
    parser.add_argument("--logs", default="logs", help="folder for the run log")


def main(argv=None, ask=input):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    add_session_arguments(parser)
    parser.add_argument("--jog", action="store_true", help="after Home, 1 degree out and back on base, shoulder, elbow")
    parser.add_argument("--stream", action="store_true", help="after Home, stream one motor out and back")
    parser.add_argument("--motor", choices=MOTORS, default="base", help="stream motor (default: base)")
    parser.add_argument("--delta", type=float, default=1.0, help="stream displacement in degrees (default: +1)")
    parser.add_argument("--hold-s", type=float, default=1.0, help="seconds to hold at the target and Home (0.2 to 5)")
    parser.add_argument("--travel-cap-deg", type=float, help="optional extra stream travel bound")
    parser.add_argument("--acknowledge-supervised-motion", action="store_true",
                        help="required for real streaming with an operator and physical stop present")
    parser.add_argument("--report", metavar="LOG", help="print a health check of a saved run log and exit")
    args = parser.parse_args(argv)

    if args.report:
        rows = [json.loads(line) for line in Path(args.report).read_text(encoding="utf-8").splitlines()
                if line.strip()]
        report = home_run_report(rows)
        print(format_home_run_report(report))
        return 0 if report["verdict"] == "PASS" else 1

    if args.stream:
        if not args.simulate and not args.acknowledge_supervised_motion:
            parser.error("Real streaming requires --acknowledge-supervised-motion")
        if not 0 < abs(args.delta) <= 1:
            parser.error("--delta must be nonzero and at most one degree")
        if not 0.2 <= args.hold_s <= 5:
            parser.error("--hold-s must be 0.2 through 5")
        if args.travel_cap_deg is not None and not 0 < args.travel_cap_deg < math.inf:
            parser.error("--travel-cap-deg must be a positive finite number")
        if find_spec("ruckig") is None:
            parser.error("Streaming needs the planning extra. Install with pip install -e .[planning]")
        try:
            target = Scorbot().preview_jog(args.motor, args.delta)["motor_count_deltas"][args.motor]
        except ValueError as exc:
            parser.error(f"--delta cannot be planned: {exc}")
        if abs(target) <= 2 * ARRIVED_COUNTS:
            parser.error("--delta must plan more than 10 counts")

    def after_home(robot, home):
        if args.jog:
            for joint in JOG_JOINTS:
                jog(robot, joint, ask)
        if args.stream:
            stream_check(robot, home, args, target, ask)

    return run_session(args, ask, after_home)


def run_session(args, ask, after_home):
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
            _, ok = confirm(robot, "home_led_check", ask, "MOTORS and POWER green, jaws empty, wrist and gripper "
                            "path clear, hand on the red stop? Home next.", "HOME")
            if not ok:
                raise OperatorDeclined("MOTORS and POWER LED check or Home declined")
            robot.vendor_home()
            home = robot.get_state()
            print("Ready. Counts:", home.signed_encoder_counts or home.encoder_counts)
            after_home(robot, home)
    except OperatorDeclined as exc:
        record_end(robot, "declined", exc)
        print(f"{label}: {exc}. Confirm the MOTORS LED is off.")
        print(f"Log: {log}")
        return EXIT_DECLINED
    except (Exception, KeyboardInterrupt) as exc:
        robot.request_stop()
        record_end(robot, "stopped", exc)
        print(f"{label} STOPPED: {type(exc).__name__}: {exc}")
        print(format_guidance(guidance_for(str(exc) or type(exc).__name__)))
        print(f"Log: {log}")
        return 1
    print(f"Log: {log}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
