"""Keyboard sessions with a fake event source and the simulated arm."""

import contextlib
import io
import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import arm, keys


class ObservedRobot(arm.SimulatedScorbot):
    def disconnect(self):
        super().disconnect()
        self._record("test_disconnected", motors_enabled=self._enabled)


def run(events, ask=lambda _prompt: ""):
    events = iter(events)

    def read():
        event = next(events)
        if isinstance(event, float):
            time.sleep(event)
            return None
        return event

    out = io.StringIO()
    with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(out), \
            patch.object(arm, "SimulatedScorbot", ObservedRobot):
        code = keys.main(["--simulate", "--logs", tmp], ask=ask, read=read)
        rows = [json.loads(line) for path in Path(tmp).glob("*.jsonl")
                for line in path.read_text(encoding="utf-8").splitlines()]
    return code, out.getvalue(), rows


def rows_for(rows, event):
    return [row for row in rows if row["event"] == event]


class KeyboardTests(unittest.TestCase):
    def test_release_stops_positive_base_and_second_key_is_ignored(self):
        code, out, rows = run([("1", True), 0.25, ("2", True), ("1", False),
                               ("2", True), ("2", False), ("ESC", True)])
        self.assertEqual(code, 0, out)
        start, = rows_for(rows, "velocity_jog_start")
        end, = rows_for(rows, "velocity_jog_complete")
        self.assertEqual((start["joint"], start["speed"], start["deadline_s"]), ("base", -10, 0.6))
        self.assertEqual(end["reason"], "stop")
        self.assertGreater(end["state"]["signed_encoder_counts"]["base"],
                           start["state"]["signed_encoder_counts"]["base"])
        self.assertIn("ignored", [row["result"] for row in rows_for(rows, "key_jog") if row["key"] == "2"])
        self.assertEqual(rows_for(rows, "session_end")[0]["outcome"], "escape")
        self.assertFalse(rows_for(rows, "test_disconnected")[0]["motors_enabled"])

    def test_repeat_renews_across_the_original_deadline(self):
        code, out, rows = run([("1", True), 0.4, ("1", True), 0.33, ("1", False), ("ESC", True)])
        self.assertEqual(code, 0, out)
        self.assertEqual([row["reason"] for row in rows_for(rows, "velocity_jog_complete")], ["stop"])
        self.assertIn("renewed", [row["result"] for row in rows_for(rows, "key_jog")])

    def test_no_release_closes_on_deadline_and_repeat_does_not_restart(self):
        code, out, rows = run([("1", True), 1.4, ("1", True), ("ESC", True)])
        self.assertEqual(code, 0, out)
        self.assertEqual(len(rows_for(rows, "velocity_jog_start")), 1)
        self.assertEqual([row["reason"] for row in rows_for(rows, "velocity_jog_complete")], ["deadline"])

    def test_space_stops_and_escape_collects_a_running_jog(self):
        code, out, rows = run([("1", True), 0.2, ("SPACE", True), ("1", True), ("1", False),
                               ("Q", True), 0.2, ("ESC", True)])
        self.assertEqual(code, 0, out)
        self.assertEqual([row["speed"] for row in rows_for(rows, "velocity_jog_start")], [-10, 10])
        self.assertEqual([row["reason"] for row in rows_for(rows, "velocity_jog_complete")], ["stop", "stop"])
        self.assertLess(rows_for(rows, "session_end")[0]["host_monotonic_ns"],
                        rows_for(rows, "test_disconnected")[0]["host_monotonic_ns"])

    def test_speed_keys_clamp_and_full_speed_starts(self):
        events = [("-", True), ("-", False)] * 5 + [("+", True), ("+", False)] * 10
        code, out, rows = run(events + [("1", True), ("1", False), ("ESC", True)])
        self.assertEqual(code, 0, out)
        self.assertEqual([row["speed"] for row in rows_for(rows, "key_jog") if row["result"] == "speed"],
                         [5, 2, 1, 1, 1, 2, 5, 10, 20, 30, 50, 75, 100, 100, 100])
        self.assertEqual([row["speed"] for row in rows_for(rows, "velocity_jog_start")], [-100])

    def test_gripper_keys_act_once_per_press(self):
        code, out, rows = run([("G", True), ("G", True), ("G", False), ("H", True), ("ESC", True)])
        self.assertEqual(code, 0, out)
        self.assertEqual([row["direction"] for row in rows_for(rows, "gripper_start")], ["open", "close"])
        self.assertEqual(out.count("gripper (vendor speed). Counts:"), 2)

    def test_eof_at_confirmation_never_homes(self):
        def closed(_prompt):
            raise EOFError

        with patch.object(arm.SimulatedScorbot, "vendor_home") as home:
            code, out, rows = run([], ask=closed)
        home.assert_not_called()
        self.assertEqual(code, arm.EXIT_DECLINED, out)
        self.assertFalse(rows_for(rows, "test_disconnected")[0]["motors_enabled"])

    def test_no_console_never_connects(self):
        out = io.StringIO()
        with patch.object(keys.sys.stdin, "isatty", return_value=False), \
                patch.object(arm, "Scorbot") as robot, contextlib.redirect_stdout(out):
            self.assertEqual(keys.main([]), 1)
        robot.assert_not_called()
        self.assertIn("Windows console", out.getvalue())
