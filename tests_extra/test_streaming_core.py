"""scorbot.streaming.StreamCore: the streaming logic on its own, no USB, no robot.

Each test names the requirement it covers (R1-R12 in
specs/2026-10-04-streaming-driver-requirements.md (in git history)).
"""

import importlib.util
import random
import unittest

HAS_RUCKIG = importlib.util.find_spec("ruckig") is not None
PERIOD = 0.024
CAP = {"base": 1400.0, "shoulder": 1100.0, "elbow": 1100.0}
LEAD = {"base": 300.0, "shoulder": 300.0, "elbow": 300.0}
ZERO = {"base": 0, "shoulder": 0, "elbow": 0}


def make(**kwargs):
    from scorbot.streaming import StreamCore
    settings = {"travel_cap": CAP, "lead_limit": LEAD, "period_s": PERIOD}
    settings.update(kwargs)
    return StreamCore(dict(settings.pop("start", ZERO)), **settings)


class Arm:
    """A perfect follower by default; ``follow`` < 1 lags, ``stuck`` does not move."""

    def __init__(self, follow=1.0, stuck=False):
        self.counts = dict(ZERO)
        self.follow, self.stuck = follow, stuck

    def apply(self, commanded):
        if not self.stuck:
            for motor, value in commanded.items():
                self.counts[motor] += round((value - self.counts[motor]) * self.follow)


def run(core, arm, steps, start=0, on_step=None):
    """Drive ``steps`` periods; return the Step records."""
    records = []
    for index in range(start, start + steps):
        now = index * PERIOD
        if on_step:
            on_step(index, now)
        step = core.step(arm.counts, now)
        records.append(step)
        if step.action == "send":
            arm.apply(step.commanded)
        if step.action in ("stop", "end"):
            break
    return records


def keep_alive(core, target):
    return lambda index, now: core.set_target(target, now)


@unittest.skipUnless(HAS_RUCKIG, "ruckig not installed (pip install .[planning])")
class StreamCoreTests(unittest.TestCase):
    def test_r1_reaches_a_target_and_holds_it(self):
        core, arm = make(), Arm()
        target = {"base": 142, "shoulder": -60, "elbow": 30}
        records = run(core, arm, 200, on_step=keep_alive(core, target))
        self.assertEqual(records[-1].commanded, target)
        self.assertEqual(arm.counts, target)
        self.assertEqual({r.action for r in records}, {"send"})

    def test_r1_a_new_target_mid_move_bends_the_motion_without_stopping(self):
        core, arm = make(), Arm()
        first, second = {"base": 600}, {"base": -300}
        records = run(core, arm, 12, on_step=keep_alive(core, first))
        moving = records[-1].commanded["base"]
        self.assertGreater(moving, 0)
        self.assertLess(moving, 600)
        records += run(core, arm, 300, start=12, on_step=keep_alive(core, second))
        positions = [r.commanded["base"] for r in records]
        self.assertEqual(positions[-1], -300)
        # it keeps moving through the change: no repeated position right after it
        self.assertNotEqual(positions[12], positions[13])
        self.assertGreater(max(positions), moving - 1)     # coasts on a little, then turns
        self.assertLess(max(positions), 600)

    def test_r2_every_step_respects_speed_acceleration_and_jerk(self):
        from scorbot.streaming import prior_limits
        limits = prior_limits()
        rng = random.Random(5)
        core, arm = make(), Arm()
        target = dict(ZERO)

        def retarget(index, now):
            if index % 9 == 0:
                for motor in target:
                    target[motor] = rng.randint(-1000, 1000)
            core.set_target(target, now)

        records = run(core, arm, 600, on_step=retarget)
        self.assertEqual(len(records), 600, core.fault)
        self.assertEqual({r.action for r in records}, {"send"}, core.fault)
        for motor in ZERO:
            positions = [r.commanded[motor] for r in records]
            velocity = [(b - a) / PERIOD for a, b in zip(positions, positions[1:])]
            acceleration = [(b - a) / PERIOD for a, b in zip(velocity, velocity[1:])]
            self.assertLessEqual(max(map(abs, velocity)), limits.max_velocity + 1e-9)
            # Acceleration and jerk allow for count rounding per sample.
            self.assertLessEqual(max(map(abs, acceleration)),
                                 limits.max_acceleration + 2 / PERIOD ** 2)
            jerk = [(b - a) / PERIOD for a, b in zip(acceleration, acceleration[1:])]
            self.assertLessEqual(max(map(abs, jerk)), limits.max_jerk + 4 / PERIOD ** 3)

    def test_r2_reversing_while_accelerating_keeps_planning(self):
        # Ruckig 0.19.4 on arm64 macOS failed on the elbow at the first reversal step.
        core, arm = make(), Arm()
        core.set_target({"base": 337, "shoulder": -755, "elbow": 655}, 0.0)
        run(core, arm, 9)
        target = {"base": -230, "shoulder": 134, "elbow": -325}
        records = run(core, arm, 100, start=9, on_step=keep_alive(core, target))
        self.assertEqual({r.action for r in records}, {"send"}, core.fault)
        self.assertEqual(arm.counts, target)

    def test_r6_a_planner_exception_latches_a_fault_without_another_setpoint(self):
        from unittest.mock import Mock
        from ruckig import RuckigError
        core = make()
        core._otg = Mock()
        core._otg.update.side_effect = RuckigError("error in step 1")
        step = core.step(ZERO, 0.0)
        self.assertEqual(step.action, "stop")
        self.assertEqual(step.state, "faulted")
        self.assertIn("error in step 1", step.fault)
        self.assertEqual(core.step(ZERO, PERIOD).action, "stop")
        core._otg.update.assert_called_once()

    def test_r3_r6_an_arm_that_does_not_follow_stops_the_stream_with_a_fault(self):
        core, arm = make(), Arm(stuck=True)
        records = run(core, arm, 400, on_step=lambda i, now: core.state == "tracking"
                      and core.set_target({"base": 1000}, now))
        last = records[-1]
        self.assertEqual(last.action, "stop")
        self.assertEqual(core.state, "faulted")
        self.assertIn("not following", core.fault)
        # Nothing sent led the arm by more than the allowance: the limit plus LEAD_TIME_S at the commanded speed
        # (ST10, 2026-12-12), and the stream's speed never passes its top speed.
        from scorbot.streaming import LEAD_TIME_S, prior_limits
        bound = LEAD["base"] + LEAD_TIME_S * prior_limits().max_velocity
        sent = [r for r in records if r.action == "send"]
        self.assertTrue(sent)
        self.assertLessEqual(max(abs(r.commanded["base"] - r.measured["base"]) for r in sent), bound)
        self.assertLessEqual(max(abs(r.lead["base"]) for r in records), bound)
        self.assertEqual(core.step(arm.counts, 99.0).action, "stop")

    def test_r4_target_outside_the_travel_cap_is_refused_and_changes_nothing(self):
        from scorbot.streaming import StreamRefused
        core, arm = make(), Arm()
        run(core, arm, 5, on_step=keep_alive(core, {"base": 100}))
        with self.assertRaises(StreamRefused):
            core.set_target({"base": 1401}, 1.0)
        with self.assertRaises(StreamRefused):
            core.set_target({"base": 50, "shoulder": -1101}, 1.0)
        records = run(core, arm, 200, start=5, on_step=keep_alive(core, {"base": 100}))
        self.assertEqual(records[-1].commanded, {"base": 100, "shoulder": 0, "elbow": 0})

    def test_r4_a_joint_limit_nearer_than_the_cap_is_the_bound_on_that_side(self):
        # The shoulder has only a few degrees of travel above home.
        core, arm = make(window={"shoulder": (-1100.0, 420.0)}), Arm()
        from scorbot.streaming import StreamRefused
        with self.assertRaises(StreamRefused) as caught:
            core.set_target({"shoulder": 500}, 0.0)
        self.assertIn("420", str(caught.exception))
        core.set_target({"shoulder": 420}, 0.0)
        core.set_target({"shoulder": -1000}, 0.0)          # the other side keeps the cap
        records = run(core, arm, 400, on_step=keep_alive(core, {"shoulder": 420}))
        self.assertEqual(records[-1].commanded["shoulder"], 420)
        self.assertIsNone(core.fault)
        with self.assertRaises(StreamRefused):
            make(start={"base": 0, "shoulder": 500, "elbow": 0},
                 window={"shoulder": (-1100.0, 420.0)})

    def test_r4_a_pose_check_refuses_targets_that_break_it_and_changes_nothing(self):
        # A joint can be inside the window of its own count and still be past a
        # limit because of another motor: the check sees all three counts.
        from scorbot.streaming import StreamRefused

        def check(counts):
            return "elbow past its limit" if counts["elbow"] > 500 and counts["shoulder"] < -100 \
                else None

        core, arm = make(pose_check=check), Arm()
        core.set_target({"elbow": 600}, 0.0)                    # fine on its own
        with self.assertRaises(StreamRefused) as caught:
            core.set_target({"shoulder": -200}, 0.0)            # merged with the elbow target
        self.assertIn("elbow past its limit", str(caught.exception))
        with self.assertRaises(StreamRefused):
            core.set_target({"elbow": 600, "shoulder": -200}, 0.0)
        records = run(core, arm, 300, on_step=keep_alive(core, {"elbow": 600}))
        self.assertEqual(records[-1].commanded, {"base": 0, "shoulder": 0, "elbow": 600})
        self.assertIsNone(core.fault)

    def test_r4_a_stream_cannot_start_on_a_pose_that_breaks_the_check(self):
        from scorbot.streaming import StreamRefused
        with self.assertRaises(StreamRefused):
            make(pose_check=lambda counts: "already past a limit")

    def test_r4_r6_a_setpoint_on_the_way_that_breaks_the_check_faults_the_stream(self):
        # Both ends are fine; the path crosses a region that is not.
        core, arm = make(pose_check=lambda c: "past a joint limit" if 200 < c["elbow"] < 400
                         else None), Arm()
        records = run(core, arm, 300, on_step=keep_alive(core, {"elbow": 600}))
        self.assertEqual(records[-1].action, "stop")
        self.assertIn("past a joint limit", core.fault)
        self.assertLess(max(r.commanded["elbow"] for r in records), 400)

    def test_r4_bad_targets_are_refused(self):
        from scorbot.streaming import StreamRefused
        core = make()
        for bad in ({}, {"wrist_pitch": 1}, {"base": float("nan")}, {"base": True},
                    {"base": "1"}, [1, 2, 3]):
            with self.subTest(bad=bad), self.assertRaises(StreamRefused):
                core.set_target(bad, 0.0)

    def test_r5_stop_takes_effect_on_the_next_step(self):
        core, arm = make(), Arm()
        run(core, arm, 10, on_step=keep_alive(core, {"base": 800}))
        core.request_stop()
        step = core.step(arm.counts, 10 * PERIOD)
        self.assertEqual(step.action, "stop")
        self.assertEqual(core.state, "stopped")
        self.assertIsNone(core.fault)
        self.assertEqual(core.step(arm.counts, 11 * PERIOD).action, "stop")

    def test_r6_controller_error_word_and_emergency_bit_fault(self):
        # Vendor ImpactDetect: abs(signed word) strictly above 70 (LEDGER.md PL98).
        for kwargs, text in (({"error_counts": {"base": 71}}, "error word"),
                             ({"error_counts": {"base": -71}}, "error word"),
                             ({"emergency": True}, "emergency")):
            with self.subTest(kwargs=kwargs):
                core = make()
                self.assertEqual(core.step(ZERO, 0.0, error_counts={"base": 70}).action, "send")
                self.assertEqual(core.step(ZERO, 0.0, error_counts={"base": -70}).action, "send")
                step = core.step(ZERO, PERIOD, **kwargs)
                self.assertEqual(step.action, "stop")
                self.assertIn(text, core.fault)

    def test_r6_a_fault_reported_from_outside_stops_the_stream(self):
        core = make()
        core.fail("stale reply")
        self.assertEqual(core.step(ZERO, 0.0).action, "stop")
        self.assertEqual(core.fault, "stale reply")

    def test_r7_no_fresh_target_slows_to_rest_and_holds(self):
        core, arm = make(hold_timeout_s=0.1), Arm()
        run(core, arm, 8, on_step=keep_alive(core, {"base": 1200}))     # 0.19 s of targets
        records = run(core, arm, 200, start=8)                          # then silence
        self.assertEqual(core.state, "holding")
        final = records[-1].commanded["base"]
        self.assertLess(final, 1200)
        self.assertEqual({r.commanded["base"] for r in records[-20:]}, {final})
        self.assertEqual({r.action for r in records}, {"send"})         # it keeps holding
        # a new target resumes
        resumed = run(core, arm, 300, start=208, on_step=keep_alive(core, {"base": 1200}))
        self.assertEqual(resumed[-1].commanded["base"], 1200)
        self.assertEqual(core.state, "tracking")

    def test_starting_limits_come_from_the_vendors_jog_profile(self):
        # The acceleration and jerk times are the vendor's velocity-jog profile
        # for a one second move, read from the DLL, not numbers typed in twice.
        from scorbot.streaming import VENDOR_MAX_SPEED_COUNTS_S, prior_limits
        from scorbot.vendor_profile import (MANUAL_ACCEL_FRACTION, MANUAL_JERK_FRACTION,
                                            VendorProfile)
        jog = VendorProfile(1.0, MANUAL_ACCEL_FRACTION, MANUAL_JERK_FRACTION)
        limits = prior_limits(0.3)      # below the speed where the vendor peak (MaxAccel / 1.5) caps it, about 0.32
        self.assertEqual(limits.max_velocity, VENDOR_MAX_SPEED_COUNTS_S * 0.3)
        self.assertAlmostEqual(limits.max_velocity / limits.max_acceleration,
                               jog.times[2] - jog.times[0])
        self.assertAlmostEqual(limits.max_acceleration / limits.max_jerk, jog.times[0])
        self.assertAlmostEqual(limits.max_velocity / limits.max_acceleration, 0.285)
        self.assertAlmostEqual(limits.max_acceleration / limits.max_jerk, 0.015)

    def test_acceleration_never_passes_the_vendors_max_accel(self):
        from scorbot.streaming import VENDOR_PEAK_ACCEL_COUNTS_S2, VENDOR_MAX_SPEED_COUNTS_S, prior_limits
        for pct in range(1, 101):
            limits = prior_limits(pct / 100)
            self.assertAlmostEqual(limits.max_velocity, VENDOR_MAX_SPEED_COUNTS_S * pct / 100)
            self.assertLessEqual(limits.max_acceleration, VENDOR_PEAK_ACCEL_COUNTS_S2)
            self.assertAlmostEqual(limits.max_acceleration / limits.max_jerk, 0.015)
        self.assertAlmostEqual(prior_limits(1.0).max_acceleration, 11000 / 1.5)   # the DLL's real peak, PL56

    def test_speed_can_change_while_streaming(self):
        from scorbot.streaming import StreamRefused, prior_limits
        cap = {m: 50000.0 for m in ZERO}
        core, arm = make(travel_cap=cap, lead_limit=cap), Arm()
        far = {"base": 40000}

        def peak(records):
            positions = [r.commanded["base"] for r in records]
            return max(abs(b - a) / PERIOD for a, b in zip(positions, positions[1:]))

        records = run(core, arm, 150, on_step=keep_alive(core, far))
        self.assertLessEqual(peak(records), prior_limits().max_velocity + 1 / PERIOD)
        core.set_speed(1.0)
        records = run(core, arm, 150, start=150, on_step=keep_alive(core, far))
        self.assertGreater(peak(records), prior_limits(0.9).max_velocity)
        self.assertLessEqual(peak(records), prior_limits(1.0).max_velocity + 1 / PERIOD)
        core.set_speed(0.1)                 # slowing down mid-move brakes, no fault
        records = run(core, arm, 200, start=300, on_step=keep_alive(core, far))
        self.assertEqual(core.state, "tracking")
        tail = [r.commanded["base"] for r in records[-20:]]
        self.assertLessEqual(max(abs(b - a) / PERIOD for a, b in zip(tail, tail[1:])),
                             prior_limits(0.1).max_velocity + 1 / PERIOD)  # one count of rounding
        for bad in (0, 1.01, float("nan"), True, "1"):
            with self.subTest(bad=bad), self.assertRaises(StreamRefused):
                core.set_speed(bad)
        core.request_stop()
        run(core, arm, 1, start=500)
        with self.assertRaises(StreamRefused):
            core.set_speed(0.5)

    def test_slowing_down_mid_acceleration_never_passes_the_vendors_max_speed(self):
        from scorbot.streaming import VENDOR_MAX_SPEED_COUNTS_S, prior_limits
        cap = {m: 50000.0 for m in ZERO}
        for switch_at in (2, 5, 10, 15, 24, 40):
            for new in (0.05, 0.25, 0.6):
                with self.subTest(switch_at=switch_at, new=new):
                    core, arm = make(travel_cap=cap, lead_limit=cap), Arm()
                    core.set_speed(1.0)
                    far = {"base": 40000}
                    records = run(core, arm, switch_at, on_step=keep_alive(core, far))
                    core.set_speed(new)
                    records += run(core, arm, 300, start=switch_at, on_step=keep_alive(core, far))
                    self.assertEqual(core.state, "tracking")
                    positions = [r.commanded["base"] for r in records]
                    speeds = [abs(b - a) / PERIOD for a, b in zip(positions, positions[1:])]
                    self.assertLessEqual(max(speeds), VENDOR_MAX_SPEED_COUNTS_S + 1 / PERIOD)
                    self.assertLessEqual(max(speeds[-20:]), prior_limits(new).max_velocity + 1 / PERIOD)

    def test_slowing_down_then_finishing_or_while_braking_stays_under_max_speed(self):
        from scorbot.streaming import VENDOR_MAX_SPEED_COUNTS_S
        cap = {m: 50000.0 for m in ZERO}
        for case in ("finish", "braking"):
            with self.subTest(case=case):
                core, arm = make(travel_cap=cap, lead_limit=cap), Arm()
                core.set_speed(1.0)
                goal = {"base": 40000} if case == "finish" else {"base": 2500}
                records = run(core, arm, 30 if case == "finish" else 40, on_step=keep_alive(core, goal))
                core.set_speed(0.05)
                if case == "finish":
                    core.finish()
                    records += run(core, arm, 400, start=30)
                    self.assertEqual(core.state, "ended")
                else:
                    records += run(core, arm, 300, start=40, on_step=keep_alive(core, goal))
                    self.assertEqual(records[-1].commanded["base"], 2500)
                positions = [r.commanded["base"] for r in records]
                speeds = [abs(b - a) / PERIOD for a, b in zip(positions, positions[1:])]
                self.assertLessEqual(max(speeds), VENDOR_MAX_SPEED_COUNTS_S + 1 / PERIOD)

    def test_the_core_has_no_wait_action(self):
        # Pacing on the echoed message number was removed until the lab confirms
        # that byte: as built it could never be fed and would have stalled.
        import inspect
        from scorbot import streaming
        self.assertFalse(hasattr(streaming, "WAIT"))
        self.assertNotIn("queued", inspect.signature(streaming.StreamCore.step).parameters)
        self.assertNotIn("queue_limit",
                         inspect.signature(streaming.StreamCore.__init__).parameters)

    def test_r11_a_lagging_arm_is_tracked_with_a_bounded_error(self):
        core, arm = make(), Arm(follow=0.5)
        records = run(core, arm, 400, on_step=keep_alive(core, {"base": 1000}))
        self.assertEqual(core.state, "tracking")
        worst = max(abs(r.lead["base"]) for r in records)
        self.assertGreater(worst, 5)
        self.assertLess(worst, LEAD["base"])
        self.assertLessEqual(abs(arm.counts["base"] - 1000), 1)

    def test_finish_slows_to_rest_then_ends_and_takes_no_more_targets(self):
        from scorbot.streaming import StreamRefused
        core, arm = make(), Arm()
        run(core, arm, 10, on_step=keep_alive(core, {"base": 900}))
        core.finish()
        records = run(core, arm, 300, start=10)
        self.assertEqual(records[-1].action, "end")
        self.assertEqual(core.state, "ended")
        self.assertEqual(records[-2].commanded, records[-1].commanded)
        self.assertEqual(arm.counts, records[-1].commanded)
        with self.assertRaises(StreamRefused):
            core.set_target({"base": 0}, 99.0)

    def test_settings_are_validated(self):
        from scorbot.streaming import StreamLimits, StreamRefused, prior_limits
        for kwargs in ({"period_s": 0}, {"hold_timeout_s": -1},
                       {"travel_cap": {"base": 1.0}}, {"lead_limit": {**LEAD, "base": 0}},
                       {"start": {"base": 0.5, "shoulder": 0, "elbow": 0}},
                       {"start": {"base": 2000, "shoulder": 0, "elbow": 0}}):
            with self.subTest(kwargs=kwargs), self.assertRaises(StreamRefused):
                make(**kwargs)
        with self.assertRaises(StreamRefused):
            StreamLimits(0, 1, 1)
        for fraction in (0, 1.5, True):
            with self.assertRaises(StreamRefused):
                prior_limits(fraction)
        limits = prior_limits(0.25)
        self.assertAlmostEqual(limits.max_velocity, 1625.0)
        self.assertAlmostEqual(limits.max_acceleration, 1625.0 / 0.285)


if __name__ == "__main__":
    unittest.main()
