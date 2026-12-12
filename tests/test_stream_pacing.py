"""#272: a stream (order 21) on the calibrated controller model sends at the rate it plans. No USB.

The real ``Stream`` and ``StreamCore`` run against ``tests/controller_model.py`` on its fake clock: the
controller takes one message per 24 ms, the stream plans one setpoint per 24 ms. ``Follower`` is an arm
that reaches each setpoint when the controller takes it, with chosen motors frozen; the lead check runs
with the limits ``start_stream`` gives at its default 2 degrees.
"""

from importlib.util import find_spec
import queue
import threading
import unittest
from types import SimpleNamespace
from unittest import mock

from scorbot import pacing, source_model
from scorbot.robot import Scorbot
from scorbot.simulated import encode_packet
from scorbot.state import decode_state
from scorbot.streaming import MOTORS, Stream, StreamCore, prior_limits
from tests.controller_model import CONTROLLER_PERIOD_S, ControllerModel

STREAM_S = 1.0
FILL = 6    # writes before the queue settles
MOVE = 0x0D  # the setpoint message (libhex.mov_comm); its setpoints are OUT bytes 12-23, absolute counts
LEAD_LIMIT_DEG = 2.0  # start_stream's default


class Follower:
    """The arm reaches each setpoint the controller takes; ``frozen`` motors never move."""

    def __init__(self, frozen=()):
        self.counts, self.frozen = dict.fromkeys(MOTORS, 0), frozen
        self.mode, self.drive = "", []      # no T/H drive for ControllerModel to starve

    def exchange(self, data):
        if data[4] == MOVE:
            for i, m in enumerate(MOTORS):
                if m not in self.frozen:
                    self.counts[m] = int.from_bytes(data[12 + 4 * i:16 + 4 * i], "little", signed=True)
        return encode_packet(self.counts)


@unittest.skipUnless(find_spec("usb") and find_spec("ruckig"), "needs PyUSB and the planning extra")
class StreamPacingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        robot = Scorbot()
        robot._legacy("conf").setup()
        cls.comm = robot._legacy("libcomm")
        cls.libdef = robot._legacy("libdef")

    def run_stream(self, stop=False, period_s=CONTROLLER_PERIOD_S, speed=0.25, frozen=()):
        # defer_clear: the stop's CLEAR waits behind the queue, the slow case for stop latency.
        wire = ControllerModel(Follower(frozen), 10, defer_clear=stop)
        counts = dict.fromkeys(MOTORS, 0)
        robot = Scorbot()
        robot._record = mock.Mock()
        robot._link_alive = lambda: True
        self.lead_limit = {m: LEAD_LIMIT_DEG * source_model.COUNTS_PER_DEGREE[m] for m in MOTORS}
        core = StreamCore(counts, travel_cap=dict.fromkeys(MOTORS, 10**6), lead_limit=self.lead_limit,
                          limits=prior_limits(speed), period_s=period_s, now=0.0)
        home = decode_state(wire.reply, connected=True, enabled=True, homed=True, fault=None).encoder_counts
        stream = Stream(robot, core, home, None, home_signed=counts)
        stream.set_target({"base": 10**5})
        stream.stop_requested_at = None

        def on_write(w):
            if w.now - w.write_starts[0] >= STREAM_S and core.state == "tracking":
                if stop:
                    stream.stop_requested_at = w.now
                    stream.request_stop("test")
                else:
                    core.finish()
        wire.on_write = on_write

        buffer = bytearray(wire.reply)
        reads, results = queue.Queue(), queue.Queue()
        reads.put([0] * 6)
        me = threading.get_ident()
        clock = SimpleNamespace(monotonic=lambda: wire.now, monotonic_ns=lambda: round(wire.now * 1e9),
                                sleep=wire.sleep)
        self.libdef.pace_reset()
        with mock.patch("time.sleep", side_effect=lambda s: wire.sleep(s) if threading.get_ident() == me else None), \
                mock.patch.object(self.libdef, "_clock", lambda: wire.now), \
                mock.patch("scorbot.streaming.time", clock):
            self.comm.stream_targets(10, wire, wire, buffer, reads, results, stream)
        self.libdef.pace_reset()
        return wire, core, stream

    def setpoints(self, wire):
        kind = wire.sent[len(wire.sent) // 2][4]     # mid-stream every message is a setpoint
        return [i for i, data in enumerate(wire.sent) if data[4] == kind]

    def test_a_stream_sends_at_the_planned_rate_and_keeps_the_controller_fed(self):
        wire, core, _ = self.run_stream()
        self.assertIsNone(core.fault)
        sent = self.setpoints(wire)
        self.assertGreater(len(sent), 20)
        span = wire.write_starts[sent[-1]] - wire.write_starts[sent[0]]
        per_step = span / (len(sent) - 1)
        self.assertLess(per_step, 1.10 * core.period_s,
                        f"{len(sent)} setpoints took {per_step * 1000:.1f} ms each for a {core.period_s * 1000:.0f} ms plan")
        moving = [wire.lags[i] for i in sent[FILL:-FILL]]
        self.assertGreaterEqual(min(moving), 1, f"the queue ran empty mid-stream: lags {moving}")
        self.assertLessEqual(max(moving), pacing.MOTION_BUFFERS + 2)
        self.assertEqual(wire.drops, 0)

    def test_a_stop_mid_stream_reaches_the_controller_within_the_queue_depth(self):
        wire, core, stream = self.run_stream(stop=True)
        self.assertEqual(core.state, "stopped")
        stop = self.setpoints(wire)[-1] + 1
        self.assertLess(stop, len(wire.sent), "no stop was sent")
        # The queue depth plus the setpoint already chosen when the stop came (PL130), 24 ms each.
        self.assertLessEqual(wire.lags[stop], pacing.MOTION_BUFFERS + 1, f"the stop waited behind {wire.lags[stop]}")
        reached = wire.write_starts[stop] + wire.lags[stop] * CONTROLLER_PERIOD_S - stream.stop_requested_at
        self.assertLessEqual(reached, 0.150, f"the stop reached the controller {reached:.3f} s after the request")

    def test_a_period_longer_than_the_controller_keeps_one_step_per_period_and_no_queue(self):
        # A queue would play the steps at the controller's 24 ms, faster than a 40 ms plan.
        wire, core, _ = self.run_stream(period_s=0.040)
        self.assertIsNone(core.fault)
        sent = self.setpoints(wire)
        gaps = [b - a for a, b in zip(wire.write_starts[sent[0]:sent[-1]], wire.write_starts[sent[0] + 1:sent[-1] + 1])]
        self.assertGreaterEqual(min(gaps), 0.040 - 1e-9)
        self.assertLessEqual(max(wire.lags[i] for i in sent), 1)

    def test_a_full_speed_stream_with_the_queue_does_not_fault_on_a_following_arm(self):
        # The reply is up to MOTION_BUFFERS steps old: 4 x 156 base counts at full speed, past the 284-count limit.
        wire, core, _ = self.run_stream(speed=1.0)
        self.assertIsNone(core.fault)
        self.assertEqual(core.state, "ended")
        self.assertGreaterEqual(max(wire.lags), 3, "the queue never built, so the lag was not tested")

    def test_a_frozen_motor_still_faults_within_the_lead_limit(self):
        for speed in (0.25, 1.0):
            with self.subTest(speed=speed):
                wire, core, stream = self.run_stream(speed=speed, frozen=("base",))
                self.assertIn("the arm is not following", core.fault or "")
                step = prior_limits(speed).max_velocity * CONTROLLER_PERIOD_S
                sent = max(int.from_bytes(d[12:16], "little", signed=True) for d in wire.sent if d[4] == MOVE)
                # As PL124: the fault comes at most the queue (and the one chosen setpoint) after the lag-0 one.
                # The limit is the larger of the degree limit and LEAD_TIME_S at top speed (streaming.lead_allowance).
                self.assertLessEqual(sent, core.lead_allowance()["base"] + (pacing.MOTION_BUFFERS + 1) * step)


if __name__ == "__main__":
    unittest.main()
