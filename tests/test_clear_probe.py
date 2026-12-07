"""scripts/clear_probe.py through the real worker loop (``libcomm.vendor_home_run``) against a fake controller.

The fake does what the arm did on 2026-12-07: one message per 24 ms, the backlog dropped at 51 (LEDGER PL117),
a 47 normally empties the queue, and a 47 sent with 19 or 20 queued makes it re-run the last 49 (PL119; the real
trigger is unknown, this only checks that the probe sees and counts what happens). Fake clock, no USB.
"""

import queue
import unittest
from importlib.util import find_spec
from unittest import mock

from scorbot import vendor_home as vh
from scorbot.robot import Scorbot
from scripts import clear_probe

PERIOD = 0.024
HOLDS = 51
USB_S = 0.0025


class ReplayingLink:
    def __init__(self, replay_lags=(19, 20)):
        self.now, self.queue, self.ring, self.echo = 0.0, [], [], 0
        self.next_take, self.replay_lags, self.sent = PERIOD, replay_lags, 0

    def sleep(self, seconds):
        self.now += max(0.0, seconds)

    def monotonic(self):
        return self.now

    def _run(self):
        while self.now >= self.next_take:
            if self.queue:
                self.echo = self.queue.pop(0)
            self.next_take += PERIOD

    def write(self, data, timeout=None):
        self.now += USB_S
        self._run()
        self.sent = data[0]
        if data[4] == vh.CLEAR:
            lag = (data[0] - 1 - self.echo) % 255
            if lag in self.replay_lags:
                self.queue = [m for m in self.ring[-49:]]
            else:
                self.queue, self.echo = [], data[0]
        else:
            self.queue.append(data[0])
            if len(self.queue) > HOLDS:
                self.queue = self.queue[-1:]
        self.ring = (self.ring + [data[0]])[-50:]
        return len(data)

    def read(self, buffer, timeout=None):
        self.now += USB_S
        self._run()
        packet = bytearray(64)
        packet[0] = self.echo
        for n in range(6):
            packet[19 + 5 * n:22 + 5 * n] = vh.ZERO24.to_bytes(3, "little")
        buffer[:] = packet
        return len(buffer)


@unittest.skipUnless(find_spec("usb"), "PyUSB is needed to import the legacy modules")
class ProbeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        robot = Scorbot()
        cls.comm, cls.lib = robot._legacy("libcomm"), robot._legacy("libdef")

    def probe(self, name, clears=8):
        limit, home_wait, drain = clear_probe.TIMINGS[name]
        link = ReplayingLink()
        source = clear_probe.ProbeSource(home_wait, drain, clears=clears)
        buffer = bytearray(64)
        link.read(buffer)
        reads, results = queue.Queue(), queue.Queue()
        reads.put([0] * 6)
        self.lib.pace_reset()
        with mock.patch.object(self.lib, "LINK_QUEUE_LIMIT", limit), \
                mock.patch.object(self.lib, "time", link), mock.patch.object(self.lib, "_clock", link.monotonic), \
                mock.patch.object(self.comm, "time", link):
            self.comm.vendor_home_run(1, link, link, buffer, reads, results, source)
        self.lib.pace_reset()
        self.assertIsNone(source.error)
        return clear_probe.classify(source.rows)

    def test_the_legacy_timing_sends_its_47s_past_the_pacing_limit(self):
        s = self.probe("old")
        self.assertEqual(s["clears"], 8)
        self.assertGreater(s["lag_at_47_max"], 20)

    def test_the_home_timing_meets_the_re_run_and_counts_it(self):
        s = self.probe("home")
        self.assertEqual(s["clears"], 8)
        self.assertGreater(s["re_runs"], 0)
        self.assertEqual(s["overflows"], 0)
        self.assertIn(s["lag_at_47_min"], (19, 20))               # held at the pacing limit, as in Home

    def test_draining_first_sends_each_47_with_at_most_one_queued(self):
        s = self.probe("drain")
        self.assertEqual(s["clears"], 8)
        self.assertLessEqual(s["lag_at_47_max"], clear_probe.DRAIN_LAG)
        self.assertEqual(s["re_runs"], 0)
        self.assertEqual(s["emptied"], 8)

    def test_link_pacing_at_4_keeps_the_47s_below_5_queued(self):
        s = self.probe("link4")
        self.assertLessEqual(s["lag_at_47_max"], 5)
        self.assertEqual(s["re_runs"], 0)

    def test_the_probe_sends_only_holds_and_47s(self):
        source = clear_probe.ProbeSource(False, False, clears=1, holds=3)
        reply = bytearray(64)
        reply[0] = 1
        sent = []
        following = 2
        while True:
            step = source(bytes(reply), following)
            if step[0] == "end":
                break
            sent.append(step[1][4])
            reply[0] = following
            following = following % 255 + 1
        self.assertEqual(set(sent), {vh.NOP, vh.CLEAR})
        self.assertEqual(sent.count(vh.CLEAR), 1)


if __name__ == "__main__":
    unittest.main()
