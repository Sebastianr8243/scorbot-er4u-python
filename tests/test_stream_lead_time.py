"""The stream's following check scales with speed (LEAD_TIME_S). Core only: no USB, no arm."""

from importlib.util import find_spec
import unittest

HAS_RUCKIG = find_spec("ruckig") is not None
PERIOD = 0.024
ARM = ("base", "shoulder", "elbow")
WRIST = ARM + ("wrist_motor_1", "wrist_motor_2")


def core(motors=ARM, lead=100.0, speed=0.25):
    from scorbot.streaming import StreamCore, prior_limits
    return StreamCore({m: 0 for m in motors}, travel_cap={m: 20000.0 for m in motors},
                      lead_limit={m: lead for m in motors}, limits=prior_limits(speed),
                      period_s=PERIOD, motors=motors)


def follow_with_delay(stream_core, target, delay_steps, steps=400):
    """Step against an arm that reaches each setpoint ``delay_steps`` periods late (lag already matched)."""
    history = [{m: 0 for m in stream_core.motors}]
    for index in range(steps):
        now = index * PERIOD
        stream_core.set_target(target, now)
        measured = history[max(0, len(history) - 1 - delay_steps)]
        step = stream_core.step(measured, now)
        if step.action != "send":
            return step
        history.append(dict(step.commanded))
    return step


@unittest.skipUnless(HAS_RUCKIG, "needs ruckig")
class LeadTimeTests(unittest.TestCase):
    def test_at_rest_the_allowance_is_the_degree_limit(self):
        self.assertEqual(core(lead=100.0, speed=1.0).lead_allowance()["base"], 100.0)

    def test_moving_widens_the_allowance_and_it_returns_to_the_degree_limit_after_the_command_stops(self):
        from scorbot.streaming import LEAD_TIME_S
        stream_core = core(lead=100.0, speed=1.0)
        widest = 0.0
        for index in range(400):
            stream_core.set_target({"base": 3000}, index * PERIOD)
            step = stream_core.step(stream_core._commanded, index * PERIOD)   # a perfect follower
            widest = max(widest, stream_core.lead_allowance()["base"])
        self.assertNotEqual(step.state, "faulted", step.fault)
        self.assertGreater(widest, 100.0 + 0.5 * 6500 * LEAD_TIME_S)
        self.assertEqual(stream_core.lead_allowance()["base"], 100.0)

    def test_a_stuck_arm_with_a_small_target_still_faults_once_the_command_rests(self):
        # The command leads by the whole 3-degree target once it stops: past the 2-degree limit.
        stream_core = core(lead=284.0, speed=0.25)
        stuck = {m: 0 for m in ARM}
        for index in range(200):
            stream_core.set_target({"base": 426}, index * PERIOD)
            if stream_core.step(stuck, index * PERIOD).action != "send":
                break
        self.assertEqual(stream_core.state, "faulted")
        self.assertIn("not following", stream_core.fault)

    def test_an_arm_trailing_by_0_1_s_at_full_speed_does_not_fault(self):
        # Before: a 2-degree limit (284 base counts) faulted once the base trailed 0.1 s at 6500 counts/s.
        step = follow_with_delay(core(lead=284.0, speed=1.0), {"base": 12000}, delay_steps=4)
        self.assertNotEqual(step.state, "faulted", step.fault)

    def test_a_fast_wrist_move_trailing_by_one_period_does_not_fault(self):
        # Pitch 60 degrees at half speed: 1674 counts on each wrist motor, opposite signs.
        step = follow_with_delay(core(WRIST, lead=56.0, speed=0.5),
                                 {"wrist_motor_1": -1674, "wrist_motor_2": 1674}, delay_steps=1)
        self.assertNotEqual(step.state, "faulted", step.fault)

    def test_a_stuck_arm_still_faults_before_the_command_leads_past_the_allowance(self):
        stream_core = core(lead=100.0, speed=1.0)
        stuck = {m: 0 for m in ARM}
        sent = []
        for index in range(400):
            stream_core.set_target({"base": 12000}, index * PERIOD)
            step = stream_core.step(stuck, index * PERIOD)
            if step.action != "send":
                break
            sent.append(step.commanded["base"])
        self.assertEqual(step.state, "faulted")
        self.assertIn("not following", stream_core.fault)
        # From rest the command ramps up under the jerk limit, so filling LEAD_TIME_S at top speed takes longer.
        self.assertLessEqual(len(sent) * PERIOD, 0.75, "an arm stalled from rest is caught within 0.75 s")

    def test_an_arm_that_stalls_mid_move_is_caught_within_about_the_lead_time(self):
        from scorbot.streaming import LEAD_TIME_S
        stream_core = core(lead=100.0, speed=1.0)
        counts = {m: 0 for m in ARM}
        stalled_at = None
        for index in range(600):
            now = index * PERIOD
            stream_core.set_target({"base": 15000}, now)
            step = stream_core.step(counts, now)
            if step.action != "send":
                break
            if index < 40:
                counts = dict(step.commanded)      # follows, then the arm stops dead at cruise speed
            elif stalled_at is None:
                stalled_at = now
        self.assertEqual(step.state, "faulted")
        self.assertLessEqual(now - stalled_at, LEAD_TIME_S + 2 * PERIOD)


if __name__ == "__main__":
    unittest.main()
