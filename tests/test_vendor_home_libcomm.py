"""openScorbot/libcomm.py: the vendor-home order (22) with fake endpoints. No USB.

``vendor_home_run`` only does I/O: it asks a ``source`` for each message, sends it with the legacy
delays and hands the reply back. These tests pin that, the sequence byte it continues, the rebuilt
``media`` (the counters jump to zero, so the old smoothed positions must not survive), and the failure
path (motors off, result 1).
"""

from importlib.util import find_spec
import json
import math
import queue
import threading
import unittest
from pathlib import Path
from unittest import mock

from scorbot import pacing
from scorbot import vendor_home as vh
from scorbot.robot import Scorbot
from scorbot.vendor_home_source import VENDOR_HOME_ORDER, VendorHomeSource
from tests.controller_model import CONTROLLER_HOLDS, CONTROLLER_PERIOD_S, USB_S, ControllerModel
from tests.vendor_home_plant import Plant

MOTION_FILL = 6   # writes before a fresh queue reaches its depth
FIXTURE = json.loads((Path(__file__).parent / "fixtures" / "vendor_home_trace05.json").read_text(encoding="utf-8"))


def non_nop(packets):
    items = [[p[4], p[5], int.from_bytes(p[6:8], "little"), int.from_bytes(p[8:12], "little", signed=True)]
             for p in packets if p[4] != vh.NOP]
    return [item for i, item in enumerate(items) if i == 0 or item != items[i - 1]]


class FlakyWire(ControllerModel):
    """Fails the write numbered ``fail_at`` (1-based) and, with ``dead``, every write after that."""

    def __init__(self, plant, fail_at, dead=False):
        super().__init__(plant, 10, period_s=0, usb_s=0)
        self.fail_at, self.dead, self.writes = fail_at, dead, 0

    def write(self, data, timeout=None):
        self.writes += 1
        if self.writes == self.fail_at or (self.dead and self.writes > self.fail_at):
            raise OSError("write timed out")
        super().write(data, timeout)


class Scripted:
    """A source that sends ``count`` NOP packets and then ends with ``finish``."""

    def __init__(self, count, finish):
        self.count, self.finish, self.calls = count, finish, []

    def __call__(self, reply, sequence):
        self.calls.append((bytes(reply), sequence))
        if len(self.calls) > self.count:
            return self.finish
        return ("send", vh.encode_out(vh.Out(vh.NOP), sequence))


@unittest.skipUnless(find_spec("usb"), "PyUSB is needed to import the legacy modules")
class VendorHomeRunTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        robot = Scorbot()
        robot._legacy("conf").setup()
        cls.comm = robot._legacy("libcomm")
        cls.libdef = robot._legacy("libdef")

    def setUp(self):
        sleeping = mock.patch("time.sleep", new=lambda seconds: None)
        sleeping.start()
        self.addCleanup(sleeping.stop)

    def run_order(self, source, plant=None, b_1=10, stale=999):
        wire = ControllerModel(plant or Plant(), b_1, period_s=0, usb_s=0)
        buffer = bytearray(wire.reply)
        reads, results = queue.Queue(), queue.Queue()
        reads.put([stale] * 6)
        returned = self.comm.vendor_home_run(b_1, wire, wire, buffer, reads, results, source)
        return wire, buffer, reads, results, returned

    def test_the_order_code_matches_the_sdk_side(self):
        self.assertEqual(self.comm.VENDOR_HOME, VENDOR_HOME_ORDER)

    def test_a_whole_home_through_the_legacy_loop(self):
        # The one full run (about 5,400 messages through the legacy helpers): everything the source asks
        # for is sent, in order; the sequence byte continues from 250 across the wrap and is handed back;
        # and the media is rebuilt from the final reply, not kept stale.
        source = VendorHomeSource()
        wire, buffer, reads, results, returned = self.run_order(source, b_1=250, stale=4321)
        self.assertTrue(source.ok)
        self.assertEqual(non_nop(wire.sent), [list(s) for s in FIXTURE["steps"]])
        self.assertTrue(results.empty())                       # success: no error code from this function
        expected, b_1 = [], 250
        for _ in wire.sent:
            b_1 = self.libdef.countByte1(b_1)
            expected.append(b_1)
        self.assertEqual([p[0] for p in wire.sent], expected)
        self.assertEqual(returned, expected[-1])               # the sync thread carries on from here
        self.assertIn(1, expected)                             # and the count wrapped the way the legacy one does
        media = reads.get_nowait()
        self.assertEqual(media, [buffer[pos] + 256 * buffer[pos + 1] for pos in self.comm.VEC_POS])
        self.assertNotIn(4321, media)
        self.assertTrue(reads.empty())

    def test_the_media_is_rebuilt_even_when_the_home_ends_at_once(self):
        _, buffer, reads, _, _ = self.run_order(Scripted(2, ("end",)), stale=4321)
        media = reads.get_nowait()
        self.assertEqual(media, [buffer[pos] + 256 * buffer[pos + 1] for pos in self.comm.VEC_POS])

    def test_what_the_next_legacy_packet_commands_is_where_the_arm_is(self):
        wire, buffer, reads, _, _ = self.run_order(Scripted(3, ("end",)), stale=4321)
        media = self.libdef.get_media(buffer, reads.get_nowait())
        region = bytes.fromhex(self.libdef.get_encoder(buffer, media))
        for index, offset in enumerate((19, 24, 29, 34, 39, 44)):
            # the slot is the reported controller count, raw24 - 0x7FFFFF (docs/requirements/count-frame.md)
            self.assertEqual(int.from_bytes(region[4 * index:4 * index + 4], "little", signed=True),
                             int.from_bytes(bytes(buffer[offset:offset + 3]), "little") - 0x7FFFFF)

    def test_a_failed_home_switches_the_motors_off_and_reports_failure(self):
        wire, buffer, reads, results, _ = self.run_order(Scripted(25, ("stop",)))
        self.assertEqual(results.get_nowait(), 1)              # not 14: a half home is a failure, not a stop
        self.assertTrue(results.empty())
        motors_off = [p for p in wire.sent[25:]]
        self.assertEqual(len(motors_off), 26)                  # libcomm.motors_off sends 26 messages
        media = reads.get_nowait()                              # motors_off smooths it by at most a count
        for value, pos in zip(media, self.comm.VEC_POS):
            self.assertLessEqual(abs(value - (buffer[pos] + 256 * buffer[pos + 1])), 2)
        self.assertNotIn(999, media)

    def test_a_usb_error_mid_home_still_sends_the_stop_and_switches_the_motors_off(self):
        # set_msg raises on any USB failure; the worker must not die with a motor still driving.
        wire = FlakyWire(Plant(), fail_at=300)
        buffer = bytearray(wire.reply)
        reads, results = queue.Queue(), queue.Queue()
        reads.put([0] * 6)
        source = VendorHomeSource()
        returned = self.comm.vendor_home_run(10, wire, wire, buffer, reads, results, source)
        self.assertIsInstance(returned, int)                      # no exception: execute() carries on
        self.assertEqual(source.error.code, vh.ERR_USB)
        self.assertIn("USB write failed", str(source.error))
        after = wire.sent[299:]                                   # the writes that got through after the failed one
        self.assertTrue(any(p[4] == vh.CLEAR for p in after))     # 47: the vendor's stop
        zero_drives = [p for p in after if p[4] == vh.MOVE and int.from_bytes(p[8:12], "little", signed=True) == 0]
        self.assertGreaterEqual(len(zero_drives), 6)              # 4D 0 to every motor
        self.assertGreaterEqual(len(after), 26)                   # and libcomm.motors_off's 26 messages
        self.assertEqual(results.get_nowait(), 1)

    def test_a_short_read_mid_home_aborts_and_switches_the_motors_off(self):
        wire = ControllerModel(Plant(), 10, period_s=0, usb_s=0)
        buffer = bytearray(wire.reply)
        reads, results = queue.Queue(), queue.Queue()
        reads.put([0] * 6)
        source = VendorHomeSource()
        read = wire.read

        def short_once(buffer, timeout=None):
            if len(wire.sent) == 300:
                buffer[:1] = wire.reply[:1]
                return 1
            return read(buffer, timeout)

        with mock.patch.object(wire, "read", side_effect=short_once):
            self.comm.vendor_home_run(10, wire, wire, buffer, reads, results, source)
        self.assertEqual(source.error.code, vh.ERR_USB)
        self.assertIn("USB read failed", str(source.error))
        self.assertFalse(source.ok)
        self.assertEqual(results.get_nowait(), 1)
        after = wire.sent[300:]
        self.assertTrue(any(p[4] == vh.CLEAR for p in after))
        self.assertEqual([p[4:12] for p in after[-26:]],
                         [bytes.fromhex(self.comm.libhex.motorsoff(i).format("00").ljust(24, "0"))[4:12]
                          for i in range(1, 27)])
        self.assertGreaterEqual(len(after), 26)

    def test_a_dead_link_is_given_up_on_after_a_few_tries_and_the_first_error_is_raised(self):
        wire = FlakyWire(Plant(), fail_at=300, dead=True)
        buffer = bytearray(wire.reply)
        reads, results = queue.Queue(), queue.Queue()
        reads.put([0] * 6)
        source = VendorHomeSource()
        self.comm.vendor_home_run(10, wire, wire, buffer, reads, results, source)
        self.assertEqual(source.error.code, vh.ERR_USB)
        self.assertTrue(source.abandoned)                         # the stop messages never got through
        self.assertEqual(results.get_nowait(), 1)
        self.assertLess(wire.writes, 300 + 40)                    # it did not keep trying for ever
        self.assertFalse(reads.empty())                           # the media is back in the queue for the next order

    def test_execute_hands_the_sequence_back_after_a_usb_error_so_the_sync_thread_is_not_stranded(self):
        wire = FlakyWire(Plant(), fail_at=300)
        buffer = bytearray(wire.reply)
        syncs, orders, reads, results = queue.Queue(), queue.Queue(), queue.Queue(), queue.Queue()
        reads.put([0] * 6)
        syncs.put(10)
        orders.put([VENDOR_HOME_ORDER, VendorHomeSource(), 0])
        orders.put([self.comm.EXIT, 1, 1])
        worker = threading.Thread(target=self.comm.execute, daemon=True,
                                  args=(syncs, orders, reads, wire, wire, buffer, results,
                                        threading.Event(), threading.Event()))
        worker.start()
        worker.join(timeout=120)
        self.assertFalse(worker.is_alive())                       # the worker did not die on the error
        self.assertEqual(results.get_nowait(), 1)                 # the home failed
        self.assertEqual(results.get_nowait(), self.comm.DONE)    # and the order was still completed
        self.assertEqual(results.get_nowait(), self.comm.DONE)    # then the exit

    def test_an_unknown_answer_from_the_source_is_a_failure_too(self):
        _, _, _, results, _ = self.run_order(Scripted(3, ("surprise",)))
        self.assertEqual(results.get_nowait(), 1)

    def test_the_first_call_gets_the_last_reply_from_the_shared_buffer(self):
        source = Scripted(2, ("end",))
        wire, buffer, _, _, _ = self.run_order(source)
        self.assertEqual(source.calls[0][0], bytes(wire.plant.reply(vh.encode_out(vh.Out(vh.NOP), 10))))    # echoes b_1, the last ID sent

    def test_the_legacy_delays_are_the_idle_pair(self):
        sleeps = []
        me = threading.get_ident()
        # time.sleep is patched for every thread, so a worker left running by an earlier test would add to the list.
        with mock.patch("time.sleep", side_effect=lambda s: sleeps.append(s) if threading.get_ident() == me else None), \
                mock.patch.object(self.libdef, "CONTROLLER_PERIOD", 0):
            self.run_order(Scripted(3, ("end",)))
        self.assertEqual(sleeps, [self.comm.WRITE, self.comm.READ] * 3)

    def run_draining(self, source, on_write=None, *, period_s=0.016, on_sleep=None, wire=None):
        if wire is None:
            wire = ControllerModel(Plant(), 10, period_s=period_s, usb_s=0, apply_on_write=True)
        wire.on_write = on_write
        wire.on_sleep = on_sleep
        source.clock = lambda: wire.now
        buffer = bytearray(wire.reply)
        reads, results = queue.Queue(), queue.Queue()
        reads.put([0] * 6)
        me = threading.get_ident()
        self.comm.libdef.pace_reset()
        with mock.patch("time.sleep", new=lambda s: wire.sleep(s) if threading.get_ident() == me else None), \
                mock.patch.object(self.comm.libdef, "_clock", wire.monotonic):
            self.comm.vendor_home_run(10, wire, wire, buffer, reads, results, source)
        self.comm.libdef.pace_reset()
        return wire, results

    def run_one_degree_move(self, stop_after_writes=None):
        from scorbot import vendor_move
        start = vendor_move.home_joints()
        target = (start[0] + math.radians(1), *start[1:])
        total_ms = vendor_move.duration_ms(start, target, speed_percent=1)
        ramp = vendor_move.setpoints(start, target, total_ms)
        stop = threading.Event()
        # Desk check of pacing only: the plant does not follow S-mode setpoints, so the lead check is off.
        source = VendorHomeSource(start=lambda first: vendor_move.run_move(first, ramp, lead_limit_deg=1e9),
                                  queue_limit=pacing.MOTION_BUFFERS, total_seconds=60, stop_event=stop)
        def on_write(wire):
            if stop_after_writes is not None and len(wire.sent) == stop_after_writes:
                stop.set()
        wire, _ = self.run_draining(source, on_write, wire=ControllerModel(Plant(), 10))
        return source, wire, ramp

    def test_a_stop_mid_move_reaches_the_controller_within_the_queue_depth(self):
        source, wire, ramp = self.run_one_degree_move(stop_after_writes=8)
        off = next(i for i, data in enumerate(wire.sent) if data[4] == vh.CONTROL_OFF)
        self.assertLess(off, len(ramp), "the stop did not cut the move short")
        # Everything queued ahead of the control-off runs first: the queue depth plus the setpoint already chosen
        # when the stop cut the pacing wait short (libdef.check still sends it), 24 ms each.
        self.assertLessEqual(wire.lags[off], pacing.MOTION_BUFFERS + 1, f"control-off waited behind {wire.lags[off]}")

    def test_a_move_runs_at_the_planned_rate_and_keeps_the_controller_fed(self):
        source, wire, ramp = self.run_one_degree_move()
        self.assertTrue(source.ok, source.error)
        moving = wire.lags[MOTION_FILL:len(ramp)]        # after the queue first fills, before the drain
        self.assertTrue(moving)
        self.assertGreaterEqual(min(moving), 1, f"the queue ran empty mid-move: lags {wire.lags[:len(ramp)]}")
        self.assertLessEqual(max(wire.lags), pacing.MOTION_BUFFERS + 2)
        planned = len(ramp) * CONTROLLER_PERIOD_S
        sent = wire.write_starts[len(ramp) - 1] - wire.write_starts[0]
        self.assertLess(sent, 1.10 * planned, f"{len(ramp)} setpoints took {sent:.3f} s for a {planned:.3f} s plan")
        self.assertEqual(wire.drops, 0)

    def test_home_keeps_the_controller_fed(self):
        for period_s in (CONTROLLER_PERIOD_S, 0.031):
            for axes in ((vh.ELBOW,), None):
                with self.subTest(period_s=period_s, axes=axes):
                    source = VendorHomeSource(version=14, axes=axes, queue_limit=pacing.HOMING_BUFFERS,
                                              check_start_lag=True)
                    wire, results = self.run_draining(source, wire=ControllerModel(Plant(), 10, period_s=period_s, defer_clear=True))
                    self.assertFalse(wire.starved, f"starved={wire.starved}, max lag={max(wire.lags)}, "
                                                    f"Home error={source.error}")
                    self.assertIsNone(source.error)
                    self.assertTrue(source.ok)
                    self.assertEqual(source.result.axes_done, vh.HOMING_SEQUENCE if axes is None else axes)
                    self.assertTrue(results.empty())
                    self.assertEqual(wire.drops, 0)
                    self.assertLessEqual(source.lag_first, pacing.HOME_START_MAX_LAG)
                    self.assertLessEqual(max(wire.lags), 30)
                    self.assertGreater(sum(15 <= lag <= 25 for lag in wire.lags), 0.8 * len(wire.lags))
                    since_clear = None
                    for data, lag, start, end in zip(wire.sent, wire.lags, wire.write_starts, wire.write_starts[1:]):
                        follows = since_clear is not None and since_clear < self.libdef.CLEAR_FOLLOW_WRITES - 1
                        since_clear = 0 if data[4] == vh.CLEAR else None if since_clear is None else since_clear + 1
                        if follows:
                            self.assertLess(end - start, 0.030)   # PL136: not held on the stale echo
                            continue
                        if data[4] == vh.CLEAR:
                            gap = 2 * USB_S       # HP11: the write after a CLEAR follows at once
                        elif lag >= pacing.HOMING_BUFFERS:
                            gap = 0.040
                        else:
                            gap = self.comm.WRITE + self.comm.READ + 2 * USB_S
                        self.assertAlmostEqual(end - start, gap)

    def test_the_write_after_a_clear_follows_at_once(self):
        # HP11 / PL129: SCORBASE sends its next write about 1.3 ms after every CLEAR (630 of 630, no replay);
        # all nine of our replays followed a 31-47 ms gap after the CLEAR.
        for period_s in (CONTROLLER_PERIOD_S, 0.031):
            with self.subTest(period_s=period_s):
                source = VendorHomeSource(version=14, queue_limit=pacing.HOMING_BUFFERS, check_start_lag=True)
                wire, _ = self.run_draining(source, wire=ControllerModel(Plant(), 10, period_s=period_s, defer_clear=True))
                self.assertIsNone(source.error)
                gaps = [end - start for data, start, end in zip(wire.sent, wire.write_starts, wire.write_starts[1:])
                        if data[4] == vh.CLEAR]
                self.assertTrue(gaps)
                self.assertLessEqual(max(gaps), 2 * USB_S + 1e-9, f"CLEAR-to-next gaps up to {max(gaps):.4f} s")

    def test_writes_after_a_clear_are_not_held_by_the_stale_lag(self):
        # PL136: a CLEAR empties the queue, but the next replies still echo pre-CLEAR IDs (lag ~20), so the
        # drain wait held the second write after the CLEAR for 40 ms; the 2026-12-11 replay followed it.
        # SCORBASE's gaps there stay under 29.4 ms (PL129).
        for period_s in (CONTROLLER_PERIOD_S, 0.031):
            with self.subTest(period_s=period_s):
                source = VendorHomeSource(version=14, queue_limit=pacing.HOMING_BUFFERS, check_start_lag=True)
                wire, _ = self.run_draining(source, wire=ControllerModel(Plant(), 10, period_s=period_s, defer_clear=True))
                self.assertIsNone(source.error)
                starts = wire.write_starts
                gaps = [starts[i + k + 1] - starts[i + k] for i, data in enumerate(wire.sent)
                        if data[4] == vh.CLEAR for k in (1, 2, 3) if i + k + 1 < len(starts)]
                self.assertTrue(gaps)
                self.assertLess(max(gaps), 0.030, f"post-CLEAR gaps up to {max(gaps):.4f} s")

    def test_a_zero_waits_for_the_clear_to_be_echoed(self):
        # PL137: SCORBASE polls before every 48 that follows a 47 until the echo reaches the 47 (40 of 40);
        # on 2026-12-11 ours sent the 48 1.3 ms after the 47, before the catch-up, and the replay followed.
        for period_s in (CONTROLLER_PERIOD_S, 0.031):
            with self.subTest(period_s=period_s):
                source = VendorHomeSource(version=14, queue_limit=pacing.HOMING_BUFFERS, check_start_lag=True)
                wire, _ = self.run_draining(source, wire=ControllerModel(Plant(), 10, period_s=period_s, defer_clear=True))
                self.assertIsNone(source.error)
                zeros, clear_id, caught_up = 0, None, True
                for data, lag in zip(wire.sent, wire.lags):
                    if data[4] == vh.SET_POSITION and clear_id is not None:
                        self.assertTrue(caught_up, f"48 id {data[0]} sent before CLEAR id {clear_id} was echoed")
                        zeros += 1
                    if data[4] == vh.CLEAR:
                        clear_id, caught_up = data[0], False
                    elif clear_id is not None:
                        echo = (data[0] - lag) % pacing.ID_RING or pacing.ID_RING
                        caught_up = caught_up or (echo - clear_id) % pacing.ID_RING < 128
                self.assertGreater(zeros, 5)

    def test_settle_polls_keep_the_held_target_until_the_zero(self):
        # The polls before a 48 run in the old encoder frame: a 0 target there drives the joint (Mode S).
        def target(data, motor):
            return int.from_bytes(data[12 + 4 * motor:16 + 4 * motor], "little", signed=True)

        source = VendorHomeSource(version=14, queue_limit=pacing.HOMING_BUFFERS, check_start_lag=True)
        wire, _ = self.run_draining(source, wire=ControllerModel(Plant(), 10, period_s=0.031, defer_clear=True))
        self.assertIsNone(source.error)
        checked = 0
        for index, data in enumerate(wire.sent):
            if data[4] != vh.SET_POSITION:
                continue
            start = index - 1
            while start > 0 and wire.sent[start][4] == vh.NOP:
                start -= 1
            for motor in range(6):
                if data[5] >> motor & 1:
                    held = target(wire.sent[start], motor)
                    for poll in wire.sent[start + 1:index]:
                        self.assertEqual(target(poll, motor), held, f"poll id {poll[0]} before 48 id {data[0]}")
                        checked += 1
        self.assertGreater(checked, 0)

    def test_calibrated_controller_completes_home_without_drops_or_replays(self):
        source = VendorHomeSource(version=14, queue_limit=pacing.HOMING_BUFFERS, check_start_lag=True)
        wire, results = self.run_draining(source, wire=ControllerModel(Plant(), 10))
        self.assertTrue(source.ok, source.error)
        self.assertEqual(source.result.axes_done, vh.HOMING_SEQUENCE)
        self.assertTrue(results.empty())
        self.assertEqual(wire.drops, 0)
        self.assertEqual(wire.replays, [])
        lag_max = max(wire.lags)
        self.assertLess(lag_max, CONTROLLER_HOLDS, f"model Home lag_max={lag_max}")

    def test_replay_stop_bypasses_the_link_pacing_gap(self):
        wire = ControllerModel(Plant(), 10, period_s=0)
        read = wire.read
        detected_at = []

        def read_with_replay(buffer, timeout=None):
            size = read(buffer, timeout)
            if not detected_at and len(wire.sent) >= 2 and wire.sent[-2][4] == vh.SET_POSITION:
                buffer[0] = (wire.sent[-2][0] - 51) % vh.ID_RING + 1
                detected_at.append((len(wire.sent), wire.now))
            return size

        source = VendorHomeSource(version=14, queue_limit=pacing.HOMING_BUFFERS)
        with mock.patch.object(wire, "read", side_effect=read_with_replay):
            _, results = self.run_draining(source, wire=wire)
        self.assertEqual(results.get_nowait(), 1)
        self.assertEqual(source.error.code, vh.ERR_REPLAY)
        [(clear_at, detected_time)] = detected_at
        self.assertEqual(wire.sent[clear_at][4], vh.CLEAR)
        self.assertEqual(source.replay.messages_since_zero, 1)
        self.assertAlmostEqual(wire.write_starts[clear_at] - detected_time, pacing.PC_PERIOD_S / 2)
        self.assertAlmostEqual(wire.write_starts[clear_at + 1] - wire.write_starts[clear_at], 2 * USB_S)

    def test_delaying_the_write_after_clear_replays_a_stale_setpoint(self):
        source = VendorHomeSource(version=14, queue_limit=pacing.HOMING_BUFFERS, check_start_lag=True)
        check = self.libdef.check

        def check_with_delay(*args, **kwargs):
            if self.libdef._link["after_clear"]:
                remaining = 0.040 - (self.libdef._clock() - self.libdef._link["last_write"])
                if remaining > 0:
                    self.libdef.time.sleep(remaining)
            return check(*args, **kwargs)

        with mock.patch.object(self.libdef, "check", check_with_delay):
            wire, _ = self.run_draining(source, wire=ControllerModel(Plant(), 10))
        self.assertGreater(len(wire.replays), 0, "40 ms after CLEAR must trigger a stale setpoint replay")

    def test_a_stall_after_the_write_after_a_clear_does_not_change_the_bytes(self):
        # #304: host stalls of 31-172 ms sat between the first and second write after a CLEAR on the arm.
        # Timing may move; what is sent may not: the non-NOP sequence still matches the recorded DLL trace.
        source = VendorHomeSource(queue_limit=pacing.HOMING_BUFFERS)
        stalled = []

        def stall(wire, seconds):
            if seconds > 0 and len(wire.sent) > 1 and wire.sent[-2][4] == vh.CLEAR and stalled[-1:] != [len(wire.sent)]:
                wire.now += 0.050
                stalled.append(len(wire.sent))

        wire, results = self.run_draining(source, on_sleep=stall)
        self.assertTrue(source.ok, source.error)
        clears = [i for i, data in enumerate(wire.sent[:-2]) if data[4] == vh.CLEAR]
        self.assertTrue(clears)
        self.assertEqual(stalled, [i + 2 for i in clears])        # one stall after every post-CLEAR write
        for i in clears:
            self.assertGreaterEqual(wire.write_starts[i + 2] - wire.write_starts[i + 1], 0.050)
        self.assertEqual(non_nop(wire.sent), [list(s) for s in FIXTURE["steps"]])
        self.assertTrue(results.empty())

    def test_pace_on_a_draining_fake_keeps_at_most_20_in_flight_and_the_dll_trace(self):
        # HP03 and HP04: the 16 ms fake retains the original non-NOP command sequence.
        source = VendorHomeSource(queue_limit=pacing.HOMING_BUFFERS)
        wire, results = self.run_draining(source)
        self.assertIsNone(source.error)
        self.assertTrue(source.ok)
        self.assertLessEqual(source.lag_max, pacing.HOMING_BUFFERS)
        self.assertEqual(non_nop(wire.sent), [list(s) for s in FIXTURE["steps"]])
        self.assertTrue(results.empty())
        for data, lag, wait in zip(wire.sent, wire.lags, wire.waits[1:]):
            if data[4] == vh.CLEAR:
                expected = 0.0                    # HP11
            else:
                expected = 0.040 - self.comm.WRITE if lag >= pacing.HOMING_BUFFERS else self.comm.READ
            self.assertAlmostEqual(wait, expected)

    def test_pace_below_the_limit_never_sends_faster_than_the_legacy_read(self):
        # HP02: the vendor waits 1 ms below the limit; ours keeps the legacy 5 ms.
        source = VendorHomeSource(queue_limit=pacing.HOMING_BUFFERS)
        reply = ControllerModel(Plant(), 10, period_s=0, usb_s=0).reply
        self.assertEqual(max(self.comm.READ, source.pace(10, reply)), self.comm.READ)
        self.assertEqual(source.pace(10 + pacing.HOMING_BUFFERS, reply), 0.008)

    def test_the_stop_is_not_held_back_by_pacing(self):
        # HP05: use a controller slower than the link gap so it builds a backlog. The stop (47) follows
        # the legacy 5 ms read wait, with no link delay on the abort packets.
        stop = threading.Event()
        source = VendorHomeSource(queue_limit=pacing.HOMING_BUFFERS, stop_event=stop)
        marks, abort_waits = [], []

        def stop_at_the_limit(wire):
            if source.aborting and source.error is None:
                abort_waits.append((wire.sent[-2][4], wire.waits[-1]))
            if not stop.is_set() and source.lag >= pacing.HOMING_BUFFERS and len(wire.sent) > 200:
                stop.set()
                marks.append(len(wire.sent))

        wire, results = self.run_draining(source, stop_at_the_limit, period_s=0.032)
        self.assertEqual(source.error.code, vh.ERR_STOPPED)
        self.assertEqual(results.get_nowait(), 1)
        cut = marks[0]
        self.assertGreaterEqual(max(wire.lags[cut - 2:cut]), pacing.HOMING_BUFFERS)   # it landed at the limit
        self.assertEqual(wire.sent[cut][4], vh.CLEAR)
        self.assertGreaterEqual(len(abort_waits), 7)
        for previous, wait in abort_waits:
            self.assertAlmostEqual(wait, 0.0 if previous == vh.CLEAR else self.comm.READ)   # HP11 after a CLEAR

    def test_the_stop_is_not_held_back_when_requested_mid_wait(self):
        stop = threading.Event()
        source = VendorHomeSource(queue_limit=pacing.HOMING_BUFFERS, stop_event=stop)
        marks = []

        def stop_during_gap(wire, seconds):
            if not marks and len(wire.sent) > 20 and wire.waiting >= self.comm.READ:
                marks.append((len(wire.sent), wire.now + min(0.001, seconds / 2)))
                stop.set()

        wire, results = self.run_draining(source, on_sleep=stop_during_gap)
        self.assertEqual(source.error.code, vh.ERR_STOPPED)
        self.assertEqual(results.get_nowait(), 1)
        pending, requested_at = marks[0]
        self.assertLessEqual(wire.write_starts[pending] - requested_at, 0.002)
        self.assertNotEqual(wire.sent[pending][4], vh.CLEAR)
        self.assertEqual(wire.sent[pending + 1][4], vh.CLEAR)
        self.assertAlmostEqual(wire.waits[pending + 1], self.comm.READ)

    def test_a_source_without_pace_keeps_the_legacy_timing(self):
        # HP06: only the home asks for pacing; the shared loop's other orders keep (WRITE, READ).
        self.assertIsNone(VendorHomeSource().pace)
        self.assertIsNone(VendorHomeSource(start=lambda first: iter(())).pace)

    def test_execute_dispatches_the_order_and_reports_done(self):
        source = Scripted(4, ("end",))
        wire = ControllerModel(Plant(), 1, period_s=0, usb_s=0)
        buffer = bytearray(wire.reply)
        syncs, orders, reads, results = queue.Queue(), queue.Queue(), queue.Queue(), queue.Queue()
        reads.put([0] * 6)
        syncs.put(10)                                           # what the sync thread would hand over
        orders.put([VENDOR_HOME_ORDER, source, 0])
        orders.put([self.comm.EXIT, 1, 1])
        worker = threading.Thread(target=self.comm.execute, daemon=True,
                                  args=(syncs, orders, reads, wire, wire, buffer, results,
                                        threading.Event(), threading.Event()))
        worker.start()
        worker.join(timeout=120)
        self.assertFalse(worker.is_alive())
        self.assertEqual(len(source.calls), 5)                  # four sends, then the end
        self.assertEqual(results.get_nowait(), self.comm.DONE)  # the home
        self.assertEqual(results.get_nowait(), self.comm.DONE)  # the exit


if __name__ == "__main__":
    unittest.main()
