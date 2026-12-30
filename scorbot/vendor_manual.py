"""The vendor's joint jog (``EnterManual(0)``, ``MoveManual``, ``CloseManual``) as a pure generator. Never imports ``usb``.

``EnterManual(0)`` queues ``47`` when settled. That first message carries the start setpoint;
otherwise it is a plain ``0D``. ``MoveManual`` scales the axis file's manual speed into an integer slot,
then advances a jerk-limited S-curve by 24 ms per message. Only the jogged slot changes. Same-axis calls
re-arm a 300-message keep-alive without changing speed or sign. ``CloseManual`` or keep-alive expiry
starts a mirrored ramp down on the next message, then ``4F 3F 53``, ``73 20``, ``42 20 00 00`` hold the last
setpoint. A close during acceleration reflects the profile about the request time.

``velocity_jog(first, axis, speed, control, window)`` yields ``vendor_home.Out`` messages like ``vendor_gripper``, so
the same ``VendorHomeSource`` and legacy runner carry it (order ``MANUAL_ORDER``). The profile reproduces every
recorded message exactly (``VENDOR_MANUAL_MOVE_TRACE.md`` section 4). Ours, not the DLL's:

* It ends with the vendor's ramp-down and close when ``control.stop()`` is called, when ``control.renew()`` was not
  called for ``control.deadline_s``, or before the
  setpoint would pass ``window`` (counts from the first reply, ramp-down included).
* A stop thrown in (``HomeError`` ``ERR_STOPPED``: ``request_stop``, the pendant's Abort) does not ramp: it holds the
  newest reply's counts and sends ``47``, ``4F 3F 53``, ``73 20``, ``42 20 00 00``, the legacy jog's stop (``libdef.stopMov``),
  and returns ``stopped``. The DLL's own ``Stop('&')`` switches control off instead (``73 FF``, ``42 FF``).
* A controller impact flag, or an arm error word above ImpactDetect (LEDGER PL98), faults the jog. The stop
  messages go out before the runner switches the motors off.
  An impact flag during the close or stop is reported after that sequence is sent.

Counts are the controller's (``raw24 - 0x7FFFFF``), as in ``vendor_home``. Unverified on the arm.
"""

import math
import struct
import threading
import time
from dataclasses import dataclass

from . import vendor_home as vh
from .errors import ScorbotError
from .pacing import ID_RING, MAX_TRUSTED_LAG, PLANNER_PERIOD_S
from .vendor_profile import VendorProfile

MANUAL_ORDER = 26
"""Command code queued to the legacy worker; it runs ``libcomm.vendor_home_run`` like orders 22 to 25."""
AXES = {"base": 0, "shoulder": 1, "elbow": 2}
"""``MoveManual``'s axis numbers, which are also the setpoint slots. The wrist is not offered (its jog is disabled)."""
MANUAL = ((-145, 145), (145, -145), (160, -160))
"""``Manual_1`` and ``Manual_2`` from the lab's base, shoulder and elbow axis files."""
HALF_PI = 1.5708
"""The DLL's divisor for ``NoEnc90`` on these axes."""
TICK_S = PLANNER_PERIOD_S
"""``PCPeriod`` 16 x ``USBCPeriod`` 1.5 x 0.001, one planner tick per message."""
_PROFILE = VendorProfile(0.6, 0.5, 0.05)
"""The manual planner's T, p and j; its acceleration half is shared with joint moves."""
KEEP_ALIVE_MESSAGES = 300
"""Messages allowed before a same-axis ``MoveManual`` must re-arm the jog; this count is unverified."""
MAX_SPEED = 100
"""``MoveManual`` speed is a signed percent of the axis' manual speed."""
DEADLINE_RANGE_S = (0.1, 3.0)
DEFAULT_DEADLINE_S = 1.0
"""Ours: how long a jog runs without ``renew``."""


class JogControl:
    """What the caller's thread tells a running jog. ``renew`` and ``stop`` only set fields; nothing is sent."""

    def __init__(self, deadline_s=DEFAULT_DEADLINE_S, clock=time.monotonic):
        low, high = DEADLINE_RANGE_S
        if isinstance(deadline_s, bool) or not isinstance(deadline_s, (int, float)) \
                or not math.isfinite(deadline_s) or not low <= deadline_s <= high:
            raise ValueError(f"deadline_s must be {low:g} through {high:g} seconds")
        self.deadline_s = float(deadline_s)
        self.clock = clock
        self.renewed = clock()
        self._messages_left = KEEP_ALIVE_MESSAGES
        self._lock = threading.Lock()
        self._stop = False
        self._ending = None

    def renew(self):
        with self._lock:
            if self._ending is not None:
                raise ScorbotError(f"The velocity jog is ending ({self._ending}); call stop()")
            self.renewed = self.clock()
            self._messages_left = KEEP_ALIVE_MESSAGES

    def tick(self):
        with self._lock:
            self._messages_left -= 1       # renew during this message re-arms the next 300

    def stop(self):
        with self._lock:
            self._stop = True

    def check_end(self, reason=None):
        """Commit to ending under the same lock that extends the jog."""
        with self._lock:
            if self._ending is None:
                if reason is not None:
                    self._ending = reason
                elif self._stop:
                    self._ending = "stop"
                elif self.clock() - self.renewed > self.deadline_s:
                    self._ending = "deadline"
                elif self._messages_left <= 0:
                    self._ending = "keepalive"
            return self._ending


@dataclass(frozen=True)
class JogRun:
    axis: int
    speed: int
    start: int
    end: int
    """The last setpoint sent, controller counts."""
    setpoints: tuple[int, ...]
    """Every slot of the last message, or the start counts if nothing was sent."""
    reason: str
    """"stop", "deadline", "keepalive", "limit", or "stopped" (held, no ramp)."""

    @property
    def stopped(self):
        return self.reason == "stopped"


def _curve(t):
    """The manual planner's acceleration followed by an open cruise."""
    if t <= 0:
        return 0.0
    ramp = _PROFILE.times[2]
    if t < ramp:
        return _PROFILE.sample(t).position
    return 0.5 + (t - ramp) * _PROFILE.peak_velocity


def slot(axis, speed):
    """The DLL's integer manual slot, including its stored float32 divide."""
    check_speed(axis, speed)
    manual = MANUAL[axis][speed > 0]
    divided = struct.unpack("f", struct.pack("f", manual * (abs(speed) / 100) / 1000))[0]
    return math.trunc(divided * (vh.AXES[axis].noenc90 / HALF_PI))


def check_speed(axis, speed):
    if axis not in AXES.values():
        raise ValueError(f"Unknown jog axis {axis!r}")
    if isinstance(speed, bool) or not isinstance(speed, int) or not 1 <= abs(speed) <= MAX_SPEED:
        raise ValueError(f"Speed must be a whole number from 1 to {MAX_SPEED} in size, either sign")


def velocity_jog(first, axis, speed, control, window, *, settled=True):
    """Jog ``axis`` at ``speed`` until ``control`` ends it. ``window`` is (low, high) counts from ``first``'s count.

    Message k carries the profile at k x 24 ms. The 300-message keep-alive count is unverified.
    """
    check_speed(axis, speed)
    low, high = window
    run = vh._Run(first, 0)
    start = first.counts[axis]
    scale = slot(axis, speed)
    if first.emergency:
        control.check_end("fault")
        raise vh.HomeError(vh.ERR_EMERGENCY, "emergency input active")
    if (scale > 0 and high <= 0) or (scale < 0 and low >= 0):
        return JogRun(axis, speed, start, start, tuple(run.setp), control.check_end("limit"))
    reason = None
    try:
        tick = 0
        ramp = _PROFILE.times[2]
        while reason is None:
            following = tick * TICK_S
            braking = scale * (_curve(following) + 0.5 if following > ramp else 2 * _curve(following))
            if tick > 0 and not low <= math.trunc(braking) <= high:
                reason = control.check_end("limit")
                break
            control.tick()
            cmd = vh.CLEAR if settled and tick == 0 else vh.NOP
            yield from _step(run, axis, start, scale * _curve(tick * TICK_S), cmd)
            reason = control.check_end()
            tick += 1
        requested = (tick - 1) * TICK_S
        end = requested + ramp if requested > ramp else 2 * requested
        while True:
            t = tick * TICK_S
            if t > end:
                break
            if requested > ramp:
                position = _curve(requested) + 0.5 - _curve(ramp - (t - requested))
            else:
                position = 2 * _curve(requested) - _curve(2 * requested - t)
            if (tick + 1) * TICK_S > end:
                run.setp[axis] = start + int(scale * position)  # the last ramp setpoint rides on 4F
                break
            yield from _step(run, axis, start, scale * position)
            tick += 1
        problem = None
        for cmd, mask, arg in ((vh.MODE, 0x3F, vh.MODE_S), (vh.CONTROL_OFF, 0x20, 0), (vh.MOTORS, 0x20, 0)):
            yield from run.send(cmd, mask, arg)
            problem = problem or run.reply.motion_problem()
        # Drain: hold until a reply answers the last close message so delayed impact flags can arrive (PL125).
        for after_close in range(MAX_TRUSTED_LAG + 2):
            # an unreadable echo (0) keeps the previous lag, so it answers nothing
            if 1 <= run.reply.echo <= ID_RING and run.reply.lag <= min(after_close, MAX_TRUSTED_LAG):
                break
            if problem:
                raise vh.HomeError(vh.ERR_IMPACT, f"{problem} while the jog closed", axis)
            if after_close > MAX_TRUSTED_LAG:
                raise vh.HomeError(vh.ERR_BAD_REPLY, "no readable reply answered the jog's last setpoint", axis)
            yield from run.send(vh.NOP)
            problem = problem or run.reply.motion_problem()
    except vh.HomeError as error:
        control.check_end("stopped" if error.code == vh.ERR_STOPPED else "fault")
        # The legacy jog's stop: hold the newest reply's counts on every message (libdef.stopMov), whatever the replies say.
        # The first is a 47, which the controller takes at once, dropping the queued setpoints (LEDGER PL117): the arm
        # stays about where the reply says. Never move the hold on by the dropped setpoints (PL125).
        run.aborting = True
        seen = getattr(error, "reply", None) or run.reply
        run.setp = list(seen.counts)
        # Only the flag counts here: the hold jumps back to the measured counts, so the error words may be large.
        alarm, impact = False, 0
        for cmd, mask, arg in ((vh.CLEAR, 0, 0), (vh.MODE, 0x3F, vh.MODE_S), (vh.CONTROL_OFF, 0x20, 0),
                               (vh.MOTORS, 0x20, 0)):
            yield from run.send(cmd, mask, arg)
            alarm = alarm or run.reply.emergency
            impact = impact or run.reply.impact
        if error.code != vh.ERR_STOPPED:
            raise
        if alarm:
            raise vh.HomeError(vh.ERR_EMERGENCY, "emergency input active while the jog stopped") from error
        if impact:
            raise vh.HomeError(vh.ERR_IMPACT, f"impact flag {impact:#04x} while the jog stopped", axis) from error
        return JogRun(axis, speed, start, run.setp[axis], tuple(run.setp), "stopped")
    if problem:     # the close went out in full; the runner now switches the motors off and the session faults
        raise vh.HomeError(vh.ERR_IMPACT, f"{problem} while the jog closed", axis)
    return JogRun(axis, speed, start, run.setp[axis], tuple(run.setp), reason)


def _step(run, axis, start, position, cmd=vh.NOP):
    run.setp[axis] = start + int(position)
    reply = yield from run.send(cmd)
    problem = reply.motion_problem()
    if problem:
        raise vh.HomeError(vh.ERR_IMPACT, f"{problem} during a jog", axis)
    if not 0 <= reply.lag <= MAX_TRUSTED_LAG:
        raise vh.HomeError(vh.ERR_BAD_REPLY, f"echo lag {reply.lag} outside 0 through {MAX_TRUSTED_LAG} during a jog", axis)
