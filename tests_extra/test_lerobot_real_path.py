"""The LeRobot plugin's real-arm branch through the real legacy USB workers, on DryLink's fake controller.

``simulate=true`` swaps out ``openScorbot`` entirely, so the other plugin tests never run the code that talks
to the arm. Here only ``Scorbot._open_link`` is replaced: the handshake, worker threads, vendor Home, stream
and gripper are the ones a real session uses. No USB is opened. Says nothing about the real controller's timing.
"""

from contextlib import ExitStack
from importlib.util import find_spec
import json
from pathlib import Path
import sys
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "plugins" / "lerobot_robot_scorbot"))
sys.path.insert(0, str(ROOT))

from lerobot_robot_scorbot import ScorbotRobot, ScorbotRobotConfig  # noqa: E402
from lerobot_robot_scorbot import robot as plugin  # noqa: E402
from scorbot import ScorbotError  # noqa: E402
from scorbot.dry_link import DryScorbot  # noqa: E402
from scorbot.streaming import StreamRefused  # noqa: E402

FRAME_S = 0.1       # 10 fps, as in the docs' record commands
JOINTS = ("base.pos", "shoulder.pos", "elbow.pos", "pitch.pos", "roll.pos")
MOTORS_OFF = b"\x42\xff\x00"


@unittest.skipUnless(find_spec("usb") and find_spec("ruckig"), "needs PyUSB and the planning extra")
class LeRobotRealPathTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(mock.patch.object(plugin, "Scorbot", self.dry_scorbot))
        extra = {"calibration_dir": self.folder / "cal"} if find_spec("lerobot") else {}
        self.robot = ScorbotRobot(ScorbotRobotConfig(
            simulate=False, real_arm_confirmed=True, log_dir=self.folder / "logs", **extra))
        self.addCleanup(self.robot.disconnect)
        # Home and the handshake at desk speed; the stream and the gripper then run at their real pace.
        with ExitStack() as fast, self.assertLogs(plugin.__name__, "WARNING"):    # no calibration file
            self.fast = fast
            self.robot.connect()
        self.home = self.robot.get_observation()

    def dry_scorbot(self, *, transport, **kwargs):
        self.dry = DryScorbot(latency_ms=1, **kwargs)
        clock = SimpleNamespace(sleep=lambda seconds: time.sleep(0), monotonic=time.monotonic)
        for name in ("libdef", "libcomm"):
            self.fast.enter_context(mock.patch.object(self.dry._legacy(name), "time", clock))
        return self.dry

    def counts(self):
        return [self.dry.dry_link.plant.reported(n) for n in range(6)]

    def drive(self, goal, frames):
        for _ in range(frames):
            started = time.monotonic()
            self.robot.get_observation()
            self.robot.send_action(dict(goal))      # it writes what it sent into the dict, as LeRobot expects
            time.sleep(max(0.0, FRAME_S - (time.monotonic() - started)))

    def events(self):
        log, = (self.folder / "logs").glob("*.jsonl")
        return [json.loads(line)["event"] for line in log.read_text(encoding="utf-8").splitlines()]

    def test_five_joints_and_the_gripper_move_and_the_motors_end_off(self):
        self.assertEqual(self.counts(), [0] * 6)
        # Away from the shoulder's near limit; no two of these cancel on a coupled motor.
        goal = {**self.home, "base.pos": 2.0, "shoulder.pos": self.home["shoulder.pos"] - 2,
                "elbow.pos": self.home["elbow.pos"] + 4, "pitch.pos": self.home["pitch.pos"] + 1, "roll.pos": 1.0}
        self.drive(goal, 20)
        measured = self.robot.get_observation()
        for joint in JOINTS:
            self.assertAlmostEqual(measured[joint], goal[joint], delta=0.1, msg=joint)
        self.assertTrue(all(self.counts()[:5]), self.counts())      # each arm motor really moved
        self.assertEqual(self.robot.send_action({**goal, "gripper.pos": 100.0})["gripper.pos"], 100.0)
        self.assertGreater(self.robot.get_observation()["gripper.pos"], 95)
        self.robot.send_action({**goal, "gripper.pos": 0.0})
        self.assertLess(self.robot.get_observation()["gripper.pos"], 5)
        self.drive({**self.home, "gripper.pos": 0.0}, 5)            # the stream carries on after the gripper
        self.robot.disconnect()
        self.assertTrue(any(packet[4:7] == MOTORS_OFF for packet in self.dry.dry_link.sent[-60:]))
        self.assertFalse([event for event in self.events() if "fault" in event])

    def test_a_lost_link_ends_the_session_and_leaves_no_arm_to_command(self):
        self.drive({**self.home, "base.pos": 2.0}, 3)
        self.dry.dry_link.endpoint_out.write = mock.Mock(side_effect=OSError("cable pulled"))
        with self.assertRaises((ScorbotError, StreamRefused)):
            self.drive({**self.home, "base.pos": 2.0}, 20)
        self.assertFalse(self.robot.is_connected)
        with self.assertRaises(ConnectionError):
            self.robot.send_action(self.home)


if __name__ == "__main__":
    unittest.main()
