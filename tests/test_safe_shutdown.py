"""SD01-SD07 (docs/requirements/safe-shutdown.md): motors-off after any failure, Ctrl+C included. Fake endpoints
only; never the arm."""

import contextlib
import io
import json
from pathlib import Path
import queue
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from importlib.util import find_spec
from unittest import mock

from scorbot import Scorbot
from scorbot.dry_link import DryLink, DryScorbot
from scorbot.transport.device_file import DeviceLinkError
from tests.link_waits import skip_link_waits
from tests.test_stream_usb_error import FailWritesWire, Source, answer


def wait_for(condition, seconds=3.0):
    deadline = time.monotonic() + seconds
    while not condition() and time.monotonic() < deadline:
        time.sleep(0.01)
    return condition()


@unittest.skipUnless(find_spec("usb"), "PyUSB is needed to import the legacy modules")
class LegacyCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        robot = Scorbot()
        robot._legacy("conf").setup()
        cls.comm = robot._legacy("libcomm")
        cls.libdef = robot._legacy("libdef")
        cls.libhex = robot._legacy("libhex")

    def setUp(self):
        sleeping = mock.patch("time.sleep")
        sleeping.start()
        self.addCleanup(sleeping.stop)

    def matches(self, packet, text):
        body = bytes.fromhex(text.format("00"))
        return packet[1:len(body)] == body[1:]

    def ends_with_motors_off(self, packets):
        tail = packets[-26:]
        return len(tail) == 26 and all(self.matches(p, self.libhex.motorsoff(i)) for i, p in enumerate(tail, 1))

    def run_order(self, call, wire):
        reads, results = queue.Queue(), queue.Queue()
        reads.put([1000] * 6)
        returned = call(wire, answer(), reads, results)
        return reads, results, returned

    def assert_recovered(self, reads, results, wire):
        self.assertIn(1, list(results.queue))
        self.assertTrue(self.ends_with_motors_off(wire.sent))
        self.assertFalse(reads.empty())


JOG_CALLS = {
    4: "move_hips", 5: "move_hips", 6: "move_shoulder", 7: "move_shoulder", 8: "move_elbow", 9: "move_elbow",
    10: "move_wrist", 11: "move_wrist", 12: "move_wrist", 13: "move_wrist",
}


class LegacyOrderErrorTests(LegacyCase):
    def jog(self, orden):
        move = getattr(self.comm, JOG_CALLS[orden])
        return lambda wire, buffer, reads, results: move(1, wire, wire, buffer, orden, reads, results, 5, 2)

    def test_a_usb_error_in_every_jog_order_switches_the_motors_off(self):
        for orden in JOG_CALLS:
            clean = FailWritesWire()
            self.run_order(self.jog(orden), clean)
            for fail_at in (1, 2, 5, clean.writes - 2):
                with self.subTest(order=orden, fail_at=fail_at):
                    wire = FailWritesWire(fail_at)
                    reads, results, _ = self.run_order(self.jog(orden), wire)
                    self.assert_recovered(reads, results, wire)

    def clamp(self, orden):
        return lambda wire, buffer, reads, results: self.comm.clamp(1, wire, wire, buffer, orden, reads, results)

    def test_a_usb_error_in_the_clamp_switches_the_motors_off(self):
        for orden in (14, 15):
            clean = FailWritesWire()
            self.run_order(self.clamp(orden), clean)
            for fail_at in (1, 3, 6, clean.writes - 1):
                with self.subTest(order=orden, fail_at=fail_at):
                    wire = FailWritesWire(fail_at)
                    reads, results, _ = self.run_order(self.clamp(orden), wire)
                    self.assert_recovered(reads, results, wire)

    def test_a_stop_during_the_clamp_start_never_sends_the_gripper_switch_on(self):
        import threading
        stop = threading.Event()
        stop.set()
        wire = FailWritesWire()
        reads, results = queue.Queue(), queue.Queue()
        reads.put([1000] * 6)
        self.comm.clamp(1, wire, wire, answer(), 14, reads, results, stop)
        self.assertFalse(any(self.matches(p, self.libhex.clamp(3)) for p in wire.sent))

    def test_a_usb_error_while_the_stream_closes_switches_the_motors_off(self):
        def stream(wire, buffer, reads, results):
            return self.comm.stream_targets(1, wire, wire, buffer, reads, results, Source(3))
        clean = FailWritesWire()
        self.run_order(stream, clean)
        for fail_at in (clean.writes, clean.writes - 1):    # inside closeMov
            with self.subTest(fail_at=fail_at):
                wire = FailWritesWire(fail_at)
                reads, results, _ = self.run_order(stream, wire)
                self.assert_recovered(reads, results, wire)


class OffGroupTests(LegacyCase):
    def test_motors_off_tries_every_exchange_after_a_failure(self):
        for failing in ((1,), (2, 3), (26,)):
            with self.subTest(failing=failing):
                wire = FailWritesWire(*failing)
                reads = queue.Queue()
                reads.put([1000] * 6)
                with self.assertRaises(self.comm.MotorsOffError) as caught:
                    self.comm.motors_off(10, wire, wire, answer(), reads)
                self.assertEqual(wire.writes, 26)
                self.assertEqual(caught.exception.sequence, 10 + 26)
                self.assertTrue(self.matches(wire.attempted[-1], self.libhex.motorsoff(26)))

    def test_clamp_off_tries_both_exchanges_after_a_failure(self):
        wire = FailWritesWire(1)
        with self.assertRaises(RuntimeError):
            self.comm._clamp_off(1, [1000] * 6, wire, wire, answer(), 0.0, 0.0, 14, "", True)
        self.assertEqual(wire.writes, 2)


@unittest.skipUnless(find_spec("usb"), "PyUSB is needed to import the legacy modules")
class SessionFaultTests(unittest.TestCase):
    def setUp(self):
        skip_link_waits(self, DryScorbot()._legacy("libdef"))   # the subject is the off order, not pacing

    def queued_offs(self, spy):
        return [c for c in spy.call_args_list if c.args[0] == [16, 1, 1]]

    def test_every_latched_fault_queues_one_motors_off_and_disable_still_works(self):
        for cause in ("latch", "emergency"):
            with self.subTest(cause=cause), DryScorbot() as robot:
                robot.enable()
                with mock.patch.object(robot._commands, "put", wraps=robot._commands.put) as spy:
                    if cause == "latch":
                        robot._latch_fault("something went wrong")
                        robot._latch_fault("again", keep_first=True)
                    else:
                        robot._emergency_input()
                    self.assertEqual(len(self.queued_offs(spy)), 1)
                self.assertTrue(wait_for(lambda: robot._results.qsize() >= 1))
                robot.disable()                      # must not raise while faulted
                self.assertIsNotNone(robot._fault)

    def test_an_order_17_queued_before_an_emergency_never_turns_the_motors_on(self):
        with DryScorbot() as robot:
            comm = robot._legacy("libcomm")
            with mock.patch.object(comm, "motors_on", wraps=comm.motors_on) as motors_on:
                robot._emergency_input()
                robot._commands.put([17, 1, 1])      # the order that passed the fault check just before
                results = []

                def drained():
                    while not robot._results.empty():
                        results.append(robot._results.get_nowait())
                    return len(results) >= 3
                self.assertTrue(wait_for(drained))
                self.assertIn(1, results)
                motors_on.assert_not_called()


class ConnectInterruptTests(unittest.TestCase):
    def setUp(self):
        skip_link_waits(self, DryScorbot()._legacy("libdef"))   # the subject is the off order, not pacing

    def test_ctrl_c_after_motors_on_attempts_motors_off_and_cleans_up(self):
        link = DryLink()
        robot = DryScorbot(link=link)
        read, write = link.endpoint_in.read, link.endpoint_out.write
        state = {"on": False}
        off_attempts = []

        def interrupting_read(buffer, timeout=None):
            if state["on"]:
                raise KeyboardInterrupt
            return read(buffer, timeout)

        def watching_write(data, timeout=None):
            if state["on"] and data[4:7] == b"\x42\xff\x00":
                off_attempts.append(bytes(data))
            result = write(data, timeout)
            if data[4:7] == b"\x42\xff\x01":
                state["on"] = True
            return result

        with mock.patch.object(link.endpoint_in, "read", side_effect=interrupting_read), \
                mock.patch.object(link.endpoint_out, "write", side_effect=watching_write):
            with self.assertRaises(KeyboardInterrupt):
                robot.connect()
        self.assertEqual(len(off_attempts), 1)
        self.assertTrue(link.closed)
        self.assertIsNone(robot._device)
        self.assertIsNotNone(robot._fault)
        self.assertTrue(robot._cancel_event.is_set())



# Ctrl+C during an order (lab run 2026-12-10 00:19Z, logs/arm-real-20261210T001914.jsonl on lab-2026-12-09): the
# sync worker's next idle write failed (Win32 error 5) and it died holding the packet sequence byte, so the
# motors-off queued at the interrupt never ran and disconnect gave up with the link open, silently.
VENDOR_HOME_ORDER = 22
MOTORS_OFF = b"\x42\xff\x00"   # motorsoff(4): the "all motors off" message of the 26-message off group
UNCONFIRMED = "motors-off NOT confirmed: use the red stop / check the MOTORS LED"


@unittest.skipUnless(find_spec("usb"), "PyUSB is needed to import the legacy modules")
class CtrlCDuringOrderTests(unittest.TestCase):
    def setUp(self):
        real_sleep = time.sleep
        patch = mock.patch("time.sleep", lambda seconds: real_sleep(0))
        patch.start()
        self.addCleanup(patch.stop)
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.log = Path(directory.name) / "arm.jsonl"
        self.robot = DryScorbot(command_timeout=30, log_path=self.log)
        for target in (mock.patch.object(self.robot._legacy("libdef"), "time",
                                         SimpleNamespace(sleep=lambda seconds: None)),
                       mock.patch("scorbot.dry_link.time", SimpleNamespace(
                           monotonic=time.monotonic, sleep=lambda seconds: None))):
            target.start()
            self.addCleanup(target.stop)
        self.robot.connect()
        self.addCleanup(self._cleanup)
        self.robot.enable()

    def _cleanup(self):
        with contextlib.suppress(Exception):
            self.robot.disconnect()

    def events(self):
        return [json.loads(line)["event"] for line in self.log.read_text(encoding="utf-8").splitlines()]

    def ctrl_c_during_home(self, sync_write_fails):
        """Ctrl+C after 40 home packets; then ``sync_write_fails(n)`` says whether the sync worker's n-th write fails."""
        link = self.robot.dry_link
        out = link.endpoint_out
        real_write = out.write
        state = {"interrupted": False, "sync_writes": 0, "failed_at": None}

        def write(data, timeout=None):
            if state["interrupted"] and threading.current_thread().name == "scorbot-sync":
                state["sync_writes"] += 1
                if sync_write_fails(state["sync_writes"]):
                    if state["failed_at"] is None:
                        state["failed_at"] = len(link.sent)
                    raise DeviceLinkError("USB I/O failed: Win32 error 5: WriteFile")
            return real_write(data, timeout)

        real_next = self.robot._next_result

        def next_result(timeout, **kwargs):
            if not state["interrupted"] and not kwargs and self.home_started.is_set():
                deadline = time.monotonic() + 10
                while len(link.sent) < self.home_start + 40 and time.monotonic() < deadline:
                    time.sleep(0.001)
                state["interrupted"] = True
                raise KeyboardInterrupt
            return real_next(timeout, **kwargs)

        self.home_started = threading.Event()
        real_command = self.robot._command

        def command(payload, **kwargs):
            if payload[0] == VENDOR_HOME_ORDER:
                self.home_start = len(link.sent)
                self.home_started.set()
            return real_command(payload, **kwargs)

        stderr = io.StringIO()
        with mock.patch.object(out, "write", side_effect=write), \
                mock.patch.object(self.robot, "_next_result", side_effect=next_result), \
                mock.patch.object(self.robot, "_command", side_effect=command), \
                contextlib.redirect_stderr(stderr):
            with self.assertRaises(KeyboardInterrupt):
                self.robot.vendor_home()
            # On the lab PC the sync worker's failed write came 0.8 s after the interrupt, before the exit order.
            deadline = time.monotonic() + 5
            while state["failed_at"] is None and time.monotonic() < deadline:
                time.sleep(0.001)
            self.assertIsNotNone(state["failed_at"], "the sync worker never wrote after the interrupt")
            started = time.monotonic()
            error = None
            try:
                self.robot.disconnect()
            except Exception as exc:     # noqa: BLE001 - the assertion below says what went wrong
                error = exc
            took = time.monotonic() - started
        return state, stderr.getvalue(), error, took

    def test_a_sync_write_failing_once_after_ctrl_c_still_sends_motors_off_and_closes(self):
        state, stderr, error, took = self.ctrl_c_during_home(lambda n: n == 1)
        link = self.robot.dry_link
        self.assertIsNotNone(state["failed_at"], "the sync worker never wrote after the interrupt")
        self.assertIsNone(error, f"disconnect raised: {error}")
        after = link.sent[state["failed_at"]:]
        self.assertTrue(any(p[4:7] == MOTORS_OFF for p in after),
                        "no motors-off reached the link after the sync worker's failed write")
        self.assertTrue(link.closed)
        self.assertIsNone(self.robot._device)
        self.assertLess(took, 5)
        self.assertNotIn(UNCONFIRMED, stderr)

    def test_a_dead_link_after_ctrl_c_says_motors_off_is_not_confirmed(self):
        link = self.robot.dry_link

        def dead_after_interrupt(n):
            # From the sync worker's first idle write on, every write fails, as on the lab PC.
            link.endpoint_out.write.side_effect = dead
            return True

        def dead(data, timeout=None):
            raise DeviceLinkError("USB I/O failed: Win32 error 5: WriteFile")

        state, stderr, error, took = self.ctrl_c_during_home(dead_after_interrupt)
        self.assertIn(UNCONFIRMED, stderr)
        self.assertIn("motors_off_unconfirmed", self.events())
        self.assertTrue(link.closed, "both workers are gone, so the link must be closed")
        self.assertLess(took, 15)

    def test_ctrl_c_sets_the_stop_event_jogs_and_the_clamp_end_on(self):
        with mock.patch.object(self.robot, "_next_result", side_effect=KeyboardInterrupt), \
                contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(KeyboardInterrupt):
                self.robot._command([4, 1, 1])
        self.assertTrue(self.robot._stop_event.is_set())


class _DeadThread:
    def is_alive(self):
        return False


class _WaitingWorker:
    """A command worker spinning for the sequence byte a dead sync worker took."""

    def is_alive(self):
        return True

    def join(self, timeout=None):
        time.sleep(0.001)


class _FakeLink:
    def __init__(self):
        self.closed = False

    def close(self):
        self.closed = True


@unittest.skipUnless(find_spec("usb"), "PyUSB is needed to import the legacy modules")
class ReseatTests(unittest.TestCase):
    """The recovery after the sync worker died holding the sequence byte (review of #264). Fakes only."""

    def setUp(self):
        from scorbot.packet import PacketTrace, TrackedInputEndpoint, TrackedOutputEndpoint
        self.robot = Scorbot()
        self.robot._legacy("conf").setup()
        self.comm = self.robot._legacy("libcomm")
        self.robot._sync_thread = _DeadThread()
        self.robot._command_thread = _WaitingWorker()
        self.robot._command_waiting.set()
        self.endpoint = mock.Mock()
        self.robot._output = TrackedOutputEndpoint(self.endpoint, PacketTrace())
        self.inner_in = mock.Mock()
        self.robot._input = TrackedInputEndpoint(self.inner_in, output=self.robot._output)

    def reply(self, value):
        packet = bytearray(answer())
        for offset in self.comm.VEC_POS:
            packet[offset], packet[offset + 1] = value & 0xFF, value >> 8
        return packet

    def test_a_short_read_is_undone_before_the_encoder_mean_is_rebuilt(self):
        import array
        complete = self.reply(1234)
        buffer = array.array("B", bytes(64))

        def read_complete(target, timeout=None):
            target[:] = array.array("B", complete)
            return 64
        self.inner_in.read.side_effect = read_complete
        self.robot._input.read(buffer, 100)
        self.endpoint.write.return_value = 64
        self.robot._output.write(bytes([5]) + bytes(63), 100)
        buffer[:32] = array.array("B", self.reply(9999)[:32])     # a short read overwrote half the buffer
        self.robot._buffer = buffer
        self.robot._wait_for_command_worker(0.05)
        self.assertEqual(bytes(buffer), bytes(complete))
        self.assertEqual(self.robot._reads.get_nowait(), self.comm.fresh_media(complete))

    def test_the_packet_id_handed_over_is_the_last_one_attempted_not_the_last_one_accepted(self):
        self.robot._buffer = bytearray(answer())
        self.endpoint.write.side_effect = [64, DeviceLinkError("Win32 error 5: WriteFile")]
        self.robot._output.write(bytes([7]) + bytes(63), 100)
        with self.assertRaises(DeviceLinkError):
            self.robot._output.write(bytes([8]) + bytes(63), 100)   # may have reached the controller
        self.robot._wait_for_command_worker(0.05)
        self.assertEqual(self.robot._sync.get_nowait(), 8)

    def test_the_link_is_closed_once_a_slow_worker_finishes_after_disconnect_gave_up(self):
        release = threading.Event()
        worker = threading.Thread(target=release.wait, daemon=True)
        worker.start()
        link = _FakeLink()
        self.robot._command_thread = worker
        self.robot._command_waiting.clear()       # still inside its slow motors-off, doing I/O
        self.robot._fault = "USB sync worker stopped: test"
        self.robot._device = self.robot._link = link
        with mock.patch.object(self.robot, "_EXIT_JOIN_S", 0.05), contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaisesRegex(Exception, "still active"):
                self.robot.disconnect()
        self.assertFalse(link.closed)              # never under a worker that may be writing
        release.set()
        self.assertTrue(wait_for(lambda: link.closed), "the link stayed open after the worker finished")


@unittest.skipUnless(find_spec("usb"), "PyUSB is needed to import the legacy modules")
class ShortWriteTests(unittest.TestCase):
    def setUp(self):
        skip_link_waits(self, DryScorbot()._legacy("libdef"))   # the subject is the off order, not pacing

    def test_a_short_motors_off_write_is_not_confirmation(self):
        robot = DryScorbot(command_timeout=30)
        robot.connect()
        self.addCleanup(robot.disconnect)
        out = robot.dry_link.endpoint_out
        real_write = out.write

        def short(data, timeout=None):
            real_write(data, timeout)
            return 32                              # PyUSB may report fewer bytes than the 64-byte packet

        stderr = io.StringIO()
        with mock.patch.object(out, "write", side_effect=short), contextlib.redirect_stderr(stderr):
            robot.disconnect()
        self.assertIn(UNCONFIRMED, stderr.getvalue())

if __name__ == "__main__":
    unittest.main()
