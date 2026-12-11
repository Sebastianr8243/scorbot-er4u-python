"""The per-message helpers in libdef must not re-parse data.json.

Each USB message used to cost several json parses (about 0.3 ms each, measured) on top of the 8 to 19 ms
sleeps. The one exception is TIME_OUT_R in set_msg: its read sits in the write-to-read gap, and caching it (with
no sleep(0)) gave the first partial reads seen on the arm (#304, PL135), so it stays. No USB is opened.
"""

import importlib.util
import time
import unittest
from unittest import mock

from scorbot import Scorbot

HAVE_USB = importlib.util.find_spec("usb") is not None


@unittest.skipUnless(HAVE_USB, "pyusb is required by the legacy modules")
class LibdefConfigReads(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lib = Scorbot()._legacy("libdef")

    def setUp(self):
        # A write from an earlier test leaves last_write set, so the next set_msg would wait out the link
        # period in 2 ms sleeps; the order depends on how pytest-xdist splits the files.
        self.lib.pace_reset()

    def reads(self, fn, *args):
        with mock.patch.object(self.lib.conf, "readData", wraps=self.lib.conf.readData) as spy:
            result = fn(*args)
        return result, [call.args for call in spy.call_args_list]

    def test_count_byte_reads_no_config(self):
        self.assertEqual(self.reads(self.lib.countByte1, 5), (6, []))
        self.assertEqual(self.reads(self.lib.countByte1, self.lib.MAX_COUNT)[0], 1)

    def test_get_media_and_get_encoder_read_no_config(self):
        buffer = [128] * 64
        _, calls = self.reads(self.lib.get_media, buffer, [0] * 6)
        self.assertEqual(calls, [])
        _, calls = self.reads(self.lib.get_encoder, buffer, [0] * 6)
        self.assertEqual(calls, [])

    def test_set_msg_reads_only_the_read_timeout(self):
        epout, epin = mock.Mock(), mock.Mock()
        epin.read.return_value = 64
        with mock.patch.object(self.lib.time, "sleep"):
            _, calls = self.reads(self.lib.set_msg, "48", epout, epin, bytearray(64), 0.008, 0.012)
        self.assertEqual(calls, [("general", "TIME_OUT_R")])
        self.assertEqual(epin.read.call_args.args[1], self.lib.conf.readData("general", "TIME_OUT_R"))
        sent = epout.write.call_args.args[0]
        self.assertEqual(len(sent) * 2, self.lib.conf.readData("general", "MSG_LEN"))  # MSG_LEN counts hex characters
        self.assertEqual(epout.write.call_args.args[1], self.lib.conf.readData("general", "TIME_OUT_W"))

    def test_a_zero_delay_still_yields(self):
        # #304: dropping the sleep(0) after a CLEAR's write and read gave the first partial reads ever seen on the
        # arm (42 and 30 of 64 bytes, 2026-12-10T235051, right after the CLEAR); every passing Home had the yield.
        epout, epin = mock.Mock(), mock.Mock()
        epin.read.return_value = 64
        with mock.patch.object(self.lib.time, "sleep") as sleep:
            self.lib.set_msg("48", epout, epin, bytearray(64), 0, 0)
        self.assertEqual(sleep.call_args_list, [mock.call(0), mock.call(0)])

    def test_the_link_clock_is_fine_grained(self):
        # #304: time.monotonic steps in 15.6 ms ticks on Windows before Python 3.13, so 30 and 40 ms gaps ran 31-47 ms.
        self.assertIs(self.lib._clock, time.perf_counter)


if __name__ == "__main__":
    unittest.main()
