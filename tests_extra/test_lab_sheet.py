"""scripts/lab_summary.py --sheet: archived records and logs from simulated runs. No USB."""

import contextlib
from importlib.util import find_spec
import io
import json
from pathlib import Path
import shutil
import tempfile
import unittest

from scorbot.simulated import encode_packet
from scorbot.state import ERROR_OFFSETS
from scripts import lab_sheet, lab_summary
from tests.test_lab_log_review import state, write_rows
from tests.test_simulated import IDLE_ANSWERS, LABELS, run_script

HAS_RUCKIG = find_spec("ruckig") is not None
GRIPPER_ARCHIVE = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "gripper_trial_sim"


def archive_rows(kind, after, **metadata):
    def recorded(index, base=0, enabled=False):
        result = state(index, base)
        for key in ("encoder_counts", "signed_encoder_counts"):
            result[key] = dict.fromkeys(result[key], 0) | {"base": base}
        return dict(result, enabled=enabled)

    return [
        {"type": "session", "data_source": "simulated", "robot_id": "desk", **metadata},
        {"type": "connected", "state": recorded(1)},
        {"type": "home_complete", "state": recorded(2, enabled=True), "method": "vendor"},
        {"type": "home_observation", "text": "home looked normal"},
        {"type": f"before_{kind}", "state": recorded(3, enabled=True)},
        {"type": f"after_{kind}", "state": recorded(4, base=142 if kind == "jog" else 0), **after},
        {"type": "operator_observation", "direction_and_displacement": "toward door",
         "other_motion": "none", "controller_indicators": "no sounds", "issue": "none"},
        {"type": "disabled", "state": recorded(5)},
    ]


def setUpModule():
    global LOGS, _tmp
    _tmp = tempfile.TemporaryDirectory()
    LOGS = Path(_tmp.name)
    idle = run_script("examples/record_raw_state.py", "--output", LOGS / "idle.jsonl", *LABELS,
                      "--pose-note", "desk rehearsal", "--seconds", "1", "--hz", "4", "--simulate",
                      "--acknowledge-connect-handshake", stdin=IDLE_ANSWERS)
    assert idle.returncode == 0, idle.stderr[-500:]
    # A simulated gripper trial archived before examples/bench_gripper.py was removed (#290).
    for path in GRIPPER_ARCHIVE.glob("*.jsonl"):
        shutil.copy(path, LOGS / path.name)
    jog = archive_rows("jog", {}, joint="base", requested_delta_deg=1)
    jog.insert(4, {"type": "motion_preview", "plan": {"motor_count_deltas": {"base": 142}}})
    write_rows(LOGS / "base.jsonl", jog)
    write_rows(LOGS / "base.controller.jsonl", [{"event": "connect", "simulated": True}])
    if HAS_RUCKIG:
        result = run_script("scripts/arm.py", "--simulate", "--stream", "--hold-s", "0.2",
                            "--logs", LOGS, stdin="HOME\nHOME_OK\nSTREAM\n", real_process=True)
        assert result.returncode == 0, result.stdout + result.stderr
        next(LOGS.glob("arm-simulated-*.jsonl")).rename(LOGS / "stream.controller.jsonl")
        stream = archive_rows("stream", {"result": {"passed": True}},
                              procedure="stream_trial", motor="base", requested_delta_deg=1)
        stream.insert(4, {"type": "stream_plan", "target_counts_from_home": 142})
        write_rows(LOGS / "stream.jsonl", stream)


def tearDownModule():
    _tmp.cleanup()


class SheetTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dir = Path(folder.name)

    def copy(self, *names):
        names = [name for name in names if (LOGS / name).exists()]
        for name in names:
            for path in LOGS.glob(name.replace(".jsonl", "*.jsonl")):
                shutil.copy(path, self.dir / path.name)
        return [self.dir / name for name in names]

    def sheet(self, paths, phone=None):
        rows, problems = lab_sheet.sheet(paths, phone or {})
        return {row["row"]: row for row in rows}, problems

    def test_rows_come_out_in_sheet_order_and_each_says_value_or_by_hand(self):
        rows, problems = self.sheet(self.copy("base.jsonl", "gripper.jsonl", "stream.jsonl", "idle.jsonl"))
        self.assertEqual(problems, [])
        self.assertEqual(list(rows)[:10], [str(n) for n in range(1, 11)])
        for row in rows.values():
            self.assertTrue(row["by_hand"] or (row["value"] and row["source"] and row["file"]), row)
        for number in ("1", "3", "4", "5", "6", "9"):
            self.assertTrue(rows[number]["by_hand"], number)

    def test_row_2_counts_right_after_home(self):
        row = self.sheet(self.copy("base.jsonl"))[0]["2"]
        self.assertIn("largest 0 counts", row["value"])
        self.assertEqual(row["source"], "home_complete")
        self.assertEqual(row["file"], "base.jsonl")

    def test_row_2_keeps_the_largest_count_over_every_home(self):
        first, = self.copy("base.jsonl")
        second = self.dir / "base-02.jsonl"
        for path, joint, counts in ((first, "base", 100), (second, "shoulder", 1)):
            rows = [json.loads(line) for line in first.read_text(encoding="utf-8").splitlines()]
            home = next(r for r in rows if r["type"] == "home_complete")["state"]["signed_encoder_counts"]
            home.update(dict.fromkeys(home, 0), **{joint: counts})
            path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
        self.assertIn("largest 100 counts (base)", self.sheet([first, second])[0]["2"]["value"])

    def test_row_2_needs_a_vendor_home(self):
        path, = self.copy("base.jsonl")
        rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
        next(r for r in rows if r["type"] == "home_complete")["method"] = "legacy"
        path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
        self.assertIn("vendor Home", self.sheet([path])[0]["2"]["by_hand"])

    def test_row_5_is_measured_only_with_a_phone_angle(self):
        paths = self.copy("base.jsonl")
        row = self.sheet(paths)[0]["5"]
        self.assertIn("--phone base=", row["by_hand"])
        self.assertIn("142 counts", row["by_hand"])          # the commanded figure, as context only
        row = self.sheet(paths, {"base": 0.8})[0]["5"]
        self.assertIn("177.5 counts per measured degree", row["value"])
        self.assertEqual(row["source"], "bench_joint before_jog/after_jog")

    def test_row_7_drift_with_motors_on_between_home_and_the_move(self):
        path, = self.copy("base.jsonl")
        row = self.sheet([path])[0]["7"]
        self.assertIn("largest 0 counts", row["value"])
        self.assertIn("home_complete", row["source"])
        rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
        before = next(r for r in rows if r["type"] == "before_jog")["state"]["encoder_counts"]
        before["shoulder"] += 3
        path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
        self.assertIn("largest 3 counts (shoulder)", self.sheet([path])[0]["7"]["value"])

    def test_row_8_takes_the_largest_opening_over_every_file(self):
        full, = self.copy("gripper.jsonl")
        partial = self.dir / "a-partial.jsonl"
        rows = [json.loads(line) for line in full.read_text(encoding="utf-8").splitlines()]
        next(r for r in rows if r["type"] == "after_gripper")["result"].update(moved_counts=1200, full_travel=False)
        partial.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
        row = self.sheet([partial, full])[0]["8"]
        self.assertIn("5000 counts", row["value"])
        self.assertEqual(row["file"], "gripper.jsonl")

    def test_a_run_that_failed_before_its_plan_is_still_reviewed(self):
        path, = self.copy("gripper.jsonl")
        rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
        cut = next(i for i, r in enumerate(rows) if r["type"] == "gripper_plan")
        path.write_text("".join(json.dumps(r) + "\n" for r in rows[:cut] + [{"type": "session_failed"}]),
                        encoding="utf-8")
        self.assertTrue(any("gripper.jsonl" in p for p in self.sheet([path])[1]))

    def test_a_simulated_controller_log_beside_a_real_log_is_a_mix(self):
        path, = self.copy("base.jsonl")
        rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
        rows[0]["data_source"] = "real"
        path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
        self.assertTrue(any("mixed" in p for p in self.sheet([path])[1]))

    def test_row_8_gripper_stroke_closed_to_open(self):
        row = self.sheet(self.copy("gripper.jsonl"))[0]["8"]
        self.assertIn("5000 counts closed to open", row["value"])
        self.assertEqual(row["file"], "gripper.jsonl")

    def test_row_8_and_gripper_times_read_the_sdk_gripper_events(self):
        # Any Scorbot log (arm.py's own log, or a .controller.jsonl) holds gripper_start/gripper_complete.
        from scorbot import SimulatedScorbot
        log = self.dir / "arm-simulated-grip.jsonl"
        with SimulatedScorbot(log_path=log) as robot:
            robot.enable()
            robot.vendor_home()
            robot.move_gripper("open")
            robot.move_gripper("close")
        rows = self.sheet([log])[0]
        self.assertIn("5000 counts closed to open (full travel)", rows["8"]["value"])
        self.assertEqual(rows["8"]["source"], "gripper_complete")
        self.assertEqual(rows["8"]["file"], log.name)
        self.assertRegex(rows["gripper times"]["value"], r"^open \d+\.\d\d s, close \d+\.\d\d s")
        self.assertEqual(rows["gripper times"]["source"], "gripper_start/gripper_complete")

    @unittest.skipUnless(HAS_RUCKIG, "streaming needs ruckig")
    def test_row_10_largest_following_error_reads_the_stream_trace(self):
        path, = self.copy("stream.jsonl")
        rows = self.sheet([path])[0]
        self.assertIn("of 70", rows["10"]["value"])
        self.assertIn("stream.controller.jsonl", rows["10"]["file"])
        trace = self.dir / "stream.controller.jsonl"
        lines = [json.loads(line) for line in trace.read_text(encoding="utf-8").splitlines()]
        reply = bytearray(encode_packet({}))
        reply[ERROR_OFFSETS[2]:ERROR_OFFSETS[2] + 2] = (0x10000 - 60).to_bytes(2, "little")   # elbow -60
        traced = next(r for r in lines if r.get("event") == "stream_trace")
        traced["packets"] = [{"direction": "in", "host_monotonic_ns": 1, "hex": reply.hex()}]
        trace.write_text("".join(json.dumps(r) + "\n" for r in lines), encoding="utf-8")
        row = self.sheet([path])[0]["10"]
        self.assertIn("largest 60 counts (elbow)", row["value"])
        self.assertIn("within 15 of 70", row["value"])

    @unittest.skipUnless(HAS_RUCKIG, "streaming needs ruckig")
    def test_extra_rows_stream_tracking_and_gripper_times(self):
        rows = self.sheet(self.copy("gripper.jsonl", "stream.jsonl"))[0]
        self.assertRegex(rows["stream tracking"]["value"], r"base \d+% lag \d+ counts, overshoot \d+")
        self.assertIn("follow_report", rows["stream tracking"]["source"])
        self.assertRegex(rows["gripper times"]["value"], r"open \d+\.\d\d s, close \d+\.\d\d s")

    def test_missing_logs_leave_rows_by_hand_with_what_to_read(self):
        rows, problems = self.sheet([])
        self.assertEqual(problems, [])
        self.assertTrue(rows["8"]["by_hand"])
        self.assertIn("gripper_complete", rows["8"]["by_hand"])
        missing = self.dir / "nope.jsonl"
        rows, problems = self.sheet([missing])
        self.assertTrue(any("nope.jsonl" in p for p in problems))

    def test_a_corrupt_line_is_a_problem_and_the_other_files_still_count(self):
        bad = self.dir / "bad.jsonl"
        bad.write_text('{"type": "session"}\n{not json\n', encoding="utf-8")
        paths = self.copy("gripper.jsonl") + [bad]
        rows, problems = self.sheet(paths)
        self.assertTrue(any("bad.jsonl" in p and "invalid JSON" in p for p in problems))
        self.assertIn("5000", rows["8"]["value"])

    def test_a_flagged_run_says_so_on_the_rows_it_fills(self):
        path, = self.copy("gripper.jsonl")
        rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
        path.write_text("".join(json.dumps(r) + "\n" for r in rows if r["type"] != "operator_observation"),
                        encoding="utf-8")
        self.assertIn("review problems", self.sheet([path])[0]["8"]["value"])

    def test_simulated_logs_get_a_banner_and_mixing_with_real_is_a_problem(self):
        paths = self.copy("base.jsonl")
        with contextlib.redirect_stdout(io.StringIO()) as out:
            lab_summary.main([str(paths[0]), "--sheet"])
        self.assertTrue(out.getvalue().startswith("SIMULATED"))
        real, = self.copy("gripper.jsonl")
        rows = [json.loads(line) for line in real.read_text(encoding="utf-8").splitlines()]
        rows[0]["data_source"] = "real"
        real.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
        self.assertTrue(any("mixed" in p for p in self.sheet(paths + [real])[1]))

    def test_cli_sheet_mode_prints_rows_and_exit_code(self):
        paths = self.copy("base.jsonl")
        with contextlib.redirect_stdout(io.StringIO()) as out:
            code = lab_summary.main([str(p) for p in paths] + ["--sheet", "--phone", "base=0.8"])
        self.assertEqual(code, 0)
        text = out.getvalue()
        self.assertLess(text.index("\n2 "), text.index("\n5 "))
        self.assertIn("by hand:", text)
        self.assertIn("not a safety", text)
        bad = self.dir / "bad.jsonl"
        bad.write_text("{not json\n", encoding="utf-8")
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(lab_summary.main([str(bad), "--sheet"]), 1)


if __name__ == "__main__":
    unittest.main()
