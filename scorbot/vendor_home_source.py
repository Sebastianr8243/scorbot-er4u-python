"""Adapter between ``vendor_home`` (a generator) and the legacy worker's message loop. Pure: no USB, no sleeps.

The legacy command worker runs one order by exchanging a message, reading the reply, and asking a
``source`` what to send next (the way the stream order does). ``VendorHomeSource`` is that source:

    source(reply_bytes, sequence) -> ("send", packet) | ("end",) | ("stop",)

``reply_bytes`` is the latest IN packet; ``sequence`` is the OUT message ID to use. The worker only
does I/O. Everything else, including what a stop means, lives here:

* A stop request, a cancel (the session is dying), the total deadline or an unreadable reply is
  thrown into the generator as a ``HomeError``. The generator answers with its abort messages (``47``,
  ``4D 0`` to every motor, hold, ``4F FF 53``); the source keeps feeding them out, and only then ends
  with ``("stop",)``. So an interrupted home still stops the motors first.
* ``("end",)`` means the home finished (``result`` is set) or the start was refused (``refusal`` is set).
  ``("stop",)`` means it failed
  (``error`` is set); the worker then switches the motors off and reports failure.
* The source never raises: an exception in the worker thread would kill it mid-home.

* Pacing (the Home only: ``queue_limit=pacing.HOMING_BUFFERS``). ``pace(sent_id, reply)`` is the wait the
  worker sleeps after each reply, at least its legacy 5 ms ``READ``: half a ``PCPeriod`` (8 ms) when 20 or more
  messages are in flight, like the vendor's ``HomingBuffers`` (LEDGER PL03). It is 0 (so the legacy wait) once a
  stop, a cancel or an abort is under way. Lag is also recorded for diagnostics.
  ``pace`` is ``None`` without ``queue_limit``: the other orders on this loop keep the legacy timing.

None of this is an emergency stop: it needs a live USB link and a responsive worker.
"""

import dataclasses
import logging
import time

from . import vendor_home as vh
from .pacing import HOME_START_MAX_LAG, ID_RING, PC_PERIOD_S, echo_lag, next_read_delay

VENDOR_HOME_ORDER = 22
"""Command code queued to the worker (21 is the stream, 18 the legacy home)."""
TOTAL_SECONDS = 800.0
"""Bound on the whole home: every axis' ``max_time`` in both passes adds up to about 730 seconds."""


def home_start_lag_refusal(lag):
    if lag is None:
        return "Vendor Home refused: reply lag unreadable echo"
    if lag > HOME_START_MAX_LAG:
        return f"Vendor Home refused: reply lag {lag} exceeds {HOME_START_MAX_LAG}"
    return None


class VendorHomeSource:
    """One vendor home, seen from the worker thread. Build a new one for every home."""

    def __init__(self, *, version=0, axes=None, stop_event=None, cancel_event=None,
                 clock=time.monotonic, total_seconds=TOTAL_SECONDS, start=None, commit=None, queue_limit=None,
                 check_start_lag=False):
        self.queue_limit = queue_limit
        self.pace = None if queue_limit is None else self._pace
        self.check_start_lag = check_start_lag
        self.refusal = None
        # ``commit(out)`` marks the message that cannot be taken back (``vendor_io.commits``). Just before handing
        # it to the worker the source checks for a stop or cancel once more and, if there is one, throws it in
        # instead of sending. After that check the message is committed: a later stop is too late and is left
        # for the caller to see on ``stop_event``, so the run still ends as a success.
        self.commit = commit
        self.committed = False
        # ``start(first_reply)`` builds the generator to run instead of the home (the post-Home gripper move,
        # ``scorbot.vendor_gripper``). It may finish before sending anything.
        self.start = start
        self.version = version
        self.axes = axes
        self.stop_event = stop_event
        self.cancel_event = cancel_event
        self.clock = clock
        self.total_seconds = total_seconds
        self.generator = None
        self.started = None
        self.messages = 0
        self.interrupted = None      # (code, message) of the interrupt that was thrown in, if any
        self.last_reply = None       # the latest reply that decoded, kept for an abort that meets bad ones
        self.result = None           # HomeResult after ("end",)
        self.error = None            # the HomeError or other exception after ("stop",)
        self.replay = None           # event sent with the first replay-stop packet, even if USB then fails
        self._thrown = False         # whether ``interrupted`` has been thrown into the generator yet
        self.aborting = False        # the last message the generator gave out belonged to its abort
        self.abandoned = False       # the worker gave up on a dead link before the abort could finish
        self.bad_while_aborting = None   # the first unreadable reply met during an abort, if any
        self.lag_first = None        # messages the controller was behind on the first reply, if measurable
        self.lag_max = None          # the largest seen
        self.lag = 0                 # the latest, handed to the home on every reply

    @property
    def ok(self):
        return self.result is not None and self.error is None

    def __call__(self, reply_bytes, sequence):
        try:
            return self._step(bytes(reply_bytes), sequence)
        except Exception as exc:                 # the worker must never see an exception from here
            self.error = self.error or exc
            return ("stop",)

    def interrupt(self, code, message):
        """Ask for the abort from outside (the worker saw a USB error). The next step throws it into the generator."""
        if self.interrupted is None:
            self.interrupted = (code, message)
            self._thrown = False

    def abandon(self):
        """The worker could not even send the abort messages (a dead link): record why, and that the stop is unsent."""
        self.abandoned = True
        if self.error is None and self.interrupted is not None:
            self.error = vh.HomeError(*self.interrupted)

    def stop_pending(self):
        return (self.aborting or self.interrupted is not None or self.error is not None
                or any(e is not None and e.is_set() for e in (self.stop_event, self.cancel_event)))

    def _pace(self, sent_id, reply_bytes):
        """Seconds to wait before the next step (the worker never waits less than its ``READ``). Never raises."""
        try:
            if self.stop_pending():
                return 0.0
            return next_read_delay(echo_lag(sent_id, bytes(reply_bytes)), self.queue_limit, PC_PERIOD_S)
        except Exception:
            # Slow, not fast: an unexpected error here must not send Home's next message at full speed.
            logging.getLogger(__name__).exception("Home pacing failed; using the slow delay")
            return PC_PERIOD_S / 2   # next_read_delay's slow wait, without calling what may have just failed

    def _measure_lag(self, reply_bytes, sequence):
        """Sent ID minus the ID the reply echoes, on the 1..255 ring; ``None`` if the reply echoes nothing usable."""
        lag = echo_lag(sequence - 1 if sequence > 1 else ID_RING, reply_bytes)
        if lag is None:
            return None
        if self.lag_first is None:
            self.lag_first = lag
        self.lag_max = lag if self.lag_max is None else max(self.lag_max, lag)
        self.lag = lag
        return lag

    def _decode(self, reply_bytes, now):
        return dataclasses.replace(vh.decode_reply(reply_bytes, now), lag=self.lag)

    def _interruption(self, now):
        if self.cancel_event is not None and self.cancel_event.is_set():
            return vh.ERR_STOPPED, "the session was cancelled"
        if self.stop_event is not None and self.stop_event.is_set() and not self.committed:
            return vh.ERR_STOPPED, "a stop was requested"
        if now - self.started > self.total_seconds:
            return vh.ERR_TIMEOUT, f"the home took longer than {self.total_seconds:.0f} seconds in all"
        return None

    def _step(self, reply_bytes, sequence):
        now = self.clock()
        if self.generator is None:
            self.started = now
            lag = self._measure_lag(reply_bytes, sequence)
            if self.check_start_lag:
                self.refusal = home_start_lag_refusal(lag)
                if self.refusal is not None:
                    return ("end",)
            first = self.last_reply = self._decode(reply_bytes, now)
            if self.start is None:
                self.generator = vh.vendor_home(first, version=self.version, axes=self.axes)
            else:
                self.generator = self.start(first)
            try:
                out = next(self.generator)
            except StopIteration as done:
                self.result = done.value
                return ("end",)
            self.aborting = bool(out.aborting)
            return self._send(out, sequence)
        reply = None
        interruption_reply = None
        self._measure_lag(reply_bytes, sequence)
        try:
            if self.aborting:
                # The home is already stopping the motors (its own fault, or an interrupt thrown earlier):
                # nothing may be thrown into the abort, or its stop messages are cut short. Feed it the
                # latest reply that decoded, whatever this one is.
                try:
                    reply = self.last_reply = self._decode(reply_bytes, now)
                except ValueError as exc:
                    reply = self.last_reply
                    self.bad_while_aborting = self.bad_while_aborting or str(exc)
                thrown = None
            else:
                if self.interrupted is None:
                    self.interrupted = self._interruption(now)
                    if self.interrupted is not None:
                        try:
                            interruption_reply = self._decode(reply_bytes, now)
                        except ValueError:
                            pass  # an interruption still wins over an unreadable reply
                    self._thrown = False
                thrown = self.interrupted if self.interrupted is not None and not self._thrown else None
                if thrown is None:
                    try:
                        reply = self.last_reply = self._decode(reply_bytes, now)
                    except ValueError as exc:
                        if self.interrupted is None:
                            self.interrupted = thrown = (vh.ERR_BAD_REPLY, f"unreadable reply: {exc}")
                            self._thrown = False
                        else:
                            reply = self.last_reply
            if thrown is not None:
                self._thrown = True
                error = vh.HomeError(*thrown)
                if interruption_reply is not None:
                    error.reply = interruption_reply
                out = self.generator.throw(error)
            else:
                out = self.generator.send(reply)
            if self.commit is not None and not self.committed and not out.aborting and self.commit(out):
                late = self._interruption(self.clock())
                if late is not None:
                    self.interrupted, self._thrown = late, True
                    error = vh.HomeError(*late)
                    if reply is not None:
                        error.reply = reply
                    out = self.generator.throw(error)
                else:
                    self.committed = True
        except StopIteration as stop:
            if self.bad_while_aborting:
                # A run that ends normally after its abort (the gripper's stop) still fails on an unreadable reply.
                # The home never gets here: its abort always raises.
                self.error = vh.HomeError(vh.ERR_BAD_REPLY, f"unreadable reply while stopping: {self.bad_while_aborting}")
                return ("stop",)
            self.result = stop.value
            return ("end",)
        except vh.HomeError as error:
            if self.replay is not None and (self.interrupted is not None or self.bad_while_aborting):
                detail = self.interrupted[1] if self.interrupted is not None else self.bad_while_aborting
                error = vh.HomeError(error.code, f"controller replayed old messages (echo jumped back {self.replay.jump}); "
                                     f"hold could not be confirmed: {detail}; re-run Home", error.axis)
            self.error = self.error or error
            return ("stop",)
        self.aborting = bool(out.aborting)
        self.messages += 1
        if out.replay is not None:
            self.replay = out.replay
        return self._send(out, sequence)

    @staticmethod
    def _send(out, sequence):
        return ("send", vh.encode_out(out, sequence))
