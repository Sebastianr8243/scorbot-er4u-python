"""Synthetic first-visit logs; reviewer never opens USB."""

from dataclasses import asdict
import json
from pathlib import Path
import tempfile
import unittest

from scripts.review_lab_logs import review_idle
from scorbot.simulated import encode_packet
from scorbot.state import JOINTS, decode_state


def state(index, base=100):
    raw = dict.fromkeys(JOINTS, 100)
    raw["base"] = base
    return {
        "packet_index": index, "fault": None, "enabled": False,
        "encoder_counts": raw,
        "signed_encoder_counts": raw.copy(),
        "encoder_sign_bytes": dict.fromkeys(JOINTS, 128),
    }


def write_rows(path, rows):
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")


class LabLogReviewTests(unittest.TestCase):
    def test_a_count_past_65535_is_not_an_invalid_sign_byte(self):
        # docs/requirements/count-frame.md: the sign byte is the top byte of the raw value.
        def far(index):
            decoded = decode_state(encode_packet({"base": 70000}), connected=True, enabled=False,
                                   homed=False, fault=None, packet_index=index)
            return asdict(decoded)

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "idle.jsonl"
            write_rows(path, [
                {"type": "session", "robot_id": "arm-1", "motion_source_sha256": "a" * 64},
                {"type": "sample", "state": far(1)},
                {"type": "sample", "state": far(2)},
            ])
            self.assertEqual(far(1)["encoder_sign_bytes"]["base"], 129)
            self.assertNotIn("invalid or missing encoder sign/count field", review_idle(path)["problems"])

    def test_idle_reports_rest_variation_and_fresh_packets(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "idle.jsonl"
            write_rows(path, [
                {"type": "session", "robot_id": "arm-1", "motion_source_sha256": "a" * 64},
                {"type": "sample", "state": state(1)},
                {"type": "sample", "state": state(2, base=101)},
            ])
            result = review_idle(path)
            self.assertEqual(result["problems"], [])
            self.assertEqual(result["count_range_at_rest"]["base"], 1)
            self.assertTrue(result["physical_review_required"])

    def test_idle_range_is_wrap_aware_at_the_zero_seam(self):
        # Raw 65535/sign 128 and raw 65534/sign 127 are one count apart, but their
        # signed values (+65535 and -1) differ by 65536.
        def seam_state(index, signed_base):
            decoded = decode_state(encode_packet({"base": signed_base}), connected=True,
                                   enabled=False, homed=False, fault=None,
                                   packet_index=index)
            return asdict(decoded)

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "idle.jsonl"
            write_rows(path, [
                {"type": "session", "robot_id": "arm-1", "motion_source_sha256": "a" * 64},
                {"type": "sample", "state": seam_state(1, 1)},    # low word 0
                {"type": "sample", "state": seam_state(2, 0)},    # low word 65535
            ])
            self.assertEqual(review_idle(path)["count_range_at_rest"]["base"], 1)

    def test_led_observations_are_reported_and_checked_only_for_new_logs(self):
        def led(step, motors="off"):
            return {"type": "led_observation", "step": step, "motors_led": motors,
                    "power_led": "green"}

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "idle.jsonl"
            base = [{"type": "sample", "state": state(1)}, {"type": "sample", "state": state(2)}]
            session = {"type": "session", "robot_id": "arm-1", "motion_source_sha256": "a" * 64}
            write_rows(path, [session, led("after_connect"), *base])
            # Old logs have no led_prompts flag, so a missing observation is fine.
            result = review_idle(path)
            self.assertEqual(result["problems"], [])
            self.assertEqual(result["led_observations"],
                             [{"step": "after_connect", "motors_led": "off",
                               "power_led": "green"}])
            write_rows(path, [dict(session, led_prompts=True), led("after_connect"), *base])
            self.assertEqual(review_idle(path)["problems"],
                             ["led observation missing after_exit"])
            write_rows(path, [dict(session, led_prompts=True), led("after_connect"), *base,
                              led("after_exit", "lit"),
                              {"type": "led_mismatch", "step": "after_exit", "led": "motors",
                               "observed": "lit", "expected": "off", "message": "stop"}])
            self.assertEqual(review_idle(path)["problems"],
                             ["LED mismatch after_exit: motors LED reported lit, "
                              "software expected off"])

    def test_idle_required_led_answers_cannot_be_unsure_or_invalid(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "idle.jsonl"
            write_rows(path, [
                {"type": "session", "robot_id": "arm-1", "led_prompts": True},
                {"type": "led_observation", "step": "after_connect",
                 "motors_led": "unsure", "power_led": "green"},
                {"type": "sample", "state": state(1)},
                {"type": "sample", "state": state(2)},
                {"type": "led_observation", "step": "after_exit",
                 "motors_led": "off", "power_led": "unknown"},
            ])
            self.assertEqual(review_idle(path)["problems"], [
                "LED observation after_connect: motors_led is unsure or invalid",
                "LED observation after_exit: power_led is unsure or invalid",
            ])

    def test_idle_required_led_answers_cannot_be_missing(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "idle.jsonl"
            write_rows(path, [
                {"type": "session", "robot_id": "arm-1", "led_prompts": True},
                {"type": "led_observation", "step": "after_connect",
                 "motors_led": "off"},
                {"type": "sample", "state": state(1)},
                {"type": "sample", "state": state(2)},
                {"type": "led_observation", "step": "after_exit",
                 "power_led": "green"},
            ])
            problems = review_idle(path)["problems"]
            self.assertIn("LED observation after_connect: power_led is unsure or invalid",
                          problems)
            self.assertIn("LED observation after_exit: motors_led is unsure or invalid",
                          problems)


if __name__ == "__main__":
    unittest.main()
