"""Record raw ER-4U controller state without requesting motion.

Connecting is not passive: the inherited USB handshake briefly sends motor-on
packets before the adapter requests motor-disable. Run only at a supervised
bench with the physical emergency stop available.

With --simulate the same procedure runs against the simulated controller, for
rehearsal away from the lab; every record is then labelled simulated.
"""

from __future__ import annotations

import argparse
from dataclasses import asdict
from datetime import datetime, timezone
import json
import contextlib
import math
from pathlib import Path
import signal
import time

from scorbot import Scorbot, SimulatedScorbot
from scorbot.preflight import run_checks
from scorbot.provenance import motion_source_sha256


class LedCheckFailed(RuntimeError):
    """A required controller LED state was not confirmed."""


# Operator LED observations. The SDK's ``enabled`` is only command history; the
# controller's green MOTORS LED is the only independent evidence of motor power,
# and POWER is green while the controller is communicating with the PC (orange:
# not communicating, flashing: USB timeout). See docs/manual/HARDWARE_REFERENCE.md.
MOTORS_KEYS = {"y": "lit", "n": "off", "u": "unsure"}
POWER_KEYS = {"g": "green", "o": "orange", "f": "flashing", "u": "unsure"}
_WORDS = {"yes": "lit", "no": "off", "lit": "lit", "off": "off", "unsure": "unsure",
          "green": "green", "orange": "orange", "flashing": "flashing"}
LED_ATTEMPTS = 3
_EXAMPLE_VALUES = frozenset({
    "arm nameplate", "controller nameplate", "current windows driver",
    "your initials", "photo/sketch of known start pose",
    "same known pose as idle capture",
})
_MISMATCH_TEXT = {
    ("motors", "off", "lit"): "Software says motors are DISABLED but the MOTORS LED was "
                              "reported LIT. Stop and check; the physical stop is "
                              "authoritative.",
    ("motors", "lit", "off"): "Software says motors are ENABLED but the MOTORS LED was "
                              "reported OFF. The controller may have cut motor power (COFF, "
                              "emergency stop, timeout or over-current). Stop and check.",
    ("power", "green", "orange"): "Software is talking to the controller but the POWER LED "
                                  "was reported ORANGE (not communicating). Stop and check.",
    ("power", "green", "flashing"): "Software is talking to the controller but the POWER LED "
                                    "was reported FLASHING (USB timeout). Stop and check.",
}


def reject_example_values(parser, **values):
    """Reject the literal sample labels before a controller connection."""
    examples = [f"--{name.replace('_', '-')}" for name, value in values.items()
                if value.strip().lower() in _EXAMPLE_VALUES]
    if examples:
        parser.error("Replace example values with actual lab metadata before connecting: "
                     + ", ".join(examples))


def ask_key(question, keys, ask=None):
    """Return (value, answered) for a single-key answer; never loops forever.

    Keys are case-insensitive and the full word (``yes``, ``green``...) works
    too. Invalid input is asked again, at most LED_ATTEMPTS times in all; after
    that, or at end of input, the answer is recorded as ``unsure``.
    """
    ask = ask or input  # Looked up per call, so a patched input() is honoured.
    for _ in range(LED_ATTEMPTS):
        try:
            answer = ask(question).strip().lower()
        except EOFError:
            print("\n  No answer (end of input); recording 'unsure'.")
            return "unsure", False
        value = keys.get(answer) or _WORDS.get(answer)
        if value in keys.values():
            return value, True
        print(f"  Type one key: {'/'.join(keys)}.")
    print("  No valid answer; recording 'unsure'.")
    return "unsure", False


def observe_leds(step, write, *, expect_motors=None, expect_power=None,
                 require_expected=False, ask=None):
    """Ask for the MOTORS and POWER LEDs, record the answers, and flag mismatches.

    The expectation is never shown before the answer, so it cannot lead the
    observer. A contradiction prints a prominent warning and writes a
    ``led_mismatch`` row. Required checks end the software run if either LED
    differs or is unsure. The physical stop remains authoritative.
    """
    ask = ask or input
    print(f"LED check {step.replace('_', ' ')}: look at the controller front panel.")
    motors, motors_ok = ask_key("  MOTORS LED lit? [y/n/u=unsure] ", MOTORS_KEYS, ask)
    power, power_ok = ask_key("  POWER LED colour? [g=green/o=orange/f=flashing/u=unsure] ",
                              POWER_KEYS, ask)
    row = dict(step=step, motors_led=motors, power_led=power,
               expected_motors_led=expect_motors, expected_power_led=expect_power)
    defaulted = [name for name, ok in (("motors_led", motors_ok), ("power_led", power_ok))
                 if not ok]
    if defaulted:
        row["defaulted_to_unsure"] = defaulted
    write("led_observation", **row)
    mismatches = [(led, expected, observed) for led, expected, observed in
                  (("motors", expect_motors, motors), ("power", expect_power, power))
                  if expected is not None and observed not in ("unsure", expected)]
    for led, expected, observed in mismatches:
        message = _MISMATCH_TEXT.get(
            (led, expected, observed),
            f"{led.upper()} LED reported {observed}; software expects {expected}. "
            "Stop and check.")
        write("led_mismatch", step=step, led=led, observed=observed, expected=expected,
              message=message)
        print("!" * 72)
        print(f"!!! WARNING ({step.replace('_', ' ')}): {message}")
        print("!!! This warning does not stop motor power. If in doubt, use the physical stop.")
        print("!" * 72)
    if require_expected:
        unconfirmed = [(led, expected, observed) for led, expected, observed in
                       (("motors", expect_motors, motors), ("power", expect_power, power))
                       if expected is not None and observed != expected]
        if unconfirmed:
            reason = (f"LED check {step} not confirmed: " + ", ".join(
                f"{led}={observed} (expected {expected})"
                for led, expected, observed in unconfirmed))
            write("led_gate_failed", step=step, reason=reason)
            print(f"!!! {reason}. End this run; use the physical stop if motor state is uncertain.")
            raise LedCheckFailed(reason)
    return row


@contextlib.contextmanager
def termination_as_interrupt():
    """Treat SIGTERM and Windows SIGBREAK like Ctrl-C while a lab script runs.

    The script already records a failure row and disconnects on KeyboardInterrupt. Closing the console window on Windows is expected to arrive
    as SIGBREAK, with a few seconds before the process is killed (unverified here).
    """
    def interrupt(signum, _frame):
        raise KeyboardInterrupt(f"stopped by signal {signum}")

    previous = {}
    for name in ("SIGTERM", "SIGBREAK"):
        number = getattr(signal, name, None)
        if number is not None:
            try:
                previous[number] = signal.signal(number, interrupt)
            except ValueError:   # not the main thread: leave handlers alone
                break
    try:
        yield
    finally:
        for number, handler in previous.items():
            signal.signal(number, handler)


def main() -> int:
    with termination_as_interrupt():
        return _run()


def _run() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True,
                        help="New JSONL file for raw samples (never overwritten)")
    parser.add_argument("--robot-id", required=True,
                        help="Your label for this physical arm, such as lab-er4u-1")
    parser.add_argument("--arm-label", required=True)
    parser.add_argument("--controller-label", required=True)
    parser.add_argument("--driver", required=True)
    parser.add_argument("--operator", required=True, help="Name or lab initials")
    parser.add_argument("--seconds", type=float, default=10.0,
                        help="Approximate sampling period, 1 to 30 seconds (default: 10)")
    parser.add_argument("--hz", type=float, default=2.0,
                        help="Samples per second, 0.2 to 10 (default: 2)")
    parser.add_argument("--pose-note", required=True,
                        help="Operator note describing the starting pose")
    parser.add_argument("--acknowledge-connect-handshake", action="store_true",
                        help="Confirm an operator is present and the physical stop is accessible")
    parser.add_argument("--simulate", action="store_true",
                        help="Rehearse with the simulated controller: no USB, no robot")
    args = parser.parse_args()

    if not args.acknowledge_connect_handshake:
        parser.error("Connecting sends motor-on handshake packets. Pass "
                     "--acknowledge-connect-handshake only at the supervised bench.")
    if not math.isfinite(args.seconds) or not 1 <= args.seconds <= 30:
        parser.error("--seconds must be between 1 and 30")
    if not math.isfinite(args.hz) or not 0.2 <= args.hz <= 10:
        parser.error("--hz must be between 0.2 and 10")
    if any(not value.strip() for value in (
            args.robot_id, args.arm_label, args.controller_label,
            args.driver, args.operator, args.pose_note)):
        parser.error("All session labels and the pose note must be nonempty")
    reject_example_values(parser, arm_label=args.arm_label,
                          controller_label=args.controller_label, driver=args.driver,
                          operator=args.operator, pose_note=args.pose_note)

    output = args.output.resolve()
    event_log = output.with_name(output.stem + ".controller.jsonl")
    if output.exists() or event_log.exists():
        parser.error("The output or controller event log already exists; choose a new --output")

    # The only difference between a lab run and a rehearsal.
    if args.simulate:
        robot_class, data_source = SimulatedScorbot, "simulated"
        print("SIMULATED rehearsal: no USB and no robot are used.")
    else:
        robot_class, data_source = Scorbot, "real"
        checks = run_checks()
        for check in checks:
            print(f"{'PASS' if check.passed else 'FAIL'} {check.name}: {check.detail}")
        if not all(check.passed for check in checks):
            print("Preflight failed; no controller connection attempted.")
            return 1

    output.parent.mkdir(parents=True, exist_ok=True)
    sample_count = math.ceil(args.seconds * args.hz)
    # The controller event log records connect, shutdown and any command errors.
    with output.open("x", encoding="utf-8") as stream:
        def write(kind, **fields):
            stream.write(json.dumps({"type": kind, "host_monotonic_ns": time.monotonic_ns(),
                                     **fields}, allow_nan=False) + "\n")
            stream.flush()

        try:
            with robot_class(log_path=event_log, robot_id=args.robot_id.strip()) as robot:
                session = {
                    "type": "session",
                    "schema_version": 1,
                    "robot_id": args.robot_id.strip(),
                    "arm_label": args.arm_label.strip(),
                    "controller_label": args.controller_label.strip(),
                    "driver": args.driver.strip(),
                    "operator": args.operator.strip(),
                    "pose_note": args.pose_note.strip(),
                    "motion_source_sha256": motion_source_sha256(),
                    "started_utc": datetime.now(timezone.utc).isoformat(),
                    "requested_seconds": args.seconds,
                    "requested_hz": args.hz,
                    "controller_event_log": event_log.name,
                    "data_source": data_source,
                    "led_prompts": True,
                }
                stream.write(json.dumps(session, allow_nan=False) + "\n")
                # Connect ends with a motor-disable request; the LED must confirm it.
                # A contradictory or unsure answer ends the run before sampling.
                observe_leds("after_connect", write,
                             expect_motors="off", expect_power="green",
                             require_expected=True)
                next_sample = time.monotonic()
                for index in range(sample_count):
                    time.sleep(max(0.0, next_sample - time.monotonic()))
                    # raw_hex keeps the reply bytes this SDK does not decode
                    # (docs/protocol/VENDOR_DLL_PROTOCOL.md section 6) for offline review.
                    state, packet = robot.get_state_and_packet()
                    write("sample", index=index, state=asdict(state), raw_hex=packet.hex())
                    next_sample += 1 / args.hz
            # Verify motor power after release. POWER has no fixed expectation here:
            # the manual does not say which colour follows a close.
            observe_leds("after_exit", write, expect_motors="off")
        except (Exception, KeyboardInterrupt) as exc:
            # If the robot context was entered, its exit path attempted disconnect.
            # Never infer an after-exit LED answer from software cleanup.
            write("session_failed", error_type=type(exc).__name__, error=str(exc))
            print("Idle capture failed. If motor state is uncertain, use the physical stop.")
            raise

    print(f"Saved {sample_count} raw samples to {output}")
    print(f"Saved controller events to {event_log}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
