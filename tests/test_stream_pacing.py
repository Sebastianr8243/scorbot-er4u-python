"""#272: a stream (order 21) on the calibrated controller model sends at the rate it plans. No USB.

The real ``Stream`` and ``StreamCore`` run against ``tests/controller_model.py`` on its fake clock: the
controller takes one message per 24 ms, the stream plans one setpoint per 24 ms. The reply is a fixed
position, so the lead check is turned off: this is a desk check of pacing only.
"""

from importlib.util import find_spec
import queue
import threading
import unittest
from types import SimpleNamespace
from unittest import mock

from scorbot import pacing
from scorbot.robot import Scorbot
from scorbot.simulated import encode_packet
from scorbot.state import decode_state
from scorbot.streaming import MOTORS, Stream, StreamCore
from tests.controller_model import CONTROLLER_PERIOD_S, ControllerModel

STREAM_S = 1.0
FILL = 6    # writes before the queue settles


@unittest.skipUnless(find_spec("usb") and find_spec("ruckig"), "needs PyUSB and the planning extra")
class StreamPacingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        robot = Scorbot()
        robot._legacy("conf").setup()
        cls.comm = robot._legacy("libcomm")
        cls.libdef = robot._legacy("libdef")

    def run_stream(self, stop=False, period_s=CONTROLLER_PERIOD_S):
        # defer_clear: the stop's CLEAR waits behind the queue, the slow case for stop latency.
        wire = ControllerModel(None, 10, defer_clear=stop)
        counts = dict.fromkeys(MOTORS, 0)
        wire.reply = encode_packet(counts)
        robot = Scorbot()
        robot._record = mock.Mock()
        robot._link_alive = lambda: True
        core = StreamCore(counts, travel_cap=dict.fromkeys(MOTORS, 10**6),
                          lead_limit=dict.fromkeys(MOTORS, 10**6), period_s=period_s, now=0.0)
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


if __name__ == "__main__":
    unittest.main()
