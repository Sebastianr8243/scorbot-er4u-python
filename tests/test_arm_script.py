"""Exercise the arm launcher without opening USB."""

import ast
import contextlib
import io
import json
from importlib.util import find_spec
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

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
        code, out, events = run(lambda _prompt: next(answers), "--stream")
        self.assertEqual(code, 0, out)
        self.assertIn("Trial result: PASSED", out)
        self.assertIn("stream_trace", {row["event"] for row in events})

    @unittest.skipUnless(find_spec("ruckig"), "streaming needs the planning extra")
    def test_stream_requires_both_confirmations(self):
        for answers in (iter(["HOME", ""]), iter(["HOME", "HOME_OK", ""])):
            with patch.object(arm.SimulatedScorbot, "start_stream") as start:
                code, out, _ = run(lambda _prompt, answers=answers: next(answers), "--stream")
            start.assert_not_called()
            self.assertEqual(code, 3, out)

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
