"""scripts/arm.py on the simulated arm: one Enter homes; Ctrl+C at the prompt homes nothing."""

import ast
import contextlib
import io
import tempfile
import unittest

from scorbot import limits
from scripts import arm


def run(ask, *extra):
    out = io.StringIO()
    with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(out):
        code = arm.main(["--simulate", "--logs", tmp, *extra], ask=ask)
    return code, out.getvalue()


class ArmScriptTests(unittest.TestCase):
    def test_enter_homes_and_exits_ok(self):
        code, out = run(lambda _prompt: "")
        self.assertEqual(code, 0, out)
        self.assertIn("Ready", out)

    def test_ctrl_c_at_the_prompt_homes_nothing(self):
        def interrupt(_prompt):
            raise KeyboardInterrupt
        code, out = run(interrupt)
        self.assertEqual(code, 1)
        self.assertNotIn("Ready", out)
        self.assertIn("STOPPED", out)

    def test_jog_moves_each_joint_and_returns(self):
        prompts = []
        code, out = run(lambda prompt: prompts.append(prompt) or "", "--jog")
        self.assertEqual(code, 0, out)
        self.assertEqual(len(prompts), 1 + len(arm.JOG_JOINTS))
        for joint in arm.JOG_JOINTS:
            self.assertIn(f"{joint} back. Counts:", out)
        ready = ast.literal_eval(out.split("Ready. Counts: ", 1)[1].splitlines()[0])
        end = ast.literal_eval(out.rsplit("back. Counts: ", 1)[1].splitlines()[0])
        for motor, value in ready.items():
            self.assertLessEqual(abs(end[motor] - value), limits.DRIFT_COUNTS, motor)

    def test_ctrl_c_before_a_jog_stops(self):
        answers = iter(["", KeyboardInterrupt])
        def ask(_prompt):
            answer = next(answers)
            if answer is KeyboardInterrupt:
                raise KeyboardInterrupt
            return answer
        code, out = run(ask, "--jog")
        self.assertEqual(code, 1)
        self.assertIn("Ready", out)
        self.assertNotIn("base +1 degree", out)


if __name__ == "__main__":
    unittest.main()
