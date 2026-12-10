"""In-SDK packet trace during jogs: recording, logging and the usb_trace export."""

import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from scorbot.packet import PacketTrace, TrackedInputEndpoint, TrackedOutputEndpoint
from scorbot.simulated import SimulatedController, SimulatedScorbot, encode_packet
from scripts.usb_trace import rows_from_controller_log, setpoint_stats


class _Out:
    def __init__(self):
        self.written = []

    def write(self, data, timeout=None):
        self.written.append(bytes(data))
        return len(data)


class _In:
    def __init__(self, packet):
        self.packet = packet
        self.wMaxPacketSize = 64

    def read(self, buffer, timeout=None):
        buffer[:len(self.packet)] = self.packet
        return len(self.packet)


class PacketTraceTests(unittest.TestCase):
    def test_records_both_directions_only_while_started(self):
        trace = PacketTrace()
        out, inp = TrackedOutputEndpoint(_Out(), trace), TrackedInputEndpoint(_In(bytes(64)), trace)
        out.write(b"\x01\x02")
        inp.read(bytearray(64))
        self.assertEqual(trace.stop(), ([], 0))
        trace.start()
        out.write(b"\x01\x02")
        inp.read(bytearray(64))
        packets, dropped = trace.stop()
        self.assertEqual([p["direction"] for p in packets], ["out", "in"])
        self.assertEqual(packets[0]["hex"], "0102")
        self.assertEqual(packets[1]["hex"], "00" * 64)
        self.assertEqual(dropped, 0)
        out.write(b"\x03")
        self.assertEqual(trace.stop(), ([], 0))

    def test_each_packet_has_the_fine_start_and_end_of_its_usb_call(self):
        # #304: host_monotonic_ns steps in 15.6 ms ticks on the lab PC; these split write, read wait and host work.
        # A fake clock that moves only inside the USB call proves the stamps sit around it.
        ticks = [0]

        def advance():
            ticks[0] += 1000
            return ticks[0]

        class Out(_Out):
            def write(self, data, timeout=None):
                self.at = advance()
                return super().write(data, timeout)

        class In(_In):
            def read(self, buffer, timeout=None):
                self.at = advance()
                return super().read(buffer, timeout)

        trace = PacketTrace()
        trace.start()
        out, inp = Out(), In(bytes(64))
        with mock.patch("scorbot.packet.time.perf_counter_ns", lambda: ticks[0]):
            TrackedOutputEndpoint(out, trace).write(b"\x01")
            TrackedInputEndpoint(inp, trace).read(bytearray(64))
        packets, _ = trace.stop()
        self.assertLess(packets[0]["perf_start_ns"], out.at)
        self.assertEqual(packets[0]["perf_end_ns"], out.at)
        self.assertLess(packets[1]["perf_start_ns"], inp.at)
        self.assertEqual(packets[1]["perf_end_ns"], inp.at)

    def test_a_failed_usb_call_keeps_its_timing(self):
        # #305 review: a timed-out read is the stall to explain, so it must leave its start, end and error.
        class Broken:
            wMaxPacketSize = 64

            def write(self, data, timeout=None):
                raise TimeoutError("write timed out")

            def read(self, buffer, timeout=None):
                raise TimeoutError("no answer")

        trace = PacketTrace()
        trace.start()
        with self.assertRaises(TimeoutError):
            TrackedOutputEndpoint(Broken(), trace).write(b"\x01")
        with self.assertRaises(TimeoutError):
            TrackedInputEndpoint(Broken(), trace).read(bytearray(64))
        packets, _ = trace.stop()
        self.assertEqual(packets, [])
        self.assertEqual([(f["direction"], f["error"]) for f in trace.failed_calls],
                         [("out", "TimeoutError: write timed out"), ("in", "TimeoutError: no answer")])
        for failure in trace.failed_calls:
            self.assertLessEqual(failure["perf_start_ns"], failure["perf_end_ns"])

    def test_output_proxy_passes_writes_through_unchanged(self):
        raw = _Out()
        out = TrackedOutputEndpoint(raw, PacketTrace())
        self.assertEqual(out.write(b"\xaa" * 64, 5), 64)
        self.assertEqual(raw.written, [b"\xaa" * 64])

    def test_limit_counts_dropped_packets(self):
        trace = PacketTrace(limit=2)
        trace.start()
        for _ in range(5):
            trace.add("out", b"\x00")
        packets, dropped = trace.stop()
        self.assertEqual((len(packets), dropped), (2, 3))


class KeepLastTests(unittest.TestCase):
    def test_keep_last_holds_the_newest_packets_and_counts_the_evicted(self):
        trace = PacketTrace(limit=3)
        trace.start(keep="last")
        for k in range(8):
            trace.add("in", bytes([k]))
        packets, dropped = trace.stop()
        self.assertEqual([p["hex"] for p in packets], ["05", "06", "07"])
        self.assertEqual(dropped, 5)

    def test_keep_last_under_the_limit_drops_nothing(self):
        trace = PacketTrace(limit=10)
        trace.start(keep="last")
        for k in range(4):
            trace.add("out", bytes([k]))
        packets, dropped = trace.stop()
        self.assertEqual((len(packets), dropped), (4, 0))

    def test_the_default_still_keeps_the_first_packets(self):
        trace = PacketTrace(limit=3)
        trace.start()
        for k in range(8):
            trace.add("in", bytes([k]))
        packets, dropped = trace.stop()
        self.assertEqual([p["hex"] for p in packets], ["00", "01", "02"])
        self.assertEqual(dropped, 5)

    def test_an_unknown_keep_mode_is_refused(self):
        with self.assertRaises(ValueError):
            PacketTrace().start(keep="middle")


class _TracingController(SimulatedController):
    """Adds one OUT and one IN packet per jog to the robot's trace, like the real proxies.

    ``traced`` is the set of command codes that add packets; add 18 to trace the home.
    """

    trace = None
    traced = range(4, 14)

    def _apply(self, payload):
        code = super()._apply(payload)
        if self.trace is not None and payload[0] in self.traced:
            self.trace.add("out", bytes(64))
            self.trace.add("in", encode_packet(self.counts))
        return code


class JogTraceTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.log = Path(self._tmp.name) / "events.jsonl"

    def tearDown(self):
        self._tmp.cleanup()

    def events(self, name):
        rows = [json.loads(line) for line in self.log.read_text(encoding="utf-8").splitlines()]
        return [row for row in rows if row["event"] == name]

    def robot(self):
        controller = _TracingController()
        robot = SimulatedScorbot(controller=controller, log_path=self.log).connect()
        robot._trace = controller.trace = PacketTrace()
        robot.enable()
        robot.vendor_home()
        return robot

    def test_jog_logs_the_packets_it_exchanged(self):
        robot = self.robot()
        try:
            robot.jog_joint("base", 1.0)
        finally:
            robot.disconnect()
        traces = self.jog_traces()
        self.assertEqual(len(traces), 1)
        self.assertEqual(traces[0]["joint"], "base")
        self.assertEqual([p["direction"] for p in traces[0]["packets"]], ["out", "in"])
        self.assertEqual(traces[0]["dropped_packets"], 0)

    def jog_traces(self):
        return [row for row in self.events("motion_trace") if row["joint"] not in ("home", "vendor_home")]

    def test_failed_jog_still_logs_its_trace(self):
        from scorbot import ScorbotError
        robot = self.robot()
        try:
            robot.sim.inject("controller_error")
            with self.assertRaises(ScorbotError):
                robot.jog_joint("base", 1.0)
        finally:
            robot.disconnect()
        self.assertEqual(len(self.jog_traces()), 1)

    def test_home_logs_the_packets_it_exchanged(self):
        controller = _TracingController()
        controller.traced = (18,)
        robot = SimulatedScorbot(controller=controller, log_path=self.log).connect()
        robot._trace = controller.trace = PacketTrace()
        try:
            robot.enable()
            robot.home(start_position_confirmed=True)
        finally:
            robot.disconnect()
        home = [row for row in self.events("motion_trace") if row["joint"] == "home"]
        self.assertEqual(len(home), 1)
        self.assertEqual(home[0]["failed_calls"], [])
        self.assertEqual([p["direction"] for p in home[0]["packets"]], ["out", "in"])
        self.assertEqual(home[0]["dropped_packets"], 0)
        self.assertEqual(home[0]["kept"], "last")       # a failure is at the end of the search
        order =[row["event"] for row in map(json.loads, self.log.read_text(
            encoding="utf-8").splitlines())]
        self.assertLess(order.index("home_start"), order.index("motion_trace"))
        self.assertLess(order.index("motion_trace"), order.index("home_complete"))

    def test_failed_home_still_logs_its_trace(self):
        from scorbot import ScorbotError
        controller = _TracingController()
        controller.traced = (18,)
        robot = SimulatedScorbot(controller=controller, log_path=self.log).connect()
        robot._trace = controller.trace = PacketTrace()
        try:
            robot.enable()
            robot.sim.inject("controller_error")
            with self.assertRaises(ScorbotError):
                robot.home(start_position_confirmed=True)
        finally:
            robot.disconnect()
        home = [row for row in self.events("motion_trace") if row["joint"] == "home"]
        self.assertEqual(len(home), 1)

    def failing_trace_write(self, robot):
        original = robot._record

        def record(event, **fields):
            if event == "motion_trace":
                raise OSError("disk full")
            return original(event, **fields)

        robot._record = record

    def test_a_log_failure_cannot_replace_the_error_of_a_failed_home(self):
        from scorbot import ScorbotError
        controller = _TracingController()
        robot = SimulatedScorbot(controller=controller, log_path=self.log).connect()
        robot._trace = controller.trace = PacketTrace()
        try:
            robot.enable()
            robot.sim.inject("controller_error")
            self.failing_trace_write(robot)
            with self.assertRaises(ScorbotError):         # not the OSError from the log write
                robot.home(start_position_confirmed=True)
        finally:
            robot.disconnect()

    def test_a_log_failure_after_a_good_home_still_raises_like_any_other_log_write(self):
        controller = _TracingController()
        robot = SimulatedScorbot(controller=controller, log_path=self.log).connect()
        robot._trace = controller.trace = PacketTrace()
        try:
            robot.enable()
            self.failing_trace_write(robot)
            with self.assertRaises(OSError):
                robot.home(start_position_confirmed=True)
        finally:
            robot.disconnect()

    def test_home_without_a_trace_logs_none(self):
        robot = SimulatedScorbot(log_path=self.log).connect()
        try:
            robot.enable()
            robot.home(start_position_confirmed=True)
        finally:
            robot.disconnect()
        self.assertEqual(self.events("motion_trace"), [])

    def test_simulator_without_trace_logs_none(self):
        robot = SimulatedScorbot(log_path=self.log).connect()
        try:
            robot.enable()
            robot.vendor_home()
            robot.jog_joint("base", 1.0)
        finally:
            robot.disconnect()
        self.assertEqual(self.events("motion_trace"), [])

    def test_usb_trace_reads_the_log_into_export_rows(self):
        robot = self.robot()
        try:
            robot.jog_joint("base", 1.0)
            robot.jog_joint("base", -1.0)
        finally:
            robot.disconnect()
        rows = rows_from_controller_log(self.log)
        self.assertEqual([r["direction"] for r in rows], ["out", "in", "out", "in"])
        self.assertEqual(rows[0]["t_s"], 0.0)
        self.assertIn("encoder_counts", rows[1])
        self.assertIn("byte0", rows[0])
        setpoint_stats(rows)  # the existing analysis accepts these rows

    def test_usb_trace_also_reads_the_packets_of_a_stream(self):
        # Scorbot._end_stream logs a stream's packets as one stream_trace row.
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        log = Path(folder.name) / "run.controller.jsonl"
        packet = encode_packet({"base": 5}).hex()
        events = [
            {"event": "motion_trace", "packets": [
                {"host_monotonic_ns": 1_000_000_000, "direction": "out", "hex": "01" * 64}]},
            {"event": "stream_trace", "steps": [], "packets": [
                {"host_monotonic_ns": 2_000_000_000, "direction": "out", "hex": "02" * 64},
                {"host_monotonic_ns": 2_024_000_000, "direction": "in", "hex": packet}]},
            {"event": "stream_complete"},
        ]
        log.write_text("".join(json.dumps(row) + chr(10) for row in events), encoding="utf-8")
        rows = rows_from_controller_log(log)
        self.assertEqual([r["direction"] for r in rows], ["out", "out", "in"])
        self.assertEqual([r["byte0"] for r in rows[:2]], [1, 2])
        self.assertEqual(rows[2]["signed_encoder_counts"]["base"], 5)


if __name__ == "__main__":
    unittest.main()
