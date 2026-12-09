"""Fallback B for LeRobot: the arm through tools/usbc_server, where the vendor USBC.dll does its own Home and joint
moves (``docs/requirements/arm-api.md`` A14). The same observe / act / gripper / close surface and the same degrees
as ``PolicyArm`` (degrees from home, from encoder counts; the DLL zeroes its encoders at Home), so data and policies
carry over. Each action is one blocking ``move_joints`` point move, clamped to ``step_deg`` per joint from the last
reading, so it is slower and coarser than Stack 2's stream. The gripper is fully open or closed. Unverified on the arm.
"""

from __future__ import annotations

import math

from . import limits, nominal, vendor_gripper, vendor_model
from .bridge import Arm, ArmError
from .policy_arm import JOINTS, MOTORS, clamp, wrist_counts, wrist_degrees
from .source_model import MOTORS as ENCODER_MOTORS

DEFAULT_STEP_DEG = 5.0      # ours: per joint per action; the server refuses more than 10 degrees (MAX_JOINT_STEP_MDEG)


def _counts_per_degree():
    """The arm motors' counts per degree exactly as ``PolicyArm`` takes them (``Scorbot._counts_per_degree``)."""
    from .robot import Scorbot

    robot = Scorbot()
    return {m: robot._counts_per_degree(m) for m in MOTORS}


class DllPolicyArm:
    joints = JOINTS

    def __init__(self, arm_factory=Arm, *, step_deg: float = DEFAULT_STEP_DEG):
        if isinstance(step_deg, bool) or not isinstance(step_deg, (int, float)) or not 0 < step_deg <= 10:
            raise ValueError("step_deg must be above 0 and at most 10 degrees")
        self._factory, self.step_deg = arm_factory, float(step_deg)
        self._arm: Arm | None = None
        self.gripper: float | None = None
        self._per_degree = _counts_per_degree()
        self.counts_seen = {}

    def connect(self) -> None:
        """Connect to the running server, which must have homed this session (it homes at start with --online)."""
        if self._arm is not None:
            raise RuntimeError("already connected")
        arm = self._factory()
        try:
            if not arm.ping().get("homed"):
                raise ArmError("the arm server has not homed this session; restart it without --no-home")
            self._arm = arm
            seen = self.observe()
            self.target = {j: seen[j] for j in self.joints}
            self.gripper = None             # unknown until the first set_gripper commands it
        except BaseException:
            self._arm = None
            arm.close()
            raise

    def _require_connected(self):
        if self._arm is None:
            raise ArmError("not connected")

    def observe(self, *, gripper: bool = False) -> dict[str, float]:
        """Degrees from home from the DLL's encoder array; ``gripper=True`` adds percent open (GetJaw's formula)."""
        self._require_connected()
        encoder = list(self._arm.where().encoder)
        if len(encoder) < 6:
            raise ArmError(f"the server sent no encoder array: {encoder!r}")
        self.counts_seen = {m: int(encoder[i]) for i, m in enumerate(ENCODER_MOTORS)}
        seen = {m: self.counts_seen[m] / self._per_degree[m] for m in MOTORS}
        seen.update(wrist_degrees({m: self.counts_seen[m] for m in limits.WRIST_MOTORS}))
        if gripper:
            seen["gripper"] = 100 * encoder[5] / vendor_gripper.RANGE_ENC
        return seen

    def _target_counts(self, target):
        counts = {m: round(target[m] * self._per_degree[m]) for m in MOTORS}
        counts.update(wrist_counts(target["pitch"], target["roll"]))
        return counts

    def act(self, goal_deg: dict) -> dict[str, float]:
        """Move toward ``goal_deg`` (absolute degrees from home) by one point move; return the target commanded.
        Bad values hold their joint; a frame outside the vendor windows is refused whole (``clamp``)."""
        self._require_connected()
        delta = {j: g - self.target[j] if isinstance(g, (int, float)) and not isinstance(g, bool)
                 else math.nan for j, g in goal_deg.items() if j in self.target}
        measured = self.observe()
        target, _ = clamp(delta, self.target, measured, step_max_deg=self.step_deg, lead_margin_deg=self.step_deg,
                          count_guard=lambda t: nominal.vendor_limit_problem(self._target_counts(t)))
        if target != self.target:
            counts = self._target_counts(target)
            radians = vendor_model.counts_to_joints([counts[m] for m in ENCODER_MOTORS])
            # the DLL's millidegrees: SetJoints multiplies by pi/180000 (vendor_move.MILLIDEGREE_RADIANS, not imported: opt-in)
            self._arm.move_joints([round(math.degrees(radians[j]) * 1000) for j in vendor_model.JOINTS])
            self.target = target
        return dict(self.target)

    def set_gripper(self, pct) -> float:
        """Below 50 closes, 50 or more opens (OpenGripper/CloseGripper); unchanged or not a number: hold."""
        self._require_connected()
        if isinstance(pct, bool) or not isinstance(pct, (int, float)) or not math.isfinite(pct):
            return self.gripper if self.gripper is not None else 0.0
        want = 100.0 if pct >= 50 else 0.0
        if want != self.gripper:
            self._arm.gripper(open=bool(want))
            self.gripper = want
        return self.gripper

    def close(self) -> None:
        """Ask the server to stop, then disconnect; the server keeps its homed session. Safe to call twice."""
        arm, self._arm = self._arm, None
        if arm is None:
            return
        try:
            arm.stop()
        finally:
            arm.close()
