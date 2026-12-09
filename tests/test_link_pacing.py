"""Every message to the controller is paced so its queue never overflows. Desk only: fake clock, fake controller.

2026-12-07, three Home runs on the arm: the host sent a message about every 18 ms (WRITE 8 ms + READ 5 ms + USB),
the controller took one about every 24 ms, the queue (sent ID minus echoed ID) climbed to 51 and the controller then
dropped about 50 queued messages at once (the echoed ID leapt 50). Dropped setpoints made the setpoint jump; one
such jump raised the impact flag on the wrist. ``libdef.check`` carries every message (idle, jogs, stream, Home), so
the pacing lives there.
"""

import unittest
from importlib.util import find_spec
from unittest import mock

from scorbot import pacing
from scorbot.robot import Scorbot

CONTROLLER_PERIOD_S = 0.024     # measured on the arm, 2026-12-07 (23.8 to 23.9 ms in all three runs)
CONTROLLER_HOLDS = 51           # the largest lag seen before the controller dropped its backlog
USB_S = 0.0025                  # one transfer each way


class FakeLink:
    """A controller that takes one message per ``CONTROLLER_PERIOD_S`` and drops its backlog past ``CONTROLLER_HOLDS``."""

    def __init__(self, period_s=CONTROLLER_PERIOD_S):
        self.period_s = period_s
        self.now = 0.0
        self.queue = []
        self.echo = 0
        self.echo_readable = True
        self.next_take = period_s
        self.drops = 0
        self.max_lag = 0
        self.sent = 0
        self.write_starts = []

    # the clock libdef sees
    def sleep(self, seconds):
        self.now += max(0.0, seconds)

    def monotonic(self):
        return self.now

    def _run(self):
        while self.now >= self.next_take:
            if self.queue:
                self.echo = self.queue.pop(0)
            self.next_take += self.period_s

    def write(self, data, timeout=None):
        self.write_starts.append(self.now)
        self.now += USB_S
        self._run()
        self.sent = data[0]
        self.queue.append(data[0])
        if len(self.queue) > CONTROLLER_HOLDS:
            self.drops += 1
            self.queue = self.queue[-1:]
        return len(data)

    def read(self, buffer, timeout=None):
        self.now += USB_S
        self._run()
        buffer[:] = bytes([self.echo if self.echo_readable else 0]) + bytes(len(buffer) - 1)
        self.max_lag = max(self.max_lag, (self.sent - self.echo) % pacing.ID_RING if self.echo else 0)
        return len(buffer)


@unittest.skipUnless(find_spec("usb"), "PyUSB is needed to import the legacy modules")
class LinkPacingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lib = Scorbot()._legacy("libdef")

    def setUp(self):
        self.lib.pace_reset()
        self.addCleanup(self.lib.pace_reset)

    def send(self, link, count, write=0.008, read=0.005):
        sequence = 1
        buffer = bytearray(64)
        with mock.patch.object(self.lib, "time", link), mock.patch.object(self.lib, "_clock", link.monotonic):
            for _ in range(count):
                self.lib.set_msg(f"{sequence:02x}0000000D", link, link, buffer, write, read)
                sequence = self.lib.countByte1(sequence)

    def test_the_legacy_timing_never_overflows_the_controller(self):
        link = FakeLink()
        self.send(link, 3000)                        # about 72 s of messages: idle, a jog, a stream or a Home
        self.assertEqual(link.drops, 0)
        self.assertLessEqual(link.max_lag, 3)

    def test_every_message_is_paced_even_when_the_echo_is_unreadable(self):
        for readable in (True, False):
            with self.subTest(readable=readable):
                link = FakeLink()
                link.echo_readable = readable
                buffer = bytearray(64)
                self.lib.pace_reset()
                commands = (0x0D, 0x0D, 0x47, 0x0D)
                with mock.patch.object(self.lib, "time", link), mock.patch.object(self.lib, "_clock", link.monotonic):
                    for sequence, command in enumerate(commands, 1):
                        self.lib.set_msg(f"{sequence:02x}000000{command:02x}", link, link, buffer, 0.008, 0.005)
                gaps = [end - start for start, end in zip(link.write_starts, link.write_starts[1:])]
                for gap, expected in zip(gaps, (pacing.CONTROLLER_PERIOD_S, 0.018, pacing.CONTROLLER_PERIOD_S)):
                    self.assertAlmostEqual(gap, expected)

    def test_the_home_timing_never_overflows_the_controller(self):
        link = FakeLink()
        self.send(link, 3000, read=0)               # the Home sleeps its own READ after set_msg; never less
        self.assertEqual(link.drops, 0)
        self.assertLessEqual(link.max_lag, 3)

    def test_a_controller_slower_than_measured_still_never_overflows(self):
        # 23.8 to 23.9 ms was measured; pacing at exactly that left no margin (a 26 ms controller reached 57).
        for period in (0.026, 0.028, 0.030):
            with self.subTest(period=period):
                self.lib.pace_reset()
                link = FakeLink(period)
                self.send(link, 3000)
                self.assertEqual(link.drops, 0)
                self.assertLessEqual(link.max_lag, 3)

    def test_the_legacy_period_matches_scorbot_pacing(self):
        self.assertEqual(self.lib.CONTROLLER_PERIOD, pacing.CONTROLLER_PERIOD_S)


if __name__ == "__main__":
    unittest.main()
