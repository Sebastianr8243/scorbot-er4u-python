"""Unit tests for the saved Home run health check and arm.py --report."""

import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scorbot.faults import format_guidance, guidance_for
from scorbot.review import format_home_run_report, home_run_report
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


if __name__ == "__main__":
    unittest.main()
