"""Review saved first-visit JSONL logs without connecting to the robot.

The report checks log structure and count evidence. It never declares physical
motion safe or calibrated; an operator must review the actual observations.
"""

import argparse
import json
from pathlib import Path

from scorbot.calibration import signed_count_delta
from scorbot.state import JOINTS

try:
    from scripts.vendor_check import read_rows
except ImportError:  # Run as a script: scripts/ itself is on sys.path.
    from vendor_check import read_rows


def _packet_checks(states):
    problems = []
    indices = [state.get("packet_index") for state in states]
    if any(type(index) is not int for index in indices):
        problems.append("missing packet index")
    elif any(later <= earlier for earlier, later in zip(indices, indices[1:])):
        problems.append("packet indices did not increase")
    for state in states:
        if state.get("fault"):
            problems.append("controller fault in recorded state")
        signs = state.get("encoder_sign_bytes")
        signed = state.get("signed_encoder_counts")
        if not isinstance(signs, dict) or not isinstance(signed, dict):
            problems.append("missing signed encoder fields")
            continue
        # The sign byte is the top byte of the 24-bit raw value, so any byte is a count
        # (docs/requirements/count-frame.md); 127/128 only near zero.
        if any(type(signs.get(joint)) is not int or not 0 <= signs[joint] <= 255
               or type(signed.get(joint)) is not int for joint in JOINTS):
            problems.append("invalid or missing encoder sign/count field")
    return sorted(set(problems))


IDLE_LED_STEPS = ("after_connect", "after_exit")
BENCH_LED_STEPS = ("after_connect", "after_enable", "after_jog", "after_disable")
STREAM_LED_STEPS = ("after_connect", "after_enable", "after_stream", "after_disable")
GRIPPER_LED_STEPS = ("after_connect", "after_enable", "after_gripper", "after_disable")
ARM_JOINTS = tuple(joint for joint in JOINTS if joint != "gripper")


def _led_review(rows, session, steps):
    """Operator LED answers, plus problems for mismatches and missing answers.

    Logs written before the LED prompts existed have no ``led_prompts`` flag in
    their session row; for them a missing observation is not a problem.
    """
    observations = [{key: row.get(key) for key in ("step", "motors_led", "power_led")}
                    for row in rows if row.get("type") == "led_observation"]
    problems = [f"LED mismatch {row.get('step')}: {row.get('led')} LED reported "
                f"{row.get('observed')}, software expected {row.get('expected')}"
                for row in rows if row.get("type") == "led_mismatch"]
    if (session or {}).get("led_prompts") is True:
        seen = {row["step"] for row in observations if isinstance(row["step"], str)}
        problems += [f"led observation missing {step}" for step in steps if step not in seen]
        valid_answers = {"motors_led": ("lit", "off"),
                         "power_led": ("green", "orange", "flashing")}
        for row in observations:
            if row["step"] not in steps:
                continue
            for led, valid in valid_answers.items():
                if row[led] not in valid:
                    problems.append(f"LED observation {row['step']}: {led} is unsure or invalid")
    return observations, problems


def review_idle(path):
    rows = read_rows(path)
    session = next((row for row in rows if row.get("type") == "session"), None)
    samples = [row["state"] for row in rows
               if row.get("type") == "sample" and isinstance(row.get("state"), dict)]
    problems = []
    if session is None:
        problems.append("missing session metadata")
    if any(row.get("type") == "session_failed" for row in rows):
        problems.append("session reported failure")
    if any(row.get("type") == "recorder_failed" for row in rows):
        problems.append("MCAP recorder reported failure")
    if len(samples) < 2:
        problems.append("need at least two idle samples")
    problems += _packet_checks(samples)
    if any(state.get("enabled") is not False for state in samples):
        problems.append("idle sample does not report motors disabled")
    ranges = {}
    for joint in JOINTS:
        values = [state.get("encoder_counts", {}).get(joint) for state in samples]
        if values and all(type(value) is int for value in values):
            # Measure against the first sample with the wrap-aware delta: these are
            # low words, which wrap by 65536 when a joint at rest jitters across 0/65535.
            try:
                offsets = [signed_count_delta(value, values[0]) for value in values]
            except ValueError:
                problems.append(f"ambiguous {joint} count change at rest")
                continue
            ranges[joint] = max(offsets) - min(offsets)
    leds, led_problems = _led_review(rows, session, IDLE_LED_STEPS)
    problems += led_problems
    return {
        "file": str(path), "kind": "idle", "robot_id": session.get("robot_id") if session else None,
        "data_source": (session or {}).get("data_source", "real"),
        "motion_source_sha256": session.get("motion_source_sha256") if session else None,
        "samples": len(samples), "count_range_at_rest": ranges,
        "led_observations": leds,
        "problems": sorted(set(problems)),
        "physical_review_required": True,
    }


def _count_deltas(events, before_kind, after_kind, planned):
    """Per-joint planned and observed count change between two recorded states."""
    before = events.get(before_kind, {}).get("state", {}).get("encoder_counts", {})
    after = events.get(after_kind, {}).get("state", {}).get("encoder_counts", {})
    deltas, problems = {}, []
    for joint in JOINTS:
        if joint not in before or joint not in after:
            problems.append(f"missing {joint} before/after count")
            continue
        try:
            observed = signed_count_delta(after[joint], before[joint])
        except ValueError:
            problems.append(f"ambiguous {joint} count difference")
            continue
        predicted = planned.get(joint, 0)
        deltas[joint] = {"planned": predicted, "observed": observed,
                         "difference": observed - predicted}
    return deltas, problems


def review_stream(path):
    """A stream trial record (the format of the removed examples/bench_stream.py): one motor out and back."""
    rows = read_rows(path)
    events = {row.get("type"): row for row in rows}
    required = ("session", "connected", "home_complete", "home_observation",
                "stream_plan", "before_stream", "after_stream",
                "operator_observation", "disabled")
    problems = [f"missing {kind}" for kind in required if kind not in events]
    for kind, text in (("session_failed", "session reported failure"),
                       ("stream_failed", "stream ended on a fault or an interrupt"),
                       ("recorder_failed", "MCAP recorder reported failure")):
        if kind in events:
            problems.append(text)
    declined = events.get("operator_declined", {}).get("text")
    states = [events[kind]["state"] for kind in
              ("connected", "home_complete", "before_stream", "after_stream", "disabled")
              if isinstance(events.get(kind, {}).get("state"), dict)]
    problems += _packet_checks(states)
    if events.get("home_observation", {}).get("text") in (None, "", "not recorded"):
        problems.append("home observation missing")
    observation = events.get("operator_observation", {})
    for field in ("direction_and_displacement", "other_motion", "controller_indicators", "issue"):
        if observation.get(field) in (None, "", "not recorded"):
            problems.append(f"operator {field} missing")
    result = (events.get("after_stream") or events.get("stream_failed") or {}).get("result") or {}
    if "after_stream" in events and not result.get("passed"):
        problems += [f"stream trial failed: {problem}"
                     for problem in result.get("problems") or ["no verdict recorded"]]
    # Out and back: every motor is planned to end where it started.
    deltas, delta_problems = _count_deltas(events, "before_stream", "after_stream", {})
    if "before_stream" in events and "after_stream" in events:
        problems += delta_problems
    session = events.get("session", {})
    leds, led_problems = _led_review(rows, session, STREAM_LED_STEPS)
    problems += led_problems
    plan = events.get("stream_plan", {})
    return {
        "file": str(path), "kind": "stream", "robot_id": session.get("robot_id"),
        "data_source": session.get("data_source", "real"),
        "motion_source_sha256": session.get("motion_source_sha256"),
        "motor": session.get("motor"), "requested_delta_deg": session.get("requested_delta_deg"),
        "target_counts_from_home": plan.get("target_counts_from_home"),
        "result": result, "count_deltas": deltas,
        "home_observation": events.get("home_observation"),
        "operator_observation": observation, "led_observations": leds,
        "operator_declined": declined,
        "problems": sorted(set(problems)),
        "physical_review_required": True,
    }


def review_gripper(path):
    """A gripper trial record (examples/bench_gripper.py, removed in #290): a vendor Home, then open and close moves."""
    rows = read_rows(path)
    events = {row.get("type"): row for row in rows}
    required = ("session", "connected", "gripper_plan", "before_gripper", "after_gripper",
                "operator_observation", "disabled")
    problems = [f"missing {kind}" for kind in required if kind not in events]
    if "session_failed" in events:
        problems.append("session reported failure")
    if "recorder_failed" in events:
        problems.append("MCAP recorder reported failure")
    session = events.get("session", {})
    befores = {row.get("move"): row for row in rows if row.get("type") == "before_gripper"}
    afters = {row.get("move"): row for row in rows if row.get("type") == "after_gripper"}
    states = [events[kind]["state"] for kind in ("connected", "disabled")
              if isinstance(events.get(kind, {}).get("state"), dict)]
    moves = []
    for number in sorted(befores, key=lambda value: (value is None, value)):
        before, after = befores[number], afters.get(number)
        if after is None:
            problems.append(f"move {number} has no result")
            continue
        states[-1:-1] = [before.get("state", {}), after.get("state", {})]
        result = after.get("result") or {}
        start = before.get("state", {}).get("encoder_counts", {})
        end = after.get("state", {}).get("encoder_counts", {})
        arm = {}
        for joint in ARM_JOINTS:
            try:
                arm[joint] = signed_count_delta(end[joint], start[joint])
            except (KeyError, ValueError):
                problems.append(f"move {number}: {joint} count cannot be compared")
        moves.append({"move": number, **{key: result.get(key) for key in
                                         ("direction", "planned_counts", "moved_counts",
                                          "full_travel")},
                      "arm_count_deltas": arm})
    planned = session.get("moves") or []
    if len(moves) != len(planned):
        problems.append(f"{len(moves)} of {len(planned)} planned moves have a result")
    problems += _packet_checks(states)
    observation = events.get("operator_observation", {})
    for field in ("direction_and_displacement", "other_motion", "controller_indicators", "issue"):
        if observation.get(field) in (None, "", "not recorded"):
            problems.append(f"operator {field} missing")
    leds, led_problems = _led_review(rows, session, GRIPPER_LED_STEPS)
    problems += led_problems
    return {
        "file": str(path), "kind": "gripper", "robot_id": session.get("robot_id"),
        "data_source": session.get("data_source", "real"),
        "motion_source_sha256": session.get("motion_source_sha256"),
        "moves": moves, "operator_observation": observation, "led_observations": leds,
        "operator_declined": events.get("operator_declined", {}).get("text"),
        "problems": sorted(set(problems)),
        "physical_review_required": True,
    }


def review_bench(path):
    rows = read_rows(path)
    events = {row.get("type"): row for row in rows}
    # A stream or gripper record given as --bench is still reviewed as what it is.
    procedure = events.get("session", {}).get("procedure")
    if procedure == "stream_trial":
        return review_stream(path)
    if procedure == "gripper_trial":
        return review_gripper(path)
    required = ("session", "connected", "home_complete", "home_observation",
                "motion_preview", "before_jog", "after_jog",
                "operator_observation", "disabled")
    problems = [f"missing {kind}" for kind in required if kind not in events]
    if "session_failed" in events:
        problems.append("session reported failure")
    if "recorder_failed" in events:
        problems.append("MCAP recorder reported failure")
    declined = events.get("operator_declined", {}).get("text")
    states = [events[kind]["state"] for kind in
              ("connected", "home_complete", "before_jog", "after_jog", "disabled")
              if isinstance(events.get(kind, {}).get("state"), dict)]
    problems += _packet_checks(states)
    if events.get("home_observation", {}).get("text") in (None, "", "not recorded"):
        problems.append("home observation missing")
    observation = events.get("operator_observation", {})
    for field in ("direction_and_displacement", "other_motion", "controller_indicators", "issue"):
        if observation.get(field) in (None, "", "not recorded"):
            problems.append(f"operator {field} missing")
    plan = events.get("motion_preview", {}).get("plan", {})
    deltas, delta_problems = _count_deltas(events, "before_jog", "after_jog",
                                           plan.get("motor_count_deltas", {}))
    problems += delta_problems
    session = events.get("session", {})
    leds, led_problems = _led_review(rows, session, BENCH_LED_STEPS)
    problems += led_problems
    return {
        "file": str(path), "kind": "bench", "robot_id": session.get("robot_id"),
        "data_source": session.get("data_source", "real"),
        "motion_source_sha256": session.get("motion_source_sha256"),
        "joint": session.get("joint"), "requested_delta_deg": session.get("requested_delta_deg"),
        "stop_after_ms": session.get("stop_after_ms"),
        "stop_trial_outcome": events.get("after_jog", {}).get("stop_trial_outcome"),
        "stopped_on_request": bool(events.get("after_jog", {}).get("stopped_on_request")),
        "count_deltas": deltas, "home_observation": events.get("home_observation"),
        "operator_observation": observation, "led_observations": leds,
        "operator_declined": declined,
        "problems": sorted(set(problems)),
        "physical_review_required": True,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--idle", type=Path)
    parser.add_argument("--bench", type=Path, action="append", default=[])
    parser.add_argument("--stream", type=Path, action="append", default=[],
                        help="Stream trial record (from the removed examples/bench_stream.py)")
    parser.add_argument("--gripper", type=Path, action="append", default=[],
                        help="Gripper trial record (from the removed examples/bench_gripper.py)")
    parser.add_argument("--session", type=Path,
                        help="Archived guided lab-session log")
    parser.add_argument("--json", action="store_true", help="With --session: print JSON")
    args = parser.parse_args()
    if args.session is not None:
        from scorbot.review import format_session_review, review_session_rows
        report = review_session_rows(read_rows(args.session))
        print(json.dumps(report, indent=2) if args.json else format_session_review(report))
        return 1 if report["problems"] else 0
    if args.idle is None:
        parser.error("--idle is required unless --session is given")
    reports = ([review_idle(args.idle)] + [review_bench(path) for path in args.bench]
               + [review_stream(path) for path in args.stream]
               + [review_gripper(path) for path in args.gripper])
    ids = {report["robot_id"] for report in reports}
    fingerprints = {report["motion_source_sha256"] for report in reports}
    if len(ids) != 1 or None in ids:
        for report in reports:
            report["problems"].append("robot ID differs or is missing across files")
    if len(fingerprints) != 1 or None in fingerprints:
        for report in reports:
            report["problems"].append("motion source fingerprint differs or is missing")
    sources = {report["data_source"] for report in reports}
    if len(sources) != 1:
        for report in reports:
            report["problems"].append("real and simulated logs mixed in one review")
    banner = "SIMULATED DATA: rehearsal logs, not evidence from the physical arm."
    if "simulated" in sources:
        print(banner)
    print(json.dumps(reports, indent=2))
    if "simulated" in sources:
        print(banner)  # repeated so it is still on screen after the long report
    return 1 if any(report["problems"] for report in reports) else 0


if __name__ == "__main__":
    raise SystemExit(main())
