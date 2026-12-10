import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
MOTION_ORDERS = set(range(4, 16)) | {18}


def ready_robot(**kwargs):
    from scorbot.simulated import SimulatedScorbot
    robot = SimulatedScorbot(**kwargs).connect()
    robot.enable()
    robot.vendor_home()
    return robot


class EncoderTests(unittest.TestCase):
    def test_packet_round_trips_through_the_real_decoder(self):
        from scorbot.simulated import encode_packet
        from scorbot.state import JOINTS, decode_state
        for value in (0, 1, -1, 142, -142, -65535, 65535):
            counts = dict.fromkeys(JOINTS, 0)
            counts["base"] = value
            state = decode_state(encode_packet(counts, switch_bits=5), connected=True,
                                 enabled=False, homed=False, fault=None)
            self.assertEqual(state.signed_encoder_counts["base"], value)
            self.assertEqual(state.home_switch_bits, 5)

    def test_out_of_range_counts_are_rejected(self):
        from scorbot.simulated import encode_packet
        for value in (0x800001, -0x800000):     # past the 24-bit raw range
            with self.assertRaises(ValueError):
                encode_packet({"base": value})


class SimulatedRobotTests(unittest.TestCase):
    def test_vendor_joint_move_beyond_lead_limit_reaches_all_arm_targets(self):
        import math

        from scorbot import vendor_model, vendor_move

        robot = ready_robot()
        try:
            target = tuple(angle + math.radians(delta) for angle, delta in
                           zip(vendor_move.home_joints(), (10, 2, -2, 2, 3)))
            expected = vendor_model.joints_to_counts(dict(zip(vendor_model.JOINTS, target)))
            after = robot.move_joint_vendor(target)
            self.assertEqual({motor: after.signed_encoder_counts[motor] for motor in expected}, expected)
            self.assertTrue(robot.sim.motors_on)
            self.assertIsNone(robot._fault)
        finally:
            robot.disconnect()

    def test_vendor_outputs_leave_all_counts_unchanged_with_gripper_faults(self):
        robot = ready_robot()
        try:
            robot.jog_joint("base", 1.0)
            robot.open_gripper()
            robot.sim.gripper_disturbs = {"base": 100, "shoulder": -75, "wrist_motor_1": 50}
            robot.sim.gripper_reversed = True
            robot.sim.gripper_blocked_at = 6000
            before = robot.get_state().signed_encoder_counts
            for name, output in (("digital", lambda: robot.set_digital_output(0, True)),
                                 ("analog", lambda: robot.set_analog_output(1, 100))):
                with self.subTest(output=name):
                    output()
                    self.assertEqual(robot.get_state().signed_encoder_counts, before)
        finally:
            robot.disconnect()

    def test_full_cycle_moves_by_exactly_the_planned_counts(self):
        robot = ready_robot()
        try:
            before = robot.get_state()
            plan = robot.preview_jog("base", 1.0,
                                     starting_signed_counts=before.signed_encoder_counts)
            after = robot.jog_joint("base", 1.0)
            self.assertTrue(after.simulated)
            self.assertEqual(after.signed_encoder_counts["base"],
                             before.signed_encoder_counts["base"]
                             + plan["motor_count_deltas"]["base"])
            self.assertGreater(after.packet_index, before.packet_index)
            self.assertEqual(abs(plan["motor_count_deltas"]["base"]), 142)
        finally:
            robot.disconnect()

    def test_state_and_packet_agree_and_stay_marked_simulated(self):
        from scorbot.state import decode_state
        robot = ready_robot()
        try:
            robot.jog_joint("base", 1.0)
            state, packet = robot.get_state_and_packet()
            self.assertTrue(state.simulated)
            self.assertIsInstance(packet, bytes)
            self.assertEqual(len(packet), 64)
            decoded = decode_state(packet, connected=True, enabled=None, homed=False, fault=None)
            self.assertEqual(decoded.encoder_counts, state.encoder_counts)
            self.assertEqual(decoded.encoder_sign_bytes, state.encoder_sign_bytes)
        finally:
            robot.disconnect()

    def test_jog_logs_vendor_limit_report_relative_to_session_home(self):
        from scorbot.simulated import SimulatedController, SimulatedScorbot
        with tempfile.TemporaryDirectory() as folder:
            log = Path(folder) / "run.jsonl"
            controller = SimulatedController(home_counts={"base": 500})
            robot = SimulatedScorbot(controller=controller, log_path=log).connect()
            try:
                robot.enable()
                robot.vendor_home()
                robot.jog_joint("base", 1.0)
            finally:
                robot.disconnect()
            rows = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
        preview = next(row for row in rows if row["event"] == "motion_preview")
        report = preview["plan"]["vendor_limit_report"]
        self.assertIn("diagnostic only", report["status"])
        self.assertEqual(abs(report["motors"]["base"]["target_from_home"]), 142)

    def test_facade_gates_are_the_real_ones(self):
        from scorbot import ScorbotError
        from scorbot.simulated import SimulatedScorbot
        robot = SimulatedScorbot().connect()
        try:
            with self.assertRaises(ScorbotError):
                robot.jog_joint("base", 1.0)  # not enabled / homed
            robot.enable()
            robot.home(start_position_confirmed=True)
            queued = len(robot.sim.commands)
            with self.assertRaises(ScorbotError):
                robot.jog_joint("wrist_pitch", 1.0)
            self.assertEqual(len(robot.sim.commands), queued)
            with self.assertRaises(ValueError):
                robot.jog_joint("base", 6.0)
        finally:
            robot.disconnect()

    def assert_latched(self, robot):
        from scorbot import ScorbotError
        with self.assertRaises(ScorbotError) as caught:
            robot.enable()
        self.assertIn("faulted", str(caught.exception).lower())
        with self.assertRaises(ScorbotError):
            robot.home(start_position_confirmed=True)
        with self.assertRaises((ScorbotError, ValueError)):
            robot.jog_joint("base", 1.0)

    def test_every_fault_kind_latches_the_session(self):
        from scorbot import ScorbotError
        from scorbot.simulated import FAULT_KINDS
        for kind in FAULT_KINDS:
            with self.subTest(kind=kind):
                robot = ready_robot(command_timeout=0.3)
                try:
                    robot.sim.inject(kind)
                    with self.assertRaises(ScorbotError):
                        robot.jog_joint("base", 1.0)
                    self.assert_latched(robot)
                finally:
                    robot.disconnect()

    def test_dropped_motors_are_invisible_until_the_next_motion_fails(self):
        from scorbot import ScorbotError
        robot = ready_robot()
        try:
            robot.sim.inject("motors_dropped")
            state = robot.get_state()
            # Like hardware: nothing in the packet shows motor power.
            self.assertTrue(state.enabled)
            self.assertTrue(state.homed)
            with self.assertRaisesRegex(ScorbotError, "error code 5"):
                robot.jog_joint("base", 1.0)
            self.assert_latched(robot)
        finally:
            robot.disconnect()

    def test_stale_feedback_queues_no_motion(self):
        from scorbot import ScorbotError
        robot = ready_robot()
        try:
            queued = len(robot.sim.commands)
            robot.sim.inject("stale_feedback")
            with self.assertRaises(ScorbotError):
                robot.jog_joint("base", 1.0)
            new_orders = {payload[0] for payload in robot.sim.commands[queued:]}
            self.assertFalse(new_orders & MOTION_ORDERS, new_orders)
        finally:
            robot.disconnect()

    def test_a_jog_past_65536_keeps_counting_and_one_starting_past_it_is_refused(self):
        # The controller's counter is 24-bit (docs/requirements/count-frame.md): until 2026-11-04 the
        # fake treated +/-65535 as an overflow. A legacy jog can only start inside -65535..65536.
        from scorbot.simulated import SimulatedController
        controller = SimulatedController(home_counts={"base": 65500})
        robot = ready_robot(controller=controller)
        controller.counts["base"] = 65500
        # Base 65500 is past the vendor EncLimit, which the jog check reads exactly (count-frame.md CT14);
        # this test is about the legacy pair's range, so that check is set aside.
        from unittest import mock
        limit_check = mock.patch("scorbot.nominal.vendor_limit_problem", return_value=None)
        limit_check.start()
        self.addCleanup(limit_check.stop)
        try:
            up = next(d for d in (1.0, -1.0) if robot.preview_jog("base", d)["motor_count_deltas"]["base"] > 0)
            plan = robot.preview_jog("base", up)
            robot.jog_joint("base", up)
            self.assertEqual(controller.counts["base"], 65500 + plan["motor_count_deltas"]["base"])
            self.assertGreater(controller.counts["base"], 65536)
            with self.assertRaises(ValueError):
                robot.jog_joint("base", up)
            self.assertIsNone(robot._fault)
        finally:
            robot.disconnect()

    def test_connection_lifecycle_matches_the_real_facade(self):
        from scorbot import ScorbotError
        from scorbot.simulated import SimulatedScorbot
        robot = SimulatedScorbot().connect()
        with self.assertRaises(ScorbotError):
            robot.connect()  # already connected
        thread = robot._command_thread
        robot.disconnect()
        self.assertFalse(thread.is_alive())
        with self.assertRaises(ScorbotError):
            robot.get_state()  # not connected
        robot.connect()  # a clean reconnect works, as on hardware
        robot.disconnect()

    def test_event_log_rows_are_marked_simulated(self):
        from scorbot.simulated import SimulatedScorbot
        with tempfile.TemporaryDirectory() as folder:
            log = Path(folder) / "events.jsonl"
            with SimulatedScorbot(log_path=log) as robot:
                robot.enable()
            rows = [json.loads(line) for line in log.read_text().splitlines()]
        self.assertTrue(rows)
        self.assertTrue(all(row["simulated"] is True for row in rows))

    def test_import_loads_no_usb_and_leaves_sys_path_alone(self):
        code = ("import sys; before = list(sys.path); import scorbot, scorbot.simulated;"
                "print('usb' in sys.modules, sys.path == before)")
        result = subprocess.run([sys.executable, "-c", code], cwd=REPO_ROOT,
                                capture_output=True, text=True)
        self.assertEqual(result.stdout.split(), ["False", "True"], result.stderr)

    def test_robot_state_keeps_positional_construction(self):
        from scorbot.state import RobotState
        state = RobotState("t", {}, {}, 0, True, False, False, None)
        self.assertFalse(state.simulated)


LABELS = ["--robot-id", "rehearsal-arm", "--arm-label", "arm-plate",
          "--controller-label", "controller-plate", "--driver", "none (simulated)",
          "--operator", "tester"]
IDLE_ANSWERS = "n\ng\nn\no\n"


def run_script(path, *args, stdin="", real_process=False):
    """Run a lab script with piped answers; returncode, stdout, stderr.

    By default the script's ``main`` runs inside this process, which is many
    times quicker than starting Python again. ``real_process=True`` starts a
    child instead; one end-to-end rehearsal keeps that.
    """
    if real_process:
        return subprocess.run([sys.executable, str(REPO_ROOT / path), *map(str, args)],
                              cwd=REPO_ROOT, input=stdin, capture_output=True, text=True,
                              timeout=120)
    import contextlib
    import importlib
    import io
    import traceback
    from types import SimpleNamespace
    from unittest.mock import patch

    module = importlib.import_module(path[:-len(".py")].replace("/", "."))
    answers = iter(stdin.splitlines())

    def piped_input(prompt=""):
        print(prompt, end="")
        try:
            return next(answers)
        except StopIteration:
            raise EOFError from None      # what a closed pipe gives input()

    out, err = io.StringIO(), io.StringIO()
    with patch.object(sys, "argv", [path, *map(str, args)]),             patch("builtins.input", piped_input),             contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = module.main()
        except SystemExit as exc:
            code = exc.code if exc.code is None or isinstance(exc.code, int) else 1
        except BaseException:  # noqa: BLE001 - a child process would exit 1 with a traceback
            traceback.print_exc(file=err)
            code = 1
    return SimpleNamespace(returncode=code or 0, stdout=out.getvalue(), stderr=err.getvalue())


def sessions_in(folder):
    return sorted(p for p in Path(folder).iterdir() if (p / "session.mcap").exists())


class SimulatedG1RehearsalTests(unittest.TestCase):
    real_process = False

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.logs = Path(self._tmp.name) / "rehearsal"

    def tearDown(self):
        self._tmp.cleanup()

    def idle(self, seconds="1", hz="2", name="idle-01.jsonl", stdin=IDLE_ANSWERS):
        return run_script("examples/record_raw_state.py", "--output", self.logs / name,
                          *LABELS, "--pose-note", "desk rehearsal", "--seconds", seconds,
                          "--hz", hz, "--simulate", "--acknowledge-connect-handshake",
                          stdin=stdin, real_process=self.real_process)

    def test_idle_sample_counts_match_at_the_rate_limits(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        from examples import record_raw_state
        from scorbot.session import load_session
        for seconds, hz, expected in (("1", "0.2", 1), ("1.05", "10", 11)):
            with self.subTest(seconds=seconds, hz=hz):
                name = f"idle-{hz}.jsonl"
                clock = [0.0]
                fake_time = SimpleNamespace(
                    monotonic=lambda clock=clock: clock[0],
                    monotonic_ns=lambda clock=clock: round(clock[0] * 1_000_000_000),
                    sleep=lambda delay, clock=clock: clock.__setitem__(0, clock[0] + delay))
                # Keep the requested cadence and all samples without waiting for wall time.
                with patch.object(record_raw_state, "time", fake_time):
                    result = self.idle(seconds, hz, name)
                self.assertAlmostEqual(clock[0], (expected - 1) / float(hz))
                self.assertEqual(result.returncode, 0, result.stderr)
                rows = [json.loads(line) for line in (self.logs / name).read_text().splitlines()]
                self.assertEqual(sum(r["type"] == "sample" for r in rows), expected)
                session = load_session(self.logs / "sessions" / rows[0]["mcap_session"])
                self.assertEqual(sum(e["topic"] == "/robot/state" for e in session.events),
                                 expected)

    def test_idle_without_led_answers_stops_before_sampling(self):
        result = self.idle(stdin="")
        self.assertEqual(result.returncode, 1, result.stderr)
        rows = [json.loads(line) for line in (self.logs / "idle-01.jsonl").read_text().splitlines()]
        leds = [r for r in rows if r["type"] == "led_observation"]
        self.assertEqual([(r["step"], r["motors_led"]) for r in leds],
                         [("after_connect", "unsure")])
        self.assertFalse(any(r["type"] == "sample" for r in rows))
        self.assertEqual(rows[-1]["type"], "session_failed")

    def test_review_repeats_the_simulated_label_after_the_report(self):
        idle = run_script("examples/record_raw_state.py", "--output", self.logs / "idle.jsonl",
                          *LABELS, "--pose-note", "desk", "--seconds", "1", "--hz", "2",
                          "--simulate", "--acknowledge-connect-handshake",
                          stdin="n\ng\nn\ng\n", real_process=True)
        self.assertEqual(idle.returncode, 0, idle.stderr)
        review = run_script("scripts/review_lab_logs.py", "--idle", self.logs / "idle.jsonl", real_process=True)
        self.assertIn("SIMULATED", review.stdout.strip().splitlines()[-1])


class ReviewLeftoverTests(unittest.TestCase):
    def test_worker_crash_does_not_wait_for_a_disable_nobody_will_answer(self):
        import time
        from scorbot import ScorbotError
        robot = ready_robot(command_timeout=5.0)
        try:
            robot.sim.inject("worker_crash")
            started = time.monotonic()
            with self.assertRaises(ScorbotError):
                robot.jog_joint("base", 1.0)
            self.assertLess(time.monotonic() - started, 1.0)
        finally:
            robot.disconnect()

    def test_late_answer_after_timeout_cannot_answer_a_later_command(self):
        import time
        from scorbot import ScorbotError
        robot = ready_robot(command_timeout=0.3)
        try:
            robot.sim.inject("late_answer")
            with self.assertRaises(ScorbotError):
                robot.jog_joint("base", 1.0)
            time.sleep(0.6)  # the stale answer has now arrived in the result queue
            with self.assertRaises(ScorbotError) as caught:
                robot.enable()
            self.assertIn("faulted", str(caught.exception).lower())
        finally:
            robot.disconnect()

    def test_failed_connect_keeps_the_real_error_and_logs_it(self):
        from scorbot import ScorbotError
        from scorbot.simulated import SimulatedController, SimulatedScorbot
        controller = SimulatedController()
        controller.inject("controller_error")  # the connect-time disable fails
        with tempfile.TemporaryDirectory() as folder:
            log = Path(folder) / "events.jsonl"
            robot = SimulatedScorbot(controller=controller, log_path=log)
            with self.assertRaises(ScorbotError) as caught:
                robot.connect()
            self.assertIn("error code 3", str(caught.exception))
            events = [json.loads(line)["event"] for line in log.read_text().splitlines()]
        self.assertIn("connect_failed", events)


class SimulatorRealismTests(unittest.TestCase):
    """Modeled homing, rest jitter and LEDs (BACKLOG #40). Hypotheses, not measurements."""

    def robot(self, **profile):
        from scorbot.simulated import SimulatedController, SimulatedScorbot, SimulatorProfile
        controller = SimulatedController(profile=SimulatorProfile(**profile),
                                         start_counts={"base": 3000, "shoulder": -2500,
                                                       "elbow": 1800})
        return controller, SimulatedScorbot(controller=controller)

    def test_switch_never_found_fails_like_legacy_homing(self):
        from scorbot import ScorbotError
        controller, robot = self.robot(model_homing=True, fail_home_motor="elbow")
        robot.connect()
        try:
            robot.enable()
            with self.assertRaisesRegex(ScorbotError, "error code 2"):
                robot.home(start_position_confirmed=True)
            with self.assertRaises(ScorbotError):
                robot.jog_joint("base", 1)
        finally:
            robot.disconnect()
        elbow_bit = controller.profile.switch_bits["elbow"]
        self.assertFalse(any(bits & elbow_bit for motor, bits, _ in controller.homing_trace
                             if motor == "elbow"))

    def test_motor_power_lost_during_homing_fails_the_home(self):
        import threading

        from scorbot import ScorbotError
        controller, robot = self.robot(model_homing=True, homing_duration_s=0.4)
        robot.connect()
        try:
            robot.enable()
            threading.Timer(0.1, controller.inject, args=("motors_dropped",)).start()
            with self.assertRaisesRegex(ScorbotError, "error code"):
                robot.home(start_position_confirmed=True)
            self.assertFalse(robot._homed)
        finally:
            robot.disconnect()
        self.assertLess(len(controller.homing_trace), 40)

    def test_rehearsal_jitter_cannot_trip_the_idle_check(self):
        from scorbot.limits import STABLE_COUNTS
        from scorbot.simulated import REHEARSAL_PROFILE
        # Two readings differ by at most twice the jitter.
        self.assertLessEqual(2 * REHEARSAL_PROFILE.rest_jitter_counts, STABLE_COUNTS)


if __name__ == "__main__":
    unittest.main()
