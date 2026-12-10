"""scorbot.transport.device_file: the Intelitek-driver link, tested against a fake Win32 layer.

The real layer (``Win32Api``) is never constructed here: opening ``\\\\.\\ERUSBDevice0`` on a PC with
the controller attached would reach the device. Everything below uses ``FakeApi``.
"""

from array import array
import sys
import threading
import time
import unittest

from unittest import mock

from scorbot.transport import device_file as df


class FakeApi:
    """Stands in for kernel32. ``replies`` is a list of bytes (or an exception) handed out by ``read_file``."""

    def __init__(self, replies=(), *, create_error=None, written=None, block=False, lose_cancels=0):
        self.replies = list(replies)
        self.create_error = create_error
        self.written_override = written
        self.block = block
        self.lose_cancels = lose_cancels   # cancels that arrive before the read is pending and do nothing
        self.calls = []
        self.sent = []
        self.unblock = threading.Event()

    def create_file(self, path):
        self.calls.append(("create", path))
        if self.create_error is not None:
            raise self.create_error
        return 7

    def write_file(self, handle, data):
        self.calls.append(("write", handle, len(data)))
        self.sent.append(bytes(data))
        return len(data) if self.written_override is None else self.written_override

    def read_file(self, handle, size):
        self.calls.append(("read", handle, size))
        if self.block:
            self.unblock.wait(5)
            raise df.Win32Error(df.ERROR_OPERATION_ABORTED, "aborted")
        item = self.replies.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    def cancel_io(self, thread_id):
        self.calls.append(("cancel", thread_id))
        if self.lose_cancels > 0:
            self.lose_cancels -= 1
            return
        self.unblock.set()

    def close_handle(self, handle):
        self.calls.append(("close", handle))


def link(api, **kwargs):
    return df.DeviceLink(api=api, **kwargs)


class OpenTests(unittest.TestCase):
    def test_import_opens_nothing_and_default_path_is_the_vendor_driver_name(self):
        self.assertEqual(df.DEFAULT_PATH, "\\\\.\\ERUSBDevice0")

    def test_open_goes_to_the_given_path_once(self):
        api = FakeApi()
        link(api, path="\\\\.\\ERUSBDevice3")
        self.assertEqual(api.calls, [("create", "\\\\.\\ERUSBDevice3")])

    def test_a_sharing_violation_names_the_other_program(self):
        api = FakeApi(create_error=df.Win32Error(df.ERROR_SHARING_VIOLATION, "busy"))
        with self.assertRaises(df.DeviceLinkError) as caught:
            link(api)
        self.assertIn("SCORBASE", str(caught.exception))

    def test_a_missing_device_says_the_driver_or_controller_is_absent(self):
        api = FakeApi(create_error=df.Win32Error(df.ERROR_FILE_NOT_FOUND, "no file"))
        with self.assertRaises(df.DeviceLinkError) as caught:
            link(api)
        self.assertIn("driver", str(caught.exception).lower())


class PlatformTests(unittest.TestCase):
    def test_off_windows_the_default_link_is_a_not_found_error_before_any_kernel32_call(self):
        with mock.patch.object(sys, "platform", "linux"):
            with self.assertRaises(df.DeviceNotFoundError):
                df.DeviceLink()


class WriteTests(unittest.TestCase):
    def test_a_64_byte_packet_is_written_whole(self):
        api = FakeApi()
        packet = bytes(range(64))
        self.assertEqual(link(api).endpoint_out.write(packet, 1500), 64)
        self.assertEqual(api.sent, [packet])

    def test_a_short_write_is_an_error(self):
        api = FakeApi(written=63)
        with self.assertRaises(df.DeviceLinkError):
            link(api).endpoint_out.write(bytes(64), 1500)

    def test_only_64_byte_packets_are_accepted(self):
        api = FakeApi()
        with self.assertRaises(ValueError):
            link(api).endpoint_out.write(bytes(63), 1500)
        self.assertEqual(api.sent, [])


class ReadTests(unittest.TestCase):
    def test_a_read_fills_the_callers_buffer_in_place_and_returns_the_count(self):
        reply = bytes(range(64))
        for buffer in (array("B", bytes(64)), bytearray(64)):
            with self.subTest(type=type(buffer).__name__):
                self.assertEqual(link(FakeApi([reply])).endpoint_in.read(buffer, 1500), 64)
                self.assertEqual(bytes(buffer), reply)

    def test_the_endpoint_reports_the_packet_size_the_sdk_asks_for(self):
        self.assertEqual(link(FakeApi()).endpoint_in.wMaxPacketSize, 64)

    def test_zero_byte_reads_are_retried_as_the_vendor_dll_does(self):
        reply = bytes([9]) * 64
        api = FakeApi([b"", b"", reply])
        buffer = bytearray(64)
        self.assertEqual(link(api).endpoint_in.read(buffer, 1500), 64)
        self.assertEqual(bytes(buffer), reply)

    def test_ten_zero_byte_reads_in_a_row_are_an_error(self):
        with self.assertRaises(df.DeviceLinkError):
            link(FakeApi([b""] * 10)).endpoint_in.read(bytearray(64), 1500)

    def test_a_partial_packet_is_an_error(self):
        with self.assertRaises(df.DeviceLinkError):
            link(FakeApi([bytes(10)])).endpoint_in.read(bytearray(64), 1500)

    def test_a_win32_error_on_read_becomes_a_device_error(self):
        api = FakeApi([df.Win32Error(31, "device not functioning")])
        with self.assertRaises(df.DeviceLinkError):
            link(api).endpoint_in.read(bytearray(64), 1500)


class TimeoutTests(unittest.TestCase):
    def test_a_read_that_never_answers_is_cancelled_and_raises_timeout(self):
        api = FakeApi(block=True)
        started = time.monotonic()
        with self.assertRaises(TimeoutError):
            link(api).endpoint_in.read(bytearray(64), 80)
        self.assertLess(time.monotonic() - started, 2.0)
        cancels = [c for c in api.calls if c[0] == "cancel"]
        self.assertTrue(cancels)
        self.assertEqual(set(cancels), {("cancel", threading.get_native_id())})

    def test_a_cancel_that_arrives_too_early_is_repeated_until_the_read_ends(self):
        api = FakeApi(block=True, lose_cancels=2)
        started = time.monotonic()
        with self.assertRaises(TimeoutError):
            link(api).endpoint_in.read(bytearray(64), 30)
        self.assertLess(time.monotonic() - started, 2.0)
        self.assertEqual(len([c for c in api.calls if c[0] == "cancel"]), 3)

    def test_an_empty_read_that_took_the_whole_timeout_is_the_drivers_timeout_not_a_retry(self):
        # ERUSB.sys waits 5 s for the controller itself, then completes the read with STATUS_TIMEOUT and no
        # bytes; the cancel cannot reach it (docs/protocol/LEDGER.md PL30). Ten such retries would be 50 s.
        class SlowEmpty(FakeApi):
            def read_file(self, handle, size):
                self.calls.append(("read", handle, size))
                time.sleep(0.12)
                return b""
        api = SlowEmpty()
        with self.assertRaises(TimeoutError):
            link(api).endpoint_in.read(bytearray(64), 100)
        self.assertEqual(len([c for c in api.calls if c[0] == "read"]), 1)

    def test_a_read_that_answers_in_time_is_never_cancelled(self):
        api = FakeApi([bytes(64)])
        link(api).endpoint_in.read(bytearray(64), 1500)
        time.sleep(0.05)
        self.assertFalse([c for c in api.calls if c[0] == "cancel"])

    def test_many_timed_calls_share_one_watchdog_thread(self):
        # #304: a new thread per USB call (about 66 a second in Home) put Thread.start() on the sender's path.
        api = FakeApi([bytes(64)] * 50)
        device = link(api)
        with mock.patch.object(df.threading, "Thread", wraps=threading.Thread) as made:
            for _ in range(50):
                device.endpoint_out.write(bytes(64), 1500)
                device.endpoint_in.read(bytearray(64), 1500)
        self.assertLessEqual(made.call_count, 1)
        device.close()

    def test_a_blocked_read_still_times_out_while_another_thread_writes(self):
        # PL32: a stop can be written from another thread while a read blocks. Each call keeps its own deadline.
        api = FakeApi(block=True)
        device = link(api)
        outcome = {}

        def blocked_read():
            outcome["reader"] = threading.get_native_id()
            try:
                device.endpoint_in.read(bytearray(64), 80)
            except TimeoutError:
                outcome["timed_out"] = True

        reader = threading.Thread(target=blocked_read)
        reader.start()
        time.sleep(0.02)
        device.endpoint_out.write(bytes(64), 1500)
        reader.join(2.0)
        self.assertTrue(outcome.get("timed_out"))
        self.assertEqual({c for c in api.calls if c[0] == "cancel"}, {("cancel", outcome["reader"])})
        device.close()

    def test_a_call_that_ended_is_never_cancelled_later(self):
        api = FakeApi([bytes(64)] * 3)
        device = link(api)
        for _ in range(3):
            device.endpoint_in.read(bytearray(64), 30)
        time.sleep(0.1)
        self.assertFalse([c for c in api.calls if c[0] == "cancel"])
        device.close()

    def test_close_stops_the_watchdog(self):
        api = FakeApi([bytes(64)])
        device = link(api)
        before = threading.active_count()
        device.endpoint_in.read(bytearray(64), 1500)
        device.close()
        deadline = time.monotonic() + 2.0
        while threading.active_count() > before and time.monotonic() < deadline:
            time.sleep(0.01)
        self.assertLessEqual(threading.active_count(), before)


class CloseTests(unittest.TestCase):
    def test_close_is_idempotent_and_use_afterwards_fails(self):
        api = FakeApi()
        device = link(api)
        device.close()
        device.close()
        self.assertEqual([c for c in api.calls if c[0] == "close"], [("close", 7)])
        with self.assertRaises(df.DeviceLinkError):
            device.endpoint_out.write(bytes(64), 1500)
        with self.assertRaises(df.DeviceLinkError):
            device.endpoint_in.read(bytearray(64), 1500)


if __name__ == "__main__":
    unittest.main()
