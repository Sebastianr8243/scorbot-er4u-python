"""Streaming target follower: the logic, with no USB, threads or sleeps in it.

A caller keeps updating a target (motor counts from home); once per period
``StreamCore.step`` moves the commanded position a small, limited step toward
it and says what to send. ``Scorbot.start_stream`` connects this to the arm
through the legacy worker; the simulator drives the same code.

Requirements and decisions:
specs/2026-10-04-streaming-driver-requirements.md (in git history) (R1-R12).
**Never run on the arm.** Every limit and period here is a prior.

Smoothing uses Ruckig (jerk-limited online trajectory generation). It is an
optional extra (``pip install .[planning]``), imported when a stream is
created.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
import math
import threading
import time

from . import limits
from .calibration import signed_count_delta
from .pacing import ID_RING, MAX_TRUSTED_LAG, MOTION_BUFFERS, PLANNER_PERIOD_S, echo_lag
from .state import (COUNT_MAX, COUNT_MIN, IMPACT_DETECT_COUNTS, collision_motors, decode_state, signed_error_word,
                    teach_mode_after)
from .vendor_profile import MANUAL_ACCEL_FRACTION, MANUAL_JERK_FRACTION, VendorProfile
from .vendor_home import REPLAY_JUMP, decode_reply

MOTORS = limits.ARM_MOTORS
WRIST_STREAM_MOTORS = MOTORS + limits.WRIST_MOTORS   # a wrist stream: setpoint order
DEFAULT_PERIOD_S = PLANNER_PERIOD_S  # vendor planner period (PCPeriod x USBCPeriod); a prior
DEFAULT_HOLD_TIMEOUT_S = 0.5      # ours
DEFAULT_REPLY_TIMEOUT_S = 0.5     # host time without an advancing controller echo
# What Scorbot.start_stream accepts (ours). A long period turns each step into
# a jump the size of the lead limit; a long hold timeout switches the hold off.
PERIOD_RANGE_S = (0.01, 0.05)
HOLD_TIMEOUT_RANGE_S = (0.05, 2.0)
VENDOR_MAX_SPEED_COUNTS_S = 6500.0   # ER4AxN.ini MaxSpeed; counts/s is inferred from the DLL
VENDOR_MAX_ACCEL_COUNTS_S2 = 11000.0  # ER4AxN.ini MaxAccel, counts/s^2 (ledger PL56)
# The DLL compares 1.5 x the profile's peak with MaxAccel, so its real peak stays at MaxAccel / 1.5 (PL56).
VENDOR_PEAK_ACCEL_COUNTS_S2 = VENDOR_MAX_ACCEL_COUNTS_S2 / 1.5
DEFAULT_SPEED_FRACTION = 0.25     # ours: start at a quarter of the vendor limit
LEAD_TIME_S = 0.2
"""Ours: how long the arm may trail a moving command before the stream faults. The base trailed a
planned move by about 0.1 s on the real arm (2026-12-10 stream trial); this is twice that. A motor's
lead allowance is its degree limit plus this time at the fastest it was commanded over the last
LEAD_TIME_S, so a fast move, or a motor with few counts per degree (the wrist), does not fault merely
for moving fast, and once the command comes to rest the allowance is the degree limit again."""
STREAM_ORDER = 21                 # openScorbot/libcomm.py:STREAM
MAX_STREAM_STEPS = 20000          # step records kept for the log (8 minutes at 24 ms)
TRACKING, HOLDING, STOPPED, FAULTED, ENDED = "tracking", "holding", "stopped", "faulted", "ended"
SEND, STOP, END = "send", "stop", "end"


class StreamRefused(ValueError):
    """A target or a setting was rejected before anything was sent."""


@dataclass(frozen=True)
class StreamLimits:
    """Per-motor limits in counts per second, per second squared and cubed."""

    max_velocity: float
    max_acceleration: float
    max_jerk: float

    def __post_init__(self):
        for name in ("max_velocity", "max_acceleration", "max_jerk"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, (int, float)) \
                    or not math.isfinite(value) or value <= 0:
                raise StreamRefused(f"{name} must be a positive finite number")


def prior_limits(speed_fraction: float = DEFAULT_SPEED_FRACTION) -> StreamLimits:
    """Starting limits for a fraction in (0, 1] of the vendor's per-motor speed.

    Acceleration and jerk use the times of the vendor's velocity-jog profile
    (``vendor_profile.py``: acceleration fraction 0.3, jerk fraction 0.05) for
    a one-second move: acceleration = speed / 0.285 s, jerk = acceleration /
    0.015 s, with acceleration never above the vendor's real peak, MaxAccel / 1.5
    (from about 32 percent speed up; ledger PL56). All priors.
    """
    if isinstance(speed_fraction, bool) or not isinstance(speed_fraction, (int, float)) \
            or not 0 < speed_fraction <= 1:
        raise StreamRefused("speed_fraction must be above 0 and at most 1")
    velocity = VENDOR_MAX_SPEED_COUNTS_S * speed_fraction
    jerk_up, _, speeding_up, *_ = VendorProfile(1.0, MANUAL_ACCEL_FRACTION,
                                                MANUAL_JERK_FRACTION).times
    acceleration = min(velocity / (speeding_up - jerk_up), VENDOR_PEAK_ACCEL_COUNTS_S2)
    return StreamLimits(velocity, acceleration, acceleration / jerk_up)


def _whole_count_velocity(max_velocity: float, period_s: float) -> float:
    # Plan at whole counts per period so the step guard cannot fall behind in cruise.
    counts = math.floor(max_velocity * period_s + 1e-9)
    if counts < 1:
        raise StreamRefused("the speed is under one count per period")
    return counts / period_s


@dataclass(frozen=True)
class Step:
    """What to do this period, and the numbers behind it (for the log)."""

    action: str                    # send, stop or end
    commanded: dict[str, int]      # counts from home; what to send when action is send
    target: dict[str, float]
    measured: dict[str, int]
    lead: dict[str, int]           # commanded minus measured, before this step
    state: str
    fault: str | None = None


class StreamCore:
    """One stream. ``set_target`` and ``request_stop`` may come from another thread."""

    def __init__(self, start: dict[str, int], *, travel_cap: dict[str, float],
                 window: dict[str, tuple[float, float]] | None = None,
                 pose_check: Callable[[dict[str, float]], str | None] | None = None,
                 lead_limit: dict[str, float], limits: StreamLimits | None = None,
                 period_s: float = DEFAULT_PERIOD_S,
                 hold_timeout_s: float = DEFAULT_HOLD_TIMEOUT_S,
                 reply_timeout_s: float = DEFAULT_REPLY_TIMEOUT_S,
                 error_limit: dict[str, int] | None = None, now: float = 0.0,
                 motors: tuple[str, ...] = MOTORS):
        from ruckig import ControlInterface, InputParameter, OutputParameter, Ruckig
        # The motors this stream drives, in setpoint order: base, shoulder, elbow, or those and
        # both wrist motors (Scorbot.start_stream(wrist=True)). Every other motor is left alone.
        if tuple(motors) not in (MOTORS, WRIST_STREAM_MOTORS):
            raise StreamRefused(f"motors must be {MOTORS} or {WRIST_STREAM_MOTORS}")
        self.motors = tuple(motors)
        for name, value in (("period_s", period_s), ("hold_timeout_s", hold_timeout_s),
                            ("reply_timeout_s", reply_timeout_s)):
            if isinstance(value, bool) or not isinstance(value, (int, float)) \
                    or not math.isfinite(value) or value <= 0:
                raise StreamRefused(f"{name} must be a positive finite number")
        for name, mapping in (("travel_cap", travel_cap), ("lead_limit", lead_limit)):
            if set(mapping) != set(self.motors) or any(
                    isinstance(v, bool) or not isinstance(v, (int, float))
                    or not math.isfinite(v) or v <= 0 for v in mapping.values()):
                raise StreamRefused(f"{name} needs a positive value for each of {self.motors}")
        if set(start) != set(self.motors) or any(type(v) is not int for v in start.values()):
            raise StreamRefused(f"start needs an integer count for each of {self.motors}")
        # Allowed counts from home per motor: the travel cap either side, cut
        # short where the vendor encoder window is nearer.
        self.bounds = {m: (max(-travel_cap[m], (window or {}).get(m, (-math.inf, math.inf))[0]),
                           min(travel_cap[m], (window or {}).get(m, (-math.inf, math.inf))[1]))
                       for m in self.motors}
        if any(not self.bounds[m][0] <= start[m] <= self.bounds[m][1] for m in self.motors):
            raise StreamRefused("the arm is already outside the travel cap or a vendor limit (USBC.dll EncLimit / ROB_4u.INI)")
        # ``pose_check`` sees every streamed count at once and returns a sentence if
        # they put a joint past its limit: a joint's angle can depend on another
        # motor's count, which ``window`` (one motor at a time) cannot see.
        self._pose_check = pose_check
        if pose_check is not None and (problem := pose_check(dict(start))):
            raise StreamRefused(f"the arm is already past a vendor limit (USBC.dll EncLimit / ROB_4u.INI): {problem}")
        limits = limits or prior_limits()
        self.period_s = period_s
        self.travel_cap = dict(travel_cap)
        self.lead_limit = dict(lead_limit)
        self.hold_timeout_s = hold_timeout_s
        self.reply_timeout_s = reply_timeout_s
        # Per motor: a signed error word whose absolute value is above this faults (vendor ImpactDetect, PL98).
        self.error_limit = dict(IMPACT_DETECT_COUNTS if error_limit is None else error_limit)
        self.state = TRACKING
        self.fault: str | None = None
        self._lock = threading.Lock()
        self._position_interface = ControlInterface.Position
        self._velocity_interface = ControlInterface.Velocity
        self._otg = Ruckig(len(self.motors), period_s)
        self._input = InputParameter(len(self.motors))
        self._planner_input = InputParameter(len(self.motors))
        self._output = OutputParameter(len(self.motors))
        positions = [float(start[m]) for m in self.motors]
        self._input.current_position = positions
        self._input.target_position = positions
        velocity = _whole_count_velocity(limits.max_velocity, period_s)
        self._input.max_velocity = [velocity] * len(self.motors)
        self._step_limit = [math.floor(velocity * period_s + 1e-9)] * len(self.motors)
        # |commanded counts per second| per motor over the last LEAD_TIME_S, newest last.
        self._recent_speed = deque(maxlen=max(1, math.ceil(LEAD_TIME_S / period_s)))
        self._input.max_acceleration = [limits.max_acceleration] * len(self.motors)
        self._input.max_jerk = [limits.max_jerk] * len(self.motors)
        self._target = {m: float(start[m]) for m in self.motors}
        self._commanded = dict(start)
        self._sent = deque([dict(start)], maxlen=MAX_TRUSTED_LAG + 1)   # setpoints sent, oldest first
        self._last_target_time = now
        self._stop_requested = False
        self._finish_requested = False
        self._rest_sent = False

    # -- caller side -----------------------------------------------------

    def set_target(self, target: dict, now: float) -> None:
        """Replace the target. Refused, with nothing changed, if it is invalid."""
        if not isinstance(target, dict) or not target or set(target) - set(self.motors):
            raise StreamRefused(f"a target names one or more of {self.motors}")
        for motor, value in target.items():
            if isinstance(value, bool) or not isinstance(value, (int, float)) \
                    or not math.isfinite(value):
                raise StreamRefused(f"{motor} target must be a finite number")
            low, high = self.bounds[motor]
            if not low <= value <= high:
                raise StreamRefused(f"{motor} target {value:g} is outside the travel cap or "
                                    f"vendor limit (USBC.dll EncLimit / ROB_4u.INI): {low:g} to {high:g} counts from home")
        with self._lock:
            if self.state not in (TRACKING, HOLDING) or self._finish_requested:
                raise StreamRefused(f"the stream is {self.state}; it takes no more targets")
            if self._pose_check is not None:
                problem = self._pose_check({**self._target,
                                            **{m: float(v) for m, v in target.items()}})
                if problem:
                    raise StreamRefused(f"that target would put the arm past a vendor limit (USBC.dll EncLimit / ROB_4u.INI): "
                                        f"{problem}")
            self._target.update({m: float(v) for m, v in target.items()})
            self._input.control_interface = self._position_interface
            self._input.target_position = [self._target[m] for m in self.motors]
            self._input.target_velocity = [0.0] * len(self.motors)
            self._last_target_time = now
            self.state = TRACKING

    def set_speed(self, speed_fraction: float) -> None:
        """Change the speed (a fraction of the vendor's MaxSpeed) from the next period on.

        Slowing down mid-move brakes within the new limits. Refused once the stream has stopped,
        faulted or ended.
        """
        limits = prior_limits(speed_fraction)
        with self._lock:
            if self.state not in (TRACKING, HOLDING):
                raise StreamRefused(f"the stream is {self.state}; its speed is fixed")
            velocity = _whole_count_velocity(limits.max_velocity, self.period_s)
            self._input.max_velocity = [velocity] * len(self.motors)
            step_limit = math.floor(velocity * self.period_s + 1e-9)
            self._step_limit = [max(current, step_limit) for current in self._step_limit]
            # Never lower acceleration or jerk mid-stream: with less jerk, an acceleration already
            # under way takes longer to end and the speed overshoots past MaxSpeed (review 2026-11-01).
            self._input.max_acceleration = [max(a, limits.max_acceleration)
                                            for a in self._input.max_acceleration]
            self._input.max_jerk = [max(j, limits.max_jerk) for j in self._input.max_jerk]

    def request_stop(self) -> None:
        with self._lock:
            self._stop_requested = True

    def finish(self) -> None:
        """Take no more targets, slow to rest, then end."""
        with self._lock:
            self._finish_requested = True

    def fail(self, reason: str) -> None:
        """Latch a fault found outside ``step`` (a bad reply, an adapter error)."""
        with self._lock:
            self._fault(reason)

    # -- worker side -----------------------------------------------------

    def _fault(self, reason: str) -> None:
        if self.fault is None:
            self.fault = reason
        self.state = FAULTED

    def _leads_too_far(self, lead: dict, extra: dict | None = None) -> bool:
        """Any motor past its lead limit, or, on a wrist stream, pitch or roll past theirs.

        A wrist motor's limit is pitch's plus roll's, and pitch is half the wrist motors' difference,
        roll half their sum, so each stays within half that limit exactly when |m1| + |m2| is within it.
        """
        allowed = self.lead_allowance(extra)
        if any(abs(lead[m]) > allowed[m] for m in self.motors):
            return True
        # The wrist pair: the shared degree limit of pitch and roll plus both motors' time allowances.
        return self.motors == WRIST_STREAM_MOTORS and abs(lead["wrist_motor_1"]) + abs(lead["wrist_motor_2"]) > \
            self.lead_limit["wrist_motor_1"] + sum(allowed[m] - self.lead_limit[m] for m in limits.WRIST_MOTORS)

    def lead_allowance(self, extra: dict | None = None) -> dict[str, float]:
        """Per motor, counts the command may lead the arm: the degree limit plus LEAD_TIME_S at the fastest
        commanded speed over the last LEAD_TIME_S (``extra``: one more period's speeds, not yet recorded)."""
        speeds = list(self._recent_speed) + ([extra] if extra else [])
        return {m: self.lead_limit[m] + LEAD_TIME_S * max((v[m] for v in speeds), default=0.0)
                for m in self.motors}

    def _decelerate(self) -> None:
        self._input.control_interface = self._velocity_interface
        self._input.target_velocity = [0.0] * len(self.motors)

    def _plan(self):
        """Keep the stream state and guards in counts. Only Ruckig uses scaled units."""
        from ruckig import Result
        # Ours: Ruckig uses absolute tolerances. Raw counts can make a valid reversal
        # fail on arm64. A power of two keeps the unit conversion exact in binary.
        scale = 1024
        planner = self._planner_input
        planner.control_interface = self._input.control_interface
        for name in ("current_position", "current_velocity", "current_acceleration",
                     "target_position", "target_velocity", "target_acceleration",
                     "max_velocity", "max_acceleration", "max_jerk"):
            setattr(planner, name, [v / scale for v in getattr(self._input, name)])
        outcome = self._otg.update(planner, self._output)
        if outcome in (Result.Working, Result.Finished):
            self._input.current_position = [p * scale for p in self._output.new_position]
            self._input.current_velocity = [v * scale for v in self._output.new_velocity]
            self._input.current_acceleration = [a * scale for a in self._output.new_acceleration]
        return outcome

    def step(self, measured: dict[str, int], now: float, *, error_counts: dict | None = None,
             emergency: bool = False, lag: int = 0) -> Step:
        """One period. Never raises: a problem becomes a fault and a stop.

        ``lag``: the reply answers the setpoint sent ``lag`` messages back (``pacing.echo_lag``).
        """
        from ruckig import Result, RuckigError
        with self._lock:
            # The reply describes the arm ``lag`` messages ago; move it on by what was sent since then, so only
            # a real following error counts (LEDGER PL124, as vendor_move.run_move). With no lag nothing changes.
            answered = self._sent[max(0, len(self._sent) - 1 - lag)]
            followed = {m: int(measured[m]) + self._commanded[m] - answered[m] for m in self.motors}
            lead = {m: self._commanded[m] - followed[m] for m in self.motors}

            def result(action):
                return Step(action, dict(self._commanded), dict(self._target),
                            {m: int(measured[m]) for m in self.motors}, lead, self.state, self.fault)

            if self.state in (FAULTED, STOPPED):
                return result(STOP)
            if self.state == ENDED:
                return result(END)
            if emergency:
                self._fault("the controller reports an emergency stop")
            elif lag > MAX_TRUSTED_LAG:
                self._fault(f"the controller's echo says {lag} messages behind, more than {MAX_TRUSTED_LAG}: "
                            "the reply cannot be matched to a setpoint")
            elif error_counts and any(abs(error_counts.get(m, 0)) > self.error_limit[m] for m in self.motors):
                self._fault(f"controller error word above ImpactDetect (vendor error 201), "
                            f"{ {m: self.error_limit[m] for m in self.motors} }: {error_counts}")
            elif self._leads_too_far(lead):
                self._fault(f"the arm is not following: command leads by {lead} counts")
            if self.state == FAULTED:
                return result(STOP)
            if self._stop_requested:
                self.state = STOPPED
                return result(STOP)
            if self._finish_requested:
                self._decelerate()
            elif self.state == TRACKING and now - self._last_target_time > self.hold_timeout_s:
                self.state = HOLDING       # no fresh target: slow to rest and hold
                self._decelerate()
            try:
                outcome = self._plan()
            except RuckigError as exc:
                self._fault(f"the trajectory generator failed: {exc}")
                return result(STOP)
            if outcome not in (Result.Working, Result.Finished):
                self._fault(f"the trajectory generator failed: {outcome}")
                return result(STOP)
            proposed = {}
            positions = self._input.current_position
            for i, (m, p, velocity) in enumerate(zip(self.motors, positions, self._input.max_velocity)):
                step_limit = math.floor(velocity * self.period_s + 1e-9)
                # Keep the old step guard until the planner has braked to the new speed.
                if abs(self._input.current_velocity[i]) * self.period_s <= step_limit + 1e-9:
                    self._step_limit[i] = step_limit
                max_step = self._step_limit[i]
                step = math.trunc(p - self._commanded[m])
                end_step = round(p) - self._commanded[m]
                # A finished position can be a fraction short of its integer endpoint.
                if outcome == Result.Finished and abs(end_step) <= max_step:
                    step = end_step
                proposed[m] = self._commanded[m] + max(-max_step, min(max_step, step))
            if any(not self.bounds[m][0] <= proposed[m] <= self.bounds[m][1] for m in self.motors):
                self._fault(f"commanded position left the travel cap: {proposed}")
                return result(STOP)
            if self._pose_check is not None and (problem := self._pose_check(dict(proposed))):
                self._fault(f"commanded position is past a vendor limit (USBC.dll EncLimit / ROB_4u.INI): {problem}: {proposed}")
                return result(STOP)
            # Checked before it is sent: the limit bounds every setpoint, so a
            # stalled arm is never asked for one more step past it.
            ahead = {m: proposed[m] - followed[m] for m in self.motors}
            speed = {m: abs(proposed[m] - self._commanded[m]) / self.period_s for m in self.motors}
            if self._leads_too_far(ahead, speed):
                self._fault(f"the arm is not following: the next command would lead by "
                            f"{ahead} counts")
                return result(STOP)
            self._commanded = proposed
            self._recent_speed.append(speed)
            self._sent.append(dict(proposed))
            if self._finish_requested and outcome == Result.Finished and all(
                    self._commanded[m] == round(p) for m, p in zip(self.motors, positions)):
                if self._rest_sent:
                    self.state = ENDED
                    return result(END)
                self._rest_sent = True     # send the resting position once, then end
            return result(SEND)


class Stream:
    """A running stream on a ``Scorbot``. Made by ``Scorbot.start_stream``.

    ``set_target`` takes motor counts from this session's home, for any of
    base, shoulder and elbow (and both wrist motors on a wrist stream), at any time. ``close`` slows to rest and ends;
    ``stop`` ends at once with the stop sequence. Neither is an emergency
    stop. Use it as a context manager so it always ends.
    """

    def __init__(self, robot, core: StreamCore, home_counts: dict, before, *, home_signed: dict,
                 use_emergency_bit: bool = False):
        self.robot, self.core = robot, core
        # Written as soon as the period allows, not at the 30 ms link floor: the worker keeps up to this many
        # queued, like a joint move (PL130, #272).
        self.queue_limit = MOTION_BUFFERS
        self._home = dict(home_counts)
        self._home_signed = dict(home_signed)    # home as the controller count (stream_control's ``home``)
        self._before = before
        self._use_emergency_bit = use_emergency_bit
        self._next_step_time = None
        self._last_reply_time = time.monotonic()
        self._last_echo = None
        self._newest_echo = None
        self.replayed = False           # the worker then stops on the measured counts, not the last setpoint
        self._lag = 0
        self.fault_reported = False     # True once the session has latched this stream's fault
        self.report_lock = threading.Lock()   # the worker and _end_stream both report
        self.steps: list[dict] = []
        self.dropped_steps = 0
        self.latest_measured: dict[str, int] | None = None
        self.measured_bounds = dict.fromkeys(core.motors, (math.inf, -math.inf))
        self.final_state = None
        self.stop_reason = None
        self._stop_lock = threading.Lock()

    def set_target(self, target: dict) -> None:
        self.core.set_target(target, time.monotonic())

    def set_speed(self, speed_fraction: float) -> None:
        """Change the speed while streaming: a fraction of the vendor's MaxSpeed, above 0 to 1."""
        self.core.set_speed(speed_fraction)
        self.robot._record("stream_speed", speed_fraction=speed_fraction)

    def request_stop(self, reason: str = "Stream.request_stop") -> None:
        with self._stop_lock:
            if self.stop_reason is None:
                self.stop_reason = reason
            self.core.request_stop()

    def close(self):
        """Slow to rest, end the stream and return the final state."""
        self.core.finish()
        return self.robot._end_stream(self)

    def stop(self):
        """End now with the stop sequence and return the final state."""
        self.request_stop("Stream.stop")
        return self.robot._end_stream(self)

    def __enter__(self):
        return self

    def __exit__(self, kind, _value, _traceback):
        if self.final_state is None and self.robot._stream is self:
            if kind is None:
                self.close()
            else:
                self.request_stop(f"exception in the caller's with block: {kind.__name__}")
                self.stop()

    def note_echo(self, reply: bytes) -> None:
        """The worker's last reply before the stream's opening CLEAR, so a replay on the first reply shows."""
        self._newest_echo = reply[0] or None

    def source(self, reply: bytes, sent_id: int | None = None):
        """Called by the worker once per period with the last reply and the ID it answers. Never raises.

        A fault is reported to the session here, on the worker, so it latches
        whether or not the caller ever ends the stream.
        """
        answer = self._step(reply, sent_id)
        if self.core.fault:
            self.interrupt(self.core.fault)
        # Timed from the answer, the last thing before the worker writes, so
        # a slow step here cannot shorten the gap to the next write. One step per period on a fixed
        # schedule, up to queue_limit - 1 steps ahead of it, so the controller keeps them queued (#272).
        # Only when the controller (one message per DEFAULT_PERIOD_S) is not slower than the plan: with
        # a longer period a queue would play the steps faster than planned.
        now, period = time.monotonic(), self.core.period_s
        ahead = (self.queue_limit - 1) * period if period <= DEFAULT_PERIOD_S else 0
        last = now - ahead if self._next_step_time is None else self._next_step_time
        self._next_step_time = max(now + period - ahead, last + period)
        return answer

    def __call__(self, reply: bytes, sent_id: int | None = None):
        return self.source(reply, sent_id)

    def interrupt(self, message: str) -> None:
        """Report a step or USB fault on the worker, even if close is never called. Never raises."""
        try:
            self.core.fail(message)
            with self.report_lock:
                if not self.fault_reported:
                    self.robot._stream_faulted(self)
                    self.fault_reported = True
        except Exception:
            pass  # a reporting failure must not skip the worker's recovery stop

    def _hold_after_fault(self, hold: bytes) -> None:
        # The worker knows which write succeeded even if its read failed. Keep
        # that exact setpoint through idle/close instead of averaging an older reply.
        if self.core.fault:
            self.robot._stream_fault_hold = hold

    def _pace(self) -> None:
        # The core plans one step per period, so steps must not come faster
        # than that or the arm would be driven past its limits. The legacy
        # loop's own delays are shorter than the vendor period. A slow loop is
        # not caught up: the arm then moves slower than planned, never faster.
        # The reply the lead check uses is older by this wait, on top of the
        # one loop it is always behind.
        now = time.monotonic()
        if self._next_step_time is not None and now < self._next_step_time:
            time.sleep(self._next_step_time - now)

    def _step(self, reply: bytes, sent_id: int | None = None):
        try:
            if self.robot._fault:
                # Latched on another thread (lost feedback, say): a faulted
                # session must not go on following targets.
                self.core.fail(f"the session faulted while streaming: {self.robot._fault}")
            elif self.robot._cancel_event.is_set():
                self.core.fail("the session was cancelled while streaming")
            if self.robot._stop_event.is_set():
                # A stop that landed after start_stream consumed the last one but before the stream was
                # published (request_stop then found no stream): honour it here. Ending clears the event.
                if getattr(self, "stop_reason", None) is None:
                    self.stop_reason = getattr(self.robot, "_stop_cause", None) or "Scorbot.request_stop"
                self.core.request_stop()
            self._pace()
            now = time.monotonic()
            # Check before refreshing: even a new echo cannot hide a late worker call.
            age = now - self._last_reply_time
            if age > self.core.reply_timeout_s:
                self.core.fail(f"no fresh controller reply for {age:.3f} s "
                               f"(reply timeout {self.core.reply_timeout_s:g} s)")
            # vendor_home.decode_reply / Reply.echo decodes IN byte 0, the echoed
            # message ID on pacing.ID_RING's 1..255 ring (255 -> 1 advances too).
            echo, replayed = decode_reply(reply, now).echo, False
            if 1 <= echo <= ID_RING and echo != self._last_echo:
                self._last_echo, self._last_reply_time = echo, now
                # An echo well behind the newest one means the controller is re-running old setpoints (PL140, PL142:
                # 47 to 49 messages, under MAX_TRUSTED_LAG). A smaller step back must not move the newest echo.
                back = 0 if self._newest_echo is None else (self._newest_echo - echo) % ID_RING
                if not 0 < back <= ID_RING // 2:
                    self._newest_echo = echo
                elif back >= REPLAY_JUMP:
                    replayed = True
                    self.core.fail(f"the controller is re-running old messages: its echo went back {back}, "
                                   f"from {self._newest_echo} to {echo}")
            state = decode_state(reply, connected=True, enabled=None, homed=True, fault=None)
            # A stream starts in Auto; the first teach-on reply ends it through the normal stop path.
            if teach_mode_after(False, reply):
                self.request_stop("teach mode")
            # The controller's collision flag (IN byte 59) on a motor this stream drives: a fault, like
            # the error limit. Another motor's bit (the gripper's move ends against a stop) is not.
            hit = [m for m in collision_motors(reply) if m in self.core.motors]
            if hit:
                self.core.fail(f"the controller's collision flag is set for {', '.join(hit)}")
            measured = {m: signed_count_delta(state.encoder_counts[m], self._home[m])
                        for m in self.core.motors}
            # The setpoint below adds the reply's 24-bit count, so its top byte must agree with the low
            # word `measured` comes from. One corrupt top byte moves the count by 65536 while the low
            # word stays: a fault, never a setpoint (docs/requirements/count-frame.md CT15).
            for m in self.core.motors:
                if state.signed_encoder_counts[m] - self._home_signed[m] != measured[m]:
                    self.core.fail(
                        f"{m}: the reply's count {state.signed_encoder_counts[m]} (top byte "
                        f"{state.encoder_sign_bytes[m]:#04x}) is not the {self._home_signed[m] + measured[m]} "
                        "its low word gives: a corrupt reply, or the motor is past the reach from home; "
                        "no setpoint sent")
                    return (STOP,)
            self.replayed = self.replayed or replayed    # only now are this reply's counts known to be sound
            errors = {m: signed_error_word(state.controller_error_counts[m]) for m in self.core.motors}
            emergency = self._use_emergency_bit and bool(reply[2] & 1)
            # An unreadable echo keeps the previous lag, as vendor_move.run_move does.
            lag = None if sent_id is None else echo_lag(sent_id, reply)
            self._lag = self._lag if lag is None else lag
            step = self.core.step(measured, time.monotonic(), error_counts=errors,
                                  emergency=emergency, lag=self._lag)
            # Trial progress and extrema stay live after the bounded trace fills.
            self.latest_measured = step.measured
            for motor, value in step.measured.items():
                low, high = self.measured_bounds[motor]
                self.measured_bounds[motor] = (min(low, value), max(high, value))
            if len(self.steps) < MAX_STREAM_STEPS:
                self.steps.append({"host_monotonic_ns": time.monotonic_ns(),
                                   "action": step.action, "state": step.state,
                                   "target": step.target, "commanded": step.commanded,
                                   "measured": step.measured, "lead": step.lead})
            else:
                self.dropped_steps += 1
            if step.action != SEND:
                return (step.action,)
            # Absolute setpoints: where the arm is now, plus how far the
            # command is from where the arm is, both in counts from home. The
            # signed count is continuous through zero, so this is home plus the
            # command there. It runs out at the ends of the controller's 24-bit
            # counter (from disassembly, unverified): that is a fault, never a
            # wrapped value (docs/requirements/count-frame.md).
            absolute = tuple(state.signed_encoder_counts[m] + step.commanded[m] - measured[m]
                             for m in self.core.motors)
            if any(not COUNT_MIN <= value <= COUNT_MAX for value in absolute):
                self.core.fail(f"setpoint outside the counter range: {absolute}")
                return (STOP,)
            return (SEND, absolute)
        except Exception as exc:   # the worker thread must never see an exception
            self.core.fail(f"stream step failed: {type(exc).__name__}: {exc}")
            return (STOP,)
