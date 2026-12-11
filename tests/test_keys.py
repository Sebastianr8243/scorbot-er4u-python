"""Keyboard sessions with a fake event source and the simulated arm."""

import contextlib
import io
import json
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from scorbot import MotionStopped
from scripts import arm, keys


class ObservedRobot(arm.SimulatedScorbot):
    def disconnect(self):
        super().disconnect()
        self._record("test_disconnected", motors_enabled=self._enabled)


TOP_1, NUMPAD_1 = 0x31, 0x61
NON_TEXT_CODES = {"SPACE": 0x20, "ESC": 0x1B, "CTRL_C": ord("C"), "FOCUS": 0}


class FakeConsole:
    def __init__(self, frames):
        self.frames = iter(frames)
        self.held = set()
        self.window_focused = True

    def key_down(self, code):
        return code in self.held

    def foreground(self):
        return self.window_focused

    def read(self):
        event = next(self.frames)
        if isinstance(event, float):
            time.sleep(event)
            return []
        if callable(event):
            return event(self)
        if event is None:
            return []
        key, down, *explicit_code = event
        code = explicit_code[0] if explicit_code else NON_TEXT_CODES[key] if key in NON_TEXT_CODES else ord(key)
        if key != "FOCUS":
            (self.held.add if down else self.held.discard)(code)
        return [(key, code, down)]

    def clear(self):
        pass


def run(events, ask=lambda _prompt: ""):
    console = FakeConsole(events)

    out = io.StringIO()
    with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(out), \
            patch.object(arm, "SimulatedScorbot", ObservedRobot):
        code = keys.main(["--simulate", "--logs", tmp], ask=ask, console=contextlib.nullcontext(console))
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
        self.assertEqual((start["joint"], start["speed"], start["deadline_s"]), ("base", -20, 0.6))
        self.assertEqual(end["reason"], "stop")
        self.assertGreater(end["state"]["signed_encoder_counts"]["base"],
                           start["state"]["signed_encoder_counts"]["base"])
        self.assertIn("ignored", [row["result"] for row in rows_for(rows, "key_jog") if row["key"] == "2"])
        self.assertEqual(rows_for(rows, "session_end")[0]["outcome"], "escape")
        self.assertFalse(rows_for(rows, "test_disconnected")[0]["motors_enabled"])

    def test_two_second_hold_renews_without_key_repeats(self):
        code, out, rows = run([("1", True)] + [0.025] * 80 + [("1", False), ("ESC", True)])
        self.assertEqual(code, 0, out)
        self.assertEqual([row["reason"] for row in rows_for(rows, "velocity_jog_complete")], ["stop"])

    def test_no_release_closes_on_deadline_and_repeat_does_not_restart(self):
        code, out, rows = run([("1", True), 1.4, ("1", True), ("ESC", True)])
        self.assertEqual(code, 0, out)
        self.assertEqual(len(rows_for(rows, "velocity_jog_start")), 1)
        self.assertEqual([row["reason"] for row in rows_for(rows, "velocity_jog_complete")], ["deadline"])

    def test_space_stops_and_escape_collects_a_running_jog(self):
        code, out, rows = run([("1", True), 0.2, ("SPACE", True), ("1", True), ("1", False),
                               ("Q", True), 0.2, ("ESC", True)])
        self.assertEqual(code, 0, out)
        self.assertEqual([row["speed"] for row in rows_for(rows, "velocity_jog_start")], [-20, 20])
        self.assertEqual([row["reason"] for row in rows_for(rows, "velocity_jog_complete")], ["stop", "stop"])
        self.assertLess(rows_for(rows, "session_end")[0]["host_monotonic_ns"],
                        rows_for(rows, "test_disconnected")[0]["host_monotonic_ns"])

    def test_speed_keys_clamp_and_full_speed_starts(self):
        events = [("-", True), ("-", False)] * 5 + [("+", True), ("+", False)] * 10
        code, out, rows = run(events + [("1", True), ("1", False), ("ESC", True)])
        self.assertEqual(code, 0, out)
        self.assertEqual([row["speed"] for row in rows_for(rows, "key_jog") if row["result"] == "speed"],
                         [10, 5, 2, 1, 1, 2, 5, 10, 20, 30, 50, 75, 100, 100, 100])
        self.assertEqual([row["speed"] for row in rows_for(rows, "velocity_jog_start")], [-100])

    def test_gripper_interruption_discards_movement_keys_while_busy(self):
        for stop_key in ("SPACE", "ESC", "CTRL_C"):
            with self.subTest(stop_key=stop_key):
                started, stopped = threading.Event(), threading.Event()
                robot = Mock()

                def move(started=started, stopped=stopped):
                    started.set()
                    self.assertTrue(stopped.wait(1), "the input loop did not stop the gripper")
                    raise MotionStopped("stopped")

                robot.open_gripper.side_effect = move
                robot.request_stop.side_effect = stopped.set

                def during_move(console, started=started):
                    self.assertTrue(started.wait(1))
                    console.held.update((ord("2"), ord("H")))
                    return [("2", ord("2"), True), ("H", ord("H"), True)]

                frames = [("G", True), during_move, (stop_key, True), ("ESC", True)]
                outcome = keys.KeyboardJog(robot).run(FakeConsole(frames))
                self.assertEqual(outcome, "ctrl_c" if stop_key == "CTRL_C" else "escape")
                robot.request_stop.assert_called_once()
                robot.start_velocity_jog.assert_not_called()
                robot.close_gripper.assert_not_called()

    def test_release_poll_ignores_queued_repeats_and_other_keyup(self):
        robot, jog = self.fake_jog()

        def released(console):
            console.held.remove(TOP_1)  # its key-up record was delivered elsewhere
            return [("1", TOP_1, True)] * 3

        def after_release(_console):
            jog.stop.assert_called_once()
            self.assertEqual(jog.renew.call_count, 2)
            return [("ESC", 0, True)]

        frames = [("1", True), ("1", True, NUMPAD_1), ("1", False, NUMPAD_1), released, after_release]
        keys.KeyboardJog(robot).run(FakeConsole(frames))
        robot.start_velocity_jog.assert_called_once()

    def test_focus_loss_requires_fresh_press_even_if_focus_returns_in_same_poll(self):
        for use_window in (False, True):
            with self.subTest(use_window=use_window):
                robot, jog = self.fake_jog()

                def lose_focus(console, use_window=use_window):
                    if use_window:
                        console.window_focused = False
                        return []
                    return [("FOCUS", 0, False), ("FOCUS", 0, True)]

                def regain_focus(console, jog=jog):
                    console.window_focused = True
                    jog.stop.assert_called_once()
                    return [("1", TOP_1, True)]

                def release_elsewhere(console, robot=robot):
                    robot.start_velocity_jog.assert_called_once()
                    console.held.clear()
                    return []

                frames = [("1", True), lose_focus, regain_focus, release_elsewhere,
                          ("1", True), ("ESC", True)]
                keys.KeyboardJog(robot).run(FakeConsole(frames))
                self.assertEqual(robot.start_velocity_jog.call_count, 2)

    @staticmethod
    def fake_jog():
        robot = Mock()
        jog = robot.start_velocity_jog.return_value
        jog.done, jog.reason, jog.speed, jog.joint = False, "stop", -10, "base"
        jog.stop.return_value = SimpleNamespace(signed_encoder_counts={"base": 0})
        return robot, jog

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

    def test_ctrl_c_console_record_stops_exits_and_restores_mode(self):
        kernel, user = Mock(), Mock()
        saved_mode = 0x01F7

        def get_mode(_handle, mode):
            mode._obj.value = saved_mode
            return True

        def count(_handle, queued):
            queued._obj.value = 1
            return True

        def read(_handle, records, _count, received):
            records[0].kind = 1
            records[0].key = keys.KeyEvent(down=1, virtual_key=ord("C"), modifiers=0x0008)
            received._obj.value = 1
            return True

        kernel.GetConsoleMode.side_effect = get_mode
        kernel.GetNumberOfConsoleInputEvents.side_effect = count
        kernel.ReadConsoleInputW.side_effect = read
        user.GetAsyncKeyState.return_value = 1  # low bit alone never means held
        robot = Mock()
        with patch.object(keys.sys, "platform", "win32"), patch.object(keys.sys.stdin, "isatty", return_value=True), \
                patch.object(keys.ctypes, "WinDLL", side_effect=(kernel, user), create=True):
            with keys.ConsoleKeys() as console:
                self.assertFalse(console.key_down(TOP_1))
                outcome = keys.KeyboardJog(robot).run(console)
        self.assertEqual(outcome, "ctrl_c")
        robot.request_stop.assert_called_once()
        self.assertEqual([call.args[1] for call in kernel.SetConsoleMode.call_args_list], [0x0080, saved_mode])
