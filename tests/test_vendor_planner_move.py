"""The homing planner moves' setpoints, message by message, against the vendor DLL's own stream.

``tests/fixtures/vendor_planner_moves.json`` holds every planner move the lab ``USBC.dll`` sent while running
``Home('A')`` against ``tools/usbc_fake/pipe_server.py`` on 2026-12-08 (``scripts/make_planner_fixture.py``): the
pre-pass wrist m2 offset and pitch moves, the back-offs and the offsets, 300 setpoint tables. These are the bytes
the DLL put in slots 0-5, not a reading of its code. What the fake cannot show: how the real controller follows
them (unverified on the arm).
"""

import json
import sys
import unittest
from pathlib import Path

from scorbot import vendor_home as vh
from tests.vendor_home_plant import Plant, run, run_generator

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from make_planner_fixture import planner_moves  # noqa: E402

FIXTURE = json.loads((Path(__file__).parent / "fixtures" / "vendor_planner_moves.json").read_text(encoding="utf-8"))
MOVES = FIXTURE["moves"]
M1, M2 = vh.WRIST_M1, vh.WRIST_M2


def delta(move):
    return tuple(t - s for s, t in zip(move["start"], move["target"]))


def relative(move):
    return [[a - b for a, b in zip(table, move["start"])] for table in move["setpoints"]]


class DllStreamTests(unittest.TestCase):
    def test_every_planner_move_the_dll_sent_is_reproduced_exactly(self):
        self.assertEqual(sum(len(m["setpoints"]) for m in MOVES), 300)
        for move in MOVES:
            with self.subTest(delta=delta(move)):
                mine = [list(t) for t in vh.planner_setpoints(move["start"], move["target"])]
                while mine and mine[0] == move["start"]:      # the DLL's first samples may equal its start
                    mine.pop(0)
                self.assertEqual(mine, move["setpoints"])

    def test_the_wrist_moves_are_in_the_recording(self):
        wrist = {(d[M1], d[M2]) for d in map(delta, MOVES)}
        for pair in ((-690, -690), (1050, -1050), (850, -850), (30, 30), (-30, 30)):
            self.assertIn(pair, wrist)

    def test_the_pre_pass_pitch_move_starts_as_an_s_curve_not_a_straight_ramp(self):
        pitch = next(m for m in MOVES if delta(m)[M1] == 1050)
        self.assertEqual([t[M1] for t in relative(pitch)][:8], [2, 4, 7, 12, 17, 25, 33, 43])


class PythonHomeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        outs, _ = run(Plant())
        cls.outs = outs
        cls.moves = planner_moves([(o.cmd, tuple(o.setpoints)) for o in outs])

    def test_every_move_python_shares_with_the_dll_carries_the_same_setpoints(self):
        theirs = {delta(m): relative(m) for m in MOVES}
        shared = [m for m in self.moves if delta(m) in theirs]
        self.assertGreaterEqual(len(shared), 10)
        for move in shared:
            with self.subTest(delta=delta(move)):
                self.assertEqual(relative(move), theirs[delta(move)])

    def test_python_makes_the_wrist_moves_in_the_dll_order(self):
        """The wrist-only offsets and first back-offs; how many later back-off steps a switch needs depends on
        when each side saw it on the fake, so those are not compared."""
        wanted = [(-690, -690), (1050, -1050), (30, 30), (-690, -690), (-30, 30), (850, -850)]
        def wrist_only(moves):
            pairs = [(d[M1], d[M2]) for d in map(delta, moves) if not any(d[:3]) and (d[M1], d[M2]) in wanted]
            return pairs
        self.assertEqual(wrist_only(MOVES), wanted)
        self.assertEqual(wrist_only(self.moves), wanted)

    def test_a_planner_move_lets_the_queue_drain_before_its_clear(self):
        lag = 12
        outs, _ = run_generator(lambda first: vh._Run(first, 0).ramp({M1: 850, M2: -850}, M1), Plant(), lag=lag)
        target = outs[-1].setpoints
        first_at_target = next(i for i, o in enumerate(outs) if o.setpoints == target)
        self.assertEqual(outs[-1].cmd, vh.CLEAR)
        self.assertEqual([o.cmd for o in outs[first_at_target:-1]], [vh.NOP] * (len(outs) - 1 - first_at_target))
        self.assertGreaterEqual(len(outs) - 1 - first_at_target, lag + vh.PLANNER_SETTLE_CYCLES)


if __name__ == "__main__":
    unittest.main()
