"""Issue #291: PolicyArm, the plugin and the teleop map speak one angle model, the vendor's in toolbox sign.

Absolute joint degrees (``scorbot.source_model``): base 0, shoulder about +120.28, elbow and pitch as
the toolbox gives at vendor Home. Simulator only; unverified on the arm.
"""

from dataclasses import replace
from importlib.util import find_spec
import math
from pathlib import Path
import tempfile
import unittest

import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "plugins" / "lerobot_robot_scorbot"))

from scorbot import SimulatedScorbot, source_model  # noqa: E402
from scorbot.policy_arm import PolicyArm  # noqa: E402


def _sim_arm(test, **kw):
    tmp = tempfile.TemporaryDirectory()
    test.addCleanup(tmp.cleanup)
    arm = PolicyArm(SimulatedScorbot(log_path=Path(tmp.name) / "e.jsonl", robot_id="t"), **kw)
    arm.connect()
    test.addCleanup(arm.close)
    return arm


@unittest.skipUnless(find_spec("ruckig"), "needs the planning extra")
class AbsoluteAngles(unittest.TestCase):
    def setUp(self):
        self.arm = _sim_arm(self, wrist=True)

    def test_home_reads_the_toolbox_home_pose(self):
        seen = self.arm.observe()
        self.assertAlmostEqual(seen["shoulder"], 120.28, delta=0.01)
        self.assertAlmostEqual(seen["base"], 0.0, places=9)
        for joint in ("elbow", "pitch", "roll"):
            self.assertAlmostEqual(seen[joint], source_model.HOME_ANGLES[joint], places=9)
        self.assertEqual(self.arm.target, {j: seen[j] for j in self.arm.joints})

    def test_a_plus_1000_count_base_move_reads_with_the_vendor_sign(self):
        real = self.arm.robot._motion_state

        def read(**kw):
            state = real(**kw)
            counts = {**state.encoder_counts, "base": (state.encoder_counts["base"] + 1000) % 65535}
            return replace(state, encoder_counts=counts)

        self.arm.robot._motion_state = read
        self.assertAlmostEqual(self.arm.observe()["base"], -7.05, delta=0.01)

    def test_the_guard_edge_is_about_124_degrees_of_shoulder(self):
        home = dict(self.arm.target)
        self.assertIsNone(self.arm._vendor_target_problem({**home, "shoulder": 123.9}))
        self.assertIsNotNone(self.arm._vendor_target_problem({**home, "shoulder": 124.1}))
        self.assertIsNone(self.arm._vendor_target_problem({**home, "shoulder": 100.0}))

    def test_holding_the_target_streams_no_counts(self):
        self.assertTrue(all(v == 0 for v in self.arm._target_counts(self.arm.target).values()))

    def test_a_shoulder_target_moves_the_shoulder_motor_by_the_vendor_scale(self):
        counts = self.arm._target_counts({**self.arm.target, "shoulder": self.arm.target["shoulder"] - 1.0})
        self.assertEqual(counts["shoulder"], -round(source_model.COUNTS_PER_DEGREE["shoulder"]))
        # The elbow is relative to the upper arm: holding it moves the elbow motor with the shoulder.
        self.assertEqual(counts["elbow"], round(source_model.COUNTS_PER_DEGREE["elbow"]))

    def test_coupled_leads_never_put_a_motor_past_the_lead_margin(self):
        # Shoulder and elbow each 1.5 degrees ahead the same way would put the elbow motor 3 degrees ahead.
        target = dict(self.arm.target)
        for _ in range(3):
            target = self.arm.act({**target, "shoulder": target["shoulder"] - 0.5,
                                   "elbow": target["elbow"] - 0.5})
        seen = self.arm.counts_seen
        lead = self.arm._target_counts(target)["elbow"] - seen["elbow"]
        self.assertLessEqual(abs(lead), 1.5 * source_model.COUNTS_PER_DEGREE["elbow"] + 1)


class TeleopShoulderUp(unittest.TestCase):
    def test_w_lifts_the_upper_arm_from_home(self):
        from lerobot_robot_scorbot import teleop_map
        home = teleop_map.home()
        self.assertAlmostEqual(home["shoulder"], source_model.HOME_ANGLES["shoulder"])
        new = teleop_map.keys_to_target({"w"}, home, 0.5)
        self.assertLess(new["shoulder"], home["shoulder"])

        def elbow_height(shoulder_deg):         # the elbow axis above the shoulder axis, mm
            return source_model.DH_LENGTHS_MM[1] * math.sin(math.radians(shoulder_deg))

        self.assertGreater(elbow_height(new["shoulder"]), elbow_height(home["shoulder"]))


if __name__ == "__main__":
    unittest.main()
