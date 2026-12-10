"""A14: LeRobot's ``backend="dll"``: ``DllPolicyArm`` drives the arm through tools/usbc_server (the vendor DLL's own
Home and joint moves) with the same observe / act / gripper surface and the same degrees as ``PolicyArm``.
A stub client stands in for the server: no DLL, no USB, no arm.
"""

import math
import sys
import unittest
from pathlib import Path

from scorbot import vendor_model, vendor_move
from scorbot.bridge import ArmError, Position
from scorbot.dll_policy_arm import DllPolicyArm
from scorbot.policy_arm import motor_counts
from scorbot.source_model import HOME_ANGLES as H, MOTORS

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "plugins" / "lerobot_robot_scorbot"))


class StubArm:
    """The parts of ``bridge.Arm`` that ``DllPolicyArm`` uses. Moves land exactly on their target."""

    def __init__(self, homed=True, encoder=(0, 0, 0, 0, 0, 0)):
        self.homed, self.encoder, self.sent, self.closed = homed, list(encoder), [], False

    def ping(self):
        return {"homed": self.homed}

    def where(self):
        return Position(0.0, 0.0, 0.0, encoder=list(self.encoder))

    def move_joints(self, millideg):
        self.sent.append(("move_joints", list(millideg)))
        radians = vendor_move.joints_from_millidegrees(millideg)
        counts = vendor_model.joints_to_counts(dict(zip(vendor_model.JOINTS, radians)))
        self.encoder[:5] = [counts[m] for m in MOTORS]
        return self.where()

    def gripper(self, open):  # noqa: A002
        self.sent.append(("gripper", open))
        self.encoder[5] = 5000 if open else 0
        return self.where()

    def stop(self):
        self.sent.append(("stop",))

    def close(self):
        self.closed = True


def arm(stub=None, step_deg=5.0):
    stub = stub or StubArm()
    policy = DllPolicyArm(lambda: stub, step_deg=step_deg)
    policy.connect()
    return policy, stub


class DllBackendTests(unittest.TestCase):
    def test_home_reads_the_toolbox_home_pose_and_a_closed_jaw(self):
        policy, _ = arm()
        seen = policy.observe(gripper=True)
        self.assertAlmostEqual(seen["shoulder"], 120.28, delta=0.01)
        for joint in ("base", "shoulder", "elbow", "pitch", "roll"):
            self.assertAlmostEqual(seen[joint], H[joint], places=6)
        self.assertEqual(seen["gripper"], 0.0)

    def test_an_action_is_one_joint_move_clamped_to_the_step(self):
        policy, stub = arm(step_deg=5.0)
        target = policy.act({"base": 20.0, "shoulder": H["shoulder"] - 2.0})
        self.assertAlmostEqual(target["base"], 5.0)
        self.assertAlmostEqual(target["shoulder"], H["shoulder"] - 2.0)
        moves = [s for s in stub.sent if s[0] == "move_joints"]
        self.assertEqual(len(moves), 1)
        seen = policy.observe()
        self.assertAlmostEqual(seen["base"], 5.0, delta=0.05)       # the move landed where the degrees say
        self.assertAlmostEqual(seen["shoulder"], H["shoulder"] - 2.0, delta=0.05)

    def test_wrist_pitch_and_roll_round_trip(self):
        policy, _ = arm()
        policy.act({"pitch": H["pitch"] + 3.0, "roll": -4.0})
        seen = policy.observe()
        # the DLL truncates each term of its joint/count conversion (vendor_model): a count or two per wrist motor
        self.assertAlmostEqual(seen["pitch"], H["pitch"] + 3.0, delta=0.1)
        self.assertAlmostEqual(seen["roll"], -4.0, delta=0.1)

    def test_bad_values_hold_and_nothing_moves_when_nothing_changes(self):
        policy, stub = arm()
        policy.act({"base": math.nan, "elbow": "x"})
        self.assertEqual([s for s in stub.sent if s[0] == "move_joints"], [])

    def test_the_gripper_is_open_or_closed_and_not_repeated(self):
        policy, stub = arm()
        self.assertEqual(policy.set_gripper(80), 100.0)
        self.assertEqual(policy.set_gripper(90), 100.0)
        self.assertEqual(policy.set_gripper(10), 0.0)
        self.assertEqual([s for s in stub.sent if s[0] == "gripper"], [("gripper", True), ("gripper", False)])

    def test_an_unhomed_server_is_refused(self):
        with self.assertRaises(ArmError):
            DllPolicyArm(lambda: StubArm(homed=False)).connect()

    def test_close_sends_stop_and_closes_the_connection(self):
        policy, stub = arm()
        policy.close()
        policy.close()
        self.assertEqual(stub.sent[-1], ("stop",))
        self.assertTrue(stub.closed)

    def test_wrist_counts_and_millidegrees_agree_with_the_vendor_model(self):
        policy, stub = arm()
        policy.act({"pitch": H["pitch"] + 2.0})
        millideg = [s for s in stub.sent if s[0] == "move_joints"][-1][1]
        counts = motor_counts({"pitch": H["pitch"] + 2.0})
        joints = vendor_model.counts_to_joints([0, 0, 0, counts["wrist_motor_1"], counts["wrist_motor_2"]])
        self.assertEqual(millideg, [round(joints[j] / vendor_move.MILLIDEGREE_RADIANS) for j in vendor_model.JOINTS])


class PluginTests(unittest.TestCase):
    def test_the_plugin_config_has_a_backend_that_defaults_to_stack2(self):
        from lerobot_robot_scorbot.robot import ScorbotRobotConfig
        self.assertEqual(ScorbotRobotConfig().backend, "stack2")
        self.assertEqual(ScorbotRobotConfig(backend="dll").backend, "dll")

    def test_backend_dll_connects_through_dll_policy_arm(self):
        import tempfile
        from unittest import mock
        from lerobot_robot_scorbot.robot import ScorbotRobot, ScorbotRobotConfig
        with tempfile.TemporaryDirectory() as logs, mock.patch("scorbot.dll_policy_arm.DllPolicyArm") as made:
            robot = ScorbotRobot(ScorbotRobotConfig(backend="dll", real_arm_confirmed=True, dll_step_deg=4.0,
                                                    log_dir=logs))
            robot.connect()
            made.assert_called_once_with(step_deg=4.0)
            made.return_value.connect.assert_called_once_with()
            robot.disconnect()
            made.return_value.close.assert_called_once_with()

    def test_backend_dll_is_refused_in_simulation_and_unknown_backends_too(self):
        from lerobot_robot_scorbot.robot import ScorbotRobot, ScorbotRobotConfig
        for config in (ScorbotRobotConfig(backend="dll", simulate=True), ScorbotRobotConfig(backend="usb", simulate=True)):
            with self.subTest(backend=config.backend), self.assertRaises(ValueError):
                ScorbotRobot(config).connect()


if __name__ == "__main__":
    unittest.main()
