"""The link to the controller through Intelitek's own driver, the way the vendor's ``USBC.dll`` does it.

Read from the DLL's communication thread (``FUN_1003bc88`` in the 2008 build, see
``docs/protocol/VENDOR_DLL_PROTOCOL.md``): it opens the driver's device name with plain ``CreateFileA``
(read and write, **no sharing**, ``OPEN_EXISTING``, no overlapped flag), then does blocking 64-byte
``WriteFile`` and ``ReadFile`` calls. There is no ``DeviceIoControl``, no event and no ``GetOverlappedResult``
anywhere in the DLL. A read that returns zero bytes is retried, ten times in a row at most. The device
name is the ``DriverLink`` entry of ``USBC.INI`` (``\\\\.\\ERUSBDevice0`` in the shipped file).

This module does the same in Python so our code runs on Intelitek's driver and skips the Zadig swap.
``Scorbot(transport="device_file"|"auto")`` uses it. Never run against a device, unverified on the arm.
The exclusive open means SCORBASE and any vendor-DLL tool must be closed first. ``ERUSB.sys`` serves each read
and write inside its dispatch routine and waits up to 5 s for the controller itself, then completes the
request with ``STATUS_TIMEOUT`` (a success status) and whatever bytes arrived; the request is never pending
and has no cancel routine, so ``CancelSynchronousIo`` (the watchdog below) most likely cannot end it early
(``docs/protocol/LEDGER.md`` PL30, read from the driver, unverified on the arm). An empty read that took the
caller's whole timeout is therefore raised as ``TimeoutError`` at once, not retried ten times. The endpoints mimic what ``openScorbot`` calls on pyusb's endpoints:
``write(data, timeout_ms)`` and ``read(buffer, timeout_ms)`` filling the buffer in place.

Standard library only. ``import`` opens nothing; the real Windows layer is built only when no fake is given.
"""

from array import array
import logging
import math
import sys
import threading
import time

DEFAULT_PATH = "\\\\.\\ERUSBDevice0"
PACKET_SIZE = 64
MAX_EMPTY_READS = 10   # the DLL counts consecutive zero-byte reads and gives up at 10
CANCEL_RETRY_S = 0.01  # a cancel sent before the read is pending is lost, so the watchdog repeats it
EMPTY_READ_TIMEOUT_MS = 4000
"""With no caller timeout, an empty read this slow is ERUSB.sys's own 5 s timeout, not a quick retry."""

ERROR_FILE_NOT_FOUND = 2
ERROR_PATH_NOT_FOUND = 3
ERROR_ACCESS_DENIED = 5
ERROR_SHARING_VIOLATION = 32
ERROR_OPERATION_ABORTED = 995

_GENERIC_READ_WRITE = 0xC0000000
_OPEN_EXISTING = 3
_THREAD_TERMINATE = 0x0001


class Win32Error(OSError):
    """A failed kernel32 call; ``code`` is the Win32 error number."""

    def __init__(self, code, message=""):
        super().__init__(f"Win32 error {code}: {message}" if message else f"Win32 error {code}")
        self.code = code


class DeviceLinkError(RuntimeError):
    """The link to the controller failed or was used wrongly."""


class DeviceNotFoundError(DeviceLinkError):
    """The device name does not exist: the driver is not bound, or the controller is absent."""


class Win32Api:
    """kernel32, as little of it as the DLL uses. Built only by ``DeviceLink`` when no fake is passed."""

    def __init__(self):
        if sys.platform != "win32":
            raise DeviceNotFoundError("Intelitek's driver link exists only on Windows")
        import ctypes
        from ctypes import wintypes
        self._c = ctypes
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
                                  wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p]
        k.CreateFileW.restype = ctypes.c_void_p
        k.WriteFile.argtypes = [ctypes.c_void_p, ctypes.c_char_p, wintypes.DWORD,
                                ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p]
        k.WriteFile.restype = wintypes.BOOL
        k.ReadFile.argtypes = [ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD,
                               ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p]
        k.ReadFile.restype = wintypes.BOOL
        k.CloseHandle.argtypes = [ctypes.c_void_p]
        k.CloseHandle.restype = wintypes.BOOL
        k.OpenThread.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        k.OpenThread.restype = ctypes.c_void_p
        k.CancelSynchronousIo.argtypes = [ctypes.c_void_p]
        k.CancelSynchronousIo.restype = wintypes.BOOL
        self._k = k
        self._wt = wintypes

    def _fail(self, what):
        raise Win32Error(self._c.get_last_error(), what)

    def create_file(self, path):
        handle = self._k.CreateFileW(path, _GENERIC_READ_WRITE, 0, None, _OPEN_EXISTING, 0, None)
        if handle is None or handle == self._c.c_void_p(-1).value:
            self._fail("CreateFile")
        return handle

    def write_file(self, handle, data):
        done = self._wt.DWORD(0)
        if not self._k.WriteFile(handle, bytes(data), len(data), self._c.byref(done), None):
            self._fail("WriteFile")
        return done.value

    def read_file(self, handle, size):
        buffer = self._c.create_string_buffer(size)
        done = self._wt.DWORD(0)
        if not self._k.ReadFile(handle, buffer, size, self._c.byref(done), None):
            self._fail("ReadFile")
        return buffer.raw[:done.value]

    def cancel_io(self, thread_id):
        thread = self._k.OpenThread(_THREAD_TERMINATE, False, thread_id)
        if thread:
            try:
                self._k.CancelSynchronousIo(thread)
            finally:
                self._k.CloseHandle(thread)

    def close_handle(self, handle):
        self._k.CloseHandle(handle)


def _open_message(error, path):
    if error.code == ERROR_SHARING_VIOLATION:
        return (f"{path} is already open in another program. Close SCORBASE, the vendor-DLL tools and anything else "
                "that talks to the controller, then try again.")
    if error.code in (ERROR_FILE_NOT_FOUND, ERROR_PATH_NOT_FOUND):
        return (f"{path} does not exist. Intelitek's driver is not bound to the controller (it may still be on "
                "WinUSB from Zadig), or the controller is not plugged in or powered.")
    if error.code == ERROR_ACCESS_DENIED:
        return f"Access to {path} was denied; try an administrator terminal."
    return f"Could not open {path}: {error}"


class _Job:
    """One armed call. Compared by identity, so two calls with the same deadline stay apart."""
    __slots__ = ("deadline", "thread_id", "fired", "cancelling")

    def __init__(self, deadline, thread_id):
        self.deadline, self.thread_id, self.fired, self.cancelling = deadline, thread_id, False, False


class _Watchdog:
    """One thread per link that cancels a blocking call past its deadline (#304: a thread per call put
    ``Thread.start()`` on the sender's path about 66 times a second). Several calls can be armed at once: a stop
    written from another thread waits behind a blocked read (PL32). The Win32 cancel runs outside the lock, so arming
    never waits for it; ``disarm`` waits only for its own job's cancel in flight, so a call that has returned is never
    cancelled after it is disarmed, nor the next I/O on its thread. A failed cancel is logged and retried. If the
    watchdog crashes, timed calls report the failure when I/O returns and future calls fail before starting I/O."""

    def __init__(self, cancel_io):
        self._cancel_io = cancel_io
        self._cond = threading.Condition()
        self._jobs = set()
        self._thread = None
        self._closed = False
        self._failure = None

    def arm(self, timeout_ms):
        with self._cond:
            if self._closed:
                raise DeviceLinkError("the device link is closed")
            self._raise_if_failed()
            if timeout_ms is None or timeout_ms <= 0:
                return None
            job = _Job(time.perf_counter() + timeout_ms / 1000.0, threading.get_native_id())
            if self._thread is None:
                thread = threading.Thread(target=self._run, daemon=True, name="device-link-watchdog")
                thread.start()
                self._thread = thread
            self._jobs.add(job)
            self._cond.notify_all()
            return job

    def disarm(self, job):
        with self._cond:
            self._jobs.discard(job)
            while job.cancelling:
                self._cond.wait()
            self._cond.notify_all()
            self._raise_if_failed()

    def _raise_if_failed(self):
        if self._failure is not None:
            raise DeviceLinkError("the link's watchdog thread has stopped; USB timeouts no longer work") from self._failure

    def close(self):
        with self._cond:
            self._closed = True
            self._cond.notify_all()

    def _run(self):
        with self._cond:
            try:
                while self._jobs or not self._closed:
                    if not self._jobs:
                        self._cond.wait()
                        continue
                    job = min(self._jobs, key=lambda job: job.deadline)
                    remaining = job.deadline - time.perf_counter()
                    if remaining > 0:
                        self._cond.wait(min(remaining, threading.TIMEOUT_MAX))
                        continue
                    job.fired = job.cancelling = True
                    self._cond.release()
                    try:
                        self._cancel_io(job.thread_id)
                    except Exception:
                        logging.exception("cancelling a timed-out USB call failed; retrying")
                    finally:
                        self._cond.acquire()
                        job.cancelling = False
                        job.deadline = time.perf_counter() + CANCEL_RETRY_S
                        self._cond.notify_all()
            except BaseException as error:
                self._failure = error
                self._cond.notify_all()
                raise


class DeviceLink:
    """One open handle to the controller and the two endpoint-shaped views of it."""

    def __init__(self, path=DEFAULT_PATH, *, api=None):
        self._api = api if api is not None else Win32Api()
        self._lock = threading.Lock()
        self._watchdog = _Watchdog(self._api.cancel_io)
        self.path = path
        try:
            self._handle = self._api.create_file(path)
        except Win32Error as error:
            kind = DeviceNotFoundError if error.code in (ERROR_FILE_NOT_FOUND, ERROR_PATH_NOT_FOUND)                 else DeviceLinkError
            raise kind(_open_message(error, path)) from error
        self.endpoint_out = _OutEndpoint(self)
        self.endpoint_in = _InEndpoint(self)

    def _live(self):
        handle = self._handle
        if handle is None:
            raise DeviceLinkError("the device link is closed")
        return handle

    def close(self):
        with self._lock:
            self._watchdog.close()
            handle, self._handle = self._handle, None
        if handle is not None:
            self._api.close_handle(handle)

    def _timed(self, call, timeout_ms):
        """Run a blocking call; past ``timeout_ms`` the link's watchdog cancels it and ``TimeoutError`` is raised."""
        if timeout_ms is not None and not math.isfinite(timeout_ms):
            raise ValueError(f"timeout_ms must be finite, got {timeout_ms!r}")
        job = self._watchdog.arm(timeout_ms)
        try:
            return call()
        except Win32Error as error:
            if job is not None and job.fired and error.code == ERROR_OPERATION_ABORTED:
                raise TimeoutError(f"no answer from the controller within {timeout_ms} ms") from error
            raise DeviceLinkError(f"USB I/O failed: {error}") from error
        finally:
            if job is not None:
                self._watchdog.disarm(job)


class _OutEndpoint:
    def __init__(self, link):
        self._link = link
        self.wMaxPacketSize = PACKET_SIZE

    def write(self, data, timeout=None):
        if len(data) != PACKET_SIZE:
            raise ValueError(f"the controller takes {PACKET_SIZE}-byte packets, got {len(data)}")
        handle = self._link._live()
        payload = bytes(data)
        written = self._link._timed(lambda: self._link._api.write_file(handle, payload), timeout)
        if written != PACKET_SIZE:
            raise DeviceLinkError(f"short write: {written} of {PACKET_SIZE} bytes")
        return written


class _InEndpoint:
    def __init__(self, link):
        self._link = link
        self.wMaxPacketSize = PACKET_SIZE

    def read(self, buffer, timeout=None):
        handle = self._link._live()
        for _ in range(MAX_EMPTY_READS):
            started = time.monotonic()
            data = self._link._timed(lambda: self._link._api.read_file(handle, PACKET_SIZE), timeout)
            if len(data) == PACKET_SIZE:
                buffer[0:PACKET_SIZE] = array("B", data) if isinstance(buffer, array) else data
                return PACKET_SIZE
            if data:
                raise DeviceLinkError(f"partial read: {len(data)} of {PACKET_SIZE} bytes")
            if (time.monotonic() - started) * 1000 >= (timeout if timeout and timeout > 0 else EMPTY_READ_TIMEOUT_MS):
                raise TimeoutError(f"no answer from the controller: the driver gave up after "
                                   f"{time.monotonic() - started:.1f} s with no bytes")
        raise DeviceLinkError(f"{MAX_EMPTY_READS} empty reads in a row; the controller is not answering")
