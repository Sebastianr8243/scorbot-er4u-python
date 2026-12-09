"""The vendor Home against a controller that is behind (``Backlog``), as the real one is: it takes a message about
every 24 ms and Stack 2 keeps up to 20 in flight (LEDGER PL117, PL118). The lab DLL on the named-pipe fake with
``--echo-lag 8`` (2026-12-08, scratch recording) waits for the queue after every ``48`` group before it holds the
setpoints (11 to 15 messages, against 3 to 7 with no lag) and after every creep step before its ``47`` (17 to 24
messages, against 10 to 14): ``VENDOR_HOMING_TRACE.md`` section 4 (creep, ``0x1000a75c``) and section 5.
"""

import unittest

from scorbot import vendor_home as vh
from tests.vendor_home_plant import Backlog, Plant, run

DEPTH = 8


def changes(outs, i):
    return [m for m in range(6) if outs[i].setpoints[m] != outs[i - 1].setpoints[m]]


class BacklogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.plant = Backlog(Plant(), DEPTH)
        cls.outs, cls.result = run(cls.plant, lag=DEPTH)

    def test_home_finishes_with_the_controller_behind(self):
        self.assertEqual(self.result.axes_done, vh.HOMING_SEQUENCE)

    def test_the_hold_after_each_48_carries_the_zeroed_counts(self):
        outs = self.outs
        for i, out in enumerate(outs):
            motor = out.mask.bit_length() - 1
            if out.cmd == vh.SET_POSITION and motor != vh.GRIPPER:
                hold = next(o for o in outs[i + 1:] if o.cmd == vh.MODE and o.arg16 == vh.MODE_S
                            and o.mask >> motor & 1)    # the first message that puts the motor back on its setpoint
                with self.subTest(message=i, motor=vh.NAMES[motor]):
                    self.assertLessEqual(abs(hold.setpoints[motor]), 2)

    def test_every_creep_target_is_consumed_before_its_47(self):
        outs, creeps = self.outs, 0
        for i in range(2, len(outs)):
            moved = changes(outs, i)
            steps = [abs(outs[i].setpoints[m] - outs[i - 1].setpoints[m]) for m in moved]
            if moved and max(steps) <= 2 and not changes(outs, i - 1) and outs[i].cmd == vh.NOP:
                clear = next(j for j in range(i + 1, len(outs)) if outs[j].cmd != vh.NOP or changes(outs, j))
                if outs[clear].cmd == vh.CLEAR:
                    creeps += 1
                    self.assertGreaterEqual(clear - i, DEPTH + 1, f"creep at message {i}")
        self.assertGreater(creeps, 0)


if __name__ == "__main__":
    unittest.main()
