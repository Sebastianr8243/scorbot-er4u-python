"""Timestamp complete USB responses without changing legacy packet construction."""

from collections import deque
from dataclasses import dataclass
import threading
import time

from .pacing import echo_lag
from .state import PACKET_MIN_LENGTH, teach_mode_after


@dataclass(frozen=True)
class PacketSnapshot:
    data: bytes
    index: int
    host_monotonic_ns: int
    teach_mode: bool = False      # the DLL's teach flag after this reply (``state.teach_mode_after``)


MAX_TRACE_PACKETS = 4000

PENDANT_ABORT = (0x21, 0xA1)
"""Reply byte 3 with the teach pendant's Abort key pressed (key 0x21, bit 6 clear; bit 7 either way).
The vendor DLL calls ``Stop('&')`` on it (``docs/protocol/LEDGER.md`` PL63, PL64)."""


class PacketTrace:
    """Copies of USB packets in both directions, kept only while started.

    Recording copies bytes the legacy code already built or read; it never
    changes a packet or the legacy sleeps. Bounded: past ``limit`` packets, by
    default the newer ones are counted as dropped (``keep="first"``, right for a
    jog); ``keep="last"`` instead evicts the oldest, right for a home search whose
    failure is at the end.
    """

    def __init__(self, limit: int = MAX_TRACE_PACKETS):
        self.limit = limit
        self._lock = threading.Lock()
        self._packets = None
        self._keep = "first"
        self._dropped = 0
        self._failed = None
        self.failed_calls: list[dict] = []
        """USB calls that raised while recording, as of the last ``stop``: direction, perf start/end, error (#304)."""

    def start(self, keep: str = "first") -> None:
        if keep not in ("first", "last"):
            raise ValueError(f"keep must be 'first' or 'last', not {keep!r}")
        with self._lock:
            self._keep = keep
            self._packets = deque(maxlen=self.limit) if keep == "last" else []
            self._dropped = 0
            self._failed = deque(maxlen=self.limit)

    def stop(self) -> tuple[list[dict], int]:
        """Stop recording; return the packets and how many were dropped."""
        with self._lock:
            packets, dropped = list(self._packets or []), self._dropped
            self.failed_calls = list(self._failed or [])
            self._packets = self._failed = None
            return packets, dropped

    def add_failure(self, direction: str, perf_ns, error: BaseException) -> None:
        """A USB call that raised: kept apart from the packets, which readers pair as out/in with bytes."""
        with self._lock:
            if self._failed is not None:
                self._failed.append({"direction": direction, "perf_start_ns": perf_ns[0], "perf_end_ns": perf_ns[1],
                                     "error": f"{type(error).__name__}: {error}"})

    def add(self, direction: str, data, host_monotonic_ns: int | None = None, perf_ns=None) -> None:
        """``perf_ns``: optional (start, end) of the USB call on ``time.perf_counter_ns``, which resolves under 1 ms
        where ``host_monotonic_ns`` steps in 15.6 ms ticks on Windows before Python 3.13 (#304)."""
        with self._lock:
            if self._packets is None:
                return
            if len(self._packets) >= self.limit:
                self._dropped += 1          # keep="last": the deque evicts its oldest
                if self._keep == "first":
                    return
            packet = {
                "direction": direction,
                "host_monotonic_ns": host_monotonic_ns or time.monotonic_ns(),
                "hex": bytes(data).hex()}
            if perf_ns is not None:
                packet["perf_start_ns"], packet["perf_end_ns"] = perf_ns
            self._packets.append(packet)


class TrackedOutputEndpoint:
    """Endpoint proxy that copies each written packet into a ``PacketTrace``.

    ``last_attempted_id`` is set before the write (a write the driver reports as failed may still have reached
    the controller, so recovery continues after it); ``short_writes`` counts writes that reported fewer bytes
    than the packet. Neither changes what is sent or when.
    """

    def __init__(self, endpoint, trace: PacketTrace):
        self._endpoint = endpoint
        self._trace = trace
        self.last_sent_id = None
        self.last_attempted_id = None
        self.short_writes = 0

    def __getattr__(self, name):
        return getattr(self._endpoint, name)

    def write(self, data, timeout=None):
        self.last_attempted_id = data[0] if data else None
        start = time.perf_counter_ns()
        try:
            result = self._endpoint.write(data, timeout)
        except BaseException as exc:
            self._trace.add_failure("out", (start, time.perf_counter_ns()), exc)
            raise
        end = time.perf_counter_ns()
        if isinstance(result, int) and result != len(data):
            self.short_writes += 1
        self.last_sent_id = data[0] if data else None
        self._trace.add("out", data, perf_ns=(start, end))
        return result


class TrackedInputEndpoint:
    """Endpoint proxy shared by the legacy sync and command workers.

    Every reply passes here, so this is where the pendant's Abort key is seen: when reply byte 3 changes to
    one of ``PENDANT_ABORT``, ``on_pendant_abort`` is called once, on the reading thread. A held key does
    not call it again, as the DLL ignores repeats of the same code. A failing callback never breaks the read.
    ``on_emergency`` sees the first active emergency bit, including a pulse absent from later snapshots.
    """

    def __init__(self, endpoint, trace: PacketTrace | None = None, on_pendant_abort=None, on_emergency=None,
                 *, output: TrackedOutputEndpoint | None = None):
        self._endpoint = endpoint
        self._trace = trace
        self._output = output
        self.latest_echo_lag = None
        self._on_pendant_abort = on_pendant_abort
        self._on_emergency = on_emergency
        self._emergency_seen = False
        self._pendant = None
        self._condition = threading.Condition()
        self._latest = None
        self._index = 0
        self._teach_mode = False

    def __getattr__(self, name):
        return getattr(self._endpoint, name)

    def read(self, buffer, timeout=None):
        start = time.perf_counter_ns()
        try:
            result = self._endpoint.read(buffer, timeout)
        except BaseException as exc:
            if self._trace is not None:
                self._trace.add_failure("in", (start, time.perf_counter_ns()), exc)
            raise
        end = time.perf_counter_ns()
        size = result if isinstance(result, int) else len(result)
        if size != len(buffer):
            raise ValueError(f"Invalid USB response length: expected {len(buffer)} bytes, got {size}")
        # Copy immediately. The legacy code reuses this mutable buffer.
        with self._condition:
            self._index += 1
            data = bytes(buffer[:size])
            # The legacy workers share a sequence token, so the writer for this read still owns the link.
            sent_id = self._output.last_sent_id if self._output is not None else None
            self.latest_echo_lag = echo_lag(sent_id, data) if sent_id else None
            self._teach_mode = teach_mode_after(self._teach_mode, data)   # every reply, as the DLL does
            self._latest = PacketSnapshot(data, self._index, time.monotonic_ns(), self._teach_mode)
            self._condition.notify_all()
            latest = self._latest
        if self._on_emergency is not None and len(latest.data) > 2 and latest.data[2] & 1:
            if not self._emergency_seen:
                self._emergency_seen = True
                try:
                    self._on_emergency()
                except Exception:
                    pass  # the read must return so the worker can send the stop
        if self._trace is not None:
            self._trace.add("in", latest.data, latest.host_monotonic_ns, perf_ns=(start, end))
        if self._on_pendant_abort is not None and len(latest.data) > 3:
            previous, self._pendant = self._pendant, latest.data[3]
            if self._pendant in PENDANT_ABORT and self._pendant != previous:
                try:
                    self._on_pendant_abort()
                except Exception:
                    pass  # the read must go on; request_stop sets its event before it logs
        return result

    @property
    def pendant_abort_held(self) -> bool:
        """Whether the last reply had the pendant's Abort key pressed."""
        return self._pendant in PENDANT_ABORT

    def snapshot(self, *, after_index=None, timeout=2.0, max_age=2.0):
        deadline = time.monotonic() + timeout
        with self._condition:
            while True:
                sample = self._latest
                if (sample is not None and len(sample.data) >= PACKET_MIN_LENGTH
                        and (after_index is None or sample.index > after_index)
                        and time.monotonic_ns() - sample.host_monotonic_ns
                        <= int(max_age * 1e9)):
                    return sample
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError("No fresh full-length USB controller response")
                self._condition.wait(remaining)
