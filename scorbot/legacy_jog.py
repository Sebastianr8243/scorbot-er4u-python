"""The upstream relative jogs of ``Scorbot``, and the calibrated step built on them.

Moved unchanged out of robot.py on 2026-12-31. LeRobot does not use them (it streams, ``stream_control.py``);
``scripts/stream_soak.py`` and the tests do. ``Scorbot`` takes the methods from ``LegacyJogMixin``; they use the
session state, ``_command``, ``_latch_fault``, ``_motion_state``, ``_record`` and the stop events through ``self``.
"""

from dataclasses import asdict
import math
import threading

from . import limits, nominal
from .calibration import signed_count_delta
from .errors import MotionStopped, ScorbotError
from .nominal import vendor_limit_report
from .state import RobotState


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


class LegacyJogMixin:

    _JOG_CODES = {
        "base": (5, 4),
        "shoulder": (6, 7),
        "elbow": (8, 9),
        "wrist_pitch": (10, 11),
        "wrist_roll": (12, 13),
    }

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
                # A stop while a homing step closes or a wrist jog runs stays set for the next check.
                if self._take_late_stop(lambda: not stopped, keep_late=homing or wrist_ok):
                    # Asked for while the move was already being closed: nothing
                    # was cut short. Say so instead of dropping it silently.
                    self._record("stop_too_late", joint=joint)
                if trace is not None:
                    packets, dropped = trace.stop()
                    trace_ok = self._record_after_motion("motion_trace", joint=joint, packets=packets,
                                                         dropped_packets=dropped, failed_calls=trace.failed_calls)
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
