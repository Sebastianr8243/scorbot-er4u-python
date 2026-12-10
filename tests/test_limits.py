"""scorbot.limits: one home for the limits that several modules must agree on."""

import unittest

from scorbot import limits, streaming
from scorbot.robot import Scorbot


class OneHomeTests(unittest.TestCase):
    def test_every_module_uses_the_same_travel_cap(self):
        self.assertIsNone(limits.TRAVEL_CAP_DEG)
        self.assertIs(Scorbot.STREAM_TRAVEL_CAP_MAX_DEG, limits.TRAVEL_CAP_DEG)

    def test_every_module_uses_the_same_motor_lists(self):
        self.assertEqual(limits.ARM_MOTORS, ("base", "shoulder", "elbow"))
        self.assertEqual(limits.RECORDED_MOTORS,
                         ("base", "shoulder", "elbow", "wrist_motor_1", "wrist_motor_2"))
        self.assertIs(streaming.MOTORS, limits.ARM_MOTORS)

    def test_every_module_uses_the_same_count_bands(self):
        self.assertEqual((limits.DRIFT_COUNTS, limits.STABLE_COUNTS), (20, 2))
        self.assertIs(Scorbot.GRIPPER_ARM_TOLERANCE_COUNTS, limits.DRIFT_COUNTS)
        self.assertIs(Scorbot.STOP_SETTLE_COUNTS, limits.STABLE_COUNTS)

    def test_the_jog_ceiling_is_the_documented_five_degrees(self):
        self.assertEqual(limits.MAX_JOG_DEG, 5.0)
        self.assertEqual(Scorbot().max_jog_degrees, limits.MAX_JOG_DEG)
        with self.assertRaises(ValueError):
            Scorbot(max_jog_degrees=limits.MAX_JOG_DEG + 0.1)

    def test_limits_are_in_the_motion_fingerprint_and_need_nothing_else(self):
        import subprocess
        import sys
        from scorbot import provenance
        self.assertIn("scorbot/limits.py", provenance._SOURCE_FILES)
        code = ("import sys, importlib.util; "
                "spec = importlib.util.spec_from_file_location('limits', sys.argv[1]); "
                "module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module); "
                "print(sorted(m for m in sys.modules if m.split('.')[0] in "
                "('scorbot', 'numpy', 'usb')))")
        out = subprocess.run([sys.executable, "-c", code, limits.__file__],
                             capture_output=True, text=True, check=True)
        self.assertEqual(out.stdout.strip(), "[]")


if __name__ == "__main__":
    unittest.main()
