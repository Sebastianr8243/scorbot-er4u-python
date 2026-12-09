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


def trip(depth):
    """The error that stops a move whose base never moves; ``error.outs`` is every message sent."""
    plant = homed(depth)
    (plant.plant if depth else plant).frozen.add(0)
    try:
        move(plant, depth, 30)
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


if __name__ == "__main__":
    unittest.main()
