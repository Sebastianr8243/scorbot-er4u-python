"""The arm as a policy sees it: absolute joint degrees in, clamped joint targets out.

``clamp`` is the one safety clamp between any policy and the arm (``examples/policy_loop.py`` and
the LeRobot plugin both use it). ``PolicyArm`` is the small connect / observe / act / close loop
around ``Scorbot.start_stream``, so a LeRobot ``Robot`` needs no motion code of its own. Never run on the arm.

One angle model (issue #291): the vendor's count/angle conversion (``vendor_model``, read from USBC.dll)
in the USNA toolbox's signs (``source_model``), from absolute counts (vendor Home zeroes them). Joints
are base, shoulder, elbow (relative to the upper arm), and with ``wrist=True`` pitch (relative to the
forearm) and roll. At vendor Home: base 0, shoulder about +120.28 (the upper arm 30 degrees back
past vertical), elbow about -95.02, pitch about -88.81, roll 0. Positive base is the vendor's
(+counts read as -degrees); positive shoulder, elbow and pitch lift (toolbox). The elbow motor sets the
forearm's angle to the floor and the wrist motors the gripper's, so holding the elbow while the
shoulder moves turns the elbow motor too, and a motor's lead is checked as well as each joint's.
Travel is guarded by Intelitek's encoder and coupled joint windows after this connection's
vendor Home; zero and signs on our arm are unverified on the arm (lab #287).
"""

from __future__ import annotations

from contextlib import ExitStack
import math
from time import monotonic

from . import limits, nominal, source_model, vendor_gripper
from .calibration import signed_count_delta
from .errors import MotionStopped, ScorbotError
from .gripper import GripperMove
from .streaming import DEFAULT_HOLD_TIMEOUT_S, DEFAULT_PERIOD_S, VENDOR_MAX_SPEED_COUNTS_S

MOTORS = limits.ARM_MOTORS
WRIST_JOINTS = ("pitch", "roll")    # source_model's names; PolicyArm(wrist=True) only
JOINTS = MOTORS + WRIST_JOINTS
LEAD_LIMIT_DEG = 2.0            # the SDK's own lead limit; our targets stay inside LEAD_MARGIN_DEG of it
LEAD_MARGIN_DEG = 1.5           # a target never leads the measured position by more than this
STEP_MAX_DEG = 0.5              # largest delta applied in one call
# ours: act() reuses the preceding observe() only this soon after it (two stream periods); older
# (a slow policy between them) and act() reads fresh, so the lead clamp never uses an old position.
MAX_REUSE_AGE_S = 2 * DEFAULT_PERIOD_S
DEFAULT_SPEED_PCT = 25          # percent of the vendor's MaxSpeed (streaming.VENDOR_MAX_SPEED_COUNTS_S)
# ours: "fixed" is STEP_MAX_DEG per call (the default); "speed" is what the vendor's MaxSpeed
# (vendor: ER4AxN.ini MaxSpeed, via streaming) at speed_pct covers since the previous call.
STEP_LIMITS = ("fixed", "speed")


def speed_step_deg(speed_pct, elapsed_s, per_degree):
    """Per motor, the degrees MaxSpeed x speed_pct covers in ``elapsed_s``. Pure.

    The time counts up to the stream's hold timeout (ours, streaming.DEFAULT_HOLD_TIMEOUT_S: after
    that the stream holds anyway); none, negative or non-finite time is no step. Never above
    LEAD_MARGIN_DEG (ours), so never above the stream's lead limit either. One entry per key of
    ``per_degree``.
    """
    dt = min(elapsed_s, DEFAULT_HOLD_TIMEOUT_S) if math.isfinite(elapsed_s) and elapsed_s > 0 else 0.0
    counts = VENDOR_MAX_SPEED_COUNTS_S * speed_pct / 100 * dt
    return {m: min(LEAD_MARGIN_DEG, counts / abs(per_degree[m])) for m in per_degree}


def _check_speed(speed_pct):
    if isinstance(speed_pct, bool) or not isinstance(speed_pct, (int, float)) \
            or not math.isfinite(speed_pct) or not 1 <= speed_pct <= 100:
        raise ValueError(f"speed_pct must be a number from 1 to 100, not {speed_pct!r}")
    return speed_pct


def clamp(delta_deg, target_deg, measured_deg, *, cap_deg=None, step_max_deg=STEP_MAX_DEG,
          lead_margin_deg=LEAD_MARGIN_DEG, count_guard=None):
    """The new commanded target (degrees) per motor. Pure.

    Motors are base, shoulder, elbow, pitch and roll. ``step_max_deg`` is one number for every motor
    or a mapping with a finite value of at least 0 for each arm motor and each motor of ``target_deg``
    (else ``ValueError``). Each delta is cut to +-step_max_deg, added to the last commanded target, cut to +-cap_deg from
    home, and kept within lead_margin_deg of the measured position. The step limit always wins:
    when feedback jumps or the last target sits past the cap, the target walks back one step at a
    time (the lead and the overshoot only shrink). Unknown motors, non-finite numbers (delta,
    measured or cap) and missing motors are ignored (the motor holds). A non-finite last target
    raises ``ValueError``: holding it would hand it on. ``cap_deg`` is only for legacy
    callers; PolicyArm has no degree cap. When its ``count_guard`` (the vendor windows) refuses
    the frame, each changed joint whose move alone the guard refuses holds at its last target and
    the others move. If the result is still refused (joints that only fail together, such as the
    coupled wrist), the whole frame holds. Held joints are reported as clamped.
    Returns (target, clamped_motors).
    """
    def finite(v):
        return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)

    if isinstance(step_max_deg, dict):
        steps = step_max_deg
        if any(not finite(steps.get(m)) or steps[m] < 0 for m in JOINTS if m in MOTORS or m in target_deg):
            raise ValueError(f"step_max_deg needs a finite step of at least 0 per motor: {steps!r}")
    else:
        steps = dict.fromkeys(JOINTS, step_max_deg)
    out, clamped = dict(target_deg), []
    for motor, asked in (delta_deg or {}).items():
        if motor in JOINTS and not finite(target_deg.get(motor)):
            raise ValueError(f"last target for {motor} is not a finite number: {target_deg.get(motor)!r}")
        if motor not in JOINTS or not all(finite(v) for v in (asked, measured_deg.get(motor))) \
                or (cap_deg is not None and (not finite(cap_deg) or cap_deg < 0)):
            clamped.append(motor)
            continue
        base, step_max_deg = target_deg[motor], steps[motor]
        step = max(-step_max_deg, min(step_max_deg, asked))
        cap = math.inf if cap_deg is None else cap_deg
        wanted = max(-cap, min(cap, base + step))
        lo, hi = measured_deg[motor] - lead_margin_deg, measured_deg[motor] + lead_margin_deg
        wanted = max(lo, min(hi, wanted))
        # One allowed range that always holds the last target: one step from it, never further past the cap.
        lo = max(base - step_max_deg, min(-cap, base))
        hi = min(base + step_max_deg, max(cap, base))
        wanted = max(lo, min(hi, wanted))
        if abs(wanted - (target_deg[motor] + asked)) > 1e-9:
            clamped.append(motor)
        out[motor] = wanted
    if count_guard is not None and count_guard(out):
        changed = [m for m in out if out[m] != target_deg[m]]
        held = [m for m in changed if count_guard({**target_deg, m: out[m]})]
        out.update({m: target_deg[m] for m in held})
        if not held or count_guard(out):
            held, out = changed, dict(target_deg)
        clamped.extend(m for m in held if m not in clamped)
    return out, clamped


def joint_angles(counts) -> dict[str, float]:
    """The five joints' absolute degrees (``source_model``) for the five motors' absolute counts. Pure."""
    return source_model.angles_from_counts(counts)


def motor_counts(angles) -> dict[str, int]:
    """The five motors' absolute counts for joint degrees, to the nearest count; joints left out are at
    their home angle. The inverse of ``joint_angles`` (the wrist motors to a count when their difference
    is odd). Pure."""
    return source_model.counts_from_angles({**source_model.HOME_ANGLES, **angles}, nearest=True)


def motor_lead_problem(counts, measured, margin_deg=LEAD_MARGIN_DEG) -> str | None:
    """Whether target ``counts`` lead the ``measured`` counts by more than ``margin_deg`` of any motor's own
    axis (a count of rounding allowed). The wrist motors are judged together, as the stream does: pitch is
    half their difference and roll half their sum, so both stay within the margin exactly when |m1| + |m2|
    stays within the margin in counts of the pair (two wrist motor counts per degree). Pure."""
    per = source_model.COUNTS_PER_DEGREE
    lead = {m: counts[m] - measured[m] for m in counts}
    far = [m for m in lead if m in MOTORS and abs(lead[m]) > margin_deg * per[m] + 1]
    if all(m in lead for m in limits.WRIST_MOTORS) and \
            abs(lead["wrist_motor_1"]) + abs(lead["wrist_motor_2"]) > margin_deg * 2 * per["wrist_motor_1"] + 2:
        far.append("wrist")
    return f"target leads the measured {', '.join(far)} past {margin_deg:g} degrees" if far else None


def stop_stream_and_move_gripper(robot, stream, direction: str):
    """End ``stream`` (slowed to rest), then move the vendor gripper. Returns (stopped state, GripperMove).

    The first half of the grasp path: ``PolicyArm`` (so the LeRobot plugin) and
    ``examples/policy_loop.py --grip-at`` both run it, then start a new stream with ``resume=True``
    from wherever the arm stopped (issue #209; unverified on the arm). Needs this connection's
    vendor Home. A stop asked for before or during the close ends it before the jaw moves.
    """
    if not (robot._homed and robot._gripper_homed):
        raise ScorbotError("Home the arm before moving the gripper (vendor_home)")
    state = stream.close()
    # Ending a stream consumes the session stop; keep it from starting the jaw instead.
    if stream.core._stop_requested:
        raise MotionStopped("A stop was requested; the gripper was not moved", state=state, started=False)
    result = robot.move_gripper(direction)
    # A clean close left a resume point and a gripper move keeps it; a stop, pendant Abort, emergency or
    # fault during the move clears it. A stop too late to end the jaw is logged stop_too_late and its event
    # cleared, so without this check a stream near home would start fresh and go on.
    with robot._stop_lock:
        stopped = robot._stream_resume_from is None
    if stopped:
        raise MotionStopped("A stop was requested during the gripper move; the stream was not resumed",
                            state=result.state)
    return state, result


class PolicyArm:
    """``connect()``, then ``observe()`` and ``act()`` at your own rate, then ``close()``.

    ``robot`` is an unconnected ``Scorbot`` or ``SimulatedScorbot``. ``act`` takes absolute targets
    in joint degrees (module docstring) for any of base, shoulder, elbow (and pitch, roll with ``wrist=True``,
    opt-in: the wrist is coupled and unmeasured), and moves the stream toward them by at
    most ``STEP_MAX_DEG`` per call (``step_limit="fixed"``, the default) or, opt-in with
    ``step_limit="speed"``, by what MaxSpeed at ``speed_pct`` covers since the previous call
    (``speed_step_deg``). Call it at least every 0.5 s or the stream holds in place.
    Needs the ``planning`` extra (Ruckig). ``simulate=False`` runs are the caller's to supervise.
    """

    def __init__(self, robot, *, speed_pct: float = DEFAULT_SPEED_PCT,
                 step_limit: str = "fixed", wrist: bool = False):
        if not isinstance(step_limit, str) or step_limit not in STEP_LIMITS:
            raise ValueError(f"step_limit must be one of {STEP_LIMITS}, not {step_limit!r}")
        if not isinstance(wrist, bool):
            raise ValueError("wrist must be True or False")
        self.robot, self.step_limit = robot, step_limit
        self.wrist = wrist
        self.joints = JOINTS if wrist else MOTORS
        self.speed_pct = _check_speed(speed_pct)
        self._stack: ExitStack | None = None
        self._stream = None
        self._seen: dict[str, float] | None = None    # the last observe(), until one act() uses it
        self.counts_seen: dict[str, int] = {}    # the last observe()'s five motor counts from home
        self._seen_at = 0.0

    def set_speed(self, speed_pct: float) -> None:
        """Change the speed (percent of the vendor's MaxSpeed, 1 to 100), live if connected."""
        speed_pct = _check_speed(speed_pct)
        if self._stream is not None:
            self._stream.set_speed(speed_pct / 100)
            self._last_act = monotonic()    # the speed step never charges earlier time at the new speed
        self.speed_pct = speed_pct

    @property
    def is_connected(self) -> bool:
        return self._stack is not None

    def _require_connected(self) -> None:
        if self._stack is None:
            raise ConnectionError("PolicyArm is not connected")

    def connect(self) -> None:
        """Connect, enable, home with ``Scorbot.vendor_home`` (moves the wrist, closes the gripper), stream."""
        if self._stack is not None:
            raise RuntimeError("already connected")
        with ExitStack() as stack:           # any failure below unwinds what was opened
            stack.enter_context(self.robot)  # connects; leaving disconnects
            self._refuse_teach_mode()        # before enable, and again before home moves the arm
            self.robot.enable()
            stack.callback(self._disable)
            self._refuse_teach_mode()
            self.robot.vendor_home()
            # The stream measures from the session home vendor Home recorded; a second read here
            # could differ by the counts the arm settled in between.
            self._home = dict(self.robot._home_counts)
            self._home_abs = {m: signed_count_delta(self._home[m], 0) for m in limits.RECORDED_MOTORS}
            self._streamed = MOTORS + (limits.WRIST_MOTORS if self.wrist else ())
            # The speed step's counts per degree. A wrist motor moves this much for a degree of
            # pitch and as much again for a degree of roll, so each gets half its speed.
            self._step_per_degree = {**{m: source_model.COUNTS_PER_DEGREE[m] for m in MOTORS}, **{
                j: 2 * source_model.COUNTS_PER_DEGREE["wrist_motor_1"] for j in self.joints[3:]}}
            self._start_stream()
            stack.push(self._exit_stream)
            home = joint_angles(self._home_abs)
            self.target = {j: home[j] for j in self.joints}
            self.gripper = 0.0               # vendor Home closes the jaw
            self._stack = stack.pop_all()

    def _refuse_teach_mode(self) -> None:
        if self.robot.get_state().teach_mode:
            raise ScorbotError("The teach pendant is in teach mode; switch it to Auto before connecting")

    def _start_stream(self, *, resume: bool = False) -> None:
        self._stream = self.robot.start_stream(
            travel_cap_deg=None, lead_limit_deg=LEAD_LIMIT_DEG,
            speed_fraction=self.speed_pct / 100, wrist=self.wrist, resume=resume)
        self._last_act = monotonic()

    def _exit_stream(self, kind, value, traceback):
        # Gripper calls replace the stream; unwind the current one, including on exceptions.
        return self._stream.__exit__(kind, value, traceback)

    def open_gripper(self) -> GripperMove:
        """Stop the joint stream, open with the vendor gripper, then resume streaming.

        Blocking; needs this connection's vendor Home. Returns measured counts and full_travel,
        not a force or object measurement. On failure the stream stays ended; close and reconnect.
        Physical-arm behaviour is unverified.
        """
        return self._move_gripper("open")

    def close_gripper(self) -> GripperMove:
        """Close with the vendor gripper; same blocking checks and result as ``open_gripper``."""
        return self._move_gripper("close")

    def set_gripper(self, pct) -> float:
        """Binary jaw from a 0 (closed) .. 100 (open) request; return the value applied (0.0 or 100.0).

        Below 50 closes, 50 or more opens. Unchanged, or not a finite number: nothing moves (hold).
        A change is a blocking ``open_gripper``/``close_gripper`` (stream paused and restarted), so the
        caller's loop stalls for the move. Compared with the last value applied, not the measured jaw: a
        jaw stopped by an object is not re-commanded every call. Physical-arm behaviour is unverified.
        """
        self._require_connected()
        if isinstance(pct, bool) or not isinstance(pct, (int, float)) or not math.isfinite(pct):
            return self.gripper
        want = 100.0 if pct >= 50 else 0.0
        if want != self.gripper:
            self._move_gripper("open" if want else "close")
        return self.gripper

    def _move_gripper(self, direction: str) -> GripperMove:
        self._require_connected()
        _, result = stop_stream_and_move_gripper(self.robot, self._stream, direction)
        self.gripper = 100.0 if direction == "open" else 0.0     # open_gripper/close_gripper too
        self._start_stream(resume=True)
        self._seen = None       # a reading from before the move is stale; act() must read again
        return result

    def _disable(self) -> None:
        try:
            self.robot.disable()    # not an emergency stop
        except Exception:
            pass                    # the session is already faulted or gone

    def observe(self, *, gripper: bool = False) -> dict[str, float]:
        """Absolute joint degrees, measured. ``gripper=True`` adds ``"gripper"``: the jaw in percent open,
        ``100 x count / RangeEnc`` (``GetJaw``: 2857 counts is 57 %), from the same reading.

        Each call waits for a controller reply newer than the last read. The next ``act()`` clamps
        against this reading instead of waiting for another one, if it comes within
        ``MAX_REUSE_AGE_S`` of the controller reply.
        """
        self._require_connected()
        self._seen = None
        state = self.robot._motion_state()      # latches the session if feedback is unavailable
        counts = state.encoder_counts
        self.counts_seen = {m: signed_count_delta(counts[m], self._home[m]) for m in source_model.MOTORS}
        angles = joint_angles({m: self._home_abs[m] + self.counts_seen[m] for m in source_model.MOTORS})
        seen = {j: angles[j] for j in self.joints}
        arrived = state.host_monotonic_ns     # when the reply arrived; none and act() never reuses it
        self._seen, self._seen_at = dict(seen), -math.inf if arrived is None else arrived / 1e9
        if gripper:
            seen["gripper"] = 100 * state.signed_encoder_counts["gripper"] / vendor_gripper.RANGE_ENC
        return seen

    def jaw(self) -> tuple[int, int]:
        """The jaw the way the DLL's ``GetJaw`` reports it: whole percent open and whole mm, from a fresh
        reading of the gripper count (``vendor_gripper.jaw_reading``, LEDGER PL101; 2857 counts is 57 % and
        40 mm). Read only: sends nothing but the usual state request. Unverified on the arm."""
        self._require_connected()
        state = self.robot._motion_state()      # latches the session if feedback is unavailable
        return vendor_gripper.jaw_reading(state.signed_encoder_counts["gripper"])

    def act(self, goal_deg: dict) -> dict[str, float]:
        """Move toward ``goal_deg`` (absolute joint degrees); return the target now commanded.

        Raises ``StreamRefused`` if the stream has faulted or ended. Bad values hold their motor.
        Clamps against the reading of the ``observe()`` just before it, used once and only within
        ``MAX_REUSE_AGE_S``; otherwise it reads a fresh one. One controller wait per frame when act
        follows observe promptly.
        """
        self._require_connected()
        delta = {m: g - self.target[m] if isinstance(g, (int, float)) and not isinstance(g, bool)
                 else math.nan for m, g in goal_deg.items() if m in self.target}
        measured, self._seen = self._seen, None
        if measured is None or monotonic() - self._seen_at > MAX_REUSE_AGE_S:
            self.observe()
            measured, self._seen = self._seen, None
        elif self.robot._fault:      # latched since that reading: refuse as a fresh read would
            raise ScorbotError(f"Controller is faulted: {self.robot._fault}")
        if not (self.robot._homed and self.robot._gripper_homed):
            raise ScorbotError("Home the arm before acting (vendor_home)")
        if self.step_limit == "speed":
            now = monotonic()
            step = speed_step_deg(self.speed_pct, now - self._last_act, self._step_per_degree)
            self._last_act = now
            target, _ = clamp(delta, self.target, measured, count_guard=self._target_problem,
                              step_max_deg=step)
        else:
            target, _ = clamp(delta, self.target, measured, count_guard=self._target_problem)
        counts = self._target_counts(target)
        self._stream.set_target(counts)
        self.target = target
        return dict(self.target)

    def _target_counts(self, target):
        """The streamed motors' counts from home for a target in joint degrees."""
        counts = motor_counts(target)
        return {m: counts[m] - self._home_abs[m] for m in self._streamed}

    def _vendor_target_problem(self, target):
        delta = self._target_counts(target)
        return nominal.vendor_limit_problem({
            m: self._home_abs[m] + delta.get(m, 0) for m in limits.RECORDED_MOTORS})

    def _target_problem(self, target):
        # Each joint's lead is clamped in degrees; a coupled motor (the elbow follows the shoulder, the
        # wrist both) could still lead by their sum, so the frame is held then too.
        return self._vendor_target_problem(target) or motor_lead_problem(
            self._target_counts(target), self.counts_seen)

    def close(self) -> None:
        """Slow to rest, motors off, disconnect. Safe to call twice."""
        stack, self._stack, self._seen = self._stack, None, None
        if stack is not None:
            stack.close()
