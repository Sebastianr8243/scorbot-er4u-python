"""Start the arm: connect, motors on, confirm the LEDs, then Home.

    python scripts/arm.py              # real arm, Intelitek's driver
    python scripts/arm.py --simulate   # no arm, no USB
    python scripts/arm.py --jog        # after Home: base, shoulder, elbow +1 degree and back, one Enter each
    python scripts/arm.py --stream --acknowledge-supervised-motion   # after Home: one bounded stream out and back
    python scripts/arm.py --stream --pose pitch=20,roll=45 --acknowledge-supervised-motion   # wrist, or several joints
    python scripts/arm.py --report LOG.jsonl   # health check of a saved run log (Home, jog steps, streams), no USB

Home waits for a typed HOME after you confirm the MOTORS and POWER LEDs are green.

The red physical stop is the emergency stop. Ctrl+C stops the arm (software only).
"""

import argparse
import contextlib
import ctypes
import gc
import json
import math
import sys
import time
from datetime import datetime, timezone
from importlib.util import find_spec
from pathlib import Path

from openScorbot import motion_profile
from scorbot import Scorbot, ScorbotError, SimulatedScorbot, limits, nominal, source_model, vendor_model, vendor_move
from scorbot.calibration import signed_count_delta
from scorbot.faults import format_guidance, guidance_for
from scorbot.review import arm_run_report, format_home_run_report
from scorbot.streaming import DEFAULT_SPEED_FRACTION, MOTORS, WRIST_STREAM_MOTORS

JOG_JOINTS = ("base", "shoulder", "elbow")
JOG_SPEED = 1     # percent
ARRIVED_COUNTS = 5
STREAM_STALL_TIMEOUT_S = 4.0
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


def follow(stream, targets, hold_s):
    """Refresh at 10 Hz and allow up to four seconds without progress. ``targets``: counts from Home per motor."""
    deadline = time.monotonic() + STREAM_STALL_TIMEOUT_S
    best_error = math.inf
    arrived_at = None
    while True:
        stream.set_target(targets)
        now = time.monotonic()
        measured = stream.latest_measured
        if arrived_at is None and measured is not None:
            error = max(abs(measured[m] - value) for m, value in targets.items())
            if error < best_error:
                best_error = error
                deadline = now + STREAM_STALL_TIMEOUT_S
            if error <= ARRIVED_COUNTS:
                arrived_at = now
        if arrived_at is None:
            if now >= deadline:
                return False
        elif now - arrived_at >= hold_s:
            return True
        time.sleep(0.1)


def parse_pose(text):
    """``base=30,pitch=-10``: degrees from the Home pose per joint. Returns the five motors' counts from Home."""
    change = {}
    for part in text.split(","):
        name, _, value = part.partition("=")
        name = name.strip()
        if name not in source_model.JOINTS or name in change:
            raise ValueError(f"{name!r}: name each of {', '.join(source_model.JOINTS)} at most once")
        change[name] = float(value)
        if not math.isfinite(change[name]):
            raise ValueError(f"{name} must be finite")
    angles = {joint: source_model.HOME_ANGLES[joint] + change.get(joint, 0.0) for joint in source_model.JOINTS}
    return source_model.counts_from_angles(angles, nearest=True)


def stream_check(robot, home, args, targets, ask):
    """Stream to ``targets`` (counts from Home per motor), hold, return to Home, and check the result."""
    answer, ok = confirm(robot, "stream_home_check", ask, "Did Home look correct, with the travel path clear?",
                         "HOME_OK")
    if not ok:
        raise OperatorDeclined(f"declined after Home (typed {answer!r})")
    wrist = any(targets.get(m) for m in limits.WRIST_MOTORS)
    motors = WRIST_STREAM_MOTORS if wrist else MOTORS
    moving = [m for m in motors if targets.get(m, 0)]
    what = args.pose if args.pose else f"{args.motor} {args.delta:+g} degrees"
    print(f"Stream {what} ({ {m: targets[m] for m in moving} } counts) at {args.speed:g}%, hold, then return.")
    print("Clear the travel path and keep the physical emergency stop within reach.")
    answer, ok = confirm(robot, "stream_confirm", ask, "Start the supervised stream?", "STREAM")
    if not ok:
        raise OperatorDeclined(f"declined before streaming (typed {answer!r})")

    def from_home(state):
        return {m: signed_count_delta(state.encoder_counts[m], home.encoder_counts[m]) for m in motors}

    before = robot.get_state()
    initial = from_home(before)
    robot._record("stream_pre_check", counts_from_home=initial, tolerance_counts=limits.DRIFT_COUNTS)
    # The stream's own bound (start_stream refuses past it too, and logs it). The old 5 counts is the likely,
    # unconfirmed, end of two 2026-12-11 runs that waited 10-36 s at the prompts with nothing logged.
    if any(abs(value) > limits.DRIFT_COUNTS for value in initial.values()):
        raise ScorbotError(f"Arm moved from Home before the stream: {initial}")
    # Use the measured Home frame and the wrist position the stream will hold.
    endpoints = {m: signed_count_delta(home.encoder_counts[m], 0) if m in motors
                 else before.signed_encoder_counts[m] for m in limits.RECORDED_MOTORS}
    for scale in (0, 1):
        problem = nominal.vendor_limit_problem({m: endpoints[m] + scale * targets.get(m, 0) for m in endpoints})
        if problem:
            raise ScorbotError(problem)
    out = {m: targets.get(m, 0) for m in motors}
    with robot.start_stream(travel_cap_deg=args.travel_cap_deg, lead_limit_deg=2.0,
                            speed_fraction=args.speed / 100, wrist=wrist) as stream:
        reached = follow(stream, out, args.hold_s)
        returned = follow(stream, dict.fromkeys(motors, 0), args.hold_s)
    final = from_home(stream.final_state)

    def overshoot_of(m):
        low, high = sorted((0, out[m]))
        measured_low, measured_high = stream.measured_bounds[m]
        return max(low - min(measured_low, final[m]), max(measured_high, final[m]) - high, 0)

    overshoot = max(overshoot_of(m) for m in moving)
    # Drift of the other motors from where they stood before the stream, not from Home: a joint that settled a
    # few counts after Home is not stream motion (arm-real-20261211T054700, shoulder 11 counts off before it began).
    other_motion = max((max(initial[m] - stream.measured_bounds[m][0], stream.measured_bounds[m][1] - initial[m],
                           abs(final[m] - initial[m])) for m in motors if m not in moving), default=0)
    if not reached or not returned or max(abs(final[m]) for m in moving) > ARRIVED_COUNTS or overshoot > 20 \
            or other_motion > 10:
        raise ScorbotError(f"Trial result: FAILED. Reached target: {reached}. Returned: {returned}. "
                           f"Final counts: {final}. Overshoot: {overshoot}. Other motor travel: {other_motion}. "
                           "Review the log before retrying.")
    robot._record("stream_trial", passed=True, final_counts_from_home=final, overshoot=overshoot,
                  other_motor_travel=other_motion, speed_percent=args.speed)
    print(f"Trial result: PASSED. Final counts from Home: {final}.")


def add_session_arguments(parser):
    parser.add_argument("--simulate", action="store_true", help="simulated arm, no USB")
    parser.add_argument("--transport", choices=("auto", "device_file", "pyusb"), default="auto")
    parser.add_argument("--logs", default="logs", help="folder for the run log")
    parser.add_argument("--steady", action="store_true",
                        help="fewer pauses between USB messages: no garbage collection, high priority on Windows")


def main(argv=None, ask=input):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    add_session_arguments(parser)
    parser.add_argument("--jog", action="store_true", help="after Home, 1 degree out and back on base, shoulder, elbow")
    parser.add_argument("--stream", action="store_true", help="after Home, stream one motor out and back")
    parser.add_argument("--motor", choices=MOTORS, default="base", help="stream motor (default: base)")
    parser.add_argument("--delta", type=float, default=1.0, help="stream displacement in degrees (default: +1)")
    parser.add_argument("--pose", help="stream several joints, or the wrist: degrees from the Home pose, "
                        "e.g. base=30,shoulder=-20 or pitch=20,roll=45 (joints: base, shoulder, elbow, pitch, roll)")
    parser.add_argument("--speed", metavar="PCT", type=float, default=DEFAULT_SPEED_FRACTION * 100,
                        help="percent of vendor MaxSpeed (1 to 100, default: %(default)g)")
    parser.add_argument("--hold-s", type=float, default=1.0, help="seconds to hold at the target and Home (0.2 to 5)")
    parser.add_argument("--travel-cap-deg", type=float, help="optional extra stream travel bound")
    parser.add_argument("--acknowledge-supervised-motion", action="store_true",
                        help="required for real streaming with an operator and physical stop present")
    parser.add_argument("--report", metavar="LOG", help="print a health check of a saved run log and exit")
    args = parser.parse_args(argv)
    if not 1 <= args.speed <= 100:
        parser.error("--speed must be 1 through 100")

    if args.report:
        rows = [json.loads(line) for line in Path(args.report).read_text(encoding="utf-8").splitlines()
                if line.strip()]
        report = arm_run_report(rows)
        print(format_home_run_report(report))
        return 0 if report["verdict"] == "PASS" else 1

    if args.stream:
        if not args.simulate and not args.acknowledge_supervised_motion:
            parser.error("Real streaming requires --acknowledge-supervised-motion")
        if not math.isfinite(args.delta):
            parser.error("--delta must be finite")
        if not 0.2 <= args.hold_s <= 5:
            parser.error("--hold-s must be 0.2 through 5")
        if args.travel_cap_deg is not None and not 0 < args.travel_cap_deg < math.inf:
            parser.error("--travel-cap-deg must be a positive finite number")
        if args.pose:
            try:
                targets = parse_pose(args.pose)
            except ValueError as exc:
                parser.error(f"--pose: {exc}")
            if problem := nominal.vendor_limit_problem(targets):
                parser.error(f"--pose: {problem}")
            if max(abs(v) for v in targets.values()) <= 2 * ARRIVED_COUNTS:
                parser.error("--pose must plan more than 10 counts on some motor")
        else:
            # Keep the stream trial's legacy signs and count scale without planning a legacy jog.
            order = Scorbot._JOG_CODES[args.motor][0 if args.delta >= 0 else 1]
            direction = motion_profile.MOTOR_DIRECTIONS[order][MOTORS.index(args.motor)]
            count_target = round(round(abs(args.delta) * motion_profile.COUNTS_PER_DEGREE[args.motor], 2), 0) * direction
            nominal_target = dict.fromkeys(limits.RECORDED_MOTORS, 0)
            nominal_target[args.motor] = count_target
            if problem := nominal.vendor_limit_problem(nominal_target):
                parser.error(f"--delta: {problem}")
            target = int(count_target)
            if abs(target) <= 2 * ARRIVED_COUNTS:
                parser.error("--delta must plan more than 10 counts")
            targets = {args.motor: target}
        if find_spec("ruckig") is None:
            parser.error("Streaming needs the planning extra. Install with pip install -e .[planning]")

    def after_home(robot, home):
        if args.jog:
            for joint in JOG_JOINTS:
                jog(robot, joint, ask)
        if args.stream:
            stream_check(robot, home, args, targets, ask)

    return run_session(args, ask, after_home)


@contextlib.contextmanager
def steady_process():
    """Keep Python and Windows from pausing us: a pause soon after a ``47`` came before most replays (LEDGER PL142).
    Yields what was done. Whether it helps on the lab PC is unmeasured."""
    kernel = old = None
    if sys.platform == "win32":
        kernel = ctypes.WinDLL("kernel32")
        process = ctypes.c_void_p(-1)                      # GetCurrentProcess()'s constant pseudo-handle
        old = kernel.GetPriorityClass(process)
    raised = bool(old and kernel.SetPriorityClass(process, 0x80))      # HIGH_PRIORITY_CLASS
    gc.collect()
    gc.disable()
    try:
        yield {"gc": False, "high_priority": raised}
    finally:
        gc.enable()
        if raised:
            kernel.SetPriorityClass(process, old)


def run_session(args, ask, after_home):
    with steady_process() if args.steady else contextlib.nullcontext() as steady:
        return _run_session(args, ask, after_home, steady)


def _run_session(args, ask, after_home, steady):
    label = "SIMULATED" if args.simulate else "REAL"
    log = Path(args.logs) / f"arm-{label.lower()}-{datetime.now(timezone.utc):%Y%m%dT%H%M%S}.jsonl"
    log.parent.mkdir(parents=True, exist_ok=True)
    print(f"{label}: the red physical stop is the emergency stop. Ctrl+C stops the arm.")
    robot = (SimulatedScorbot(log_path=log) if args.simulate
             else Scorbot(log_path=log, transport=args.transport))
    try:
        with robot:
            print("Connected. Counts:", counts(robot))
            if steady:
                robot._record("steady", **steady)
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
