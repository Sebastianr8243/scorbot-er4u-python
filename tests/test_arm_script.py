"""scripts/arm.py on the simulated arm: one Enter homes; Ctrl+C at the prompt homes nothing."""

import contextlib
import io
import tempfile
import unittest

from scripts import arm


def run(ask):
    out = io.StringIO()
    with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(out):
        code = arm.main(["--simulate", "--logs", tmp], ask=ask)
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


if __name__ == "__main__":
    unittest.main()
