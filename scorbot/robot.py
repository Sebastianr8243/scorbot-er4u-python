"""Small, synchronous Python adapter around the original USB controller code."""

import array
from dataclasses import asdict
from functools import partial
import importlib
import json
import math
import time
from datetime import datetime, timezone
from pathlib import Path
import queue
import sys
import threading
import traceback
import warnings

from . import joint_move, limits, nominal, vendor_model
from .calibration import load_calibration, signed_count_delta
from .errors import MotionStopped, ScorbotError, _WorkerCrashed
from .gripper import GripperMixin, GripperMove  # noqa: F401  (GripperMove stays importable from here)
from .io import IoMixin
from .manual_jog import ManualJogMixin, VelocityJog  # noqa: F401  (VelocityJog importable from here)
from .homing import HomingMixin
from .torque import TorqueMixin
from .stream_control import StreamMixin
from .streaming import Stream
from .nominal import vendor_limit_report
from .packet import PacketTrace, TrackedInputEndpoint, TrackedOutputEndpoint
from .preflight import PID, VID
from .state import ERROR_OFFSETS, JOINTS, RobotState, decode_state, impact_motors, signed_error_word


def _loggable(payload):
    """A queued command for the JSON log: numbers and text as they are, anything else (the stream's and
    the vendor home's ``source``) by its type name, so a callable never reaches ``json.dumps``."""
    return [item if isinstance(item, (int, float, str, bool)) or item is None else type(item).__name__
            for item in payload]


def _home_relative_targets(encoder_counts, home_counts, deltas) -> dict[str, int | None]:
    """Jog targets as wrap-aware counts from this session's home, for the diagnostic.

    None where the offset is unknown (no home, or ambiguous near half the
    counter range). Never raises: the diagnostic must not affect motion.
    """
    targets = {}
    for motor, delta in deltas.items():
        try:
            targets[motor] = signed_count_delta(encoder_counts[motor], home_counts[motor]) + delta
        except (KeyError, TypeError, ValueError):
            targets[motor] = None
    return targets


class _CommandWithResults(list):
    """Keep a disable's reply separate from late replies to fault cleanup."""

    def __init__(self, payload):
        super().__init__(payload)
        self.results = queue.Queue()


class _HandshakeOutputEndpoint:
    """Keep the last attempted packet: even a failed write may have reached USB."""

    def __init__(self, endpoint):
        self._endpoint = endpoint
        self.last_packet = None
        self.motors_may_be_on = False

    def __getattr__(self, name):
        return getattr(self._endpoint, name)

    def write(self, data, timeout=None):
        self.last_packet = bytes(data)
        if data[4:7] == b"\x42\xff\x01":
            self.motors_may_be_on = True
        return self._endpoint.write(data, timeout)


def slow_sleep_warning(platform: str = sys.platform, version=sys.version_info) -> str | None:
    """Why the legacy pacing runs slow here, or None. On Windows before Python 3.11 every
    ``time.sleep`` rounds up to the 15.6 ms system tick: the legacy layer's 5 ms read sleep
    then takes about 16 ms, and a 24 ms stream period overshoots. Slower, never faster."""
    if platform == "win32" and tuple(version[:2]) < (3, 11):
        return (f"Python {version[0]}.{version[1]} on Windows: time.sleep rounds up to about 15.6 ms, "
                "so the legacy read pacing and the stream period run slow. Use Python 3.11 or newer "
                "(the bench kit ships 3.13).")
    return None


class Scorbot(HomingMixin, GripperMixin, IoMixin, TorqueMixin, StreamMixin, ManualJogMixin):
    """ER-4U legacy USB adapter.

    Legacy jogs are relative. Calibrated absolute steps require measured data;
    neither the queued disable command nor ``request_stop`` is an emergency stop.
    """

    _STOPPED_CODE = 14  # openScorbot/libcomm.py:STOPPED
    # "Has it stopped" follows the USNA ScorBot Toolbox for MATLAB
    # (ScorWaitForMove): successive readings 0.05 s apart that no longer change,
    # giving up after 8 s. We ask for three such pairs in a row, so one pause
    # in a slow move is not taken for rest. The count band is our lab idle
    # band (limits.STABLE_COUNTS). None of it is measured on our arm.
    STOP_SETTLE_INTERVAL_S = 0.05
    STOP_SETTLE_TIMEOUT_S = 8.0
    STOP_SETTLE_COUNTS = limits.STABLE_COUNTS
    STOP_SETTLE_QUIET_PAIRS = 3
    # Gripper (ours, not measured): how far short of the planned travel still
    # counts as the whole move, and how far an arm motor may read differently
    # after a gripper move before the session faults.
    GRIPPER_FULL_TRAVEL_TOLERANCE_COUNTS = 100
    GRIPPER_ARM_TOLERANCE_COUNTS = limits.DRIFT_COUNTS

    _JOG_CODES = {
        "base": (5, 4),
        "shoulder": (6, 7),
        "elbow": (8, 9),
        "wrist_pitch": (10, 11),
        "wrist_roll": (12, 13),
    }

    def __init__(self, *, log_path: str | Path | None = None,
                 command_timeout: float = 30.0, max_jog_degrees: float = limits.MAX_JOG_DEG,
                 response_timeout: float = 2.0, robot_id: str | None = None,
                 calibration_path: str | Path | None = None, transport: str = "pyusb"):
        if transport not in ("pyusb", "device_file", "auto"):
            raise ValueError("transport must be 'pyusb', 'device_file' or 'auto'")
        if (not math.isfinite(command_timeout) or command_timeout <= 0
                or not math.isfinite(max_jog_degrees) or not 0 < max_jog_degrees <= limits.MAX_JOG_DEG
                or not math.isfinite(response_timeout) or response_timeout <= 0):
            raise ValueError("Timeouts must be positive; maximum jog must be 0-5 degrees")
        if calibration_path is not None and not robot_id:
            raise ValueError("robot_id is required when loading calibration")
        self.transport = transport
        self.transport_used = None
        self._link = None
        self.log_path = Path(log_path) if log_path else None
        self.command_timeout = command_timeout
        self.max_jog_degrees = max_jog_degrees
        self.response_timeout = response_timeout
        self.robot_id = robot_id
        self._calibration = (load_calibration(calibration_path, robot_id=robot_id)
                             if calibration_path is not None else None)
        self._input = None
        self._output = None   # the traced OUT endpoint; its last_sent_id re-seats a sequence byte a dead sync worker took
        self._trace = None
        self._last_state_index = 0
        self._home_counts = None
        self._prehome_travel = dict.fromkeys(joint_move.JOINTS, 0.0)
        self._prehome_run = None
        self._motion_lock = threading.RLock()
        self._move_thread = None    # the thread whose joint move is on the wire (see _refuse_if_moving)
        self._state_lock = threading.Lock()
        self._device = None
        self._buffer = None
        self._sync_thread = None
        self._command_thread = None
        self._commands = queue.Queue()
        self._results = queue.Queue()
        self._sync = queue.Queue()
        self._command_waiting = threading.Event()   # the legacy workers hand the sequence byte over with it
        self._reads = queue.Queue()
        self._lock = threading.Lock()
        self._cancel_event = threading.Event()
        self._stop_event = threading.Event()
        self._stop_cause = None       # why the pending stop was asked for, for a stream that is not up yet
        self._stop_lock = threading.Lock()       # makes "was a stop asked for" + clear one step
        self._stream = None
        self._stream_resume_from = None
        self._enabled = False
        self.controller_version = None   # the 72 reply's IN bytes 11-14, set by connect (LEDGER PL123)
        self._homed = False
        # True only after a vendor Home, which zeroes the gripper; read together with _homed, so every clear of
        # _homed (a fault, a lost link) also ends it.
        self._gripper_homed = False
        self._vendor_joint_target = None   # () after vendor Home; otherwise the last completed target, in radians
        self._vendor_joint_hold = None     # idle setpoint bytes after a vendor joint move; wins over _idle_hold
        # Idle setpoint bytes the last legacy order left (jog target, stop or enable snapshot; LEDGER.md PL98).
        # None: the idle messages follow the encoders (motors off, after a fault, homing).
        self._idle_hold = None
        self._stream_fault_hold = None   # exact accepted stream setpoints, retained through fault cleanup
        self._fault = None
        self._fault_off_queued = False
        self._fault_off_lock = threading.Lock()
        self._worker_failed = False

    def __enter__(self):
        return self.connect()

    def __exit__(self, _type, _value, _traceback):
        self.disconnect()

    def _legacy(self, name):
        # The original modules use bare imports. Keep this compatibility shim
        # here until the protocol code is converted into a proper package.
        directory = str(Path(__file__).resolve().parent.parent / "openScorbot")
        if directory not in sys.path:
            sys.path.insert(0, directory)
        return importlib.import_module(name)

    def _record(self, event: str, **fields):
        if self.log_path is None:
            return
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        row = {"event": event,
               "host_monotonic_ns": time.monotonic_ns(),
               "timestamp_utc": datetime.now(timezone.utc).isoformat(),
               "robot_id": self.robot_id, **fields}
        with self.log_path.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(row, allow_nan=False) + "\n")

    def _record_after_motion(self, event: str, **fields) -> bool:
        """``_record`` for a row written after a motion ran. A write error latches a fault
        (keeping any earlier one) and returns False instead of escaping, so it can never
        skip the post-motion checks or leave the session unlatched. Never raises."""
        try:
            self._record(event, **fields)
            return True
        except Exception as exc:
            self._latch_fault(f"The {event} record could not be written: {exc}", keep_first=True)
            try:
                self._record("record_fault", error=self._fault)
            except Exception:
                pass   # the log is what just failed
            return False

    @staticmethod
    def _import_usb():
        try:
            import usb.core
            import usb.util
        except ImportError as exc:
            raise ScorbotError("Install the package dependencies before connecting") from exc
        return usb

    def _open_link(self):
        """The Intelitek-driver link, or ``None`` when ``auto`` falls back to pyusb. Never touches pyusb."""
        from .transport import device_file
        try:
            link = device_file.DeviceLink()
        except device_file.DeviceNotFoundError as exc:
            if self.transport == "device_file":
                raise ScorbotError(str(exc)) from exc
            self._record("transport_fallback", used="pyusb", reason=str(exc))
            return None
        self._device = self._link = link
        self.transport_used = "device_file"
        self._record("transport", used="device_file")
        return link

    def connect(self):
        if self._device is not None:
            raise ScorbotError("Already connected")
        if self._fault is not None:
            raise ScorbotError("Create a new Scorbot instance after a fault")
        self._stream_resume_from = None
        self._clear_idle_holds()
        # Disconnect can leave an EXIT marker and the previous encoder mean on these queues.
        self._sync = queue.Queue()
        self._reads = queue.Queue()
        self._cancel_event.clear()
        self._stop_event.clear()
        self._stop_cause = None
        slow = slow_sleep_warning()
        if slow:
            warnings.warn(slow, RuntimeWarning, stacklevel=2)
            self._record("slow_sleep", message=slow)
        usb = self._import_usb() if self.transport == "pyusb" else None

        self._legacy("conf").setup()
        legacy_sync = self._legacy("libsync")
        legacy_comm = self._legacy("libcomm")
        handshake_out = None
        try:
            link = self._open_link() if self.transport != "pyusb" else None
            if link is None and usb is None:
                usb = self._import_usb()
            if link is not None:
                self._device = link
                self._link = link
                endpoint_in, endpoint_out = link.endpoint_in, link.endpoint_out
            else:
                finder = usb.core.find
                if sys.platform == "win32":
                    try:
                        import libusb_package
                    except ImportError:
                        pass
                    else:
                        finder = libusb_package.find
                device = finder(idVendor=VID, idProduct=PID)
                if device is None:
                    raise ScorbotError(f"ER-4U USB controller {VID:04X}:{PID:04X} was not found")
                self._device = device
                self.transport_used = "pyusb"
                # Kept on purpose: ERUSB.sys never resets, but a reset may also clear a stale reply that the
                # handshake would accept as fresh (review finding, unverified on hardware). Drop it only after a lab test.
                device.reset()
                try:
                    interface_number = device[0].interfaces()[0].bInterfaceNumber
                    if device.is_kernel_driver_active(interface_number):
                        device.detach_kernel_driver(interface_number)
                except (NotImplementedError, usb.core.USBError):
                    # Kernel driver management is unavailable on some Windows backends.
                    pass
                interface = device.get_active_configuration()[(0, 0)]
                # The driver pins OUT 0x02 and IN 0x83 (LAB_BUILD_FINDINGS.md, C3); do the same, never "first of each".
                endpoint_in = usb.util.find_descriptor(
                    interface, custom_match=lambda endpoint: endpoint.bEndpointAddress == 0x83)
                endpoint_out = usb.util.find_descriptor(
                    interface, custom_match=lambda endpoint: endpoint.bEndpointAddress == 0x02)
                if endpoint_in is None or endpoint_out is None:
                    raise ScorbotError("The USB controller endpoints were not found")
            # Copies packets during jogs (motion_trace); packets are unchanged.
            self._trace = PacketTrace()
            endpoint_out = self._output = TrackedOutputEndpoint(endpoint_out, self._trace)
            endpoint_in = TrackedInputEndpoint(endpoint_in, self._trace, on_pendant_abort=self._pendant_abort,
                                              on_emergency=self._emergency_input, output=endpoint_out)
            self._input = endpoint_in
            if link is not None:
                buffer = array.array("B", bytes(endpoint_in.wMaxPacketSize))
            else:
                buffer = usb.util.create_buffer(endpoint_in.wMaxPacketSize)
            handshake_out = _HandshakeOutputEndpoint(endpoint_out)
            legacy_def = self._legacy("libdef")
            legacy_def.pace_reset()
            legacy_def.set_stop_check(lambda: self._stop_event.is_set() or self._cancel_event.is_set())
            sequence, encoder_mean = legacy_sync.msg_start(handshake_out, endpoint_in, buffer)
            self._buffer = buffer
            self._sync.put(sequence)
            self._reads.put(encoder_mean)
            self._sync_thread = threading.Thread(
                target=self._run_sync_worker,
                args=(legacy_sync, self._sync, self._reads, endpoint_out, endpoint_in, buffer,
                      self._command_waiting),
                daemon=True,
                name="scorbot-sync")
            self._command_thread = threading.Thread(
                target=self._run_command_worker,
                args=(self._sync, self._commands, self._reads, endpoint_out,
                      endpoint_in, buffer, self._results, legacy_comm),
                daemon=True,
                name="scorbot-commands")
            self._sync_thread.start()
            self._command_thread.start()
            # The legacy handshake sends motor-on packets. Disable immediately
            # after it completes; enabling requires a separate explicit call.
            self._command([16, 1, 1])
            handshake_out = None
            self._enabled = False
            self.controller_version = getattr(legacy_sync, "controller_version", None)
            self._record("connect", state=asdict(self.get_state()), controller_version=self.controller_version)
            return self
        except (Exception, KeyboardInterrupt) as exc:
            if (handshake_out is not None and handshake_out.motors_may_be_on
                    and not any(worker is not None and worker.is_alive()
                                for worker in (self._sync_thread, self._command_thread))):
                try:
                    # No workers can disable yet; do not let a broken IN endpoint block motor-off.
                    libdef, libhex = self._legacy("libdef"), self._legacy("libhex")
                    last = handshake_out.last_packet
                    sequence = libdef.countByte1(last[0])
                    header = libhex.motorsoff(4).format(libdef.f_byte(sequence))
                    packet = bytes.fromhex(libdef.fill_msg(header, 24)) + last[12:]
                    endpoint_out.write(packet, libdef.TIME_OUT_W)
                except Exception:
                    pass  # The connection error below always warns that motor state is unverified.
            self._latch_fault(str(exc))
            self._record("connect_failed", error=self._fault)
            self._cancel_event.set()
            try:
                self.disconnect()
            except Exception as cleanup_error:
                self._record("connect_cleanup_failed", error=str(cleanup_error))
            if isinstance(exc, KeyboardInterrupt):
                raise
            raise ScorbotError(
                f"Connection failed: {exc}. Controller motor state is unverified; "
                "use the physical stop if needed") from exc

    def _latch_fault(self, message: str, *, keep_first: bool = False) -> None:
        """Reject motion from now on; motor and home state become unverified."""
        self._cancel_event.set()
        if not (keep_first and self._fault):
            self._fault = message
        self._enabled = None
        self._homed = False
        self._home_counts = None
        self._vendor_joint_target = None
        self._vendor_joint_hold = None
        self._idle_hold = None
        self._reset_prehome()
        self._queue_fault_off()

    def _queue_fault_off(self, *, force: bool = False) -> None:
        """Queue one best-effort disable per instance, only while the link can send it.

        ``force`` queues it even when the link looks dead (a command that timed out or was interrupted: the
        worker may still recover and run it, as before).
        """
        with self._fault_off_lock:
            if not self._fault_off_queued and (force or self._link_alive()):
                self._fault_off_queued = True
                self._commands.put([16, 1, 1])

    def _sync_dead(self) -> bool:
        return self._sync_thread is not None and not self._sync_thread.is_alive()

    def _link_alive(self) -> bool:
        """Whether a queued command can still reach USB.

        The legacy workers pass the sequence byte between them, so if either one
        has died a queued command is never executed.
        """
        return (not self._worker_failed
                and self._command_thread is not None and self._command_thread.is_alive()
                and not self._sync_dead())

    def _run_sync_worker(self, legacy_sync, *args):
        try:
            legacy_sync.syncro(*args, self._idle_setpoint, self._idle_reply)
        except Exception as exc:
            self._worker_died("sync", exc)

    def _clear_idle_holds(self) -> None:
        self._idle_hold = None
        self._vendor_joint_hold = None
        legacy = sys.modules.get("libdef")
        if legacy is not None:
            legacy.ultimo_hold = None

    def _set_idle_hold(self, hold: bytes | None) -> None:
        """The command worker's hand-off after each order: the setpoint bytes idle messages hold, or None."""
        self._idle_hold = None if self._fault else hold   # a latched session follows the encoders

    def _idle_setpoint(self) -> bytes | None:
        """What the idle message carries instead of the encoders: the vendor joint hold, else the legacy hold.

        USBC.dll's idle message keeps its setpoints, so the arm holds the last commanded target; after a stop
        or an enable they are the measured counts, taken once (LEDGER.md PL98). Unverified on the arm.
        """
        if self._fault:
            return self._stream_fault_hold
        hold = self._vendor_joint_hold
        return hold if hold is not None else self._idle_hold

    def _idle_reply(self, reply: bytes) -> None:
        """The DLL's impact check on an idle reply (LEDGER.md PL98). Runs on the sync worker; never raises.

        Motors on and an arm motor's signed error word strictly above its ImpactDetect: latch error 201 and
        queue motors off, as a stream fault does. The gripper is left out: Stack 2 switches gripper control off
        after every gripper move, and a grasp leaves a large error word. Never run on the arm.
        """
        try:
            if self._enabled is not True or self._fault:
                return
            hit = [name for name in impact_motors(reply) if name != "gripper"]
            if not hit:
                return
            words = {name: signed_error_word(int.from_bytes(reply[offset:offset + 2], "little"))
                     for name, offset in zip(JOINTS, ERROR_OFFSETS) if name in hit}
            self._latch_fault(f"Impact while holding (vendor error 201) on {', '.join(hit)}: error word {words} "
                              "above ImpactDetect", keep_first=True)
            self._cancel_event.set()
            with self._stop_lock:
                self._stream_resume_from = None
                self._stop_event.set()
            fault = self._fault
            threading.Thread(target=self._record_quietly, args=("idle_impact",), kwargs={"error": fault},
                             daemon=True, name="scorbot-impact-log").start()
        except Exception:
            pass  # the sync worker must keep sending idle messages

    def _run_command_worker(self, *args):
        *legacy_args, legacy_comm = args
        try:
            legacy_comm.execute(*legacy_args, self._cancel_event, self._stop_event, self._command_waiting,
                                self._set_idle_hold)
        except Exception as exc:
            self._worker_died("command", exc)
        finally:
            self._command_waiting.clear()   # the sync worker must not wait for a byte nobody will take

    def _worker_died(self, name: str, exc: Exception) -> None:
        # The legacy loops have no error handling. A dead worker stops idle packets,
        # possibly while the operator is at a prompt and nothing reads state, so
        # fault, wake any waiting command, and say so on the terminal.
        message = f"USB {name} worker stopped: {exc}"
        self._worker_failed = True
        self._latch_fault(message, keep_first=True)
        self._cancel_event.set()
        self._results.put(_WorkerCrashed(
            f"{message}. Motor state is unverified; use the physical stop if needed"))
        print(f"\n*** {message}. The controller is no longer receiving idle "
              "packets and motor state is unverified; use the physical stop. ***",
              file=sys.stderr, flush=True)
        try:
            self._record(f"{name}_worker_crashed", error=str(exc),
                         traceback=traceback.format_exc())
        except Exception:
            pass  # A log write failure must not replace the banner with a traceback.

    def _next_result(self, timeout: float, *, results=None):
        if results is None:
            result = self._results.get(timeout=timeout)
        else:
            deadline = time.monotonic() + timeout
            while True:
                try:
                    result = results.get(timeout=min(0.1, max(0, deadline - time.monotonic())))
                    break
                except queue.Empty:
                    if not self._link_alive():
                        raise _WorkerCrashed(
                            "USB worker stopped; motor state is unverified; use the physical stop") from None
                    if time.monotonic() >= deadline:
                        raise
        if isinstance(result, _WorkerCrashed):
            self._worker_failed = True
            raise result
        if isinstance(result, Exception):
            self._worker_failed = True
            raise _WorkerCrashed(
                f"USB command worker crashed: {result}. Motor state is unverified; "
                "use the physical stop if needed") from result
        return result

    def _command(self, payload: list[int | float], *, timeout: float | None = None,
                 allow_faulted: bool = False) -> None:
        if self._device is None:
            raise ScorbotError("Not connected")
        if self._fault and not allow_faulted:
            raise ScorbotError(f"Controller is faulted: {self._fault}")
        if self._stream is not None:
            raise ScorbotError("A stream is active; close or stop it first")
        if (allow_faulted or self._command_thread is not None) and not self._link_alive():
            self._worker_failed = True
            self._latch_fault("USB worker is not running; motor state is unverified; use the physical stop")
            raise _WorkerCrashed(self._fault)
        if payload[0] in (16, 18, 22, 528):  # motors-off, either Home, disconnect (including the simulator)
            self._stream_resume_from = None
        if payload[0] in (*range(4, 19), 22, 23, 528):
            self._vendor_joint_target = None
            self._vendor_joint_hold = None
        wait_timeout = self.command_timeout if timeout is None else timeout
        with self._lock:
            next_result = self._next_result
            if allow_faulted:
                try:
                    while True:
                        self._next_result(0)
                except queue.Empty:
                    pass
                payload = _CommandWithResults(payload)
                next_result = partial(self._next_result, results=payload.results)
            self._record("command_start", payload=_loggable(payload))
            self._commands.put(payload)
            try:
                result = next_result(wait_timeout)
                if result != 0:
                    while next_result(wait_timeout) != 0:
                        pass
                    if result == self._STOPPED_CODE:
                        self._record("command_stopped", payload=_loggable(payload))
                        raise MotionStopped("The jog ended early on a stop request")
                    raise ScorbotError(f"Legacy controller returned error code {result}")
                if self._fault and not allow_faulted:
                    raise ScorbotError(f"Controller is faulted: {self._fault}")
            except MotionStopped:
                raise  # not a fault; jog_joint checks that the arm settled
            except queue.Empty as exc:
                self._latch_fault("Command timed out; physical stop may be required")
                self._queue_fault_off(force=True)
                self._cancel_event.set()
                self._record("command_timeout", payload=_loggable(payload))
                raise ScorbotError(self._fault) from exc
            except ScorbotError as exc:
                already_faulted = self._fault is not None
                self._latch_fault(str(exc), keep_first=True)
                # A crashed worker may still look alive while it exits, but it will
                # never answer a disable; waiting for one only delays the fault.
                if (not already_faulted and payload[0] != 16 and not isinstance(exc, _WorkerCrashed)
                        and self._link_alive()):
                    try:
                        disable_result = self._results.get(timeout=min(2.0, self.command_timeout))
                    except queue.Empty:
                        disable_result = "timeout"
                    self._record("disable_after_error", result=disable_result)
                elif isinstance(exc, _WorkerCrashed):
                    self._record("disable_skipped_worker_crashed")
                self._record("command_error", payload=_loggable(payload), error=self._fault)
                raise
            except (KeyboardInterrupt, SystemExit):
                self._latch_fault("Python interrupted during a controller command")
                self._queue_fault_off(force=True)
                self._cancel_event.set()
                with self._stop_lock:    # jogs and the clamp end on the stop event only, with their stop sequence
                    self._stream_resume_from = None
                    self._stop_cause = "KeyboardInterrupt"
                    self._stop_event.set()
                self._record("command_interrupted", payload=_loggable(payload))
                raise
            # The command ran; a failed row latches (the next command is refused) but does not
            # raise, so disconnect's exit command still joins the worker and closes the device.
            self._record_after_motion("command_complete", payload=_loggable(payload))

    def get_state(self, *, after_index: int | None = None) -> RobotState:
        """Return a copied, recent USB response; optionally wait for a newer one."""
        return self.get_state_and_packet(after_index=after_index)[0]

    def get_state_and_packet(self, *, after_index: int | None = None
                             ) -> tuple[RobotState, bytes]:
        """``get_state`` plus a copy of the reply it was decoded from.

        The packet holds bytes this SDK does not decode; it is evidence for
        offline review, never an input to a motion decision.
        """
        if self._device is None or self._input is None:
            raise ScorbotError("Not connected")
        if self._sync_dead():
            raise ScorbotError(f"USB sync worker is not running: {self._fault}")
        try:
            with self._state_lock:
                required_index = max(self._last_state_index, after_index or 0)
                sample = self._input.snapshot(
                    after_index=required_index, timeout=self.response_timeout,
                    max_age=self.response_timeout)
                self._last_state_index = sample.index
        except TimeoutError as exc:
            raise ScorbotError(str(exc)) from exc
        state = decode_state(sample.data, connected=True,
                             enabled=self._enabled, homed=self._homed,
                             fault=self._fault, packet_index=sample.index,
                             host_monotonic_ns=sample.host_monotonic_ns,
                             teach_mode=getattr(sample, "teach_mode", False))
        return state, bytes(sample.data)

    def _motion_state(self, *, after_index=None):
        try:
            state = self.get_state(after_index=after_index)
            if state.emergency:
                raise ScorbotError("Controller emergency input active")
        except (ScorbotError, ValueError) as exc:
            self._latch_fault(f"Controller feedback is unavailable: {exc}")
            self._record("feedback_fault", error=self._fault)
            raise ScorbotError(self._fault) from exc
        # A worker can fault the session between commands; no motion step may
        # proceed (or mark the arm homed) on a state read after that.
        if self._fault:
            raise ScorbotError(f"Controller is faulted: {self._fault}")
        return state

    def _refuse_if_moving(self) -> None:
        # The DLL refuses a move while one is running (error 911, LEDGER PL97) instead of queueing it.
        # Checked before the lock, so a second thread is refused at once, not after the first move.
        thread = self._move_thread
        if thread is not None and thread != threading.get_ident():
            raise ScorbotError("A joint move is in progress; wait for it or stop it (USBC.dll error 911)")

    def _refuse_if_streaming(self) -> None:
        # Before any log row or trace change, so a refused call leaves no mark.
        if self._stream is not None:
            raise ScorbotError("A stream is active; close or stop it first")

    def enable(self):
        with self._motion_lock:
            self._refuse_if_streaming()
            self._motion_state()
            self._command([17, 1, 1])
            self._enabled = True

    def request_stop(self) -> None:
        """Ask the jog in progress to end early. This is NOT an emergency stop.

        Safe to call from another thread while ``jog_joint`` is running; it takes
        only a short internal lock (never held across I/O). The legacy loop checks it after each step, then sends the
        vendor's arm-stop sequence (clear the controller's buffer, then the
        end-of-move commands, all carrying the measured position instead of
        the jog target) and ``jog_joint`` raises ``MotionStopped``. It needs a
        live USB link and a responsive worker, acts at the next packet, and the
        arm coasts. A request that arrives while the move is already being
        closed is logged as ``stop_too_late`` and the jog completes. A request
        made while nothing is moving refuses the next jog once. The sequence is
        from disassembly and unverified on the arm; the physical stop is
        authoritative.
        """
        with self._stop_lock:
            self._stream_resume_from = None
            stream = self._stream
            if stream is not None:
                if isinstance(stream, Stream):
                    stream.request_stop("Scorbot.request_stop")
                else:
                    stream.request_stop()
            self._stop_cause = "Scorbot.request_stop"
            self._stop_event.set()
        self._record("stop_requested")

    def _pendant_abort(self) -> None:
        """The teach pendant's Abort key was pressed: the same stop as ``request_stop`` (LEDGER.md PL64, PL67).

        The vendor DLL calls ``Stop('&')`` on it. Runs inside a USB read on a worker thread, and that worker
        must return to send the stop messages, so nothing here touches the disk: the log row is written on a
        thread of its own. While the key stays held, ``_consume_stop`` refuses every motion start (ours; the
        DLL stops once). Not an emergency stop.
        """
        with self._stop_lock:
            self._stream_resume_from = None
            stream = self._stream
            if stream is not None:
                if isinstance(stream, Stream):
                    stream.request_stop("pendant Abort key")
                else:
                    stream.request_stop()
            self._stop_cause = "pendant Abort key"
            self._stop_event.set()
        threading.Thread(target=self._record_quietly, args=("pendant_abort",), daemon=True,
                         name="scorbot-pendant-log").start()

    def _emergency_input(self) -> None:
        """Latch even a one-reply emergency pulse and use the existing worker stop and disable paths."""
        self._cancel_event.set()
        with self._stop_lock:
            self._stream_resume_from = None
            self._stop_event.set()
        self._latch_fault("Controller emergency input active", keep_first=True)

    def _record_quietly(self, event: str, **fields) -> None:
        try:
            self._record(event, **fields)
        except Exception:
            pass  # a log failure must not hide the stop, which already happened

    def _wait_for_rest(self, before: RobotState) -> tuple[RobotState, bool]:
        """Return the last reading and whether the shared quiet-pair rule found rest."""
        deadline = time.monotonic() + self.STOP_SETTLE_TIMEOUT_S
        current = self._motion_state(after_index=before.packet_index)
        quiet = 0
        while True:
            previous = current
            time.sleep(self.STOP_SETTLE_INTERVAL_S)
            current = self._motion_state(after_index=previous.packet_index)
            try:
                moved = max(abs(signed_count_delta(current.encoder_counts[name],
                                                   previous.encoder_counts[name]))
                            for name in JOINTS)
            except ValueError:
                moved = None  # ambiguous near half the counter range: not settled
            quiet = quiet + 1 if moved is not None and moved <= self.STOP_SETTLE_COUNTS else 0
            if quiet >= self.STOP_SETTLE_QUIET_PAIRS:
                return current, True
            if time.monotonic() >= deadline:
                return current, False

    def _settled_after_stop(self, before: RobotState, *,
                            fault: str = "The arm was still moving after a stop request"
                            ) -> RobotState:
        """Wait until successive readings stop changing, or latch a fault."""
        current, settled = self._wait_for_rest(before)
        if settled:
            return current
        self._latch_fault(f"{fault}; use the physical stop if needed")
        self._record("stop_settle_failed", error=self._fault, state=asdict(current))
        raise ScorbotError(self._fault)

    def disable(self):
        """Queue a motor-disable command while the worker is responsive."""
        with self._motion_lock:
            self._refuse_if_streaming()
            self._command([16, 1, 1], allow_faulted=True)
            self._enabled = False
            self._homed = False
            self._home_counts = None
            self._reset_prehome(keep_travel=True)

    def _reset_prehome(self, *, keep_travel: bool = False) -> None:
        """Forget the pre-home phase's cumulative target and, unless ``keep_travel``, its
        travel. The travel bounds the whole session: disabling the motors drops the target
        (the arm may sag or be moved) but must not reopen the cap."""
        self._stream_resume_from = None
        if not keep_travel:
            self._prehome_travel = dict.fromkeys(joint_move.JOINTS, 0.0)
        self._prehome_run = None

    def _consume_stop(self) -> bool:
        """Whether a stop was asked for, clearing it: one step, so a stop that lands in
        between is kept for the next check instead of being wiped with this one."""
        with self._stop_lock:
            asked = self._stop_event.is_set()
            self._stop_event.clear()
            self._stop_cause = None
            asked = asked or bool(getattr(self._input, "pendant_abort_held", False))
            if asked:
                self._stream_resume_from = None
        return asked

    def _counts_per_degree(self, joint: str) -> int:
        """Signed motor counts of a +1 degree legacy jog of ``joint`` (what ``preview_jog(joint, 1.0)``
        reports), without the jog ceiling, so a robot built with ``max_jog_degrees`` below 1 can stream."""
        if joint not in self._JOG_CODES:
            raise ValueError(f"Unknown joint: {joint}")
        plan = self._legacy("motion_profile").plan_jog(self._JOG_CODES[joint][0], 1.0, 10)
        return plan["motor_count_deltas"][joint]

    def preview_jog(self, joint: str, delta_degrees: float, *, speed: int = 10,
                    starting_signed_counts: dict[str, int] | None = None) -> dict:
        """Plan motor setpoints offline; this never opens USB or queues a command."""
        if joint not in self._JOG_CODES:
            raise ValueError(f"Unknown joint: {joint}")
        if (isinstance(delta_degrees, bool)
                or not isinstance(delta_degrees, (int, float))
                or not math.isfinite(delta_degrees)
                or not 0 < abs(delta_degrees) <= self.max_jog_degrees):
            raise ValueError("Jog must be finite, nonzero and within the jog ceiling")
        order = self._JOG_CODES[joint][0 if delta_degrees > 0 else 1]
        plan = self._legacy("motion_profile").plan_jog(order, abs(delta_degrees), speed)
        plan["increments"] = list(plan["increments"])
        plan["execution_status"] = (
            "wrist jog disabled for callers; sent only as the pitch follower of a coupled "
            "joint move, never verified on the arm"
            if joint.startswith("wrist_") else "supervised jog only after homing")
        if starting_signed_counts is not None:
            if not isinstance(starting_signed_counts, dict):
                raise ValueError("Starting signed counts must be a mapping")
            targets = {}
            for motor, delta in plan["motor_count_deltas"].items():
                value = starting_signed_counts.get(motor)
                # The legacy jog keeps a moving joint as its low word and the sign word of 128 or 127
                # (libdef.get_signo raises on any other byte), so it starts only from -65535..65536; the
                # target may run past it (docs/requirements/count-frame.md).
                if type(value) is not int or not -65535 <= value <= 65536:
                    raise ValueError(f"Missing or invalid signed count for {motor}")
                targets[motor] = value + delta
            plan["starting_signed_counts"] = {
                motor: starting_signed_counts[motor]
                for motor in targets
            }
            plan["target_signed_counts"] = targets
        return plan

    def jog_joint(self, joint: str, delta_degrees: float, *, speed: int = 10):
        """Move one joint by a bounded legacy relative jog; read back raw state."""
        self._stream_resume_from = None
        return self._jog_joint(joint, delta_degrees, speed)

    def _jog_joint(self, joint: str, delta_degrees: float, speed: int, *, homing: bool = False,
                   wrist_ok: bool = False):
        """``jog_joint``. ``homing`` is for ``home_inch`` only: it lets a jog run before any
        home exists, so no check that needs a home (calibrated soft limits, the
        vendor limits) applies. ``wrist_ok`` is for the coupled joint moves only (pre-home,
        homing, park): it lets the wrist pitch jog through, never the roll. Every other check,
        and the stop, are unchanged."""
        self._refuse_if_moving()
        with self._motion_lock:
            self._refuse_if_streaming()
            if joint not in self._JOG_CODES:
                raise ValueError(f"Unknown joint: {joint}")
            if joint.startswith("wrist_") and not (wrist_ok and joint == "wrist_pitch"):
                raise ScorbotError("Wrist jogs are disabled until two-motor bench verification")
            if (isinstance(delta_degrees, bool)
                    or not isinstance(delta_degrees, (int, float))
                    or not math.isfinite(delta_degrees)
                    or not 0 < abs(delta_degrees) <= self.max_jog_degrees):
                raise ValueError(f"Jog must be finite, nonzero and at most {self.max_jog_degrees} degrees")
            if isinstance(speed, bool) or not isinstance(speed, int) or not 1 <= speed <= 20:
                raise ValueError("Legacy speed must be an integer from 1 to 20")
            if not self._enabled or not (self._homed or homing):
                raise ScorbotError("Enable and home before jogging")
            before = self._motion_state()
            if self._calibration and not homing and joint in self._calibration.joints:
                calibration = self._calibration.joints[joint]
                if self._home_counts is None:
                    raise ScorbotError("Session home count is unavailable")
                try:
                    current_angle = calibration.angle(
                        before.encoder_counts[calibration.encoder],
                        self._home_counts[calibration.encoder])
                except ValueError as exc:
                    self._latch_fault(f"Calibrated state invalid: {exc}")
                    raise ScorbotError(self._fault) from exc
                if (not calibration.soft_min_deg <= current_angle <= calibration.soft_max_deg
                        or not calibration.soft_min_deg <= current_angle + delta_degrees <= calibration.soft_max_deg):
                    raise ValueError("Jog would leave measured soft limits")
            if self._consume_stop():
                # Asked to stop while nothing was moving: refuse this jog once,
                # so a request made just before a jog starts is never lost.
                self._record("stop_before_motion", joint=joint,
                             requested_delta_deg=delta_degrees)
                raise MotionStopped("A stop was requested; the jog was not started",
                                    state=before, started=False)
            positive, negative = self._JOG_CODES[joint]
            preview = self.preview_jog(
                joint, delta_degrees, speed=speed,
                starting_signed_counts=before.signed_encoder_counts)
            if not homing:
                self._refuse_past_joint_limit(before, preview["motor_count_deltas"])
            preview["vendor_limit_report"] = vendor_limit_report(_home_relative_targets(
                before.encoder_counts, self._home_counts, preview["motor_count_deltas"]))
            self._record("motion_preview", plan=preview, state=asdict(before))
            self._record("motion_start", joint=joint, requested_delta_deg=delta_degrees,
                         speed=speed, state=asdict(before))
            trace = self._trace
            if trace is not None:
                trace.start()
            stopped = False
            trace_ok = True
            outer, self._move_thread = self._move_thread, threading.get_ident()
            try:
                self._command([positive if delta_degrees > 0 else negative,
                               speed, abs(delta_degrees)])
            except MotionStopped:
                stopped = True
            finally:
                self._move_thread = outer
                with self._stop_lock:      # a stop landing between the check and the clear is kept
                    too_late = self._stop_event.is_set() and not stopped
                    if not ((homing or wrist_ok) and too_late):
                        # In a coupled move (homing, pre-home, park), a stop that arrives as a
                        # step closes, or while a wrist jog runs (its loop takes no stop event),
                        # stays set so the next jog, or the end of the move, honours it.
                        self._stop_event.clear()
                if too_late:
                    # Asked for while the move was already being closed: nothing
                    # was cut short. Say so instead of dropping it silently.
                    self._record("stop_too_late", joint=joint)
                if trace is not None:
                    packets, dropped = trace.stop()
                    trace_ok = self._record_after_motion("motion_trace", joint=joint, packets=packets,
                                                         dropped_packets=dropped)
            if not trace_ok:
                raise ScorbotError(self._fault)
            if stopped:
                after = self._settled_after_stop(before)
                self._record("motion_stopped", joint=joint,
                             requested_delta_deg=delta_degrees, speed=speed,
                             state=asdict(after))
                raise MotionStopped("The jog ended early on a stop request", state=after)
            after = self._motion_state(after_index=before.packet_index)
            self._record("motion_complete", joint=joint,
                         requested_delta_deg=delta_degrees, speed=speed,
                         state=asdict(after))
            return after

    def _refuse_past_joint_limit(self, before: RobotState, deltas: dict) -> None:
        """Vendor bounds in absolute counts; existing violations may shrink, never grow.

        Only vendor Home establishes the zero, which is the controller's count zero, so the
        absolute count is the reply's signed count, exact over 24 bits (count-frame.md CT14);
        the session home is not read here. A reply without those counts faults the session.
        Vendor defaults are not measured on our arm; a refusal queues no motion.
        """
        if not (self._homed and self._gripper_homed):
            raise ScorbotError("Run vendor Home before jogging with vendor limits")
        try:
            now = {m: before.signed_encoder_counts[m] for m in limits.RECORDED_MOTORS}
        except (KeyError, TypeError, ValueError) as exc:
            self._latch_fault(f"Cannot place the arm relative to vendor Home to check its "
                              f"vendor limit (USBC.dll EncLimit / ROB_4u.INI): {exc!r}")
            raise ScorbotError(self._fault) from exc
        after = {m: value + deltas.get(m, 0) for m, value in now.items()}
        problem = nominal.vendor_limit_problem(after)
        if problem:
            was = nominal.vendor_limit_excess(now)
            worse = any(over > was.get(name, 0.0) + 1e-6
                        for name, over in nominal.vendor_limit_excess(after).items())
            if worse:
                raise ValueError("Jog would pass a vendor limit (USBC.dll EncLimit / ROB_4u.INI), "
                                 f"not measured: {problem}")

    def get_joint_angles(self) -> dict[str, float]:
        """Return calibrated angles only after a verified home on this arm."""
        with self._motion_lock:
            if self._calibration is None:
                raise ScorbotError("No validated physical calibration is loaded")
            if not self._homed or self._home_counts is None or self._fault:
                raise ScorbotError("A verified home is required for calibrated angles")
            state = self._motion_state()
            result = {}
            try:
                for name, calibration in self._calibration.joints.items():
                    result[name] = calibration.angle(
                        state.encoder_counts[calibration.encoder],
                        self._home_counts[calibration.encoder])
            except ValueError as exc:
                self._latch_fault(f"Calibrated state invalid: {exc}")
                self._record("calibration_fault", error=self._fault)
                raise ScorbotError(self._fault) from exc
            return result

    def move_joint_vendor(self, target_joints, *, total_ms=None, speed_percent=None):
        """Move five joints (base, shoulder, elbow, pitch, roll) in vendor radians; desk only, not run on the arm.

        Requires a fresh vendor Home and enabled motors. Starts from the last completed target, never the
        encoders. Other motion and interruptions invalidate that target until another vendor Home.
        Timing is the DLL's: ``total_ms`` is its ``Time`` (whole ms, refused below ``vendor_move.minimum_ms``, the
        DLL's 909), otherwise ``speed_percent`` is its ``Speed`` (1 to 100; None is the DLL's default factor) and
        ``vendor_move.duration_ms`` gives the duration. Uses the post-Home gripper's worker and reply/stop checks.
        """
        from . import vendor_move
        from .pacing import MOTION_BUFFERS
        from .vendor_gripper import GRIPPER_ORDER
        from .vendor_home_source import VendorHomeSource

        self._stream_resume_from = None
        self._refuse_if_moving()
        with self._motion_lock:
            self._refuse_if_streaming()
            if self._device is None:
                raise ScorbotError("Not connected")
            if not self._enabled:
                raise ScorbotError("Enable motors before moving joints")
            if not (self._homed and self._gripper_homed) or self._vendor_joint_target is None:
                raise ScorbotError("A fresh vendor_home is required before moving joints with the vendor profile")
            target = tuple(target_joints)
            if len(target) != 5 or any(isinstance(v, bool) or not isinstance(v, (int, float))
                                       or not math.isfinite(v) for v in target):
                raise ValueError("Target needs five finite joint radians: base, shoulder, elbow, pitch, roll")
            counts = vendor_model.joints_to_counts(dict(zip(vendor_model.JOINTS, target)))
            problem = nominal.vendor_limit_problem(counts)
            if problem:
                raise ValueError("Target exceeds vendor limit (USBC.dll EncLimit / ROB_4u.INI), "
                                 f"not measured: {problem}")
            start = self._vendor_joint_target or vendor_move.home_joints()
            if total_ms is not None and speed_percent is not None:
                raise ValueError("Give total_ms or speed_percent, not both (the DLL's Time or Speed)")
            if total_ms is None:
                total_ms = max(1, vendor_move.duration_ms(start, target, speed_percent=speed_percent))
            ramp = vendor_move.setpoints(start, target, total_ms)
            if total_ms < vendor_move.minimum_ms(start, target):
                raise ValueError("total_ms is below the vendor's shortest time for this move (USBC.dll error 909)")
            before = self._motion_state()
            if self._consume_stop():
                raise MotionStopped("A stop was requested; the joint move was not started", state=before,
                                    started=False)
            before = self._settled_after_stop(before, fault="The arm was not at rest before a joint move")
            seconds = total_ms / 1000 + 30.0
            def start_move(first):
                stopped = yield from vendor_move.run_move(first, ramp, lead_limit_deg=self.max_jog_degrees)
                counts = source.last_reply.counts[:5] if stopped else ramp[-1]
                self._vendor_joint_hold = b"".join(int(v).to_bytes(4, "little", signed=True)
                                                 for v in (*counts, 0, 0, 0))
                return stopped

            source = VendorHomeSource(start=start_move, queue_limit=MOTION_BUFFERS,
                stop_event=self._stop_event, cancel_event=self._cancel_event, total_seconds=seconds)
            self._record("vendor_joint_start", start=start, target=target, total_ms=total_ms, state=asdict(before))
            trace = self._trace
            if trace is not None:
                trace.start()
            outer, self._move_thread = self._move_thread, threading.get_ident()
            trace_ok = True
            try:
                self._command([GRIPPER_ORDER, source, 0], timeout=seconds + 30.0)
            except ScorbotError as exc:
                self._consume_stop()
                self._record("vendor_joint_fault", error=self._fault, detail=str(source.error or exc))
                raise ScorbotError(f"Vendor joint move failed: {source.error or exc}. Motors-off was sent but "
                                   "is not confirmed: check the MOTORS LED") from exc
            finally:
                self._move_thread = outer
                if trace is not None:
                    packets, dropped = trace.stop()
                    trace_ok = self._record_after_motion("motion_trace", joint="vendor_joint", packets=packets,
                                                         dropped_packets=dropped)
            if not trace_ok:
                raise ScorbotError(self._fault)
            with self._stop_lock:
                too_late = self._stop_event.is_set() and not source.result
                self._stop_event.clear()
            if too_late:
                self._record("stop_too_late", joint="vendor_joint")
            if source.result:
                self._enabled = False    # the abort switched the arm motors off
                after = self._settled_after_stop(before)
                self._record("vendor_joint_stopped", state=asdict(after))
                raise MotionStopped("The joint move ended early on a stop request", state=after)
            after = self._settled_after_stop(before, fault="The arm was still moving after its joint move")
            self._record("vendor_joint_complete", target=target, state=asdict(after))
            self._vendor_joint_target = target
            return after

    def move_joint(self, joint: str, target_degrees: float, *, speed: int = 10):
        """One bounded calibrated target step, using the existing jog backend."""
        with self._motion_lock:
            self._stream_resume_from = None
            if self._calibration is None or joint not in self._calibration.joints:
                raise ScorbotError(f"No validated physical calibration for {joint}")
            if (isinstance(target_degrees, bool)
                    or not isinstance(target_degrees, (int, float))
                    or not math.isfinite(target_degrees)):
                raise ValueError("Target angle must be finite")
            calibration = self._calibration.joints[joint]
            if not calibration.soft_min_deg <= target_degrees <= calibration.soft_max_deg:
                raise ValueError("Target exceeds the measured soft limits")
            current = self.get_joint_angles()[joint]
            delta = target_degrees - current
            if abs(delta) > self.max_jog_degrees:
                raise ValueError("Absolute target exceeds one bounded jog")
            if abs(delta) < 0.01:
                return current
            self.jog_joint(joint, delta, speed=speed)
            achieved = self.get_joint_angles()[joint]
            if abs(achieved - target_degrees) > 2.0:
                self._latch_fault("Calibrated move did not reach target within 2 degrees")
                self._record("following_error", joint=joint,
                             target_deg=target_degrees, achieved_deg=achieved)
                raise ScorbotError(self._fault)
            self._record("absolute_move_complete", joint=joint,
                         target_deg=target_degrees, achieved_deg=achieved)
            return achieved

    _EXIT_JOIN_S = 10.0   # the queued motors-off, then the exit order's own motors-off and close (~2 s at pace)
    _DONE = 0            # conf.py general.DONE: the legacy worker's "order finished" result

    def _wait_for_command_worker(self, timeout: float) -> None:
        """Wait for the command worker to run its queued orders and exit.

        If the sync worker died (a failed idle write, as on the lab PC 2026-12-10 00:19Z) it took the packet
        sequence byte with it, and the command worker waits for that byte forever: the motors-off queued at the
        fault never reaches USB. Hand it the last packet ID sent, once, and the encoder mean the dead worker
        also took (rebuilt from the last reply), so the queued orders still run.
        Unverified on the arm: whether the controller accepts the next ID after a failed write.
        """
        deadline = time.monotonic() + timeout
        reseated = False
        while self._command_thread.is_alive() and time.monotonic() < deadline:
            self._command_thread.join(timeout=0.02)
            if reseated or not self._spinning_without_byte():
                continue
            last_id = self._output.last_attempted_id if self._output is not None else None
            if last_id is None:
                return   # nothing to re-seat it with; waiting cannot help
            reseated = True
            self._record_quietly("sequence_reseated", last_attempted_id=last_id)
            # A short read may have overwritten part of the buffer: back to the last complete reply, in place,
            # as the legacy jog recovery does (safe-shutdown.md SD01), before the mean is rebuilt from it.
            latest = getattr(self._input, "_latest", None)
            if latest is not None and len(latest.data) == len(self._buffer):
                self._buffer[:] = array.array("B", latest.data) if isinstance(self._buffer, array.array) \
                    else type(self._buffer)(latest.data)
            if self._reads.empty():
                self._reads.put(self._legacy("libcomm").fresh_media(self._buffer))
            self._sync.put(last_id)

    def _spinning_without_byte(self) -> bool:
        """The sync worker is dead and the command worker waits for a sequence byte: it does no USB I/O."""
        return self._sync_dead() and self._command_waiting.is_set()

    def _close_when_workers_end(self) -> None:
        """Close the link from a daemon thread once both workers have ended, never under one that may write.

        A slow motors-off on a failing link (26 exchanges at the 1.5 s write timeout) outlasts disconnect's wait;
        without this the handle stayed open after both workers had exited.
        """
        workers = [w for w in (self._command_thread, self._sync_thread) if w is not None]
        link, device = self._link, self._device

        def close():
            while any(worker.is_alive() for worker in workers):
                time.sleep(0.05)
            try:
                if link is not None:
                    link.close()
                elif device is not None:
                    import usb.util
                    usb.util.dispose_resources(device)
                self._record_quietly("link_closed_late")
            except Exception as exc:
                self._record_quietly("link_close_late_failed", error=str(exc))

        threading.Thread(target=close, daemon=True, name="scorbot-late-close").start()

    def _motors_off_unconfirmed(self) -> None:
        message = "motors-off NOT confirmed: use the red stop / check the MOTORS LED"
        print(f"\n*** {message} ***", file=sys.stderr, flush=True)
        self._record_quietly("motors_off_unconfirmed", error=message, fault=self._fault)

    def disconnect(self):
        self._stream_resume_from = None
        self._clear_idle_holds()
        if self._device is None:
            return
        self._abandon_stream()
        self._cancel_event.set()
        # The exit order sends the motors-off group (its second message is the stop, 47) and closes the
        # controller side. Motors-off counts as confirmed only when that order reports done: every write of
        # it was accepted by the driver (not proof the controller obeyed; unverified on the arm).
        confirmed = self._command_thread is None
        short_before = self._output.short_writes if self._output is not None else 0
        try:
            if self._command_thread is not None and self._command_thread.is_alive():
                if self._fault is None and self._link_alive():
                    self._command([528, 1, 1])
                    confirmed = True
                    self._command_thread.join(timeout=self._EXIT_JOIN_S)
                else:
                    exit_order = _CommandWithResults([528, 1, 1])
                    self._commands.put(exit_order)
                    self._wait_for_command_worker(self._EXIT_JOIN_S)
                    confirmed = self._DONE in list(exit_order.results.queue)
                # libdef.check ignores a short write's count (PyUSB may report fewer than 64 bytes): not confirmed.
                if self._output is not None and self._output.short_writes != short_before:
                    confirmed = False
                # A worker still waiting for a byte nobody will send does no I/O: the link can be closed under it.
                if self._command_thread.is_alive() and not self._spinning_without_byte():
                    self._close_when_workers_end()
                    raise ScorbotError(
                        "Command worker is still active; USB resources remain open until it ends. "
                        "Use the physical stop if motor state is uncertain")
        finally:
            if not confirmed:
                self._motors_off_unconfirmed()
        if self._sync_thread is not None and self._sync_thread.is_alive():
            self._sync.put(528)
            self._sync_thread.join(timeout=5)
            if self._sync_thread.is_alive():
                raise ScorbotError(
                    "Sync worker is still active; USB resources remain open. "
                    "Use the physical stop if motor state is uncertain")
        self._clear_idle_holds()
        self._legacy("libdef").pace_reset()
        if self._link is not None:
            self._link.close()
            self._link = None
        else:
            import usb.util
            usb.util.dispose_resources(self._device)
        self._device = None
        self.transport_used = None
        self._buffer = None
        self._input = None
        self._output = None
        self._trace = None
        self._last_state_index = 0
        self._enabled = False
        self._homed = False
        self._home_counts = None
