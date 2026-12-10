"""Every message to the controller is paced so its queue never overflows. Desk only: fake clock, fake controller.

2026-12-07, three Home runs on the arm: the host sent a message about every 18 ms (WRITE 8 ms + READ 5 ms + USB),
the controller took one about every 24 ms, the queue (sent ID minus echoed ID) climbed to 51 and the controller then
dropped about 50 queued messages at once (the echoed ID leapt 50). Dropped setpoints made the setpoint jump; one
such jump raised the impact flag on the wrist. ``libdef.check`` carries every message (idle, jogs, stream, Home), so
the pacing lives there.
"""

import unittest
from importlib.util import find_spec
from itertools import groupby
import json
from pathlib import Path
from unittest import mock

from scorbot import pacing
from scorbot import vendor_home as vh
from scorbot.robot import Scorbot
from tests.controller_model import CONTROLLER_PERIOD_S, STALE_REPLAY_AFTER_S, ControllerModel
from tests.vendor_home_plant import Plant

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
        link = ControllerModel()
        self.send(link, 3000)                        # about 72 s of messages: idle, a jog, a stream or a Home
        self.assertEqual(link.drops, 0)
        self.assertLessEqual(link.max_lag, 3)

    def test_every_message_is_paced_even_when_the_echo_is_unreadable(self):
        for readable in (True, False):
            with self.subTest(readable=readable):
                link = ControllerModel()
                link.echo_readable = readable
                buffer = bytearray(64)
                self.lib.pace_reset()
                commands = (0x0D, 0x0D, 0x47, 0x0D)
                with mock.patch.object(self.lib, "time", link), mock.patch.object(self.lib, "_clock", link.monotonic):
                    for sequence, command in enumerate(commands, 1):
                        self.lib.set_msg(f"{sequence:02x}000000{command:02x}", link, link, buffer, 0.008, 0.005)
                gaps = [end - start for start, end in zip(link.write_starts, link.write_starts[1:])]
                for gap in gaps:
                    self.assertAlmostEqual(gap, pacing.CONTROLLER_PERIOD_S)

    def test_the_home_timing_never_overflows_the_controller(self):
        link = ControllerModel()
        self.send(link, 3000, read=0)               # the Home sleeps its own READ after set_msg; never less
        self.assertEqual(link.drops, 0)
        self.assertLessEqual(link.max_lag, 3)

    def test_a_controller_slower_than_measured_still_never_overflows(self):
        # 23.8 to 23.9 ms was measured; pacing at exactly that left no margin (a 26 ms controller reached 57).
        for period in (0.026, 0.028, 0.030, 0.031):
            with self.subTest(period=period):
                self.lib.pace_reset()
                link = ControllerModel(period_s=period)
                self.send(link, 3000)
                self.assertEqual(link.drops, 0)
                self.assertLessEqual(link.max_lag, 3)

    def test_the_legacy_period_matches_scorbot_pacing(self):
        self.assertEqual(self.lib.CONTROLLER_PERIOD, pacing.CONTROLLER_PERIOD_S)


FIXTURE = Path(__file__).parent / "fixtures" / "arm_real_home_ok_20261210.json"


def compact_home_trace(log):
    """Convert the original JSONL log to rows of write ms, reply ms, ID, command and echo."""
    events = {row["event"]: row for row in map(json.loads, log.splitlines())}
    packets = events["motion_trace"]["packets"]
    origin = packets[0]["host_monotonic_ns"]
    rows = []
    for out, reply in zip(packets[::2], packets[1::2], strict=True):
        assert (out["direction"], reply["direction"]) == ("out", "in")
        data = bytes.fromhex(out["hex"])
        rows.append([(out["host_monotonic_ns"] - origin) // 1_000_000,
                     (reply["host_monotonic_ns"] - origin) // 1_000_000,
                     data[0], data[4], bytes.fromhex(reply["hex"])[0]])
    complete = events["home_complete"]
    return {"home_complete": {key: complete[key] for key in ("seconds", "cycles", "lag_first", "lag_max")},
            "rows": rows}


class ControllerModelTests(unittest.TestCase):
    def test_clear_discards_queued_setpoints_and_only_replays_the_last_applied_one(self):
        plant = Plant()
        plant.mode[0] = "S"
        wire = ControllerModel(plant, 10, usb_s=0)
        reply = bytearray(wire.reply)
        last = vh.encode_out(vh.Out(vh.NOP, setpoints=(100, 0, 0, 0, 0, 0)), 11)
        wire.write(last)
        wire.sleep(CONTROLLER_PERIOD_S)
        wire.read(reply)
        self.assertEqual(plant.reported(0), 100)

        wire.write(vh.encode_out(vh.Out(vh.NOP, setpoints=(900, 0, 0, 0, 0, 0)), 12))
        wire.write(vh.encode_out(vh.Out(vh.CLEAR), 13))
        self.assertFalse(wire.queue)
        wire.read(reply)
        self.assertEqual(reply[0], 13)
        self.assertEqual(plant.reported(0), 0)

        wire.sleep(2 * STALE_REPLAY_AFTER_S)
        wire.write(vh.encode_out(vh.Out(vh.NOP), 14))
        self.assertEqual(plant.reported(0), 100)
        wire.write(vh.encode_out(vh.Out(vh.NOP), 15))
        self.assertEqual(wire.replays, [last[12:36]])
        wire.read(reply)
        self.assertEqual(reply[0], 13)


class ControllerTraceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.trace = json.loads(FIXTURE.read_text(encoding="utf-8"))
        cls.rows = cls.trace["rows"]

    def test_real_home_clear_gaps_and_lag(self):
        self.assertLess(FIXTURE.stat().st_size, 100_000)
        self.assertEqual(len(self.rows), 2000)
        gaps = [following[0] - row[0] for row, following in zip(self.rows, self.rows[1:]) if row[3] == vh.CLEAR]
        self.assertTrue(gaps)
        # The Windows clock ticks every 15.6 ms, so allow one tick while staying below the 31–47 ms replay gaps.
        self.assertLessEqual(max(gaps), 20)
        lags = [pacing.echo_lag(sent, bytes([echo])) for _, _, sent, _, echo in self.rows]
        self.assertEqual(max(lags), 20)
        self.assertEqual(self.trace["home_complete"]["lag_max"], 48)

    def test_real_home_period_with_a_sustained_backlog(self):
        # Windows' 15.6 ms clock and echo jumps skew the all-intervals estimate (17.6 ms).
        def backlogged(row):
            _, _, sent, command, echo = row
            return command != vh.CLEAR and pacing.echo_lag(sent, bytes([echo])) >= 10

        elapsed_ms = advances = 0
        for busy, group in groupby(self.rows, key=backlogged):
            if busy:
                run = list(group)
                if len(run) >= 6:
                    elapsed_ms += run[-1][1] - run[0][1]
                    advances += sum((end[4] - start[4]) % pacing.ID_RING for start, end in zip(run, run[1:]))
        self.assertGreater(advances, 0)
        period_s = elapsed_ms / (1000 * advances)
        self.assertAlmostEqual(period_s, CONTROLLER_PERIOD_S, delta=CONTROLLER_PERIOD_S * 0.1,
                               msg=f"sustained backlog period was {period_s * 1000:.2f} ms")

if __name__ == "__main__":
    unittest.main()
