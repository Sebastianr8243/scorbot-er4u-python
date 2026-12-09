"""The vendor manual jog with the controller behind: each reply carries the setpoints of the message ``depth`` back
and says so in ``lag``, as the real controller does with up to 20 messages in flight (LEDGER PL117, PL118). The lead
check (ours, ``ERR_LEAD`` 579) must compare the reply with the setpoint it answers (PL124): a followed fast jog closes
at every lag, a frozen axis still faults within ``depth`` messages of the lag-0 fault. Before the fix a base jog at
-100% faulted with 579 at lag 20 (desk run, 2026-12-08).
"""

import unittest

from scorbot import vendor_home as vh, vendor_manual as vm
from tests.test_vendor_manual import OPEN, Clock, reply


def lagged(depth, *, frozen=False, close_at=120, stop_at=None, freeze_at=None, lag=None, late=None, late_fields=None):
    control = vm.JogControl(3.0, clock=Clock())
    generator = vm.velocity_jog(reply(), 0, -100, control, OPEN)
    sent, history = [], [reply().counts]
    out = next(generator)
    while True:
        sent.append(out)
        if len(sent) == close_at + 1:
            control.stop()
        if freeze_at is not None and len(sent) == freeze_at:
            frozen, history[0] = True, history[-1]
        history.append(history[0] if frozen else out.setpoints)
        answered = history[max(0, len(history) - 1 - depth)]
        try:
            if len(sent) == stop_at:
                out = generator.throw(vh.HomeError(vh.ERR_STOPPED, "a stop was requested"))
            else:
                fields = {"lag": depth if lag is None else lag}
                if late is not None and len(sent) >= late:
                    fields.update(late_fields)
                out = generator.send(vh.Reply(counts=tuple(answered), switches=0, now=0.0,
                                              **{"echo": len(sent) % 255 + 1, **fields}))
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

    def test_a_stop_holds_where_the_arm_is_when_the_clear_drops_the_queue(self):
        """A ``47`` is taken at once and the queued messages are dropped (LEDGER PL117, arm logs): the arm is about
        where the newest reply says, not where the newest setpoint was going. The stop must hold there and never
        command the travel the queue would have given (an earlier version did: 1,900 counts at lag 20, PL125)."""
        for depth in (0, 8, 20):
            with self.subTest(lag=depth):
                sent, run = lagged(depth, stop_at=100)
                self.assertTrue(run.stopped)
                path = [out.setpoints[0] for out in sent[:100]]
                step = max(abs(b - a) for a, b in zip(path, path[1:]))
                applied = path[max(0, len(path) - 1 - depth)]       # where the arm is when the 47 lands
                self.assertEqual(sent[100].cmd, vh.CLEAR)
                for out in sent[100:]:
                    self.assertLessEqual(abs(out.setpoints[0] - applied), 2 * step)

    def test_an_axis_that_jams_near_the_end_still_faults_at_every_lag(self):
        """The last ``lag`` setpoints get no reply before the close unless the jog drains: an axis that jams there
        faulted at lag 0 and closed as fine at lag 20, 1,884 counts from its setpoint (PL125)."""
        for freeze_at in (102, 106, 110, 114):          # each faults at lag 0 (desk probe, 2026-12-08)
            with self.assertRaises(vh.HomeError):
                lagged(0, freeze_at=freeze_at)
            for depth in (8, 20):
                with self.subTest(freeze_at=freeze_at, lag=depth), self.assertRaises(vh.HomeError) as caught:
                    lagged(depth, freeze_at=freeze_at)
                self.assertEqual(caught.exception.code, vm.ERR_LEAD)

    def test_a_lag_past_any_legitimate_backlog_faults(self):
        with self.assertRaises(vh.HomeError) as caught:
            lagged(0, frozen=True, lag=vm.MAX_TRUSTED_LAG + 1)
        self.assertEqual(caught.exception.code, vm.ERR_LEAD)

    def test_the_drain_needs_a_readable_echo_and_faults_on_impact(self):
        """PL125 review: after the close, an echo of 0 keeps the old lag, so it must not count as the answer;
        an impact during the drain faults at once rather than after more holds."""
        sent, run = lagged(8)
        close = len(sent) - 8                    # the drain's first message
        with self.assertRaises(vh.HomeError):
            lagged(8, late=close - 3, late_fields={"echo": 0})
        with self.assertRaises(vh.HomeError) as caught:
            lagged(8, late=close, late_fields={"impact": 0x01})
        self.assertEqual(caught.exception.code, vh.ERR_IMPACT)


if __name__ == "__main__":
    unittest.main()
