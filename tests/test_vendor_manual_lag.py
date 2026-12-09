"""The vendor manual jog with the controller behind: each reply carries the setpoints of the message ``depth`` back
and says so in ``lag``, as the real controller does with up to 20 messages in flight (LEDGER PL117, PL118). The lead
check (ours, ``ERR_LEAD`` 579) must compare the reply with the setpoint it answers (PL124): a followed fast jog closes
at every lag, a frozen axis still faults within ``depth`` messages of the lag-0 fault. Before the fix a base jog at
-100% faulted with 579 at lag 20 (Codex desk run, 2026-12-08).
"""

import unittest

from scorbot import vendor_home as vh, vendor_manual as vm
from tests.test_vendor_manual import OPEN, Clock, reply


def lagged(depth, *, frozen=False, close_at=120, stop_at=None):
    control = vm.JogControl(3.0, clock=Clock())
    generator = vm.velocity_jog(reply(), 0, -100, control, OPEN)
    sent, history = [], [reply().counts]
    out = next(generator)
    while True:
        sent.append(out)
        if len(sent) == close_at + 1:
            control.stop()
        history.append(history[0] if frozen else out.setpoints)
        answered = history[max(0, len(history) - 1 - depth)]
        try:
            if len(sent) == stop_at:
                out = generator.throw(vh.HomeError(vh.ERR_STOPPED, "a stop was requested"))
            else:
                out = generator.send(reply(answered, lag=depth))
        except StopIteration as done:
            return sent, done.value
        except vh.HomeError as error:
            error.sent = sent
            raise


class LagTests(unittest.TestCase):
    def test_a_followed_full_speed_jog_closes_at_every_lag(self):
        for depth in (0, 8, 12, 16, 20):
            with self.subTest(lag=depth):
                sent, run = lagged(depth)
                self.assertEqual(run.reason, "stop")

    def test_a_frozen_axis_still_faults_within_lag_messages_of_lag_zero(self):
        def fault(depth):
            with self.assertRaises(vh.HomeError) as caught:
                lagged(depth, frozen=True)
            self.assertEqual(caught.exception.code, vm.ERR_LEAD)
            return len(caught.exception.sent)

        at_zero = fault(0)
        for depth in (8, 12, 16, 20):
            with self.subTest(lag=depth):
                self.assertLessEqual(fault(depth), at_zero + depth)

    def test_a_stop_holds_where_the_queued_setpoints_take_the_arm(self):
        """The controller applies queued messages in order, so a stop's hold arrives after every setpoint already
        sent: holding the lagging reply's count would pull the base back by the in-flight distance."""
        for depth in (0, 8, 20):
            with self.subTest(lag=depth):
                sent, run = lagged(depth, stop_at=100)
                self.assertTrue(run.stopped)
                path = [out.setpoints[0] for out in sent[:100]]
                step = max(abs(b - a) for a, b in zip(path, path[1:]))
                for out in sent[100:]:
                    self.assertLessEqual(abs(out.setpoints[0] - path[-1]), 2 * step)


if __name__ == "__main__":
    unittest.main()
