import queue
import threading
import time
import unittest
import importlib.util
from types import SimpleNamespace
from unittest.mock import patch

from scorbot import Scorbot
from scorbot.robot import ScorbotError
from scorbot.packet import PacketSnapshot
from scorbot.state import decode_state


def crashing_sync(delay=0.0):
    """A stand-in for libsync whose loop dies the way a USB read error kills it."""
    def syncro(*_args):
        time.sleep(delay)
        raise RuntimeError("USB read failed: pipe error")
    return SimpleNamespace(syncro=syncro)


class StateTests(unittest.TestCase):
    def test_decodes_six_little_endian_encoder_values(self):
        packet = bytearray(64)
        packet[5] = 0b10101
        for index, offset in enumerate((19, 24, 29, 34, 39, 44), start=1):
            packet[offset:offset + 2] = (index * 1000).to_bytes(2, "little")
            packet[offset + 2] = 128
        state = decode_state(bytes(packet), connected=True, enabled=False,
                             homed=False, fault=None)
        # raw low word 1000 under 128 is count 1001; encoder_counts is the count's low word (CT13)
        self.assertEqual(state.encoder_counts["base"], 1001)
        self.assertEqual(state.encoder_counts["gripper"], 6001)
        self.assertEqual(state.home_switch_bits, 0b10101)

    def test_decodes_negative_ones_complement_count_and_rejects_bad_sign(self):
        packet = bytearray(64)
        for offset in (19, 24, 29, 34, 39, 44):
            packet[offset + 2] = 128
        packet[19:21] = (65534).to_bytes(2, "little")
        packet[21] = 127
        state = decode_state(bytes(packet), connected=True, enabled=False,
                             homed=False, fault=None)
        self.assertEqual(state.encoder_counts["base"], 65535)     # count -1's low word (CT13)
        self.assertEqual(state.encoder_sign_bytes["base"], 127)
        self.assertEqual(state.signed_encoder_counts["base"], -1)
        self.assertEqual(state.signed_encoder_counts["shoulder"], 1)    # low 0, sign 128
        packet[21] = 0          # the top byte of the 24-bit raw value: a count past -65535
        state = decode_state(bytes(packet), connected=True, enabled=False, homed=False, fault=None)
        self.assertEqual(state.signed_encoder_counts["base"], 65534 - 0x7FFFFF)

    def test_rejects_short_packet(self):
        with self.assertRaises(ValueError):
            decode_state(bytes(48), connected=True, enabled=False,
                         homed=False, fault=None)


class CommandTests(unittest.TestCase):
    def setUp(self):
        self.robot = Scorbot(command_timeout=0.5)
        self.robot._device = object()
        self.robot._buffer = bytearray(64)

    def test_command_and_reply_are_separate(self):
        def worker():
            self.assertEqual(self.robot._commands.get(timeout=0.5), [16, 1, 1])
            self.robot._results.put(0)

        thread = threading.Thread(target=worker)
        thread.start()
        self.robot._command([16, 1, 1])
        thread.join(timeout=1)
        self.assertFalse(thread.is_alive())

    def test_jog_requires_homing_and_bounded_delta(self):
        with self.assertRaises(ScorbotError):
            self.robot.jog_joint("base", 1)
        self.robot._enabled = self.robot._homed = True
        with self.assertRaises(ValueError):
            self.robot.jog_joint("base", 6)
        self.assertTrue(self.robot._commands.empty())

    def test_error_is_drained_and_faults_controller(self):
        self.robot._results.put(2)
        self.robot._results.put(1)
        self.robot._results.put(0)
        with self.assertRaisesRegex(ScorbotError, "error code 2"):
            self.robot._command([4, 10, 1])
        self.assertTrue(self.robot._results.empty())
        self.assertIsNotNone(self.robot._fault)

    def test_timeout_requests_homing_cancel_and_disable(self):
        self.robot.command_timeout = 0.01
        with self.assertRaisesRegex(ScorbotError, "timed out"):
            self.robot._command([18, 1, 1])
        self.assertTrue(self.robot._cancel_event.is_set())
        self.assertEqual(self.robot._commands.get_nowait(), [18, 1, 1])
        self.assertEqual(self.robot._commands.get_nowait(), [16, 1, 1])

    def test_sync_worker_crash_faults_session_and_blocks_state(self):
        self.robot._input = object()
        with patch("sys.stderr") as stderr:
            thread = threading.Thread(target=self.robot._run_sync_worker,
                                      args=(crashing_sync(), None))
            thread.start()
            thread.join(timeout=1)
        self.robot._sync_thread = thread
        self.assertIn("sync worker stopped", self.robot._fault)
        self.assertTrue(self.robot._cancel_event.is_set())
        self.assertIsNone(self.robot._enabled)
        self.assertFalse(self.robot._homed)
        self.assertTrue(any("physical stop" in str(call) for call in stderr.write.call_args_list))
        with self.assertRaisesRegex(ScorbotError, "sync worker is not running"):
            self.robot.get_state()
        with self.assertRaisesRegex(ScorbotError, "faulted"):
            self.robot._command([17, 1, 1])
        self.assertTrue(self.robot._commands.empty())

    def test_sync_worker_crash_wakes_a_pending_command(self):
        self.robot.command_timeout = 5.0
        with patch("sys.stderr"):
            threading.Thread(target=self.robot._run_sync_worker,
                             args=(crashing_sync(delay=0.05),)).start()
            started = time.monotonic()
            with self.assertRaisesRegex(ScorbotError, "sync worker stopped"):
                self.robot._command([4, 10, 1])
        self.assertLess(time.monotonic() - started, 2.0)

    @unittest.skipUnless(importlib.util.find_spec("usb"), "PyUSB is not installed")
    def test_disconnect_after_sync_crash_with_no_byte_to_reseat_closes_and_says_motors_off_unconfirmed(self):
        class DeadThread:
            def is_alive(self):
                return False

        class SpinningWorker:
            def __init__(self):
                self.waited = 0.0

            def is_alive(self):
                return True

            def join(self, timeout):
                self.waited += timeout or 0

        self.robot._fault = "USB sync worker stopped: test"
        self.robot._sync_thread = DeadThread()
        self.robot._command_thread = worker = SpinningWorker()
        self.robot._command_waiting.set()     # the worker waits for the sequence byte the dead sync worker took
        with patch("usb.util.dispose_resources") as dispose, patch("sys.stderr") as stderr:
            self.robot.disconnect()
            dispose.assert_called_once()
        self.assertLess(worker.waited, 1.0)   # no packet ID was ever sent, so there is nothing to re-seat
        self.assertTrue(any("motors-off NOT confirmed" in str(call) for call in stderr.write.call_args_list))
        self.assertIsNone(self.robot._device)

    def test_sync_worker_normal_exit_is_not_a_fault(self):
        self.robot._run_sync_worker(SimpleNamespace(syncro=lambda *_args: None))
        self.assertIsNone(self.robot._fault)
        self.assertFalse(self.robot._cancel_event.is_set())

    def test_command_worker_crash_is_loud_and_names_the_worker(self):
        def crash(*_args):
            raise RuntimeError("USB write failed")

        with patch("sys.stderr") as stderr:
            self.robot._run_command_worker(None, SimpleNamespace(execute=crash))
            with self.assertRaisesRegex(ScorbotError, "USB command worker stopped"):
                self.robot._command([4, 10, 1])
        self.assertTrue(self.robot._cancel_event.is_set())
        self.assertTrue(any("physical stop" in str(call) for call in stderr.write.call_args_list))

    def test_home_refuses_switch_byte_the_legacy_decoder_misreads(self):
        packet = bytearray(64)
        for offset in (19, 24, 29, 34, 39, 44):
            packet[offset + 2] = 128
        packet[5] = 34  # bit 32 plus shoulder: get_switch would miss the shoulder.

        class Input:
            def snapshot(self, **_kwargs):
                return PacketSnapshot(bytes(packet), 1, time.monotonic_ns())

        self.robot._input = Input()
        self.robot._enabled = True
        with self.assertRaisesRegex(ScorbotError, "unexpected bits 0x20"):
            self.robot.home(start_position_confirmed=True)
        self.assertTrue(self.robot._commands.empty())
        self.assertIsNone(self.robot._fault)

    @unittest.skipUnless(importlib.util.find_spec("usb"), "PyUSB is not installed")
    def test_faulted_disconnect_keeps_usb_handle_if_worker_is_active(self):
        class StuckWorker:
            alive = True

            def is_alive(self):
                return self.alive

            def join(self, timeout):
                pass

        self.robot._fault = "test fault"
        self.robot._command_thread = worker = StuckWorker()
        with patch("usb.util.dispose_resources") as dispose, patch.object(self.robot, "_EXIT_JOIN_S", 0.05),                 patch("sys.stderr"):
            with self.assertRaisesRegex(ScorbotError, "still active"):
                self.robot.disconnect()
            time.sleep(0.2)                      # the late closer must keep waiting for the stuck worker
            dispose.assert_not_called()
            worker.alive = False                 # once it ends, the handle is released
            deadline = time.monotonic() + 3
            while not dispose.called and time.monotonic() < deadline:
                time.sleep(0.01)
            dispose.assert_called_once()


@unittest.skipUnless(importlib.util.find_spec("usb"), "PyUSB is not installed")
class LegacyPacketTests(unittest.TestCase):
    def test_large_encoder_change_resets_running_mean(self):
        legacy = Scorbot()._legacy("libdef")
        packet = bytearray(64)
        packet[19:21] = (2000).to_bytes(2, "little")
        updated = legacy.get_media(packet, [0] * 6)
        self.assertEqual(updated[0], 2000)

    def test_encoder_mean_remains_integer_for_usb_packet(self):
        legacy = Scorbot()._legacy("libdef")
        packet = bytearray(64)
        for offset in (19, 24, 29, 34, 39, 44):
            packet[offset:offset + 2] = (100).to_bytes(2, "little")
            packet[offset + 2] = 128
        mean = legacy.get_media(packet, [100] * 6)
        self.assertTrue(all(type(value) is int for value in mean))
        # low word 100 under sign byte 128 is controller count 101 (docs/requirements/count-frame.md)
        self.assertEqual(legacy.get_encoder(packet, mean), "65000000" * 6)

    def test_motion_increments_remain_integer_for_usb_packet(self):
        legacy = Scorbot()._legacy("libdef")
        for count in (1, 6, 12, 50, 90, 99):
            increment = legacy.incremento(count, 20, 100)
            self.assertIs(type(increment), int)
            self.assertEqual(len(legacy.detrans(increment)), 4)

    def test_homing_search_stops_on_cancel_or_deadline(self):
        homing = Scorbot()._legacy("setHome")
        result = queue.Queue()
        cancel = threading.Event()
        self.assertFalse(homing.search_must_stop(time.monotonic() + 5, cancel, result))
        cancel.set()
        self.assertTrue(homing.search_must_stop(time.monotonic() + 5, cancel, result))
        self.assertEqual(result.get_nowait(), 2)
        cancel.clear()
        self.assertTrue(homing.search_must_stop(time.monotonic() - 1, cancel, result))
        self.assertEqual(result.get_nowait(), 2)

    def test_handshake_acknowledgment_wait_has_deadline(self):
        sync = Scorbot()._legacy("libsync")
        with patch.object(sync, "HANDSHAKE_WAIT_TIMEOUT_S", 0):
            with self.assertRaisesRegex(TimeoutError, "handshake"):
                sync.send_wait(1, None, None, bytearray(64))


if __name__ == "__main__":
    unittest.main()
