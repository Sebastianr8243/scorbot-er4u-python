"""Vendor travel guards, offline frames and a simulated vendor Home only."""

from contextlib import ExitStack
from importlib.util import find_spec
import math
from types import SimpleNamespace
from unittest import mock

import pytest

from scorbot import ScorbotError, SimulatedScorbot, nominal, policy_arm, source_model, vendor_model
from scorbot.calibration import signed_count_delta
from scorbot.policy_arm import JOINTS, PolicyArm, clamp, joint_angles, motor_counts

HOME = source_model.HOME_ANGLES


def arm_frames(home=None):
    # Absolute toolbox degrees (issue #291); no worker, USB or arm. The arm follows every target at once.
    arm = PolicyArm(SimpleNamespace(_fault=None, _homed=True, _gripper_homed=True))
    arm._stack = ExitStack()
    arm._home = dict.fromkeys((*vendor_model.MOTORS, "gripper"), 0)
    arm._home.update({m: v % 65535 for m, v in (home or {}).items()})
    arm._home_abs = {m: signed_count_delta(arm._home[m], 0) for m in vendor_model.MOTORS}
    arm._streamed = vendor_model.MOTORS
    arm.joints = JOINTS
    arm.wrist = True
    angles = joint_angles(arm._home_abs)
    arm.target = {j: angles[j] for j in JOINTS}
    arm._stream = mock.Mock()

    def observe():
        arm._seen, arm.counts_seen = dict(arm.target), arm._target_counts(arm.target)
    arm.observe = observe
    return arm


def counts(arm):
    return motor_counts(arm.target)


def vendor_degrees(arm):
    return {j: math.degrees(v) for j, v in
            vendor_model.counts_to_joints(counts(arm).values()).items()}


def walk(arm, goal, frames=1200):
    for _ in range(frames):
        before = dict(arm.target)
        arm.act(goal)
        assert all(abs(arm.target[j] - before[j]) <= policy_arm.STEP_MAX_DEG + 1e-9 for j in JOINTS)
    return arm.target


def test_base_reaches_vendor_plus_170_beyond_two_degrees():
    arm = arm_frames()
    # Policy base is the vendor's, sign included.
    assert walk(arm, {"base": 170.0})["base"] == 170.0
    assert vendor_degrees(arm)["base"] == pytest.approx(170, abs=0.01)


def test_base_past_174_holds_only_the_base_at_the_last_allowed_step():
    arm = arm_frames()
    walk(arm, {"base": 180})
    assert 173 < vendor_degrees(arm)["base"] <= 174
    before = dict(arm.target)
    assert arm.act({"base": 180, "roll": 0.1}) == {**before, "roll": 0.1}


def test_encoder_box_binds_even_when_joint_angles_allow_more():
    arm = arm_frames()
    walk(arm, {"roll": 570})
    assert 14980 <= counts(arm)["wrist_motor_1"] <= 15000
    assert 360 < vendor_degrees(arm)["roll"] < 570


def test_roll_vendor_window_binds_independently_of_encoder_box():
    arm = arm_frames()
    walk(arm, {"pitch": HOME["pitch"] + 45, "roll": 600}, frames=1300)
    assert 569 < vendor_degrees(arm)["roll"] <= 570
    assert counts(arm)["wrist_motor_1"] < 15000
    assert abs(vendor_degrees(arm)["pitch"]) < 113


def test_shoulder_upward_room_uses_vendor_window():
    arm = arm_frames()
    walk(arm, {"shoulder": 140})
    assert -124 <= vendor_degrees(arm)["shoulder"] < -123.5
    assert 123.5 < arm.target["shoulder"] <= 124
    # The opposite side admits the vendor's +31 (toolbox -31), beyond the USNA -28.28. The elbow turns
    # back as the shoulder goes, so the forearm keeps its angle to the floor and only the shoulder binds.
    arm = arm_frames()
    walk(arm, {"shoulder": -40, "elbow": HOME["elbow"] + HOME["shoulder"] + 40})
    assert 30.5 < vendor_degrees(arm)["shoulder"] <= 31


def test_absolute_session_home_counts_are_included():
    arm = arm_frames({"base": -24000})
    assert arm.target["base"] == pytest.approx(169.15, abs=0.02)       # -24000 counts (one's complement) at the session home
    walk(arm, {"base": 180})
    assert 173 < vendor_degrees(arm)["base"] <= 174
    assert 173 < arm.target["base"] <= 174


def test_elbow_at_its_window_holds_alone_and_is_reported_clamped():
    arm = arm_frames()
    walk(arm, {"elbow": -170})
    assert 159 < vendor_degrees(arm)["elbow"] <= 160
    before = dict(arm.target)
    new, held = clamp({"elbow": -0.5, "base": 0.1}, before, before,
                      count_guard=arm._vendor_target_problem)
    assert new == {**before, "base": 0.1}
    assert held == ["elbow"]


def test_shoulder_past_its_window_holds_while_the_base_moves():
    arm = arm_frames()
    walk(arm, {"shoulder": HOME["shoulder"] + 3.5})        # 3.7 degrees of room back from home
    before = dict(arm.target)
    new, held = clamp({"shoulder": 0.5, "base": 0.5}, before, before,
                      count_guard=arm._vendor_target_problem)
    assert new == {**before, "base": 0.5}
    assert held == ["shoulder"]


def test_a_refused_combination_of_allowed_single_moves_holds_the_whole_frame():
    before = dict.fromkeys(JOINTS, 0.0)
    both_up = lambda t: t["base"] > 0 and t["elbow"] > 0  # noqa: E731
    new, held = clamp({"base": 0.5, "elbow": 0.5, "shoulder": 0}, before, before,
                      count_guard=both_up)
    assert new == before
    assert set(held) == {"base", "elbow"}



def test_holding_the_refused_joint_falls_back_to_the_whole_frame_if_the_rest_is_still_refused():
    before = dict.fromkeys(JOINTS, 0.0)
    guard = lambda t: t["shoulder"] > 0 or (t["base"] > 0 and t["elbow"] > 0)  # noqa: E731
    new, held = clamp({"base": 0.5, "elbow": 0.5, "shoulder": 0.5}, before, before,
                      count_guard=guard)
    assert new == before
    assert set(held) == {"base", "elbow", "shoulder"}

def test_w2_replay_base_and_elbow_follow_while_shoulder_holds_at_its_window():
    # #281: teleop asks shoulder 5 back with the shoulder at its vendor window; base and elbow froze.
    # 3.5 degrees from home (402 counts in the old legacy scale, 397 in the vendor's).
    arm = arm_frames()
    walk(arm, {"base": 10, "shoulder": HOME["shoulder"] + 3.5})
    assert arm.target["base"] == 10
    walk(arm, {"base": 0, "shoulder": HOME["shoulder"] + 5, "elbow": HOME["elbow"] - 5}, frames=60)
    assert arm.target["base"] == 0
    assert arm.target["elbow"] == pytest.approx(HOME["elbow"] - 5)
    assert arm.target["shoulder"] == pytest.approx(HOME["shoulder"] + 3.5)
    assert counts(arm)["shoulder"] == 397


def test_act_refuses_before_connect_or_after_home_is_invalidated():
    arm = PolicyArm(SimpleNamespace())
    with pytest.raises(ConnectionError):
        arm.act({"base": 1})
    arm = arm_frames()
    arm.robot._homed = False
    with pytest.raises(ScorbotError, match="[Hh]ome"):
        arm.act({"base": 1})
    arm._stream.set_target.assert_not_called()


@pytest.mark.skipif(not find_spec("ruckig"), reason="needs the planning extra")
@pytest.mark.parametrize("wrist", [False, True])
def test_policy_stream_checks_vendor_windows_on_targets_and_setpoints(tmp_path, wrist):
    arm = PolicyArm(SimulatedScorbot(log_path=tmp_path / "sim.jsonl"), wrist=wrist)
    arm.connect()
    try:
        core = arm._stream.core
        target = dict.fromkeys(core.motors, 0)
        # +170 vendor base and roll over 360, including the held wrist on arm-only streams.
        target["base"] = -24122
        if wrist:
            target.update(wrist_motor_1=12000, wrist_motor_2=12000)
        assert core._pose_check(target) is None
        assert core.bounds["base"] == (-25000, 20000)
        assert core._pose_check({**target, "base": -24800}) is not None
        assert core._pose_check({**target, "base": -25001}) is not None
        # Use the core's public refusal path without submitting any large valid target to the worker.
        from scorbot.streaming import StreamRefused
        with pytest.raises(StreamRefused):
            arm._stream.set_target({"base": -24800})
        assert core._target == dict.fromkeys(core.motors, 0)
    finally:
        arm.close()


def test_all_encoder_axes_and_coupled_pitch_use_vendor_conversion():
    zero = dict.fromkeys((*vendor_model.MOTORS, "gripper"), 0)
    for motor, limit in nominal.VENDOR_ENCODER_SOFT_LIMITS.items():
        for outside in (limit.minimum - 1, limit.maximum + 1):
            assert "EncLimit" in nominal.vendor_limit_problem({**zero, motor: outside})
    # Each count is in the encoder box, but their differential exceeds the joint pitch window.
    assert "pitch" in nominal.vendor_limit_problem({**zero, "wrist_motor_1": 14000,
                                                    "wrist_motor_2": -14000})
