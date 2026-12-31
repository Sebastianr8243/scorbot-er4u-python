"""scripts/lab_summary.py: the one-page read of lab-day logs, on hand-made records. No USB."""

import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest

from scripts import lab_summary
from scorbot.state import JOINTS


def write(folder, name, rows):
    path = Path(folder) / name
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    return path


class SummaryTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dir = folder.name

    def test_policy_run_line_and_failed_run(self):
        steps = [{"type": "policy_step", "measured_deg": {"base": 0.2 * i, "shoulder": 0, "elbow": 0},
                  "clamped": i == 1} for i in range(5)]
        ok = write(self.dir, "p.jsonl", [{"type": "session", "procedure": "policy_run"}, *steps,
                                         {"type": "after_policy", "result": {"passed": True, "policy_errors": 0,
                                                                              "problems": []}}])
        lines, problems = lab_summary.summarize(ok, {})
        self.assertEqual(problems, [])
        self.assertIn("5 steps, 1 clamped", lines[0])
        crashed = write(self.dir, "q.jsonl", [{"type": "session", "procedure": "policy_run"}, *steps])
        self.assertTrue(lab_summary.summarize(crashed, {})[1])

    def test_a_wildcard_expands_and_skips_controller_event_logs(self):
        a = write(self.dir, "base-01.jsonl", [{"type": "sample"}])
        write(self.dir, "base-01.controller.jsonl", [{"type": "event"}])
        found = lab_summary.expand([Path(self.dir) / "*.jsonl"])
        self.assertEqual([p.name for p in found], [a.name])
        with self.assertRaises(SystemExit):
            lab_summary.main([str(Path(self.dir) / "nothing-*.jsonl")])

    def arm_log(self, ok=True):
        """An arm.py log (row shapes from arm-real-20261211T024916): Home, then one jog step."""
        zero = dict.fromkeys(JOINTS, 0)
        return write(self.dir, "arm-real-20261211T024916.jsonl", [
            {"event": "connect"}, {"event": "home_led_check", "answer": "", "confirmed": True},
            {"event": "home_start", "controller_version": 14},
            {"event": "home_complete", "seconds": 77.0, "cycles": 4513, "lag_first": 1, "lag_max": 22},
            {"event": "jog_step", "joint": "base", "leg": "out", "speed_percent": 1, "total_ms": 362,
             "expected": zero | {"base": -141}, "measured": zero | {"base": -146 if ok else -20}, "ok": ok}])

    def test_an_arm_py_log_is_summarised_by_the_arm_report(self):
        lines, problems = lab_summary.summarize(self.arm_log(), {})
        out = "\n".join(lines)
        self.assertEqual(problems, [])
        self.assertIn("arm-real-20261211T024916.jsonl  ARM run (scripts/arm.py): PASS", out)
        self.assertIn("  Home: complete in 77.0 s, 4513 cycles, controller v14", out)
        self.assertIn("  Jog base out: ok; counts expected/measured base -141/-146", out)
        self.assertNotIn("not a record this tool knows", out)

    def test_a_failed_arm_py_step_is_a_problem_and_exit_code_1(self):
        path = self.arm_log(ok=False)
        with contextlib.redirect_stdout(io.StringIO()) as out:
            code = lab_summary.main([str(path)])
        self.assertEqual(code, 1)
        text = out.getvalue()
        self.assertIn("ARM run (scripts/arm.py): FAIL", text)
        self.assertEqual(text.count("counts missed the vendor target"), 1)   # once, as a PROBLEM line
        self.assertIn("  PROBLEM: jog base out: counts missed the vendor target", text)

    def test_unknown_file_and_bad_phone_argument(self):
        self.assertTrue(lab_summary.summarize(write(self.dir, "x.jsonl", [{"type": "hi"}]), {})[1])
        with self.assertRaises(SystemExit):
            lab_summary.parse_phone(["wrist=1"])


if __name__ == "__main__":
    unittest.main()
