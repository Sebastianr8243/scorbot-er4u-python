"""Error text to plain-language guidance: pure, no robot."""

import unittest

from scorbot.faults import (
    FAULT_STEPS,
    REFUSED_STEPS,
    STEPS,
    STOPPED_STEPS,
    Guidance,
    format_guidance,
    guidance_for,
)

CASES = {
    "561: homing time elapsed on shoulder": ("home_timeout", "fault"),
    "561: the controller did not echo the CLEAR before a zero": ("home_timeout", "fault"),
    "561: the home took longer than 800 seconds in all": ("home_timeout", "fault"),
    "Vendor home failed on the shoulder (error 561): 561: homing time elapsed on shoulder": (
        "home_timeout", "fault"),
    "572: the controller's echo says 51 messages behind, more than 50: the reply cannot be matched to a setpoint": (
        "stale_echo", "fault"),
    "572: the arm is not following: the next command leads too far": ("not_following", "fault"),
    "572: vendor limit (USBC.dll EncLimit / ROB_4u.INI), not measured: shoulder 999 > 500": (
        "vendor_limit", "fault"),
    "572: no reply answered the move's last setpoint": ("no_final_reply", "fault"),
    "572: travel check failed": ("vendor_travel", "fault"),
    "Stream fault: the arm is not following: command leads by {'base': 500} counts": (
        "not_following", "fault"),
    "the arm is not following: the next command would lead by {'base': 500} counts": (
        "not_following", "fault"),
    "14: pendant Abort pressed": ("home_stopped", "stopped"),
    "14: a stop was requested": ("home_stopped", "stopped"),
    "14: the session was cancelled": ("home_stopped", "stopped"),
    "Vendor home failed (error 14): 14: a stop was requested": ("home_stopped", "stopped"),
    "300: emergency input active": ("emergency", "fault"),
    "Controller emergency input active": ("emergency", "fault"),
    "Controller feedback is unavailable: Controller emergency input active": ("emergency", "fault"),
    "Stream fault: the controller reports an emergency stop": ("emergency", "fault"),
    "A joint move is in progress; wait for it or stop it (USBC.dll error 911)": (
        "motion_in_progress", "refused"),
    "A stream is active; close or stop it first": ("stream_active", "refused"),
    "A stream is already active": ("stream_active", "refused"),
    "Enable motors before homing": ("motors_not_enabled", "refused"),
    "Enable motors before moving the gripper": ("motors_not_enabled", "refused"),
    "The base is at the edge of its vendor limit that way (not measured)": (
        "vendor_limit_refused", "refused"),
    "Velocity jog joint must be one of base, shoulder, elbow, not 'wrist_pitch'": (
        "invalid_joint", "refused"),
    "Vendor home failed on the wrist_m1 (error 201): 201: impact flag 0x08 (wrist_m1)": (
        "impact", "fault"),
    "201: impact flag 0x08 (wrist_m1) on wrist_m1": ("impact", "fault"),
    "575: unreadable reply: reply too short: 12 bytes": ("bad_reply", "fault"),
    "577: USB error: write failed": ("usb_error", "fault"),
    "Stream fault: the controller's echo says 51 messages behind, more than 50: the reply cannot be matched to a setpoint": (
        "stale_echo", "fault"),
    "": ("stopped", "stopped"),
    "KeyboardInterrupt": ("stopped", "stopped"),
    "A stop was requested; the jog was not started": ("stopped", "stopped"),
    "The jog ended early on a stop request": ("stopped", "stopped"),
    "Command timed out; physical stop may be required": ("timeout", "fault"),
    "Controller is faulted: Command timed out; physical stop may be required": ("timeout", "fault"),
    "Controller is faulted: 561: homing time elapsed on shoulder": ("home_timeout", "fault"),
    "Legacy controller returned error code 1": ("error_too_large", "fault"),
    "Legacy controller returned error code 2": ("not_settled", "fault"),
    "Controller feedback is unavailable: Simulated stale feedback: no fresh controller response": (
        "feedback", "fault"),
    "USB command worker stopped: USB write failed": ("worker_crash", "fault"),
    "USB sync worker is not running: USB sync worker stopped: boom": ("worker_crash", "fault"),
    "LED check before_arm not confirmed: motors=off (expected lit)": ("led_gate", "fault"),
    "counts drift": ("counts_drift", "fault"),
    "Controller is faulted: Legacy controller returned error code 3": ("faulted", "fault"),
    "Legacy controller returned error code 10": ("unknown", "fault"),
    "something new": ("unknown", "fault"),
}


class GuidanceTests(unittest.TestCase):
    def _assert_known(self, text, expected_key, expected_severity):
        guidance = guidance_for(text)
        self.assertIsInstance(guidance, Guidance)
        self.assertEqual(guidance.key, expected_key)
        self.assertEqual(guidance.severity, expected_severity)
        self.assertNotIn("Unexpected error", format_guidance(guidance))
        return guidance

    def test_known_texts_map_to_their_keys_and_severities(self):
        for text, (key, severity) in CASES.items():
            with self.subTest(text=text):
                guidance = guidance_for(text)
                self.assertEqual(guidance.key, key)
                self.assertEqual(guidance.severity, severity)
                if key != "unknown":
                    self.assertNotIn("Unexpected error", format_guidance(guidance))

    def test_561_home_timeout(self):
        for text in (
            "561: homing time elapsed on shoulder",
            "561: the controller did not echo the CLEAR before a zero",
            "561: the home took longer than 800 seconds in all",
            "Controller is faulted: 561: homing time elapsed on shoulder",
        ):
            with self.subTest(text=text):
                self._assert_known(text, "home_timeout", "fault")

    def test_572_vendor_move_variants(self):
        lag = self._assert_known(
            "572: the controller's echo says 51 messages behind, more than 50: the reply cannot be matched to a setpoint",
            "stale_echo", "fault",
        )
        self.assertIn("behind", lag.meaning.lower())
        follow = self._assert_known(
            "572: the arm is not following: the next command leads too far",
            "not_following", "fault",
        )
        self.assertIn("lead", follow.meaning.lower())
        limit = self._assert_known(
            "572: vendor limit (USBC.dll EncLimit / ROB_4u.INI), not measured: base 999 > 500",
            "vendor_limit", "fault",
        )
        self.assertIn("limit", limit.meaning.lower())
        no_reply = self._assert_known(
            "572: no reply answered the move's last setpoint",
            "no_final_reply", "fault",
        )
        self.assertIn("last setpoint", no_reply.meaning.lower())
        self._assert_known("572: something else", "vendor_travel", "fault")

    def test_streaming_not_following(self):
        for text in (
            "Stream fault: the arm is not following: command leads by {'base': 500} counts",
            "the arm is not following: the next command would lead by {'base': 500} counts",
        ):
            with self.subTest(text=text):
                self._assert_known(text, "not_following", "fault")

    def test_14_home_stopped(self):
        for text in (
            "14: pendant Abort pressed",
            "14: a stop was requested",
            "14: the session was cancelled",
            "Vendor home failed (error 14): 14: a stop was requested",
        ):
            with self.subTest(text=text):
                self._assert_known(text, "home_stopped", "stopped")

    def test_300_and_emergency_variants(self):
        for text in (
            "300: emergency input active",
            "Controller emergency input active",
            "Controller feedback is unavailable: Controller emergency input active",
            "Stream fault: the controller reports an emergency stop",
        ):
            with self.subTest(text=text):
                self._assert_known(text, "emergency", "fault")

    def test_911_motion_in_progress(self):
        self._assert_known(
            "A joint move is in progress; wait for it or stop it (USBC.dll error 911)",
            "motion_in_progress", "refused",
        )

    def test_stream_active(self):
        for text in (
            "A stream is active; close or stop it first",
            "A stream is already active",
        ):
            with self.subTest(text=text):
                self._assert_known(text, "stream_active", "refused")

    def test_enable_motors_before(self):
        for text in (
            "Enable motors before homing",
            "Enable motors before moving the gripper",
        ):
            with self.subTest(text=text):
                self._assert_known(text, "motors_not_enabled", "refused")

    def test_limit_and_joint_value_errors(self):
        self._assert_known(
            "The base is at the edge of its vendor limit that way (not measured)",
            "vendor_limit_refused", "refused",
        )
        self._assert_known(
            "Velocity jog joint must be one of base, shoulder, elbow, not 'wrist_pitch'",
            "invalid_joint", "refused",
        )

    def test_201_impact(self):
        for text in (
            "201: impact flag 0x08 (wrist_m1) on wrist_m1",
            "Vendor home failed on the wrist_m1 (error 201): 201: impact flag 0x08 (wrist_m1)",
        ):
            with self.subTest(text=text):
                self._assert_known(text, "impact", "fault")

    def test_575_577_and_messages_behind(self):
        self._assert_known("575: unreadable reply: reply too short: 12 bytes", "bad_reply", "fault")
        self._assert_known("577: USB error: write failed", "usb_error", "fault")
        self._assert_known(
            "the controller's echo says 51 messages behind, more than 50: the reply cannot be matched to a setpoint",
            "stale_echo", "fault",
        )

    def test_empty_keyboard_interrupt_and_motion_stopped(self):
        for text in (
            "",
            "KeyboardInterrupt",
            "A stop was requested; the jog was not started",
            "The jog ended early on a stop request",
        ):
            with self.subTest(text=text):
                self._assert_known(text, "stopped", "stopped")

    def test_existing_fault_rules(self):
        for text, key in (
            ("Command timed out; physical stop may be required", "timeout"),
            ("Legacy controller returned error code 1", "error_too_large"),
            ("Legacy controller returned error code 2", "not_settled"),
            ("Controller feedback is unavailable: Simulated stale feedback: no fresh controller response", "feedback"),
            ("USB command worker stopped: USB write failed", "worker_crash"),
            ("LED check before_arm not confirmed: motors=off (expected lit)", "led_gate"),
            ("counts drift", "counts_drift"),
            ("Controller is faulted: Legacy controller returned error code 3", "faulted"),
        ):
            with self.subTest(text=text):
                self._assert_known(text, key, "fault")

    def test_unknown_stays_unexpected_error_with_fault_steps(self):
        for text in ("Legacy controller returned error code 10", "something new"):
            with self.subTest(text=text):
                guidance = guidance_for(text)
                self.assertEqual(guidance.key, "unknown")
                self.assertEqual(guidance.severity, "fault")
                self.assertEqual(guidance.steps, FAULT_STEPS)
                self.assertIn("Unexpected error", format_guidance(guidance))

    def test_every_guidance_uses_its_severity_steps(self):
        for text in CASES:
            guidance = guidance_for(text)
            self.assertIsInstance(guidance, Guidance)
            self.assertEqual(guidance.steps, STEPS[guidance.severity])
            self.assertGreaterEqual(len(guidance.steps), 1)
            self.assertLessEqual(len(guidance.steps), 3)

    def test_fault_steps_name_the_stop_the_start_pose_and_holding(self):
        joined = " ".join(FAULT_STEPS)
        self.assertIn("physical stop", joined)
        self.assertIn("MOTORS LED", joined)
        self.assertIn("start pose", joined)
        self.assertIn("Connecting turns the motors on", joined)
        self.assertIn("unverified", joined)

    def test_stopped_steps_name_check_and_run_again(self):
        joined = " ".join(STOPPED_STEPS).lower()
        self.assertIn("run again", joined)
        self.assertIn("homes first", joined)

    def test_refused_steps_never_say_new_session_or_rehome(self):
        joined = " ".join(REFUSED_STEPS).lower()
        self.assertIn("nothing moved", joined)
        self.assertNotIn("new session", joined)
        self.assertNotIn("home", joined)

    def test_inferred_causes_say_probably(self):
        for text in (
            "Legacy controller returned error code 1",
            "Legacy controller returned error code 2",
            "USB command worker stopped: x",
            "LED check after_enable not confirmed",
            "counts drift",
            "error 201: impact flag 0x08",
            "300: emergency input active",
            "Stream fault: the arm is not following: command leads by {'base': 500} counts",
        ):
            with self.subTest(text=text):
                self.assertIn("probably", guidance_for(text).meaning.lower())

    def test_error_too_large_lists_motors_off_as_a_cause(self):
        self.assertIn("motor power", guidance_for("Legacy controller returned error code 1").meaning)

    def test_format_numbers_the_steps(self):
        guidance = guidance_for("Legacy controller returned error code 1")
        text = format_guidance(guidance)
        self.assertTrue(text.startswith("Joint error too large: "))
        self.assertIn("\n  1. ", text)
        self.assertIn(f"\n  {len(guidance.steps)}. ", text)
        self.assertNotIn("emergency stop", text.lower().replace("not an emergency stop", ""))


if __name__ == "__main__":
    unittest.main()
