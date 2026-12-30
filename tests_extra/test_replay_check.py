"""``scripts/replay_check.py``: pauses after a ``47`` and replayed echoes in a Home log (LEDGER PL142)."""

import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import replay_check


def packets(commands, *, pause_before=None, replay_at=None, timed=True):
    """One OUT and one IN per command, 2 ms apart. The echo is the ID just sent; from ``replay_at`` it is 45 back."""
    rows, now = [], 0
    for index, command in enumerate(commands):
        if index == pause_before:
            now += 90_000_000
        sent = 100 + index
        for direction, first in (("out", sent), ("in", sent - 45 if index == replay_at else sent)):
            data = bytearray(64)
            data[0] = first % 256
            data[4] = command if direction == "out" else 0
            row = {"direction": direction, "host_monotonic_ns": now, "hex": data.hex()}
            if timed:
                row.update(perf_start_ns=now, perf_end_ns=now + 500_000)
            rows.append(row)
            now += 1_000_000
    return rows


NOP, CLEAR = 0x0D, 0x47
COMMANDS = [NOP] * 5 + [CLEAR] + [NOP] * 10


def run(trace, result="home_complete"):
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "log.jsonl"
        rows = [{"event": "motion_trace", "joint": "vendor_home", "packets": trace, "dropped_packets": 0},
                {"event": result, "error": "Vendor home failed (error 201)" if result == "home_failed" else None}]
        path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            code = replay_check.main([str(path)])
        return code, output.getvalue()


class ReplayCheckTests(unittest.TestCase):
    def test_a_clean_run_passes(self):
        code, text = run(packets(COMMANDS))
        self.assertEqual(code, 0)
        self.assertIn("1 stop commands (47), 0 followed by a pause, 0 replays", text)

    def test_a_pause_after_a_stop_command_and_a_replay_are_counted(self):
        code, text = run(packets(COMMANDS, pause_before=6, replay_at=8), "home_failed")
        self.assertEqual(code, 1)
        self.assertIn("1 followed by a pause, 1 replays", text)
        self.assertIn("error 201", text)

    def test_a_pause_far_from_a_stop_command_is_not_counted(self):
        code, text = run(packets(COMMANDS, pause_before=2))
        self.assertEqual(code, 0)
        self.assertIn("0 followed by a pause", text)

    def test_a_log_without_call_timing_still_counts_replays(self):
        code, text = run(packets(COMMANDS, replay_at=8, timed=False))
        self.assertEqual(code, 1)
        self.assertIn("pauses not measured", text)
        self.assertIn("1 replays", text)

    def test_a_log_without_a_home_trace_is_an_error(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "log.jsonl"
            path.write_text('{"event": "connect"}\n', encoding="utf-8")
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(replay_check.main([str(path)]), 2)

    def test_a_wildcard_is_expanded_because_powershell_does_not(self):
        with tempfile.TemporaryDirectory() as folder:
            for name in ("arm-real-1.jsonl", "arm-real-2.jsonl"):
                (Path(folder) / name).write_text('{"event": "connect"}\n', encoding="utf-8")
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(replay_check.main([str(Path(folder) / "arm-real-*.jsonl")]), 2)
                self.assertEqual(replay_check.main([str(Path(folder) / "none-*.jsonl")]), 2)
            self.assertIn("arm-real-1.jsonl: no vendor", out.getvalue())
            self.assertIn("arm-real-2.jsonl: no vendor", out.getvalue())
            self.assertIn("no log matches", out.getvalue())


if __name__ == "__main__":
    unittest.main()
