"""plugins/lerobot_robot_scorbot (Stack 2, real-arm opt-in patched to simulator) and examples/lerobot_sim_check.py.

Pure parts run everywhere: feature dicts, the real-arm refusal, the teleoperator maps, the record command. A drive
on the simulated controller runs where Ruckig is installed (the stand-in base class without lerobot). The checks
against a real lerobot run only where lerobot is importable; the full record and replay is the example, by hand.
"""

import atexit
from contextlib import ExitStack
from importlib.util import find_spec
import json
import math
from pathlib import Path
import sys
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "plugins" / "lerobot_robot_scorbot"))
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT))

from scorbot import source_model  # noqa: E402
from examples import lerobot_sim_check  # noqa: E402
from lerobot_robot_scorbot import robot as plugin  # noqa: E402
from lerobot_robot_scorbot import REAL_ARM_REFUSED, ScorbotRobot, ScorbotRobotConfig  # noqa: E402
from lerobot_robot_scorbot.teleop_map import (  # noqa: E402
    DEFAULT_SCRIPT, check_limits, home, keys_to_target, parse_script, script_walk, step_toward, to_action)
from test_calibration_load import copy as calibration_data  # noqa: E402

KEYS = ("base.pos", "shoulder.pos", "elbow.pos", "pitch.pos", "roll.pos", "gripper.pos")
HOME_OBS = {**{j + ".pos": source_model.HOME_ANGLES[j] for j in source_model.JOINTS}, "gripper.pos": 0.0}
HAVE_LEROBOT = find_spec("lerobot") is not None




def sim_config(tmp, *, simulate=True, **kw):
    extra = {"calibration_dir": Path(tmp) / "cal"} if HAVE_LEROBOT else {}
    return ScorbotRobotConfig(simulate=simulate, log_dir=Path(tmp) / "logs", **extra, **kw)


class RobotShapeTests(unittest.TestCase):
    def test_the_real_arm_is_refused(self):
        with self.assertRaises(ValueError) as caught:
            ScorbotRobot(ScorbotRobotConfig())
        self.assertEqual(str(caught.exception), REAL_ARM_REFUSED)
        self.assertFalse(ScorbotRobotConfig().simulate)
        self.assertFalse(ScorbotRobotConfig().real_arm_confirmed)

    def test_features_are_five_joints_in_degrees_and_the_gripper(self):
        with tempfile.TemporaryDirectory() as tmp:
            robot = ScorbotRobot(sim_config(tmp))
        self.assertEqual(robot.action_features, dict.fromkeys(KEYS, float))
        self.assertEqual(robot.observation_features, dict.fromkeys(KEYS, float))
        self.assertEqual(robot.name, "scorbot_sim")
        self.assertFalse(robot.is_connected)
        self.assertTrue(robot.is_calibrated)

    def test_not_connected_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            robot = ScorbotRobot(sim_config(tmp))
        with self.assertRaises(ConnectionError):
            robot.get_observation()
        with self.assertRaises(ConnectionError):
            robot.send_action(dict.fromkeys(KEYS, 0.0))
        robot.disconnect()      # nothing to close


class CalibrationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.hardware = self.enterContext(mock.patch.object(plugin, "Scorbot", wraps=plugin.Scorbot))
        self.connect = self.enterContext(mock.patch.object(plugin.PolicyArm, "connect", autospec=True))
        self.enterContext(mock.patch.object(plugin.PolicyArm, "close", autospec=True))

    def robot(self, *, simulate=False, **config):
        robot = ScorbotRobot(sim_config(self.tmp, simulate=simulate, real_arm_confirmed=True, **config))
        self.addCleanup(robot.disconnect)
        return robot

    def calibration_path(self):
        path = self.tmp / "calibration.json"
        path.write_text(json.dumps(calibration_data(home_count=0)), encoding="utf-8")
        return str(path)

    def test_real_without_calibration_connects_and_warns_once(self):
        robot = self.robot()
        with self.assertLogs(plugin.__name__, level="WARNING") as logs:
            robot.connect()
        self.connect.assert_called_once()
        self.assertFalse(robot.is_calibrated)
        self.assertEqual(robot.calibration_source_sha256, "none")
        self.assertEqual(len(logs.output), 1)
        self.assertIn("vendor priors", logs.output[0])
        self.assertIn("unmeasured", logs.output[0])

    def test_real_loads_calibration_for_its_robot_id(self):
        path = self.calibration_path()
        robot = self.robot(robot_id="arm-1", calibration_path=path)
        self.assertFalse(robot.is_calibrated)
        robot.connect()
        self.hardware.assert_called_once()
        self.assertEqual(self.hardware.call_args.kwargs["calibration_path"], path)
        self.assertTrue(robot.is_calibrated)
        self.assertEqual(robot.calibration_source_sha256, "a" * 64)
        if HAVE_LEROBOT:
            self.assertFalse(robot.calibration_fpath.exists())

    def test_real_rejects_calibration_for_another_robot_before_connect(self):
        robot = self.robot(robot_id="other", calibration_path=self.calibration_path())
        with self.assertRaisesRegex(ValueError, "robot ID"):
            robot.connect()
        self.connect.assert_not_called()
        self.assertFalse(robot.is_calibrated)

    def test_sim_passes_calibration_to_its_controller(self):
        path = self.calibration_path()
        robot = self.robot(simulate=True, robot_id="arm-1", calibration_path=path)
        self.assertTrue(robot.is_calibrated)
        with mock.patch.object(plugin, "SimulatedScorbot", wraps=plugin.SimulatedScorbot) as sim:
            robot.connect()
        self.assertEqual(sim.call_args.kwargs["calibration_path"], path)
        self.assertTrue(robot.is_calibrated)

    def test_calibrate_prints_procedure_and_fit_command_without_motion(self):
        robot = self.robot()
        arm = mock.Mock()
        with mock.patch.object(robot, "_arm", arm), mock.patch("builtins.print") as output:
            robot.calibrate()
        self.assertEqual(arm.mock_calls, [])
        self.hardware.assert_not_called()
        output.assert_called_once()
        message = output.call_args.args[0]
        for hint in ("docs/lab/PHYSICAL_CALIBRATION.md", "D1", "D3", "scorbot analyze fit-calibration"):
            self.assertIn(hint, message)


class RealArmGateTests(unittest.TestCase):
    def test_connect_rechecks_the_opt_in_before_hardware(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(plugin, "Scorbot") as hardware:
            config = sim_config(tmp)
            robot = ScorbotRobot(config)
            self.addCleanup(robot.disconnect)
            config.simulate = False
            with self.assertRaisesRegex(ValueError, "real_arm_confirmed"):
                robot.connect()
            hardware.assert_not_called()


@unittest.skipUnless(find_spec("ruckig"), "needs the planning extra")
class RealArmCleanupTests(unittest.TestCase):
    def setUp(self):
        from scorbot import SimulatedScorbot
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.hardware = self.stack.enter_context(mock.patch.object(plugin, "Scorbot",
                                                            side_effect=SimulatedScorbot))
        self.atexit = self.stack.enter_context(mock.patch.object(plugin, "atexit"))
        self.register = self.atexit.register
        self.unregister = self.atexit.unregister
        config = sim_config(self.tmp.name, real_arm_confirmed=True, speed_pct=30, step_limit="speed")
        config.simulate = False
        self.robot = ScorbotRobot(config)
        self.addCleanup(self.robot.disconnect)

    def connect(self):
        self.robot.connect()
        self.hardware.assert_called_once()
        self.assertEqual(self.hardware.call_args.kwargs["robot_id"], self.robot.config.robot_id)
        self.assertEqual(self.hardware.call_args.kwargs["transport"], "auto")   # Intelitek's driver first
        self.assertEqual(self.robot.name, "scorbot")
        self.assertEqual((self.robot._arm.speed_pct, self.robot._arm.step_limit, self.robot._arm.wrist),
                         (30, "speed", True))
        controller = self.robot._arm.robot
        self.assertTrue(controller.sim.motors_on)
        self.disable = self.stack.enter_context(mock.patch.object(controller, "disable", wraps=controller.disable))
        self.register.assert_called_once_with(self.robot.disconnect)
        self.exit_cleanup = self.robot.disconnect
        return controller

    def assert_stopped_once(self, controller):
        self.exit_cleanup()
        self.robot.disconnect()
        self.disable.assert_called_once_with()
        self.assertFalse(controller.sim.motors_on)
        self.assertFalse(self.robot.is_connected)
        self.unregister.assert_called_once_with(self.exit_cleanup)

    def test_real_class_atexit_and_disconnect_disable_exactly_once(self):
        controller = self.connect()
        self.exit_cleanup()
        self.assert_stopped_once(controller)

    def test_disconnect_then_atexit_disable_exactly_once(self):
        controller = self.connect()
        self.robot.disconnect()
        self.assert_stopped_once(controller)

    def test_a_foreign_atexit_registration_does_not_confuse_the_hook_check(self):
        from scorbot import SimulatedScorbot
        stub = mock.Mock()
        self.addCleanup(atexit.unregister, stub)

        def make_controller(**kwargs):
            controller = SimulatedScorbot(**kwargs)
            atexit.register(stub)
            return controller

        self.hardware.side_effect = make_controller
        controller = self.connect()
        self.assert_stopped_once(controller)
        stub.assert_not_called()

    def test_real_path_teleop_steps_move_base_then_stop(self):
        """The lab teleop path end to end, real classes, simulated controller: home, base to 2 degrees at 10 fps, off."""
        controller = self.connect()
        self.assertTrue(controller._homed)
        target, deadline = 2.0, time.monotonic() + 10
        while self.robot.get_observation()["base.pos"] < target - 0.2 and time.monotonic() < deadline:
            sent = self.robot.send_action({"base.pos": target})["base.pos"]    # 10 fps, as lerobot-record
            self.assertLessEqual(sent, target)
            time.sleep(0.1)
        self.assertGreater(self.robot.get_observation()["base.pos"], target - 0.2)
        self.robot.disconnect()
        self.disable.assert_called_once_with()
        self.assertFalse(controller.sim.motors_on)

    def assert_operation_stops(self, source, error):
        controller = self.connect()
        if source == "camera":
            camera = mock.Mock(is_connected=True)
            camera.async_read.side_effect = error
            camera.disconnect.side_effect = RuntimeError("cleanup fault")
            self.robot.cameras = {"front": camera}
            operation = self.robot.get_observation
            patch = mock.patch.object(self.robot._arm, "observe", return_value={})
        else:
            operation = (self.robot.get_observation if source == "observe"
                         else lambda: self.robot.send_action({"base.pos": 0.1}))
            patch = mock.patch.object(self.robot._arm, source, side_effect=error)
        with patch, self.assertRaises(type(error)) as caught:
            operation()
        self.assertIs(caught.exception, error)
        self.assert_stopped_once(controller)

    def test_observation_error_stops_without_masking(self):
        self.assert_operation_stops("observe", RuntimeError("loop fault"))

    def test_action_interrupt_stops_without_masking(self):
        self.assert_operation_stops("act", KeyboardInterrupt())

    def test_camera_error_stops_even_when_camera_cleanup_raises(self):
        self.assert_operation_stops("camera", RuntimeError("camera fault"))

    def test_failed_camera_connect_stops_and_cleans_other_cameras(self):
        first = mock.Mock(spec=["is_connected", "connect", "disconnect"], is_connected=True)
        first.connect.side_effect = KeyboardInterrupt
        first.disconnect.side_effect = RuntimeError("camera cleanup fault")
        second = mock.Mock(spec=["is_connected", "connect", "disconnect"], is_connected=True)
        self.robot.cameras = {"first": first, "second": second}
        with self.assertRaises(KeyboardInterrupt):
            self.robot.connect()
        first.disconnect.assert_called_once_with()
        second.disconnect.assert_called_once_with()
        self.assertFalse(self.robot.is_connected)

    def test_interrupt_during_home_unwinds_and_motors_end_off(self):
        from scorbot import SimulatedScorbot
        controller = SimulatedScorbot(log_path=Path(self.tmp.name) / "home-fault.jsonl")
        self.hardware.side_effect = None
        self.hardware.return_value = controller
        with mock.patch.object(controller, "vendor_home", side_effect=KeyboardInterrupt), \
                mock.patch.object(controller, "disable", wraps=controller.disable) as disable:
            with self.assertRaises(KeyboardInterrupt):
                self.robot.connect()
            self.robot.disconnect()
            disable.assert_called_once_with()
        self.assertFalse(controller.sim.motors_on)
        self.assertFalse(self.robot.is_connected)
        self.register.assert_called_once_with(self.robot.disconnect)
        self.unregister.assert_called_once_with(self.robot.disconnect)

    def test_arm_close_error_never_raises_or_repeats_cleanup(self):
        controller = self.connect()
        arm = self.robot._arm
        close = arm.close
        def fail_after_close():
            close()
            raise KeyboardInterrupt
        with mock.patch.object(arm, "close", side_effect=fail_after_close) as closer:
            self.robot.disconnect()
            self.assert_stopped_once(controller)
            closer.assert_called_once_with()


@unittest.skipUnless(find_spec("ruckig"), "needs the planning extra")
class SimDriveTests(unittest.TestCase):
    def test_configured_speed_reaches_policy_arm_and_stream(self):
        with tempfile.TemporaryDirectory() as tmp:
            robot = ScorbotRobot(sim_config(tmp, speed_pct=60))
            with mock.patch.object(plugin.SimulatedScorbot, "start_stream", autospec=True,
                                   side_effect=plugin.SimulatedScorbot.start_stream) as start:
                robot.connect()
                try:
                    self.assertEqual(robot._arm.speed_pct, 60)
                    self.assertEqual(start.call_args.kwargs["speed_fraction"], 0.6)
                finally:
                    robot.disconnect()

    def test_the_twin_receives_counts_and_gripper_from_the_same_observation(self):
        with tempfile.TemporaryDirectory() as tmp:
            robot = ScorbotRobot(sim_config(tmp, cameras={}))
            robot.connect()
            try:
                robot._scene = mock.Mock()
                for gripper_pct in (0.0, 100.0):
                    with self.subTest(gripper_pct=gripper_pct):
                        if gripper_pct:
                            robot.send_action({"gripper.pos": gripper_pct})
                        robot._scene.reset_mock()
                        with mock.patch.object(robot._arm, "observe", wraps=robot._arm.observe) as observed:
                            obs = robot.get_observation()
                        observed.assert_called_once_with(gripper=True)
                        self.assertAlmostEqual(obs["gripper.pos"], gripper_pct, delta=1.0)
                        robot._scene.set_angles.assert_called_once_with(
                            [obs[k] for k in KEYS[:5]], obs["gripper.pos"])
            finally:
                robot.disconnect()

    def test_connect_observe_act_disconnect(self):
        with tempfile.TemporaryDirectory() as tmp:
            robot = ScorbotRobot(sim_config(tmp))
            robot.connect()
            try:
                h = HOME_OBS
                self.assertEqual(robot.get_observation(), h)
                sent = robot.send_action({"base.pos": 90.0, "shoulder.pos": h["shoulder.pos"] - 0.25,   # elbow left out
                                          "pitch.pos": h["pitch.pos"] - 3.0, "roll.pos": 0.1})
                want = {**h, "base.pos": 0.5, "shoulder.pos": h["shoulder.pos"] - 0.25,
                        "pitch.pos": h["pitch.pos"] - 0.5, "roll.pos": 0.1}
                self.assertEqual(sent.keys(), want.keys())
                for key in want:
                    self.assertAlmostEqual(sent[key], want[key], places=9, msg=key)
                self.assertEqual(robot._arm._stream.core.motors[3:], ("wrist_motor_1", "wrist_motor_2"))
                with self.assertRaises(RuntimeError):
                    robot.connect()
            finally:
                robot.disconnect()
            self.assertFalse(robot.is_connected)
            robot.disconnect()

    def test_gripper_threshold_no_op_and_restart(self):
        with tempfile.TemporaryDirectory() as tmp:
            robot = ScorbotRobot(sim_config(tmp))
            robot.connect()
            try:
                arm = robot._arm
                stream = arm._stream
                self.assertEqual(robot.get_observation()["gripper.pos"], 0.0)
                self.assertEqual(robot.send_action({"gripper.pos": 49.0})["gripper.pos"], 0.0)
                self.assertEqual(robot.send_action({"base.pos": 0.2})["gripper.pos"], 0.0)  # missing: hold
                self.assertIs(arm._stream, stream)
                sent = robot.send_action({"base.pos": 0.5, "gripper.pos": 73.0})
                self.assertEqual((sent["gripper.pos"], sent["base.pos"]), (100.0, 0.5))
                self.assertIsNot(arm._stream, stream)
                self.assertIs(arm.robot._stream, arm._stream)       # streaming again after the move
                self.assertAlmostEqual(robot.get_observation()["gripper.pos"], 100.0, delta=1.0)
                stream = arm._stream
                self.assertEqual(robot.send_action({"gripper.pos": 100.0})["gripper.pos"], 100.0)
                self.assertIs(arm._stream, stream)                  # unchanged: no move
                self.assertEqual(robot.send_action({"gripper.pos": 0.0})["gripper.pos"], 0.0)
                self.assertAlmostEqual(robot.get_observation()["gripper.pos"], 0.0, delta=1.0)
            finally:
                robot.disconnect()

    def test_a_fault_during_the_gripper_move_disconnects_and_stops(self):
        from unittest import mock
        from scorbot import ScorbotError
        from scorbot.robot import MotionStopped
        for error in (ScorbotError("test fault"), MotionStopped("test stop", state=None, started=True)):
            with self.subTest(error=type(error).__name__), tempfile.TemporaryDirectory() as tmp:
                robot = ScorbotRobot(sim_config(tmp))
                robot.connect()
                scorbot = robot._arm.robot
                with mock.patch.object(scorbot, "move_gripper", side_effect=error):
                    with self.assertRaises(type(error)):
                        robot.send_action({"gripper.pos": 100.0})
                self.assertFalse(robot.is_connected)
                self.assertIsNone(robot._arm)
                self.assertIsNone(scorbot._stream)
                self.assertFalse(scorbot.sim.motors_on)

    def test_connect_runs_the_vendor_home(self):
        from scorbot.vendor_home_source import VENDOR_HOME_ORDER
        with tempfile.TemporaryDirectory() as tmp:
            robot = ScorbotRobot(sim_config(tmp))
            robot.connect()
            try:
                orders = [c[0] for c in robot._arm.robot.sim.commands]
                self.assertIn(VENDOR_HOME_ORDER, orders)
                self.assertNotIn([18, 1, 1], robot._arm.robot.sim.commands)     # the legacy Home
            finally:
                robot.disconnect()

    def test_the_config_speed_reaches_the_arm(self):
        with tempfile.TemporaryDirectory() as tmp:
            robot = ScorbotRobot(sim_config(tmp, speed_pct=80))
            robot.connect()
            try:
                self.assertEqual(robot._arm.speed_pct, 80)
                self.assertEqual(robot._arm.step_limit, "fixed")
            finally:
                robot.disconnect()

    def test_the_config_step_limit_reaches_the_arm(self):
        with tempfile.TemporaryDirectory() as tmp:
            robot = ScorbotRobot(sim_config(tmp, step_limit="speed"))
            robot.connect()
            try:
                self.assertEqual(robot._arm.step_limit, "speed")
            finally:
                robot.disconnect()


@unittest.skipUnless(find_spec("ruckig"), "needs the planning extra")
class RecordedActionTests(unittest.TestCase):
    """#280: lerobot-record 0.7.0 records the dict it passed to send_action, read after the call."""

    def test_a_30_deg_s_sweep_records_the_sent_action_and_counts_clamps(self):
        with tempfile.TemporaryDirectory() as tmp:
            robot = ScorbotRobot(sim_config(tmp))
            robot.connect()
            try:
                small = {**HOME_OBS, "base.pos": 0.1}
                robot.send_action(small)
                self.assertEqual((robot.last_clamped, robot.clamped_frames), ((), 0))
                t0, frames = time.perf_counter(), 30
                for i in range(1, frames + 1):
                    asked = {**HOME_OBS, "base.pos": 0.1 + 30.0 * i / 30}
                    goal = asked["base.pos"]
                    sent = robot.send_action(asked)
                    self.assertEqual(asked, sent)        # what the dataset records is what the arm was sent
                    self.assertEqual(robot.last_clamped, ("base.pos",) if sent["base.pos"] != goal else ())
                    time.sleep(max(0.0, t0 + i / 30 - time.perf_counter()))
                self.assertGreater(robot.clamped_frames, 0)
                self.assertLessEqual(robot.clamped_frames, frames)
            finally:
                robot.disconnect()


class RecordWrapperTests(unittest.TestCase):
    """plugins/.../record.py against a stand-in lerobot_record (the real one runs in examples/lerobot_sim_check.py)."""

    def stub(self, same_dict=True):
        calls = []
        record_mod = SimpleNamespace(record_loop=lambda **kw: calls.append(kw) or kw["robot"].bump(),
                                     main=lambda: calls.append("main"))
        processors = SimpleNamespace(make_default_processors=lambda: (
            (lambda t: t[0]), (lambda t: t[0] if same_dict else dict(t[0])), None))
        modules = {"lerobot": SimpleNamespace(), "lerobot.scripts": SimpleNamespace(lerobot_record=record_mod),
                   "lerobot.scripts.lerobot_record": record_mod, "lerobot.processor": processors}
        self.enterContext(mock.patch.dict(sys.modules, modules))
        from lerobot_robot_scorbot import record
        return record, record_mod, calls

    def test_each_recorded_episode_logs_its_clamp_count(self):
        record, record_mod, calls = self.stub()
        robot = SimpleNamespace(clamped_frames=4, calibration_source_sha256="a" * 64)
        robot.bump = lambda: setattr(robot, "clamped_frames", robot.clamped_frames + 3)
        self.enterContext(mock.patch.object(record_mod, "record_loop", record_mod.record_loop))
        record.main()
        self.assertEqual(calls, ["main"])
        with self.assertLogs(level="INFO") as logs:
            record_mod.record_loop(robot=robot, dataset=SimpleNamespace(meta=SimpleNamespace(total_episodes=2)))
            record_mod.record_loop(robot=robot)                 # the reset phase records nothing: no line
        self.assertEqual(len(logs.output), 1)
        self.assertIn("scorbot: episode 2: 3 clamped frames", logs.output[0])   # the audit reads this line
        self.assertIn(f"calibration_source_sha256={'a' * 64}", logs.output[0])

    def test_a_lerobot_that_copies_the_action_is_refused(self):
        record, _, calls = self.stub(same_dict=False)
        with self.assertRaises(RuntimeError):
            record.main()
        self.assertEqual(calls, [])


class TeleopMapTests(unittest.TestCase):
    def test_each_joint_key_steps_exactly_its_motor_in_either_case(self):
        from lerobot_robot_scorbot.teleop_map import JOINT_KEYS, keys_to_target
        bindings = {"a": ("base", 1), "d": ("base", -1),
                    "s": ("shoulder", 1), "w": ("shoulder", -1),
                    "k": ("elbow", 1), "i": ("elbow", -1),
                    "t": ("pitch", 1), "g": ("pitch", -1),
                    "l": ("roll", 1), "j": ("roll", -1)}
        self.assertEqual(JOINT_KEYS, bindings)
        for key, (motor, sign) in bindings.items():
            for raw in (key, key.upper()):
                with self.subTest(key=raw):
                    start = home()
                    self.assertEqual(keys_to_target([raw], start, 0.5), {**home(), motor: home()[motor] + sign * 0.5})
                    self.assertEqual(start, home())

    def test_pitch_and_roll_keys_step_and_repeated_presses_accumulate(self):
        from lerobot_robot_scorbot.teleop_map import keys_to_target
        target = home()
        for _ in range(3):
            target = keys_to_target(iter(["t", "j"]), target, 0.5)
        want = {**home(), "pitch": home()["pitch"] + 1.5, "roll": -1.5}
        self.assertEqual(target.keys(), want.keys())
        for key in want:
            self.assertAlmostEqual(target[key], want[key], places=9)

    def test_duplicate_joint_keys_still_move_at_most_one_step(self):
        from lerobot_robot_scorbot.teleop_map import keys_to_target
        self.assertEqual(keys_to_target(["a", "A", "a"], home(), 0.5), {**home(), "base": 0.5})

    def test_the_gripper_keys_open_close_and_hold(self):
        from lerobot_robot_scorbot.teleop_map import keys_to_target
        for held in (0.0, 37.0, 100.0):
            for pressed, want in ((["o"], 100.0), (["c"], 0.0), ([], held), (["o", "c"], held)):
                with self.subTest(held=held, pressed=pressed):
                    start = {**home(), "gripper": held}
                    self.assertEqual(keys_to_target(pressed, start, 0.5), {**home(), "gripper": want})
                    self.assertEqual(start, {**home(), "gripper": held})

    def test_unbound_record_and_invalid_keys_hold_without_mutating_the_target(self):
        from lerobot_robot_scorbot.teleop_map import RECORD_KEYS, keys_to_target
        start = {"base": 1.0, "shoulder": 0.0, "elbow": -1.0, "pitch": 0.5, "roll": -0.5, "gripper": 100.0}
        snapshot = dict(start)
        fake_right = mock.Mock(name="Key.right")
        fake_right.name = "right"
        for pressed in ([], ["x", "up", "down", "shift", "ctrl"], list(RECORD_KEYS),
                        [key.upper() for key in RECORD_KEYS], [fake_right, None, 5]):
            with self.subTest(pressed=pressed):
                self.assertEqual(keys_to_target(pressed, start, 0.5), snapshot)
                self.assertEqual(start, snapshot)

    def test_bindings_are_lowercase_letters_disjoint_from_record_controls(self):
        from lerobot_robot_scorbot.teleop_map import GRIPPER_KEYS, JOINT_KEYS, RECORD_KEYS
        self.assertEqual(GRIPPER_KEYS, {"o": 100.0, "c": 0.0})
        self.assertIsInstance(RECORD_KEYS, frozenset)
        self.assertEqual(RECORD_KEYS, frozenset({"right", "left", "esc", "n", "r", "q"}))
        bindings = set(JOINT_KEYS) | set(GRIPPER_KEYS)
        self.assertTrue(bindings.isdisjoint(RECORD_KEYS))
        self.assertTrue(all(len(key) == 1 and "a" <= key <= "z" for key in bindings))

    def test_opposite_keys_cancel(self):
        from lerobot_robot_scorbot.teleop_map import keys_to_target
        start = {**dict.fromkeys(home(), 1.0), "gripper": 37.0}
        for pressed in (["a", "d"], ["s", "w"], ["k", "i"], ["t", "g"], ["l", "j"],
                        list("adswkitglj")):
            with self.subTest(pressed=pressed):
                self.assertEqual(keys_to_target(pressed, start, 0.5), start)

    def test_key_name_normalizes_letters_named_keys_and_invalid_values(self):
        from lerobot_robot_scorbot.teleop_map import key_name
        fake_up = mock.Mock()
        fake_up.name = "up"
        for raw, want in (("A", "a"), (fake_up, "up"), ("RIGHT", "right"), ("", ""), (None, None), (5, None)):
            with self.subTest(raw=raw):
                self.assertEqual(key_name(raw), want)

    def test_action_keys(self):
        self.assertEqual(tuple(to_action(home())), KEYS)

    def test_limits(self):
        for step in (0, 0.6, math.nan, math.inf, True):
            with self.subTest(step=step), self.assertRaises(ValueError):
                check_limits(step)
        check_limits(0.5)
        check_limits(0.1)

    def test_scripts(self):
        self.assertEqual(parse_script(DEFAULT_SCRIPT)[-1], home())
        self.assertEqual(parse_script("-170,0,0,0,400")[0]["roll"], 400)
        self.assertEqual(parse_script(" 1, -0.5 ,2 "),
                         [{"base": 1.0, "shoulder": -0.5, "elbow": 2.0, "pitch": home()["pitch"], "roll": 0.0,
                           "gripper": 0.0}])
        self.assertEqual(parse_script("1,-0.5,2,0.5,-1"),
                         [{"base": 1.0, "shoulder": -0.5, "elbow": 2.0, "pitch": 0.5, "roll": -1.0,
                           "gripper": 0.0}])
        self.assertEqual(parse_script("0,0,0,0,0,100")[0]["gripper"], 100.0)
        for text in ("", "1,2", "1,2,3,4", "1,2,3,4,5,6,7", "a,0,0", "nan,0,0",
                     "0,0,0,0,0,101", "0,0,0,0,0,-1", "0,0,0,0,0,nan",
                     "1,0,0;;0,0,0"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                parse_script(text)

    def test_the_walk_moves_one_step_per_call_and_visits_every_waypoint(self):
        waypoints = parse_script(DEFAULT_SCRIPT)
        walk = script_walk(waypoints, 0.5)
        last, visited = home(), []
        for _ in range(40):
            target = next(walk)
            self.assertTrue(all(abs(target[m] - last[m]) <= 0.5 + 1e-9 for m in target if m != "gripper"))
            if target in waypoints and target not in visited:
                visited.append(target)
            last = target
        self.assertEqual(len(visited), len(waypoints))

    def test_step_toward_stops_at_the_goal(self):
        self.assertEqual(step_toward(home(), {"base": 0.2}, 0.5)["base"], 0.2)

    def test_step_toward_sets_the_gripper_at_once(self):
        target = step_toward(home(), {"base": 2.0, "gripper": 100.0}, 0.5)
        self.assertEqual((target["base"], target["gripper"]), (0.5, 100.0))
        self.assertEqual(step_toward(target, {"base": 2.0}, 0.5)["gripper"], 100.0)


class CheckCommandTests(unittest.TestCase):
    def test_the_record_command_is_simulated_local_and_unattended(self):
        args = lerobot_sim_check.command("ds", "scratch")
        for flag in ("--robot.type=scorbot", "--robot.simulate=true", "--dataset.push_to_hub=false",
                     "--teleop.type=scorbot_joint_scripted", "--dataset.video=false"):
            self.assertIn(flag, args)
        self.assertFalse([a for a in args if "push_to_hub=true" in a or "cameras" in a or "keys" in a])
        self.assertEqual(lerobot_sim_check.env()["HF_HUB_OFFLINE"], "1")

    def test_the_script_ends_at_home(self):
        self.assertEqual(parse_script(lerobot_sim_check.SCRIPT)[-1], home())


class ReplayCheckTests(unittest.TestCase):
    def replay(self, recorded_base, replayed_base):
        states = [[base, 0.0, 0.0, 0.0, 0.0, 0.0] for base in recorded_base]
        observations = [dict(zip(KEYS, [base, 0.0, 0.0, 0.0, 0.0, 0.0])) for base in replayed_base]
        action = [0.5, 0.0, 0.0, 0.0, 0.0, 0.0]
        robot = mock.Mock()
        robot.get_observation.side_effect = lambda: observations[robot.send_action.call_count]
        with mock.patch.object(lerobot_sim_check, "rows", return_value=[(0, state, action) for state in states]), \
                mock.patch.object(lerobot_sim_check, "make", return_value=robot), \
                mock.patch.object(lerobot_sim_check.time, "sleep"):
            try:
                lerobot_sim_check.check_replay(None, "scratch")
            finally:
                robot.disconnect.assert_called_once_with()
        return robot

    def test_replay_reads_one_observation_before_each_action(self):
        robot = self.replay([0.0, 0.5], [0.0, 0.5])
        self.assertEqual(robot.get_observation.call_count, 2)
        self.assertEqual([call[0] for call in robot.method_calls],
                         ["connect", "get_observation", "send_action", "get_observation", "send_action", "disconnect"])

    def test_replay_allows_different_progress_toward_the_same_previous_action(self):
        self.replay([0.0, 0.1], [0.0, 0.5])

    def test_replay_still_rejects_observations_too_far_from_the_previous_action(self):
        with self.assertRaisesRegex(AssertionError, "replayed observations lag actions"):
            self.replay([0.0, 2.1], [0.0, 2.1])


class FloatLike:
    """What a 0-d tensor or numpy scalar looks like to the boundary: not an int or float, but has __float__."""
    def __init__(self, value):
        self.value = value

    def __float__(self):
        return float(self.value)


class SimTeleopLoopTests(unittest.TestCase):
    """The lerobot-record loop on the simulated robot: get_observation, the teleoperator's step, send_action."""
    STEP = 0.5

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.robot = ScorbotRobot(sim_config(tmp.name))
        self.robot.connect()
        self.addCleanup(self.robot.disconnect)
        self.target, self.sent = home(), {}

    def frame(self, held):
        """One loop pass with these keys held; returns the target the robot reports commanded."""
        self.robot.get_observation()
        self.target = keys_to_target(held, self.target, self.STEP, commanded=plugin.commanded_action())
        self.sent = self.robot.send_action(to_action(self.target))
        return self.sent

    def test_release_stops_the_commanded_target_within_a_frame(self):
        for _ in range(200):                # far longer than the arm can follow: the lead clamp binds
            self.frame({"a"})
        held = self.sent["base.pos"]
        self.assertGreater(held, 0.0)
        self.assertLess(held, 200 * self.STEP - 5, "the lead clamp never bound; the test proves nothing")
        for _ in range(5):
            self.assertEqual(self.frame(set())["base.pos"], held)
        self.assertEqual(self.target["base"], held)         # the teleoperator did not keep its own runaway target

    def test_a_refused_frame_does_not_grow_a_gap_and_other_joints_resume_at_once(self):
        arm = self.robot._arm
        with mock.patch.object(arm, "_vendor_target_problem", side_effect=lambda deg: deg["base"] > 2.0):
            for _ in range(100):            # base keeps asking past the vendor window; every frame is refused
                self.frame({"a"})
            edge = self.sent["base.pos"]
            self.assertLessEqual(edge, 2.0)
            before = self.sent["shoulder.pos"]
            self.assertEqual(self.frame({"s"})["shoulder.pos"], before + self.STEP)     # not frozen after release
            self.assertEqual(self.sent["base.pos"], edge)

    def test_no_commanded_target_yet_keeps_the_teleoperators_own_target(self):
        plugin._last_sent = None
        self.assertEqual(keys_to_target({"a"}, home(), 0.5, commanded=None)["base"], 0.5)


class ActionBoundaryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.robot = ScorbotRobot(sim_config(tmp.name))
        self.robot.connect()
        self.addCleanup(self.robot.disconnect)

    def send(self, base, gripper=0.0):
        self.robot.get_observation()
        return self.robot.send_action({**dict.fromkeys(KEYS, 0.0), "base.pos": base, "gripper.pos": gripper})

    def test_float_like_values_move_the_arm_like_plain_floats(self):
        sent = self.send(FloatLike(0.5), FloatLike(100.0))
        self.assertEqual(sent["base.pos"], 0.5)
        self.assertEqual(sent["gripper.pos"], 100.0)

    @unittest.skipUnless(find_spec("numpy"), "numpy is not in this environment")
    def test_numpy_float32_moves_the_arm_like_a_float(self):
        import numpy as np
        sent = self.send(np.float32(0.5), np.float32(100.0))
        self.assertEqual((sent["base.pos"], sent["gripper.pos"]), (0.5, 100.0))

    @unittest.skipUnless(find_spec("torch"), "torch is not in this environment")
    def test_a_0d_tensor_moves_the_arm_like_a_float(self):
        import torch
        sent = self.send(torch.tensor(0.5), torch.tensor(100.0))
        self.assertEqual((sent["base.pos"], sent["gripper.pos"]), (0.5, 100.0))

    def test_non_finite_values_are_refused_with_a_clear_error_and_the_arm_stays_connected(self):
        for bad in (math.nan, math.inf, FloatLike(math.nan)):
            with self.subTest(bad=bad), self.assertRaisesRegex(ValueError, r"base\.pos.*finite"):
                self.send(bad)
            self.assertTrue(self.robot.is_connected)
        with self.assertRaisesRegex(ValueError, r"gripper\.pos.*finite"):
            self.send(0.0, math.nan)

    def test_a_value_that_is_not_a_single_number_is_refused_with_a_clear_error(self):
        class Many:
            def __float__(self):
                raise TypeError("only length-1 arrays can be converted")
        with self.assertRaisesRegex(ValueError, r"base\.pos.*single number"):
            self.send(Many())

    def test_bool_and_missing_values_still_hold(self):
        self.assertEqual(self.send(True)["base.pos"], 0.0)          # PolicyArm's own check, not loosened
        self.robot.get_observation()
        sent = self.robot.send_action({"base.pos": 0.5})            # joints and gripper left out hold
        self.assertEqual((sent["base.pos"], sent["gripper.pos"]), (0.5, 0.0))


HAVE_TWIN = HAVE_LEROBOT and find_spec("mujoco") is not None and find_spec("ruckig") is not None
TWIN_TOL_DEG = 1e-9         # the twin is posed kinematically from the same counts: no physics lag


def twin_cameras(width=160, height=120):
    from lerobot_robot_scorbot.sim_cameras import ScorbotTwinCameraConfig
    return {name: ScorbotTwinCameraConfig(camera=name, width=width, height=height) for name in ("front", "wrist")}


@unittest.skipUnless(HAVE_TWIN, "needs lerobot, mujoco and ruckig (the LeRobot venv)")
class TwinCameraTests(unittest.TestCase):
    def test_the_twin_render_shows_the_jaw_at_the_observed_gripper_pos(self):
        import numpy as np
        from scorbot import mujoco_twin
        with tempfile.TemporaryDirectory() as tmp:
            robot = ScorbotRobot(sim_config(tmp, cameras=twin_cameras()))
            robot.connect()
            try:
                closed = robot.get_observation()
                self.assertAlmostEqual(closed["gripper.pos"], 0.0, delta=1.0)
                for name in mujoco_twin.JAW_JOINTS:
                    self.assertAlmostEqual(robot._scene.data.joint(name).qpos[0],
                                           mujoco_twin.jaw_opening(closed["gripper.pos"]), delta=1e-9, msg=name)
                robot.send_action({"gripper.pos": 100.0})
                obs = robot.get_observation()
                self.assertAlmostEqual(obs["gripper.pos"], 100.0, delta=1.0)
                for name in mujoco_twin.JAW_JOINTS:
                    self.assertAlmostEqual(robot._scene.data.joint(name).qpos[0],
                                           mujoco_twin.jaw_opening(obs["gripper.pos"]), delta=1e-9, msg=name)
                self.assertFalse(np.array_equal(obs["wrist"], closed["wrist"]), "opening the jaw left the wrist frame unchanged")
            finally:
                robot.disconnect()

    def test_the_twin_follows_the_commanded_pose(self):
        import time
        from scorbot import mujoco_twin, policy_arm
        with tempfile.TemporaryDirectory() as tmp:
            robot = ScorbotRobot(sim_config(tmp, cameras=twin_cameras()))
            robot.connect()
            try:
                offsets = {"base.pos": 1.0, "shoulder.pos": -1.0, "elbow.pos": 1.5, "pitch.pos": 1.0, "roll.pos": -1.0}
                goal = {k: HOME_OBS[k] + d for k, d in offsets.items()}
                for _ in range(8):
                    robot.send_action(dict(goal))
                    time.sleep(0.05)
                time.sleep(0.8)
                obs = robot.get_observation()
                arm = robot._arm
                want = mujoco_twin.chain_angles(policy_arm.motor_counts({k.removesuffix(".pos"): v
                                                                         for k, v in goal.items()}))
                data = robot._scene.data
                for name, deg in zip(mujoco_twin.JOINTS, want):
                    got = math.degrees(data.joint(name).qpos[0])
                    self.assertAlmostEqual(got, deg, delta=0.05, msg=name)    # the sim settled on the command
                seen = mujoco_twin.chain_angles(arm.counts_seen)
                for name, deg in zip(mujoco_twin.JOINTS, seen):
                    self.assertAlmostEqual(math.degrees(data.joint(name).qpos[0]), deg, delta=TWIN_TOL_DEG, msg=name)
                self.assertTrue(all(abs(obs[k] - goal[k]) < 0.1 for k in goal), obs)
            finally:
                robot.disconnect()
            self.assertIsNone(robot._scene)

    def test_front_and_wrist_images_come_through_get_observation(self):
        import numpy as np
        with tempfile.TemporaryDirectory() as tmp:
            robot = ScorbotRobot(sim_config(tmp, cameras=twin_cameras(160, 120)))
            self.assertEqual(robot.observation_features["front"], (120, 160, 3))
            self.assertEqual(robot.observation_features["wrist"], (120, 160, 3))
            robot.connect()
            try:
                obs = robot.get_observation()
                for name in ("front", "wrist"):
                    self.assertEqual(obs[name].shape, (120, 160, 3), name)
                    self.assertEqual(obs[name].dtype, np.uint8, name)
                    self.assertGreater(int(obs[name].std()), 0, f"{name} is a blank frame")
                self.assertFalse(np.array_equal(obs["front"], obs["wrist"]), "both cameras gave the same frame")
                again = robot.get_observation()
                self.assertTrue(np.array_equal(again["front"], obs["front"]), "same pose, different frame")
            finally:
                robot.disconnect()
            self.assertFalse(any(cam.is_connected for cam in robot.cameras.values()))

    def test_state_and_images_come_from_one_encoder_snapshot(self):
        from dataclasses import replace
        from unittest import mock
        with tempfile.TemporaryDirectory() as tmp:
            robot = ScorbotRobot(sim_config(tmp, cameras=twin_cameras()))
            robot.connect()
            try:
                arm = robot._arm
                real = arm.robot._motion_state
                state = real()
                moved = replace(state, encoder_counts={**state.encoder_counts,
                                                       "base": state.encoder_counts["base"] + 100})
                reads = iter([moved, state])        # a second read would see the arm back where it was
                with mock.patch.object(arm.robot, "_motion_state", side_effect=lambda **kw: next(reads)),                         mock.patch.object(robot._scene, "set_angles", wraps=robot._scene.set_angles) as posed:
                    obs = robot.get_observation()
                self.assertAlmostEqual(obs["base.pos"], -100 / source_model.COUNTS_PER_DEGREE["base"])
                self.assertEqual(arm.counts_seen["base"], 100)              # the arm sat at home before
                self.assertEqual(posed.call_args.args[0], [obs[k] for k in KEYS[:5]])
            finally:
                robot.disconnect()

    def test_posing_the_twin_never_gives_act_a_reading_of_unknown_age(self):
        import time
        with tempfile.TemporaryDirectory() as tmp:
            robot = ScorbotRobot(sim_config(tmp, cameras=twin_cameras()))
            robot.connect()
            try:
                arm = robot._arm
                obs = robot.get_observation()
                # the reuse cache holds observe()'s own reading, stamped with its controller reply time
                self.assertEqual(arm._seen, {k.removesuffix(".pos"): v for k, v in obs.items()
                                             if k.endswith(".pos") and k != "gripper.pos"})
                self.assertLessEqual(arm._seen_at, time.monotonic())
                self.assertGreater(arm._seen_at, time.monotonic() - 1.0)
            finally:
                robot.disconnect()

    def test_lerobot_builds_the_twin_camera_from_its_type_name(self):
        from lerobot.cameras import CameraConfig, make_cameras_from_configs
        from lerobot_robot_scorbot.sim_cameras import ScorbotTwinCamera, ScorbotTwinCameraConfig
        self.assertIs(CameraConfig.get_choice_class("scorbot_twin"), ScorbotTwinCameraConfig)
        cams = make_cameras_from_configs(twin_cameras())
        self.assertIsInstance(cams["front"], ScorbotTwinCamera)

    def test_a_frame_bigger_than_the_offscreen_buffer_is_refused(self):
        from lerobot_robot_scorbot.sim_cameras import ScorbotTwinCameraConfig
        with self.assertRaises(ValueError):
            ScorbotTwinCameraConfig(camera="front", width=1280, height=720)
        with self.assertRaises(ValueError):
            ScorbotTwinCameraConfig(camera="side")

    def test_a_twin_camera_without_the_robot_says_so(self):
        from lerobot_robot_scorbot.sim_cameras import ScorbotTwinCamera
        cam = ScorbotTwinCamera(twin_cameras()["front"])
        with self.assertRaisesRegex(RuntimeError, "scorbot robot"):
            cam.connect()


@unittest.skipUnless(HAVE_LEROBOT, "needs lerobot (examples/lerobot_sim_check.py in its own venv)")
class WithLerobotTests(unittest.TestCase):
    @unittest.skipUnless(find_spec("pynput"), "LeRobot's keyboard teleoperator needs pynput even to construct")
    def test_keys_teleop_clears_held_keys_when_release_case_changes(self):
        from lerobot_robot_scorbot import ScorbotJointKeys
        from lerobot_robot_scorbot.teleop import ScorbotJointKeysConfig
        teleop = ScorbotJointKeys(ScorbotJointKeysConfig())
        with mock.patch.object(type(teleop), "is_connected", new_callable=mock.PropertyMock, return_value=True):
            base, pitch = HOME_OBS["base.pos"] + 0.5, HOME_OBS["pitch.pos"] + 0.5     # one step from home
            teleop.event_queue.put(("A", True))
            self.assertEqual(teleop.get_action()["base.pos"], base)
            teleop.event_queue.put(("a", False))
            self.assertEqual(teleop.get_action()["base.pos"], base)
            self.assertEqual(teleop.get_action()["base.pos"], base)

            teleop.event_queue.put((SimpleNamespace(name="shift"), True))
            teleop.event_queue.put((None, True))
            teleop.event_queue.put(("t", True))
            self.assertEqual(teleop.get_action()["pitch.pos"], pitch)
            self.assertTrue(teleop.current_pressed["shift"])
            self.assertNotIn(None, teleop.current_pressed)
            teleop.event_queue.put(("T", False))
            self.assertEqual(teleop.get_action()["pitch.pos"], pitch)
            self.assertEqual(teleop.get_action()["pitch.pos"], pitch)
            self.assertEqual(teleop.current_pressed, {"a": False, "shift": True, "t": False})

    @unittest.skipUnless(find_spec("pynput"), "LeRobot's keyboard teleoperator needs pynput even to construct")
    def test_keys_teleop_steps_from_the_robots_commanded_target(self):
        from lerobot_robot_scorbot import ScorbotJointKeys
        from lerobot_robot_scorbot.teleop import ScorbotJointKeysConfig
        teleop = ScorbotJointKeys(ScorbotJointKeysConfig())
        teleop.current_pressed = {"a": True}
        with mock.patch.object(teleop, "_drain_pressed_keys", return_value=None),                 mock.patch.object(type(teleop), "is_connected", new_callable=mock.PropertyMock, return_value=True),                 mock.patch.object(plugin, "_last_sent", {**to_action(home()), "base.pos": 2.0}):
            self.assertEqual(teleop.get_action()["base.pos"], 2.5)      # one step past what the arm was told
            teleop.current_pressed = {"a": False}
            self.assertEqual(teleop.get_action()["base.pos"], 2.0)      # release: the command, not a runaway

    def test_registered_and_built_by_lerobot(self):
        from lerobot.robots import Robot, RobotConfig
        from lerobot.robots.utils import make_robot_from_config
        from lerobot.teleoperators import Teleoperator, TeleoperatorConfig
        self.assertIs(RobotConfig.get_choice_class("scorbot"), ScorbotRobotConfig)
        for name in ("scorbot_joint_keys", "scorbot_joint_scripted"):
            self.assertIsNotNone(TeleoperatorConfig.get_choice_class(name))
        with tempfile.TemporaryDirectory() as tmp:
            robot = make_robot_from_config(sim_config(tmp))
            self.assertIsInstance(robot, ScorbotRobot)
            self.assertIsInstance(robot, Robot)
        from lerobot_robot_scorbot import ScorbotJointScripted
        from lerobot_robot_scorbot.teleop import ScorbotJointScriptedConfig
        teleop = ScorbotJointScripted(ScorbotJointScriptedConfig())
        self.assertIsInstance(teleop, Teleoperator)
        teleop.connect()
        self.assertEqual(teleop.get_action(), {**HOME_OBS, "base.pos": 0.5})
        self.assertEqual(teleop.action_features, dict.fromkeys(KEYS, float))
        teleop.disconnect()

    @unittest.skipUnless(find_spec("pynput"), "LeRobot's keyboard teleoperator needs pynput even to construct")
    def test_keys_teleop_maps_lerobots_keyboard_action_to_joint_targets(self):
        from lerobot.teleoperators.keyboard import KeyboardTeleop, KeyboardTeleopConfig
        from lerobot_robot_scorbot import ScorbotJointKeys
        from lerobot_robot_scorbot.teleop import ScorbotJointKeysConfig
        teleop = ScorbotJointKeys(ScorbotJointKeysConfig())     # no connect: that needs pynput and a keyboard
        self.assertIn(KeyboardTeleop, ScorbotJointKeys.__bases__)
        self.assertIn(KeyboardTeleopConfig, ScorbotJointKeysConfig.__bases__)
        self.assertEqual(teleop.action_features, dict.fromkeys(KEYS, float))
        teleop.current_pressed = {"a": True, "t": True, "o": True, "d": False}
        with mock.patch.object(teleop, "_drain_pressed_keys", return_value=None) as drain, \
                mock.patch.object(type(teleop), "is_connected", new_callable=mock.PropertyMock, return_value=True):
            def stepped(n):     # the teleop starts at home; a and t step base and pitch, o opens the jaw
                return {**HOME_OBS, "base.pos": HOME_OBS["base.pos"] + 0.5 * n,
                        "pitch.pos": HOME_OBS["pitch.pos"] + 0.5 * n, "gripper.pos": 100.0}
            self.assertEqual(teleop.get_action(), stepped(1))
            drain.assert_called_once_with()
            self.assertEqual(teleop.get_action(), stepped(2))
            last = to_action(dict(teleop._target))
        with mock.patch.object(type(teleop), "is_connected", new_callable=mock.PropertyMock, return_value=False):
            self.assertEqual(teleop.get_action(), last)


if __name__ == "__main__":
    unittest.main()
