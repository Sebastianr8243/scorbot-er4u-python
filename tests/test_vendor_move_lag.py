"""A joint move with the controller behind (``Backlog``), as the real one is: about one message per 24 ms with up to
20 in flight (LEDGER PL117, PL118), so a reply describes the arm ``lag`` messages ago. Stack 2's lead check
(``vendor_move.run_move``, ours, not the DLL's) must not read that lag as an arm that is not following, and must still
stop an arm that does not follow. Desk measurement 2026-12-08 before the fix: base +30 deg at 80% aborted with 572
from lag 12, base +10 deg from lag 16 (LEDGER PL124).
"""

import math
import unittest

from scorbot import vendor_home as vh, vendor_move as vm
from tests.vendor_home_plant import Backlog, Plant, run, run_generator

LEAD_DEG = 5.0


def homed(depth):
    plant = Backlog(Plant(), depth) if depth else Plant()
    run(plant, lag=depth)
    return plant


def move(plant, depth, deg):
    start = vm.home_joints()
    target = (start[0] + math.radians(deg), *start[1:])
    ramp = vm.setpoints(start, target, vm.duration_ms(start, target, speed_percent=80))
    return run_generator(lambda first: vm.run_move(first, ramp, lead_limit_deg=LEAD_DEG), plant, lag=depth)


def trip(depth, deg=30):
    """The error that stops a move whose base never moves; ``error.outs`` is every message sent."""
    plant = homed(depth)
    (plant.plant if depth else plant).frozen.add(0)
    try:
        move(plant, depth, deg)
    except vh.HomeError as error:
        return error
    raise AssertionError(f"the frozen base was not stopped at lag {depth}")


class LagTests(unittest.TestCase):
    def test_a_followed_move_finishes_at_every_lag(self):
        for depth in (0, 8, 12, 16, 20):
            for deg in (10, 30):
                with self.subTest(lag=depth, degrees=deg):
                    outs, stopped = move(homed(depth), depth, deg)
                    self.assertFalse(stopped)

    def test_a_frozen_base_still_stops_at_every_lag_within_lag_messages_of_lag_zero(self):
        at_zero = trip(0)
        self.assertEqual(at_zero.code, vh.ERR_TRAVEL)
        for depth in (8, 12, 16, 20):
            with self.subTest(lag=depth):
                error = trip(depth)
                self.assertEqual(error.code, vh.ERR_TRAVEL)
                self.assertLessEqual(len(error.outs), len(at_zero.outs) + depth)

    def test_the_last_setpoints_are_checked_before_success(self):
        """A frozen base 8 deg from its target with a 5 deg lead limit: the lead only passes 5 deg in the last
        ``lag`` setpoints, which no reply had answered when the move returned. It must drain and fault (PL125)."""
        for depth in (0, 8, 20):
            with self.subTest(lag=depth):
                self.assertEqual(trip(depth, 8).code, vh.ERR_TRAVEL)

    def test_a_lag_past_any_legitimate_backlog_stops_the_move(self):
        """Pacing keeps at most 21 messages in flight (PL118); a larger lag is a bad echo, not a measurement."""
        start = vm.home_joints()
        ramp = vm.setpoints(start, (start[0] + math.radians(5), *start[1:]), 500)
        def answer(counts, echo, lag):
            return vh.Reply(counts=tuple(counts), switches=0, now=0.0, echo=echo % 255 + 1, lag=lag)

        generator = vm.run_move(answer((0,) * 8, 0, 0), ramp, lead_limit_deg=LEAD_DEG)
        out = next(generator)
        with self.assertRaises(vh.HomeError) as caught:
            for echo in range(1, len(ramp) + 40):
                out = generator.send(answer(out.setpoints, echo, vm.MAX_TRUSTED_LAG + 1))
        self.assertEqual(caught.exception.code, vh.ERR_TRAVEL)


def drive(ramp, last_reply):
    """Feed ``run_move`` replies that follow at lag 0; every reply after the last ramp setpoint is ``last_reply(out)``."""
    def answer(counts, echo, **fields):
        return vh.Reply(counts=tuple(counts), switches=0, now=0.0, echo=echo % 255 + 1, **fields)

    generator = vm.run_move(answer((0,) * 8, 0), ramp, lead_limit_deg=LEAD_DEG)
    out = next(generator)
    for echo in range(1, 200):
        late = echo >= len(ramp)
        try:
            out = generator.send(last_reply(out, echo) if late else answer(out.setpoints, echo))
        except StopIteration as done:
            return done.value


class DrainTests(unittest.TestCase):
    """PL125 review: the drain must check the same things as the ramp and needs a readable echo to finish."""

    def setUp(self):
        start = vm.home_joints()
        self.ramp = vm.setpoints(start, (start[0] + math.radians(5), *start[1:]), 500)

    def test_an_impact_on_the_final_reply_faults(self):
        with self.assertRaises(vh.HomeError) as caught:
            drive(self.ramp, lambda out, echo: vh.Reply(counts=tuple(out.setpoints), switches=0, now=0.0,
                                                         echo=echo % 255 + 1, impact=0x01))
        self.assertEqual(caught.exception.code, vh.ERR_IMPACT)

    def test_an_unreadable_echo_never_answers_the_last_setpoint(self):
        with self.assertRaises(vh.HomeError):
            drive(self.ramp, lambda out, echo: vh.Reply(counts=tuple(out.setpoints), switches=0, now=0.0, echo=0))


if __name__ == "__main__":
    unittest.main()
