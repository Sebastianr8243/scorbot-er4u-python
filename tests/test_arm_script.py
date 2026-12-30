"""Exercise the arm launcher without opening USB."""

import ast
import contextlib
import ctypes
import gc
import io
import json
from importlib.util import find_spec
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

from scorbot import ScorbotError, limits
from scripts import arm


def run(ask, *extra):
    out = io.StringIO()
    with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(out):
        code = arm.main(["--simulate", "--logs", tmp, *extra], ask=ask)
        events = [json.loads(line) for path in Path(tmp).glob("*.jsonl")
                  for line in path.read_text(encoding="utf-8").splitlines()]
    return code, out.getvalue(), events


class ArmScriptTests(unittest.TestCase):
    def test_confirming_leds_homes_and_exits_ok(self):
        code, out, events = run(lambda _prompt: "HOME")
        self.assertEqual(code, 0, out)
        self.assertIn("Ready", out)
        self.assertIn("HOME", [row["answer"] for row in events if row["event"] == "home_led_check"])
        self.assertNotIn("stream_start", {row["event"] for row in events})

    def test_steady_applies_during_home_is_logged_and_is_undone(self):
        """--steady: no garbage collection, and high priority on Windows, for the whole session (LEDGER PL142)."""
        def priority():
            return ctypes.WinDLL("kernel32").GetPriorityClass(ctypes.c_void_p(-1)) if sys.platform == "win32" else None

        for flags, steady in ((("--steady",), True), ((), False)):
            with self.subTest(steady=steady):
                before, seen = priority(), []

                def ask(_prompt, seen=seen):
                    seen.append((gc.isenabled(), priority()))
                    return "HOME"

                code, out, events = run(ask, *flags)
                self.assertEqual(code, 0, out)
                self.assertEqual(seen, [(not steady, 0x80 if steady and before else before)])
                self.assertEqual((gc.isenabled(), priority()), (True, before))
                rows = [row for row in events if row["event"] == "steady"]
                self.assertEqual(len(rows), steady)

    def test_declining_leds_never_calls_home(self):
        with patch.object(arm.SimulatedScorbot, "vendor_home") as home:
            code, out, events = run(lambda _prompt: "no", "--jog")
        home.assert_not_called()
        self.assertEqual(code, 3, out)
        self.assertNotIn("Ready", out)
        self.assertIn("no", [row["answer"] for row in events if row["event"] == "home_led_check"])

    def test_prints_fault_guidance(self):
        with patch.object(arm.SimulatedScorbot, "vendor_home", side_effect=ScorbotError("command timed out")):
            code, out, _ = run(lambda _prompt: "HOME")
        self.assertEqual(code, 1, out)
        self.assertIn("Command timed out: The controller did not answer in time.", out)

    @unittest.skipUnless(find_spec("ruckig"), "streaming needs the planning extra")
    def test_stream_moves_out_and_back(self):
        answers = iter(["HOME", "HOME_OK", "STREAM"])
        with patch("scorbot.streaming.MAX_STREAM_STEPS", 1):
            code, out, events = run(lambda _prompt: next(answers), "--stream", "--delta", "5")
        self.assertEqual(code, 0, out)
        self.assertIn("base +5 degrees ({'base': 709} counts)", out)
        self.assertIn("Trial result: PASSED", out)
        trace = next(row for row in events if row["event"] == "stream_trace")
        self.assertGreater(trace["dropped_steps"], 0)
        self.assertEqual([row["speed_fraction"] for row in events if row["event"] == "stream_start"], [0.25])
        check = [row for row in events if row["event"] == "stream_pre_check"]
        self.assertEqual([row["tolerance_counts"] for row in check], [limits.DRIFT_COUNTS])

    def test_stream_rejects_each_vendor_window_before_connecting(self):
        for motor, delta, limit in (("shoulder", "20", "EncLimit"), ("shoulder", "5", "ROB_4u"),
                                    ("base", "1e308", "EncLimit")):
            with self.subTest(motor=motor, delta=delta), patch.object(arm, "run_session") as session:
                err = io.StringIO()
                with contextlib.redirect_stderr(err), self.assertRaises(SystemExit) as refused:
                    run(lambda _prompt: "", "--stream", "--motor", motor, "--delta", delta)
                self.assertEqual(refused.exception.code, 2)
                self.assertIn(limit, err.getvalue())
                session.assert_not_called()

    @unittest.skipUnless(find_spec("ruckig"), "streaming needs the planning extra")
    def test_pose_streams_the_wrist_out_and_back_at_full_speed(self):
        # 2026-12-12 desk check: a 60-degree pitch at 50% faulted "not following" under the 2-degree lead limit.
        code, out, events = run(lambda _prompt: "", "--stream", "--pose", "pitch=60", "--speed", "100", "--hold-s", "0.2")
        self.assertEqual(code, 0, out)
        self.assertIn("Trial result: PASSED", out)
        self.assertEqual([row["wrist"] for row in events if row["event"] == "stream_start"], [True])

    @unittest.skipUnless(find_spec("ruckig"), "streaming needs the planning extra")
    def test_pose_streams_several_joints_together(self):
        code, out, events = run(lambda _prompt: "", "--stream", "--pose",
                                "base=-30,shoulder=-30,elbow=-30,pitch=-20,roll=45", "--speed", "50", "--hold-s", "0.2")
        self.assertEqual(code, 0, out)
        self.assertIn("Trial result: PASSED", out)

    def test_parse_pose_gives_opposite_wrist_counts_for_pitch_and_equal_for_roll(self):
        pitch = arm.parse_pose("pitch=20")
        roll = arm.parse_pose("roll=20")
        self.assertEqual((pitch["base"], pitch["shoulder"], pitch["elbow"]), (0, 0, 0))
        self.assertEqual(pitch["wrist_motor_1"], -pitch["wrist_motor_2"])
        self.assertEqual(roll["wrist_motor_1"], roll["wrist_motor_2"])
        self.assertNotEqual(pitch["wrist_motor_1"], 0)

    def test_pose_rejects_bad_names_repeats_and_tiny_moves_before_connecting(self):
        for pose, message in (("wrist=3", "name each of"), ("base=1,base=2", "name each of"),
                              ("base=nan", "must be finite"), ("base=0.01", "more than 10 counts")):
            with self.subTest(pose=pose), patch.object(arm, "run_session") as session:
                err = io.StringIO()
                with contextlib.redirect_stderr(err), self.assertRaises(SystemExit) as refused:
                    run(lambda _prompt: "", "--stream", "--pose", pose)
                self.assertEqual(refused.exception.code, 2)
                self.assertIn(message, err.getvalue())
                session.assert_not_called()

    def test_stream_rejects_out_of_range_speed(self):
        for speed in ("0", "101"):
            with self.subTest(speed=speed), patch.object(arm, "run_session") as session:
                err = io.StringIO()
                with contextlib.redirect_stderr(err), self.assertRaises(SystemExit) as refused:
                    run(lambda _prompt: "", "--stream", "--speed", speed)
                self.assertEqual(refused.exception.code, 2)
                self.assertIn("--speed must be 1 through 100", err.getvalue())
                session.assert_not_called()

    @unittest.skipUnless(find_spec("ruckig"), "streaming needs the planning extra")
    def test_stream_logs_and_uses_selected_speed(self):
        code, out, events = run(lambda _prompt: "", "--stream", "--speed", "60", "--hold-s", "0.2")
        self.assertEqual(code, 0, out)
        self.assertEqual([row["speed_fraction"] for row in events if row["event"] == "stream_start"], [0.6])
        self.assertEqual([row["speed_percent"] for row in events if row["event"] == "stream_trial"], [60])

    def test_stream_allows_more_than_four_seconds_while_making_progress(self):
        with patch.object(arm, "time") as clock:
            clock.monotonic.side_effect = range(10)
            stream = Mock()
            def update_measurement(_):
                stream.latest_measured = {"base": 10 * clock.sleep.call_count}
            stream.set_target.side_effect = update_measurement
            self.assertTrue(arm.follow(stream, {"base": 70}, 1))

    @unittest.skipUnless(find_spec("ruckig"), "streaming needs the planning extra")
    def test_stream_requires_both_confirmations(self):
        for answers in (iter(["", "n"]), iter(["", "", "n"])):
            with patch.object(arm.SimulatedScorbot, "start_stream") as start:
                code, out, _ = run(lambda _prompt, answers=answers: next(answers), "--stream")
            start.assert_not_called()
            self.assertEqual(code, 3, out)

    @unittest.skipUnless(find_spec("ruckig"), "streaming needs the planning extra")
    def test_the_log_says_why_a_stream_session_ended(self):
        # 2026-12-11: a stream run ended after Home with no reason in the log (011741).
        answers = iter(["HOME", "nope"])
        code, out, events = run(lambda _prompt: next(answers), "--stream")
        self.assertEqual(code, 3, out)
        self.assertIn({"answer": "nope", "confirmed": False},
                      [{k: row[k] for k in ("answer", "confirmed")} for row in events if row["event"] == "stream_home_check"])
        end = [row for row in events if row["event"] == "session_end"]
        self.assertEqual(len(end), 1, events)
        self.assertEqual(end[0]["outcome"], "declined")
        self.assertIn("typed 'nope'", end[0]["error"])

    def test_the_log_says_why_a_session_stopped_on_an_error(self):
        with patch.object(arm.SimulatedScorbot, "vendor_home", side_effect=ScorbotError("command timed out")):
            code, _, events = run(lambda _prompt: "HOME")
        self.assertEqual(code, 1)
        end = [row for row in events if row["event"] == "session_end"]
        self.assertEqual([(row["outcome"], row["error"]) for row in end],
                         [("stopped", "ScorbotError: command timed out")])

    @unittest.skipUnless(find_spec("ruckig"), "streaming needs the planning extra")
    def test_enter_alone_runs_home_and_the_stream_and_logs_the_trial(self):
        code, out, events = run(lambda _prompt: "", "--stream")
        self.assertEqual(code, 0, out)
        self.assertIn("Trial result: PASSED", out)
        self.assertEqual([row["passed"] for row in events if row["event"] == "stream_trial"], [True])

    def test_the_old_words_still_confirm_in_any_case(self):
        code, out, _ = run(lambda _prompt: "home")
        self.assertEqual(code, 0, out)

    def test_no_keyboard_never_homes(self):
        def closed(_prompt):
            raise EOFError
        with patch.object(arm.SimulatedScorbot, "vendor_home") as home:
            code, out, events = run(closed)
        home.assert_not_called()
        self.assertEqual(code, 3, out)
        self.assertEqual([row["confirmed"] for row in events if row["event"] == "home_led_check"], [False])

    def test_ctrl_c_at_the_prompt_homes_nothing(self):
        def interrupt(_prompt):
            raise KeyboardInterrupt
        code, out, _ = run(interrupt)
        self.assertEqual(code, 1)
        self.assertNotIn("Ready", out)
        self.assertIn("STOPPED", out)

    def test_jog_moves_each_joint_and_returns(self):
        prompts = []
        answers = iter(["HOME", "", "", ""])
        code, out, _ = run(lambda prompt: prompts.append(prompt) or next(answers), "--jog")
        self.assertEqual(code, 0, out)
        self.assertEqual(len(prompts), 1 + len(arm.JOG_JOINTS))
        for joint in arm.JOG_JOINTS:
            self.assertIn(f"{joint} back. Counts:", out)
        ready = ast.literal_eval(out.split("Ready. Counts: ", 1)[1].splitlines()[0])
        end = ast.literal_eval(out.rsplit("back. Counts: ", 1)[1].splitlines()[0])
        for motor, value in ready.items():
            self.assertLessEqual(abs(end[motor] - value), limits.DRIFT_COUNTS, motor)

    def test_each_jog_step_records_speed_duration_and_motor_deltas(self):
        answers = iter(["HOME", "", "", ""])
        code, out, events = run(lambda _prompt: next(answers), "--jog")
        self.assertEqual(code, 0, out)
        steps = [row for row in events if row["event"] == "jog_step"]
        self.assertEqual([(row["joint"], row["leg"]) for row in steps],
                         [(joint, leg) for joint in arm.JOG_JOINTS for leg in ("out", "back")])
        for row in steps:   # GV03: speed and duration; GV04: every motor's delta against the vendor counts
            self.assertEqual(row["speed_percent"], arm.JOG_SPEED)
            self.assertGreater(row["total_ms"], 0)
            self.assertEqual(set(row["expected"]), set(row["measured"]))
            self.assertIn("gripper", row["expected"])
            self.assertTrue(row["ok"], row)
        self.assertIn(f"base +1 degree: speed {arm.JOG_SPEED}, {steps[0]['total_ms']} ms", out)

    def test_a_jog_whose_counts_miss_the_vendor_target_fails(self):
        real = arm.counts
        calls = {"n": 0}
        def off_by_one_motor(robot):
            calls["n"] += 1
            measured = dict(real(robot))
            if calls["n"] == 3:            # the reading after base's +1 degree leg
                measured["wrist_motor_1"] += limits.DRIFT_COUNTS + 1
            return measured
        answers = iter(["HOME", "", "", ""])
        with patch.object(arm, "counts", off_by_one_motor):
            code, out, events = run(lambda _prompt: next(answers), "--jog")
        self.assertEqual(code, 1, out)
        self.assertIn("wrist_motor_1", out)
        self.assertNotIn("shoulder +1 degree.", out)
        self.assertFalse([row for row in events if row["event"] == "jog_step"][-1]["ok"])

    def test_a_stop_during_a_jog_leg_fails_that_step_and_ends_the_jogs(self):
        real = arm.SimulatedScorbot.move_joint_vendor
        calls = {"n": 0}
        def stopped_on_the_way_back(robot, *a, **k):
            calls["n"] += 1
            if calls["n"] == 2:
                raise ScorbotError("The joint move ended early on a stop request")
            return real(robot, *a, **k)
        answers = iter(["HOME", "", "", ""])
        with patch.object(arm.SimulatedScorbot, "move_joint_vendor", stopped_on_the_way_back):
            code, out, events = run(lambda _prompt: next(answers), "--jog")
        self.assertEqual(code, 1, out)
        self.assertEqual(calls["n"], 2)                     # no later motion
        last = [row for row in events if row["event"] == "jog_step"][-1]
        self.assertEqual((last["joint"], last["leg"], last["ok"]), ("base", "back", False))
        self.assertIn("stop request", last["error"])

    def test_ctrl_c_before_a_jog_stops(self):
        answers = iter(["HOME", KeyboardInterrupt])
        def ask(_prompt):
            answer = next(answers)
            if answer is KeyboardInterrupt:
                raise KeyboardInterrupt
            return answer
        code, out, _ = run(ask, "--jog")
        self.assertEqual(code, 1)
        self.assertIn("Ready", out)
        self.assertNotIn("base +1 degree", out)


if __name__ == "__main__":
    unittest.main()
