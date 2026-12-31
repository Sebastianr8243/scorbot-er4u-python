"""Review saved first-visit JSONL logs without connecting to the robot.

The report checks log structure and count evidence. It never declares physical
motion safe or calibrated; an operator must review the actual observations.
"""

import argparse
import json
from pathlib import Path

from scorbot.calibration import signed_count_delta
from scorbot.review import read_rows
from scorbot.state import JOINTS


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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--idle", type=Path, required=True)
    args = parser.parse_args()
    report = review_idle(args.idle)
    report["problems"] += [message for key, message in (
        ("robot_id", "robot ID is missing"), ("motion_source_sha256", "motion source fingerprint is missing"))
        if report[key] is None]
    banner = "SIMULATED DATA: rehearsal logs, not evidence from the physical arm."
    simulated = report["data_source"] == "simulated"
    if simulated:
        print(banner)
    print(json.dumps([report], indent=2))
    if simulated:
        print(banner)  # repeated so it is still on screen after the long report
    return 1 if report["problems"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
