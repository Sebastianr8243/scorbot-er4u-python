"""scorbot.bridge's FakeArm, taught points and box, and the two arm-server example scripts. No server, no DLL."""

import _thread
import json
import math
import socket
import tempfile
import threading
import time
import unittest
from pathlib import Path

from examples import arm_characterise, arm_latency, pick_place
from scorbot import bridge


class TaughtPointTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.positions = Path(self.dir.name) / "positions.json"
        self.box = Path(self.dir.name) / "arm.json"

    def test_teach_then_go_returns_to_the_point(self):
        arm = bridge.FakeArm(start=(300, 10, 150))
        arm.teach("above_a", self.positions, self.box)
        arm.move_by(dz=-40)
        arm.teach("at_a", self.positions, self.box)
        self.assertEqual(json.loads(self.box.read_text())["box_mm"]["z"], [110, 150])
        arm.go("above_a", self.positions)
        self.assertEqual((arm.x, arm.y, arm.z), (300, 10, 150))

    def test_cli_calibration_dir_keeps_one_arms_files_apart(self):
        from unittest import mock
        arm = bridge.FakeArm(start=(300, 10, 150))
        with mock.patch.object(bridge, "Arm", return_value=arm), mock.patch("builtins.print"):
            self.assertEqual(bridge.main(["--calibration-dir", str(Path(self.dir.name) / "arm3"), "teach", "p"]), 0)
            arm.move_by(dz=-40)
            self.assertEqual(bridge.main(["--calibration-dir", str(Path(self.dir.name) / "arm3"), "go", "p"]), 0)
        self.assertEqual(arm.z, 150)
        self.assertTrue((Path(self.dir.name) / "arm3" / "positions.json").exists())
        self.assertTrue((Path(self.dir.name) / "arm3" / "arm.json").exists())

    def test_go_restores_the_wrist(self):
        arm = bridge.FakeArm()
        arm.wrist_by(dpitch=200)
        arm.teach("tilted", self.positions, self.box)
        arm.wrist_by(dpitch=200, droll=50)
        arm.go("tilted", self.positions)
        self.assertEqual((arm.pitch, arm.roll), (200, 0))
        arm.wrist_by(droll=50)
        arm.move_to(300, 0, 200)            # no pitch or roll given: the wrist stays
        self.assertEqual((arm.pitch, arm.roll), (200, 50))

    def test_go_to_an_unknown_name_is_refused(self):
        with self.assertRaisesRegex(bridge.ArmError, "no taught position"):
            bridge.FakeArm().go("nowhere", self.positions)

    def test_widen_box_keeps_other_keys(self):
        self.box.write_text(json.dumps({"note": "kept"}))
        bridge.widen_box(self.box, [(1, 2, 3), (-1, 5, 0)])
        data = json.loads(self.box.read_text())
        self.assertEqual(data["note"], "kept")
        self.assertEqual(data["box_mm"], {"x": [-1, 1], "y": [2, 5], "z": [0, 3]})

    def test_measured_flag_survives_teach(self):
        bridge.widen_box(self.box, [(1, 2, 3)])
        self.assertFalse(json.loads(self.box.read_text())["measured"])
        bridge.widen_box(self.box, [(1, 2, 3)], measured=True)
        bridge.FakeArm().teach("a", self.positions, self.box)
        self.assertTrue(json.loads(self.box.read_text())["measured"])

    def test_position_from_a_reply_converts_xyz_to_mm(self):
        position = bridge.Position.from_reply({"xyz": [300000, -5000, 200000, -63000, 10], "encoder": [1]})
        self.assertEqual((position.x, position.y, position.z, position.pitch, position.roll), (300, -5, 200, -63000, 10))
        self.assertIsNone(bridge.Position.from_reply({"ok": True}))

    def test_fake_move_to_needs_a_home(self):
        arm = bridge.FakeArm(homed=False)
        with self.assertRaises(bridge.ArmError):
            arm.move_to(1, 2, 3)
        arm.home()
        arm.move_to(1, 2, 3)

    def test_fake_move_joints_records_and_updates_where(self):
        arm = bridge.FakeArm()
        self.assertEqual(arm.where().joint, [0, 0, 0, 0, 0])
        pos = arm.move_joints([1000.0, -2000, 3000, 0, 500])
        self.assertEqual(arm.commands[-1], ("move_joints", (1000, -2000, 3000, 0, 500)))
        self.assertEqual(pos.joint, [1000, -2000, 3000, 0, 500])
        self.assertEqual(arm.where().joint, [1000, -2000, 3000, 0, 500])

    def test_fake_move_joints_needs_a_home(self):
        arm = bridge.FakeArm(homed=False)
        with self.assertRaisesRegex(bridge.ArmError, "needs a Home"):
            arm.move_joints([1, 2, 3, 4, 5])
        arm.home()
        arm.move_joints([1, 2, 3, 4, 5])

    def test_fake_move_joints_rejects_bad_values(self):
        arm = bridge.FakeArm()
        for bad in (
            [1, 2, 3, 4],
            [1.5, 0, 0, 0, 0],
            [float("nan"), 0, 0, 0, 0],
            [float("inf"), 0, 0, 0, 0],
            [float("-inf"), 0, 0, 0, 0],
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                arm.move_joints(bad)


class ClientTests(unittest.TestCase):
    """The real Arm client against a one-connection stand-in server on localhost. No DLL."""

    def serve(self, replies):
        """Answer each received line with the next canned reply (a callable gets the request); returns the port."""
        listener = socket.socket()
        listener.bind(("127.0.0.1", 0))
        listener.listen(1)
        self.addCleanup(listener.close)
        self.requests = []

        def run():
            connection, _ = listener.accept()
            with connection, connection.makefile("rwb") as stream:
                for reply in replies:
                    request = json.loads(stream.readline())
                    self.requests.append(request)
                    for line in reply(request) if callable(reply) else [reply]:
                        stream.write((json.dumps(line) + "\n").encode())
                    stream.flush()

        threading.Thread(target=run, daemon=True).start()
        return listener.getsockname()[1]

    def test_where_sends_one_line_and_returns_mm(self):
        port = self.serve([lambda r: [{"id": r["id"], "ok": True, "xyz": [300000, 0, 200000, 1, 2]}]])
        with bridge.Arm(port=port, timeout=5) as arm:
            position = arm.where()
        self.assertEqual(self.requests[0]["op"], "where")
        self.assertEqual((position.x, position.y, position.z, position.pitch, position.roll), (300, 0, 200, 1, 2))

    def test_a_reply_for_an_earlier_request_is_skipped(self):
        port = self.serve([lambda r: [{"id": r["id"] - 1, "ok": False, "error": "stale"},
                                      {"id": r["id"], "ok": True, "xyz": [1000, 2000, 3000, 0, 0]}]])
        with bridge.Arm(port=port, timeout=5) as arm:
            self.assertEqual(arm.where().z, 3)

    def test_a_refusal_raises_with_the_servers_whole_reply(self):
        port = self.serve([lambda r: [{"id": r["id"], "ok": False, "error": "each of dx, dy, dz must be at most 50 mm"}]])
        with bridge.Arm(port=port, timeout=5) as arm, self.assertRaisesRegex(bridge.ArmError, "at most 50") as caught:
            arm.move_by(dx=60)
        self.assertEqual(self.requests[0], {"op": "move_by", "id": 1, "dx": 60, "dy": 0.0, "dz": 0.0})
        self.assertFalse(caught.exception.reply["ok"])

    def test_a_dll_hang_reply_keeps_the_physical_stop_warning(self):
        # the server sends code 8 together with its own short error text; the warning must not be lost
        port = self.serve([lambda r: [{"id": r["id"], "ok": False, "code": 8, "error": "a DLL call did not return"}]])
        with bridge.Arm(port=port, timeout=5) as arm, self.assertRaises(bridge.ArmError) as caught:
            arm.move_by(dx=1)
        self.assertRegex(str(caught.exception), "(?i)physical stop")
        self.assertIn("a DLL call did not return", str(caught.exception))
        self.assertEqual(caught.exception.reply["code"], 8)

    def test_a_busy_server_is_reported_as_busy(self):
        port = self.serve([lambda r: [{"ok": False, "busy": True, "error": "busy: another client is connected"}]])
        with bridge.Arm(port=port, timeout=5) as arm, self.assertRaisesRegex(bridge.ArmError, "busy: another client"):
            arm.where()

    def test_a_closed_connection_raises(self):
        port = self.serve([lambda r: []])
        with bridge.Arm(port=port, timeout=5) as arm, self.assertRaisesRegex(bridge.ArmError, "closed the connection"):
            arm.where()

    def test_ctrl_c_interrupts_a_wait_and_asks_for_stop(self):
        # A socket read that blocks for the whole timeout is not woken by Ctrl+C on Windows (checked 2026-10-26,
        # Python 3.13), so a move could not be stopped from the keyboard. The client has to wake up often.
        gate = threading.Event()
        self.addCleanup(gate.set)
        port = self.serve([lambda r: (gate.wait(5), [])[1], lambda r: []])
        started = time.monotonic()
        with bridge.Arm(port=port, timeout=30) as arm:
            timer = threading.Timer(0.3, _thread.interrupt_main)
            self.addCleanup(timer.cancel)       # a setup failure must not leave it to interrupt the next test
            timer.start()
            with self.assertRaises(KeyboardInterrupt):
                arm.where()
            elapsed = time.monotonic() - started
            gate.set()
            for _ in range(40):
                if len(self.requests) > 1:
                    break
                time.sleep(0.05)
        self.assertLess(elapsed, 2.0)
        self.assertEqual([request["op"] for request in self.requests], ["where", "stop"])

    def test_a_reply_that_never_comes_times_out_as_an_arm_error(self):
        gate = threading.Event()
        self.addCleanup(gate.set)
        port = self.serve([lambda r: (gate.wait(5), [])[1]])
        with bridge.Arm(port=port, timeout=0.5) as arm, self.assertRaisesRegex(bridge.ArmError, "no reply"):
            arm.where()

    def test_a_confirmed_stop_is_ok(self):
        port = self.serve([lambda r: [{"id": r["id"], "ok": True}]])
        with bridge.Arm(port=port, timeout=5) as arm:
            arm.stop_confirmed()
        self.assertEqual(self.requests[0]["op"], "stop")

    def test_a_stop_met_by_a_busy_line_is_a_failure(self):
        port = self.serve([lambda r: [{"ok": False, "busy": True, "error": "busy: another client is connected"}]])
        with bridge.Arm(port=port, timeout=5) as arm, self.assertRaisesRegex(bridge.ArmError, "busy: another client"):
            arm.stop_confirmed()

    def test_a_stop_with_no_reply_is_a_failure(self):
        gate = threading.Event()
        self.addCleanup(gate.set)
        port = self.serve([lambda r: (gate.wait(5), [])[1]])
        with bridge.Arm(port=port, timeout=5) as arm, self.assertRaisesRegex(bridge.ArmError, "stop was not confirmed"):
            arm.stop_confirmed(timeout=0.5)

    def test_the_stop_command_exits_nonzero_unless_confirmed(self):
        from contextlib import redirect_stdout
        from io import StringIO
        port = self.serve([lambda r: [{"ok": False, "busy": True, "error": "busy: another client is connected"}]])
        out = StringIO()
        with redirect_stdout(out):
            code = bridge.main(["--port", str(port), "stop"])
        self.assertEqual(code, 1)
        self.assertNotIn("ok", out.getvalue().split())
        port = self.serve([lambda r: [{"id": r["id"], "ok": True}]])
        out = StringIO()
        with redirect_stdout(out):
            code = bridge.main(["--port", str(port), "stop"])
        self.assertEqual((code, out.getvalue().strip()), (0, "ok"))

    def test_no_server_says_to_start_it(self):
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        with self.assertRaisesRegex(bridge.ArmError, "start tools/usbc_server first"):
            bridge.Arm(port=port)

    def test_move_joints_sends_ints_and_validates(self):
        target = [1000, -2000, 3000, 0, 500]
        port = self.serve([lambda r: [{"id": r["id"], "ok": True,
                                      "xyz": [300000, 0, 200000, 0, 0], "joint": target}]])
        with bridge.Arm(port=port, timeout=5) as arm:
            with self.assertRaises(ValueError):
                arm.move_joints([1, 2, 3, 4])
            position = arm.move_joints([1000.0, -2000.0, 3000, 0, 500])
        self.assertEqual(self.requests[0], {"op": "move_joints", "id": 1, "millideg": target})
        self.assertEqual(position.joint, target)


class ScaledArm(bridge.FakeArm):
    """A fake whose DLL xyz has a known scale, to check the characterisation math."""

    def __init__(self, units_per_mm):
        super().__init__()
        self.units = units_per_mm

    def where(self):
        xyz = [round(v * self.units) for v in (self.x, self.y, self.z)] + [0, 0]
        return bridge.Position(*(v / bridge.XYZ_UNITS_PER_MM for v in xyz[:3]), 0, 0, [], [], xyz)

    def move_by(self, dx=0.0, dy=0.0, dz=0.0):
        super().move_by(dx, dy, dz)
        return self.where()


class CharacteriseTests(unittest.TestCase):
    def test_scale_and_spread_on_known_numbers(self):
        before = bridge.Position(0, 0, 0, xyz=[0, 0, 0, 0, 0])
        after = bridge.Position(0, 0, 0, xyz=[20000, 500, 0, 0, 0])
        self.assertEqual(arm_characterise.scale(before, after, "x", 20), (1000.0, 0.5))
        self.assertAlmostEqual(arm_characterise.spread_mm([(0, 0, 0), (2, 0, 0)]), 1.0)
        self.assertEqual(len(arm_characterise.grid_offsets(40)), 9)

    def test_characterise_returns_to_the_start(self):
        arm = ScaledArm(units_per_mm=1000)
        report, reached = arm_characterise.characterise(arm, grid_mm=30, repeats=4, read=lambda _prompt: "")
        for axis in "xyz":
            self.assertAlmostEqual(report["frame"][axis]["units_per_mm"], 1000)
        self.assertAlmostEqual(report["repeatability"]["spread_mm"], 0)
        self.assertEqual((arm.x, arm.y, arm.z), (300, 0, 200))
        self.assertLess(max(g["dll_error_mm"] for g in report["grid"]), 1e-9)
        self.assertIn((330, 30, 200), [tuple(round(v) for v in p) for p in reached])

    def test_wrong_unit_shows_in_the_scale(self):
        report, _ = arm_characterise.characterise(ScaledArm(units_per_mm=100), grid_mm=10, repeats=2,
                                                  read=lambda _prompt: "")
        self.assertAlmostEqual(report["frame"]["z"]["units_per_mm"], 100)
        self.assertTrue(math.isclose(report["grid"][0]["dll_error_mm"], math.hypot(9, 9), rel_tol=1e-6))

    def test_summarise_turns_mat_numbers_into_a_scale_and_worst_errors(self):
        report = {"step_mm": 20.0,
                  "frame": {"x": {"units_per_mm": 1000.0, "mat_mm": 19.0}, "y": {"units_per_mm": 1000.0, "mat_mm": 20.0},
                            "z": {"units_per_mm": 1000.0, "mat_mm": None}},
                  "repeatability": {"spread_mm": 0.0, "readings": [{"mat_mm": 0.5}, {"mat_mm": None}, {"mat_mm": 1.5}]},
                  "grid": [{"mat_error_mm": 2.0, "dll_error_mm": 0.0}, {"mat_error_mm": None, "dll_error_mm": 0.0}]}
        result = arm_characterise.summarise(report)
        self.assertAlmostEqual(result["mat_mm_per_commanded_mm"]["x"], 0.95)
        self.assertAlmostEqual(result["suggested_units_per_mm"]["x"], 1000 * 20 / 19)
        self.assertNotIn("z", result["mat_mm_per_commanded_mm"])
        self.assertEqual(result["worst_repeat_mat_mm"], 1.5)
        self.assertEqual(result["worst_grid_mat_mm"], 2.0)

    def test_summarise_compares_offsets_by_size_not_sign(self):
        report = {"step_mm": 20.0, "frame": {},
                  "repeatability": {"readings": [{"mat_mm": -3.0}, {"mat_mm": 0.5}]},
                  "grid": [{"mat_error_mm": -2.5}, {"mat_error_mm": 1.0}]}
        result = arm_characterise.summarise(report)
        self.assertEqual(result["worst_repeat_mat_mm"], 3.0)
        self.assertEqual(result["worst_grid_mat_mm"], 2.5)

    def test_summarise_with_no_mat_answers_says_so(self):
        report = {"step_mm": 20.0, "frame": {"x": {"units_per_mm": 1000.0, "mat_mm": None}},
                  "repeatability": {"readings": []}, "grid": []}
        result = arm_characterise.summarise(report)
        self.assertEqual(result["mat_mm_per_commanded_mm"], {})
        self.assertIsNone(result["worst_repeat_mat_mm"])

    def test_mat_answers_are_recorded_and_bad_ones_skipped(self):
        self.assertEqual(arm_characterise.ask("q", read=lambda _p: "1.5"), 1.5)
        self.assertIsNone(arm_characterise.ask("q", read=lambda _p: "abc"))


class PickPlaceTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.positions = Path(self.dir.name) / "positions.json"
        self.positions.write_text(json.dumps({name: {"x": 300, "y": i * 10, "z": 100}
                                              for i, name in enumerate(pick_place.POINTS)}))

    def arm(self):
        arm = bridge.FakeArm()
        arm.go = lambda name: bridge.go(arm, name, self.positions)
        return arm

    def test_runs_alternate_direction_and_grip_in_order(self):
        arm, rows = self.arm(), []
        answers = iter(["y", "1.0", "y", ""])
        pick_place.run(arm, 2, rows.append, read=lambda _p: next(answers))
        self.assertEqual([(r["from"], r["to"]) for r in rows], [("a", "b"), ("b", "a")])
        grips = [c[1] for c in arm.commands if c[0] == "gripper"]
        self.assertEqual(grips, [True, False, True] * 2)
        self.assertEqual(pick_place.summary(rows), {"runs": 2, "placed": 2, "success_rate": 1.0, "mean_error_mm": 1.0})

    def test_a_refused_move_ends_the_runs_and_is_recorded(self):
        arm = self.arm()
        arm.homed = False
        rows = pick_place.run(arm, 3, lambda _row: None, read=lambda _p: "y")
        self.assertEqual(len(rows), 1)
        self.assertFalse(rows[0]["placed"])
        self.assertIn("Home", rows[0]["failure"])


class ArmLatencyTests(unittest.TestCase):
    def test_latency_times_each_call_in_order(self):
        arm, rows = bridge.FakeArm(), []
        ticks = iter(range(0, 1000, 2))          # a fake clock: every call takes 2 s
        result = arm_latency.run(arm, rows.append, speed=30, pairs=2, sizes=(5, 10), reads=3,
                                 clock=lambda: next(ticks))
        self.assertEqual(result, rows)
        self.assertEqual([r["kind"] for r in rows],
                         ["where"] * 3 + ["move_by_5mm"] * 4 + ["move_by_10mm"] * 4 + ["gripper"] * 4)
        self.assertTrue(all(r["seconds"] == 2 for r in rows))
        self.assertEqual(arm.commands[0], ("speed", 30))
        self.assertEqual((arm.x, arm.y, arm.z), (300.0, 0.0, 200.0))

    def test_latency_summary(self):
        rows = [{"kind": "move_by_5mm", "seconds": s} for s in (0.5, 1.0, 4.0)]
        self.assertEqual(arm_latency.summary(rows),
                         {"move_by_5mm": {"n": 3, "median_s": 1.0, "worst_s": 4.0, "per_second": 1.0}})

    def test_server_timing_is_summarised(self):
        ticks = iter(range(0, 100, 2))
        row = arm_latency.timed("move_by_5mm", lambda: bridge.Position(0, 0, 0, timing={"teach": 0.1, "move": 0.9}),
                                clock=lambda: next(ticks))
        self.assertEqual(row["steps"], {"teach": 0.1, "move": 0.9})
        self.assertNotIn("steps", arm_latency.timed("where", lambda: None))
        rows = [row, {**row, "steps": {"teach": 0.3, "move": 0.5}}, {**row, "steps": {"teach": 0.2, "move": 0.7}}]
        self.assertEqual(arm_latency.summary(rows)["move_by_5mm"]["steps"], {"teach": 0.2, "move": 0.7})

    def test_main_does_not_start_without_go(self):
        self.assertEqual(arm_latency.main([], read=lambda _p: "no"), 1)


if __name__ == "__main__":
    unittest.main()
