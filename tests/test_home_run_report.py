"""Unit tests for the saved Home run health check and arm.py --report."""

import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scorbot.faults import format_guidance, guidance_for
from scorbot.review import arm_run_report, format_home_run_report, home_run_report
from scripts import arm


def make_packet(direction: str, host_monotonic_ns: int, byte0: int, byte4: int = 0x0D) -> dict:
    raw = bytearray(64)
    raw[0] = byte0 & 0xFF
    raw[4] = byte4 & 0xFF
    return {
        "direction": direction,
        "host_monotonic_ns": host_monotonic_ns,
        "hex": raw.hex(),
    }


def write_jsonl(path: Path, rows: list[dict]) -> None:
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")


class HomeRunReportTests(unittest.TestCase):
    def test_complete_run_with_fast_clear_passes(self):
        rows = [
            {"event": "home_start", "controller_version": 14},
            {
                "event": "motion_trace",
                "joint": "vendor_home",
                "packets": [
                    make_packet("in", 0, byte0=1),
                    make_packet("out", 1_000_000, byte0=2, byte4=0x47),
                    make_packet("out", 2_000_000, byte0=3, byte4=0x0D),
                ],
            },
            {
                "event": "home_complete",
                "seconds": 79.7,
                "cycles": 4563,
                "lag_first": 0,
                "lag_max": 2,
                "axes": ["shoulder", "elbow", "wrist_roll", "wrist_pitch", "base", "gripper"],
            },
        ]
        report = home_run_report(rows)
        self.assertEqual(report["result"], "complete")
        self.assertEqual(report["verdict"], "PASS")
        self.assertEqual(report["problems"], [])
        self.assertEqual(report["controller_version"], 14)
        self.assertEqual(report["seconds"], 79.7)
        self.assertEqual(report["cycles"], 4563)
        self.assertEqual(report["lag_max"], 2)
        self.assertEqual(report["trace_lag_max"], 2)
        self.assertEqual(report["clears"], 1)
        self.assertEqual(report["clear_gap_ms_max"], 1.0)

        text = format_home_run_report(report)
        self.assertIn("Home: complete in 79.7 s, 4563 cycles, controller v14", text)
        self.assertIn("CLEARs 1, longest gap to next write 1.0 ms", text)
        self.assertIn("Verdict: PASS", text)

    def test_warning_lag_passes_with_warning_line(self):
        rows = [
            {"event": "home_start", "controller_version": 14},
            {"event": "home_complete", "seconds": 60.0, "cycles": 3000, "lag_first": 0, "lag_max": 47},
        ]
        report = home_run_report(rows)
        self.assertEqual(report["verdict"], "PASS")
        self.assertTrue(any(p.startswith("warning:") for p in report["problems"]))

        text = format_home_run_report(report)
        self.assertIn("Lag max 47 of 51 (margin 4)", text)
        self.assertTrue(any(line.startswith("warning:") for line in text.splitlines()))
        self.assertIn("Verdict: PASS", text)

    def test_slow_clear_gap_fails(self):
        rows = [
            {"event": "home_start", "controller_version": 14},
            {
                "event": "motion_trace",
                "joint": "vendor_home",
                "packets": [
                    make_packet("in", 0, byte0=1),
                    make_packet("out", 1_000_000, byte0=2, byte4=0x47),
                    make_packet("out", 41_000_000, byte0=3, byte4=0x0D),
                ],
            },
            {"event": "home_complete", "seconds": 80.0, "cycles": 4000, "lag_first": 0, "lag_max": 2},
        ]
        report = home_run_report(rows)
        self.assertEqual(report["clear_gap_ms_max"], 40.0)
        self.assertEqual(report["verdict"], "FAIL")
        self.assertTrue(any(not p.startswith("warning:") for p in report["problems"]))
        self.assertTrue(any("15.6 ms resolution" in p and "PR #266" in p for p in report["problems"]))

    def test_clear_gap_within_clock_tick_passes(self):
        rows = [
            {"event": "home_start", "controller_version": 14},
            {
                "event": "motion_trace",
                "joint": "vendor_home",
                "packets": [
                    make_packet("in", 0, byte0=1),
                    make_packet("out", 1_000_000, byte0=2, byte4=0x47),
                    make_packet("out", 16_600_000, byte0=3, byte4=0x0D),
                ],
            },
            {"event": "home_complete", "seconds": 80.0, "cycles": 4000, "lag_first": 0, "lag_max": 2},
        ]
        report = home_run_report(rows)
        self.assertAlmostEqual(report["clear_gap_ms_max"], 15.6)
        self.assertEqual(report["problems"], [])
        self.assertEqual(report["verdict"], "PASS")

    def test_home_failed_with_error_201_includes_guidance(self):
        err = "Vendor home failed on the wrist_m1 (error 201): 201: impact flag 0x08 on wrist_m1"
        rows = [
            {"event": "home_start", "controller_version": 14},
            {"event": "home_failed", "error": err},
        ]
        report = home_run_report(rows)
        self.assertEqual(report["result"], "failed")
        self.assertEqual(report["error"], err)
        self.assertEqual(report["verdict"], "FAIL")

        text = format_home_run_report(report)
        self.assertIn("Verdict: FAIL", text)
        self.assertIn(format_guidance(guidance_for(err)), text)

    def test_no_home_rows_fails(self):
        report = home_run_report([{"event": "connected"}])
        self.assertEqual(report["result"], "no home")
        self.assertEqual(report["verdict"], "FAIL")
        self.assertIsNone(report["lag_max"])
        self.assertIsNone(report["trace_lag_max"])
        self.assertIsNone(report["clear_gap_ms_max"])

        text = format_home_run_report(report)
        self.assertIn("Home: no home", text)
        self.assertIn("Verdict: FAIL", text)

    def test_trace_lag_wraparound_and_worker_crash_fail(self):
        rows = [
            {"event": "home_start", "controller_version": 14},
            {
                "event": "motion_trace",
                "joint": "vendor_home",
                "packets": [
                    make_packet("in", 0, byte0=250),
                    make_packet("out", 1_000_000, byte0=46, byte4=0x0D),  # (46 - 250) % 255 = 51
                ],
            },
            {"event": "sync_worker_crashed", "error": "read failed"},
            {"event": "home_complete", "seconds": 50.0, "cycles": 2500, "lag_first": 0, "lag_max": 10},
        ]
        report = home_run_report(rows)
        self.assertEqual(report["lag_max"], 10)
        self.assertEqual(report["trace_lag_max"], 51)
        self.assertEqual(report["verdict"], "FAIL")
        self.assertTrue(any("sync worker crashed" in p for p in report["problems"]))
        self.assertFalse(any("lag" in p.lower() for p in report["problems"]))
        self.assertIn("Lag max 10 of 51 (margin 41)", format_home_run_report(report))

    def test_trace_lag_fallback_fails_when_home_complete_lag_absent(self):
        rows = [
            {"event": "home_start", "controller_version": 14},
            {
                "event": "motion_trace",
                "joint": "vendor_home",
                "packets": [
                    make_packet("in", 0, byte0=250),
                    make_packet("out", 1_000_000, byte0=46, byte4=0x0D),  # (46 - 250) % 255 = 51
                ],
            },
            {"event": "home_complete", "seconds": 50.0, "cycles": 2500},
        ]
        report = home_run_report(rows)
        self.assertEqual(report["lag_max"], 51)
        self.assertEqual(report["trace_lag_max"], 51)
        self.assertEqual(report["verdict"], "FAIL")
        self.assertTrue(any("51" in p for p in report["problems"]))
        self.assertIn("Lag max 51 of 51 (margin 0)", format_home_run_report(report))

    def test_arm_main_report_never_connects_or_writes_logs(self):
        pass_rows = [
            {"event": "home_start", "controller_version": 14},
            {"event": "home_complete", "seconds": 70.0, "cycles": 3500, "lag_first": 0, "lag_max": 5},
        ]
        fail_rows = [
            {"event": "home_start", "controller_version": 14},
            {"event": "home_failed", "error": "Vendor home failed on the wrist_m1 (error 201): 201: impact flag 0x08"},
        ]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pass_log = root / "pass.jsonl"
            fail_log = root / "fail.jsonl"
            logs_dir = root / "logs"
            logs_dir.mkdir()
            write_jsonl(pass_log, pass_rows)
            write_jsonl(fail_log, fail_rows)

            with patch.object(arm, "Scorbot") as mock_real, patch.object(arm, "SimulatedScorbot") as mock_sim:
                out_pass = io.StringIO()
                with contextlib.redirect_stdout(out_pass):
                    code_pass = arm.main(["--report", str(pass_log), "--logs", str(logs_dir)])

                out_fail = io.StringIO()
                with contextlib.redirect_stdout(out_fail):
                    code_fail = arm.main(["--report", str(fail_log), "--logs", str(logs_dir)])

            mock_real.assert_not_called()
            mock_sim.assert_not_called()
            self.assertEqual(list(logs_dir.iterdir()), [])
            self.assertEqual(code_pass, 0, out_pass.getvalue())
            self.assertIn("Verdict: PASS", out_pass.getvalue())
            self.assertEqual(code_fail, 1, out_fail.getvalue())
            self.assertIn("Verdict: FAIL", out_fail.getvalue())


HOME_ROWS = [
    {"event": "home_start", "controller_version": 14},
    {"event": "home_complete", "seconds": 77.0, "cycles": 4513, "lag_first": 1, "lag_max": 22},
]
ZERO = {"base": 0, "shoulder": 0, "elbow": 0, "wrist_motor_1": 0, "wrist_motor_2": 0, "gripper": 0}


def jog_step(joint="base", leg="out", expected=None, measured=None, ok=True, **extra):
    """A jog_step row as arm.py writes it (shape from arm-real-20261211T024916)."""
    row = {"event": "jog_step", "joint": joint, "leg": leg, "speed_percent": 1, "total_ms": 362, "ok": ok}
    if expected is not None:
        row.update(expected=ZERO | expected, measured=ZERO | measured)
    return row | extra


STREAM_START = {"event": "stream_start", "speed_fraction": 0.25, "wrist": False,
                "start_counts_from_home": {"base": 1, "shoulder": 2, "elbow": 6}}
STREAM_TRIAL = {"event": "stream_trial", "passed": True, "speed_percent": 25.0, "overshoot": 3,
                "other_motor_travel": 2, "final_counts_from_home": {"base": 0, "shoulder": 1, "elbow": 0}}


class ArmRunReportTests(unittest.TestCase):
    def report_text(self, rows):
        report = arm_run_report(rows)
        return report, format_home_run_report(report)

    def test_home_only_log_reads_exactly_as_before(self):
        self.assertEqual(format_home_run_report(arm_run_report(HOME_ROWS)),
                         format_home_run_report(home_run_report(HOME_ROWS)))

    def test_each_jog_step_gets_a_line_with_expected_and_measured_counts(self):
        rows = HOME_ROWS + [
            jog_step("base", "out", {"base": -141}, {"base": -146, "shoulder": -6, "elbow": 2}),
            jog_step("base", "back", {"base": 141}, {"base": 146, "elbow": -2}),
        ]
        report, text = self.report_text(rows)
        self.assertEqual(report["verdict"], "PASS")
        self.assertIn("Jog base out: ok; counts expected/measured base -141/-146, shoulder 0/-6, elbow 0/2",
                      text)
        self.assertIn("Jog base back: ok; counts expected/measured base 141/146, elbow 0/-2", text)
        self.assertTrue(text.endswith("Verdict: PASS"))

    def test_a_jog_step_that_missed_its_target_fails(self):
        rows = HOME_ROWS + [jog_step("elbow", "out", {"elbow": 113}, {"elbow": 60}, ok=False)]
        report, text = self.report_text(rows)
        self.assertEqual(report["verdict"], "FAIL")
        self.assertIn("Jog elbow out: FAILED; counts expected/measured elbow 113/60", text)
        self.assertIn("jog elbow out: counts missed the vendor target", text)

    def test_a_jog_step_that_raised_fails_with_its_error(self):
        rows = HOME_ROWS + [jog_step("shoulder", "back", ok=False, error="ScorbotError: link lost")]
        report, text = self.report_text(rows)
        self.assertEqual(report["verdict"], "FAIL")
        self.assertIn("Jog shoulder back: FAILED (ScorbotError: link lost)", text)

    def test_a_passed_stream_trial_gets_one_line_and_passes(self):
        rows = HOME_ROWS + [STREAM_START, {"event": "stream_trace"}, {"event": "stream_complete"}, STREAM_TRIAL]
        report, text = self.report_text(rows)
        self.assertEqual(report["verdict"], "PASS", text)
        self.assertIn("Stream 1: complete; trial PASSED at 25%, overshoot 3, other-motor travel 2, "
                      "final counts from Home base 0, shoulder 1, elbow 0", text)

    def test_a_stream_with_no_trial_row_warns_but_does_not_fail(self):
        # arm-real-20261211T025719: written before arm.py logged stream_trial.
        rows = HOME_ROWS + [STREAM_START, {"event": "stream_trace"}, {"event": "stream_complete"}]
        report, text = self.report_text(rows)
        self.assertEqual(report["verdict"], "PASS")
        self.assertIn("Stream 1: complete; no stream_trial row", text)
        self.assertTrue(any(p.startswith("warning:") and "stream 1" in p for p in report["problems"]))

    def test_a_stream_fault_fails(self):
        rows = HOME_ROWS + [STREAM_START, {"event": "stream_fault", "error": "Stream fault: arm is not following"},
                            {"event": "stream_trace"},
                            {"event": "session_end", "outcome": "stopped",
                             "error": "ScorbotError: Stream fault: arm is not following"}]
        report, text = self.report_text(rows)
        self.assertEqual(report["verdict"], "FAIL")
        self.assertIn("Stream 1: FAULT: Stream fault: arm is not following", text)
        self.assertIn("Session: stopped: ScorbotError: Stream fault: arm is not following", text)

    def test_a_failed_trial_check_fails_through_session_end(self):
        error = ("ScorbotError: Trial result: FAILED. Reached target: True. Returned: True. Final counts: "
                 "{'base': 0}. Overshoot: 31. Other motor travel: 2. Review the log before retrying.")
        rows = HOME_ROWS + [STREAM_START, {"event": "stream_complete"},
                            {"event": "session_end", "outcome": "stopped", "error": error}]
        report, text = self.report_text(rows)
        self.assertEqual(report["verdict"], "FAIL")
        self.assertIn("Stream 1: complete; no stream_trial row", text)
        self.assertIn(f"Session: stopped: {error}", text)

    def test_a_stopped_stream_and_a_refused_stream_fail(self):
        rows = HOME_ROWS + [{"event": "stream_refused_not_home", "counts_from_home": {"base": 40}},
                            STREAM_START, {"event": "stream_stopped", "reason": "operator"}]
        report, text = self.report_text(rows)
        self.assertEqual(report["verdict"], "FAIL")
        self.assertIn("Stream 1: stopped (operator)", text)
        self.assertTrue(any("stream_refused_not_home" in p for p in report["problems"]))

    def test_arm_main_report_prints_jog_lines_and_fails_on_a_bad_step(self):
        rows = HOME_ROWS + [jog_step("base", "out", {"base": -141}, {"base": 20}, ok=False)]
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "jog.jsonl"
            write_jsonl(log, rows)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = arm.main(["--report", str(log)])
        self.assertEqual(code, 1)
        self.assertIn("Jog base out: FAILED", out.getvalue())
        self.assertIn("Verdict: FAIL", out.getvalue())


if __name__ == "__main__":
    unittest.main()
