"""scorbot.vendor_home: the vendor's Home as a pure state machine, checked against a recording.

``tests/fixtures/vendor_home_trace05.json`` is every command Intelitek's own ``USBC.dll`` sent while
running ``Home('A')`` against a model of the arm on a named pipe (``tests/vendor_home_plant.py`` is
that model). The port must send the same non-``0D`` commands in the same order. That proves the OUT
bytes are the vendor's; the replies were a model, and the real controller's acceptance is unverified.
"""

import json
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

from scorbot import vendor_home as vh
from tests.vendor_home_plant import LaggedPlant, Plant, commands, run, run_generator

FIXTURE = json.loads((Path(__file__).parent / "fixtures" / "vendor_home_trace05.json").read_text(encoding="utf-8"))
"""The lab DLL against the gripper-stop model: trace04 (2008 build, no gripper stops, so its gripper moves
ended on the vendor's timer) plus a ``47`` before each gripper ``4D 0``, which the vendor sends on a stall."""


def as_lists(steps):
    return [list(step) for step in steps]


class GoldenTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.outs, cls.result = run(Plant())
        cls.mine = commands(cls.outs)

    def test_every_non_nop_command_matches_the_vendor_recording(self):
        self.assertEqual(self.mine, as_lists(FIXTURE["steps"]))

    def test_the_recipe_tier_matches_too(self):
        recipe = [c for c in self.mine if (c[0] == vh.MOVE and c[3] != 0) or c[0] in (vh.SET_POSITION, vh.MODE, vh.SLAVE)]
        recipe = [c for i, c in enumerate(recipe) if i == 0 or c != recipe[i - 1]]
        self.assertEqual(recipe, as_lists(FIXTURE["recipe"]))

    def test_the_vendor_order_is_shoulder_elbow_roll_pitch_base_gripper(self):
        self.assertEqual(self.result.axes_done, (1, 2, 4, 3, 0, 5))
        self.assertEqual(self.result.axes_done, vh.HOMING_SEQUENCE)

    def test_every_axis_is_zeroed_and_the_home_ends_with_the_gripper_off(self):
        zeroed = {c[1] for c in self.mine if c[0] == vh.SET_POSITION}
        self.assertEqual(zeroed, {1 << n for n in range(6)})
        self.assertEqual(self.mine[-2:], [[vh.CONTROL_OFF, 0x20, 0, 0], [vh.MOTORS, 0x20, 0, 0]])

    def test_two_runs_send_identical_messages(self):
        again, _ = run(Plant())
        self.assertEqual([o.__dict__ for o in again], [o.__dict__ for o in self.outs])

    def test_every_motor_has_its_drive_stopped_before_it_is_zeroed_and_at_the_end(self):
        last = {}
        for out in self.outs:
            if out.cmd == vh.MOVE:
                last[out.mask] = out.arg32
            elif out.cmd == vh.SET_POSITION:
                self.assertEqual(last.get(out.mask, 0), 0, f"48 sent while mask {out.mask:#x} is still driven")
        self.assertEqual({m: v for m, v in last.items() if v}, {})

    def test_no_message_leaves_the_vendor_command_set(self):
        allowed = {vh.NOP, vh.CLEAR, vh.MODE, vh.SLAVE, vh.MOVE, vh.SET_POSITION, vh.CONTROL_OFF, vh.MOTORS}
        self.assertLessEqual({o.cmd for o in self.outs}, allowed)

    def test_setpoints_never_jump_far_from_the_measured_position(self):
        # The model's axes follow the setpoints in mode S, so a large gap would be a lurch on the real arm.
        gap = max_setpoint_gap(Plant())
        self.assertLess(gap, 1100, f"largest setpoint-to-measured gap {gap}")


class LaggedControllerTests(unittest.TestCase):
    def test_no_setpoint_jumps_when_the_controller_answers_late(self):
        # 2026-12-07 on the arm, about 30 messages late. Run 1: the shoulder was zeroed at count 336 while the
        # replies still read 336, the setpoint stayed there, impact on the shoulder. Run 2: the roll offset move
        # ended with 47 while 30 setpoints were queued; 47 dropped them, the setpoint jumped about 190 counts,
        # impact on wrist m1.
        for version in (0, 9):
            for lag in (0, 6, 20, 30):
                with self.subTest(version=version, lag=lag):
                    plant = LaggedPlant(lag)
                    _, result = run(plant, version=version, lag=lag)
                    self.assertEqual(result.axes_done, vh.HOMING_SEQUENCE)
                    self.assertLessEqual(plant.worst_gap, 70)        # ImpactDetect, ER4AxN.ini


class ReplayingControllerTests(unittest.TestCase):
    def test_a_controller_that_re_runs_old_messages_after_a_47_only_repeats_a_hold(self):
        # 2026-12-07 run 4: after a 47 the echo went back from 74 to 46 and the wrist followed the offset move's
        # old setpoints about 100 counts back; impact on both wrist motors.
        for lag in (0, 20):
            with self.subTest(lag=lag):
                plant = LaggedPlant(lag, replay_every=3, replay_after_drives=False)
                _, result = run(plant, lag=lag)
                self.assertEqual(result.axes_done, vh.HOMING_SEQUENCE)
                self.assertGreater(plant.replays, 10)
                self.assertLessEqual(plant.worst_gap, 70)

    def test_a_re_run_after_a_short_drive_stops_the_home_before_any_setpoint_jump(self):
        # Re-running a drive that is still among the last 49 messages would drive the motor again; nothing can wait
        # before a stop's 47, so the home stops with 578 instead.
        for lag in (0, 20):
            with self.subTest(lag=lag):
                plant = LaggedPlant(lag, replay_every=3)
                with self.assertRaises(vh.HomeError) as caught:
                    run(plant, lag=lag)
                self.assertEqual(caught.exception.code, vh.ERR_REPLAY)
                self.assertLessEqual(plant.worst_gap, 70)

    def test_a_re_run_over_anything_but_holds_stops_the_home(self):
        def moved_then_replayed(first):
            home = vh._Run(first, 0)
            home.setp[vh.SHOULDER] += 5                # a setpoint change: the controller's last messages differ
            yield from home.cycle()
            yield from home.cycle()
        home = moved_then_replayed(vh.Reply((0,) * 6, 0, 0.0, echo=60))
        next(home)
        next_reply = vh.Reply((0,) * 6, 0, 0.0, echo=61)
        home.send(next_reply)
        with self.assertRaises(vh.HomeError) as caught:
            home.send(vh.Reply((0,) * 6, 0, 0.0, echo=13))    # back 48
        self.assertEqual(caught.exception.code, vh.ERR_REPLAY)

    def test_a_forward_leap_is_not_a_re_run(self):
        run_ = vh._Run(vh.Reply((0,) * 6, 0, 0.0, echo=100), 0)
        steps = run_.wait(1)
        next(steps)
        with self.assertRaises(StopIteration):
            steps.send(vh.Reply((0,) * 6, 0, 0.0, echo=150))
        self.assertEqual(run_.replays, 0)


def max_setpoint_gap(plant):
    """Largest |setpoint - measured count| at any message while that motor is in mode S."""
    now = 0.0
    first = vh.decode_reply(plant.exchange(vh.encode_out(vh.Out(vh.NOP), 1)), now)
    home = vh.vendor_home(first)
    out, sequence, gap = next(home), 1, 0
    while True:
        for n in range(6):
            if plant.mode[n] == "S":
                gap = max(gap, abs(out.setpoints[n] - plant.reported(n)))
        sequence = sequence % 255 + 1
        now += 0.016
        try:
            out = home.send(vh.decode_reply(plant.exchange(vh.encode_out(out, sequence)), now))
        except StopIteration:
            return gap


class CodecTests(unittest.TestCase):
    def test_out_packet_layout(self):
        packet = vh.encode_out(vh.Out(vh.MOVE, 0x02, 0x1234, -90, (1, -2, 3, 4, 5, 6)), 7)
        self.assertEqual(len(packet), 64)
        self.assertEqual(packet[0], 7)
        self.assertEqual(packet[4], 0x4D)
        self.assertEqual(packet[5], 0x02)
        self.assertEqual(packet[6:8], b"\x34\x12")
        self.assertEqual(packet[8:12], bytes.fromhex("a6ffffff"))
        self.assertEqual(int.from_bytes(packet[16:20], "little", signed=True), -2)
        self.assertEqual(packet[36:44], bytes(8))   # PL51: raw zero bytes, not ZERO24

    def test_the_setpoint_stream_message_is_all_nop_plus_slots(self):
        packet = vh.encode_out(vh.Out(vh.NOP, setpoints=(0,) * 6), 5)
        self.assertEqual(packet[4:12], b"\x0d" + bytes(7))

    def test_reply_counts_are_raw24_minus_7fffff(self):
        packet = bytearray(64)
        for n, count in enumerate((0, 5, -5, 70000, -70000, 1)):
            packet[19 + 5 * n:22 + 5 * n] = ((count + vh.ZERO24) & 0xFFFFFF).to_bytes(3, "little")
        packet[5], packet[59], packet[2] = 0x12, 0x20, 0x09
        reply = vh.decode_reply(bytes(packet), 1.5)
        self.assertEqual(reply.counts, (0, 5, -5, 70000, -70000, 1))
        self.assertEqual((reply.switches, reply.impact, reply.emergency, reply.now), (0x12, 0x20, True, 1.5))

    def test_reply_error_words_are_signed_16_bit_per_motor(self):
        packet = bytearray(64)
        for offset, word in zip((22, 27, 32, 37, 42, 47), (0, -153, 70, 0, 0, 300)):
            packet[offset:offset + 2] = (word & 0xFFFF).to_bytes(2, "little")
        self.assertEqual(vh.decode_reply(bytes(packet), 0).errors, (0, -153, 70, 0, 0, 300))

    def test_an_impact_error_names_the_flagged_motors_and_carries_counts_and_error_words(self):
        # The next lab failure must leave its evidence in the message itself, with no behaviour change.
        with self.assertRaises(vh.HomeError) as caught:
            run(Plant(), on_cycle=lambda n, p: setattr(p, "impact", 0x12 if n > 60 else 0))
        text = str(caught.exception)
        self.assertEqual(caught.exception.code, vh.ERR_IMPACT)
        self.assertIn("flag 0x12", text)
        self.assertIn("(shoulder, wrist_m2)", text)
        self.assertIn("error words [0, 0, 0, 0, 0, 0]", text)
        self.assertIn("counts [", text)

    def test_emergency_bit_clear_at_the_idle_baseline(self):
        packet = bytearray(64)
        packet[2] = 0x08
        self.assertFalse(vh.decode_reply(bytes(packet), 0).emergency)

    def test_short_reply_is_refused(self):
        with self.assertRaises(ValueError):
            vh.decode_reply(bytes(40), 0)


class CouplingTests(unittest.TestCase):
    def test_drive_values_match_the_vendor_table(self):
        # The values seen in the vendor's own messages.
        self.assertEqual(vh.drive_values(vh.SHOULDER, -90), {1: -90, 2: 45, 3: 22, 4: -22})
        self.assertEqual(vh.drive_values(vh.ELBOW, 100), {2: 100, 3: 50, 4: -50})
        self.assertEqual(vh.drive_values(vh.WRIST_M1, 90), {3: 90, 4: -90})
        self.assertEqual(vh.drive_values(vh.WRIST_M2, -90), {4: -90, 3: -90})
        self.assertEqual(vh.drive_values(vh.BASE, 110), {0: 110})

    def test_position_vectors_match_the_offset_table(self):
        self.assertEqual(vh.position_vector(vh.SHOULDER, -190), {1: -190, 2: 190, 3: 95, 4: -95})
        self.assertEqual(vh.position_vector(vh.ELBOW, 45), {2: 45, 3: 22, 4: -22})
        self.assertEqual(vh.position_vector(vh.WRIST_M1, 850), {3: 850, 4: -850})
        self.assertEqual(vh.position_vector(vh.WRIST_M2, -690), {4: -690, 3: -690})
        self.assertEqual(vh.position_vector(vh.WRIST_M1, vh.PREPASS_PITCH_COUNTS), {3: 1050, 4: -1050})

    def test_the_config_matches_the_lab_arms_parameter_files(self):
        self.assertEqual([(a.type, a.velocity, a.offset) for a in vh.AXES],
                         [(14, 110, 0), (16, 90, -190), (14, 100, 45), (15, 90, 850), (16, -90, -690), (17, -165, 0)])


class SafetyTests(unittest.TestCase):
    def test_opposite_count_direction_still_uses_the_dll_time_limit(self):
        with self.assertRaises(vh.HomeError) as caught:
            run(Plant(gain=-0.1), axes=(vh.SHOULDER,), cycle_s=0.1)
        self.assertEqual((caught.exception.code, caught.exception.axis), (vh.ERR_TIMEOUT, vh.SHOULDER))

    def test_a_type_14_reverse_wait_on_a_frozen_axis_times_out(self):
        plant = Plant(bands={}, frozen={vh.ELBOW})
        with self.assertRaises(vh.HomeError) as caught:
            run(plant, axes=(vh.ELBOW,), cycle_s=0.1)
        self.assertEqual((caught.exception.code, caught.exception.axis), (vh.ERR_TIMEOUT, vh.ELBOW))
        outs = caught.exception.outs
        self.assertNotIn(vh.SET_POSITION, [o.cmd for o in outs])
        self.assertEqual([o.arg32 for o in outs if o.cmd == vh.MOVE and o.mask == 4 and o.arg32], [100, -100])

    def test_a_planner_move_finishes_its_setpoints_without_waiting_for_measured_counts(self):
        plant = Plant(frozen={vh.SHOULDER})
        outs, _ = run_generator(lambda first: vh._Run(first, 0).ramp({vh.SHOULDER: 100}, vh.SHOULDER),
                                plant, max_cycles=200)
        self.assertEqual(outs[-1].cmd, vh.CLEAR)
        self.assertEqual(outs[-1].setpoints[vh.SHOULDER], plant.reported(vh.SHOULDER) + 100)

    def test_type_17_countdown_closes_and_zeroes_without_a_stall(self):
        outs, result = run(Plant(gripper_range=(-10**6, 10**6)), axes=(vh.GRIPPER,))
        drives = [i for i, o in enumerate(outs) if o.cmd == vh.MOVE and o.mask == 0x20]
        self.assertEqual([outs[i].arg32 for i in drives], [-165, 0, 165, 0])
        for start, stop in zip(drives[::2], drives[1::2]):
            self.assertEqual(stop - start - 1, 120)
            self.assertEqual(outs[stop - 1].cmd, vh.NOP)  # PL23: no clear at countdown expiry
        self.assertEqual([o.mask for o in outs if o.cmd == vh.SET_POSITION], [0x20])
        self.assertEqual(result.axes_done, (vh.GRIPPER,))

    def test_emergency_input_raises_300_at_once(self):
        plant = Plant()
        with self.assertRaises(vh.HomeError) as caught:
            run(plant, on_cycle=lambda n, p: setattr(p, "emergency", n > 50))
        self.assertEqual(caught.exception.code, vh.ERR_EMERGENCY)

    def test_an_impact_after_an_offset_move_raises_before_zeroing(self):
        plant = Plant()
        with self.assertRaises(vh.HomeError) as caught:
            run_generator(lambda first: vh._Run(first, 0).tail(vh.SHOULDER, -190), plant,
                          on_cycle=lambda n, p: setattr(p, "impact", 0x02 if n > 15 else 0))
        self.assertEqual((caught.exception.code, caught.exception.axis), (vh.ERR_IMPACT, vh.SHOULDER))
        self.assertNotIn(vh.SET_POSITION, [o.cmd for o in caught.exception.outs])

    def test_a_switch_that_never_trips_ends_in_a_timeout(self):
        with self.assertRaises(vh.HomeError) as caught:
            run(Plant(bands={}), cycle_s=0.05)
        self.assertEqual(caught.exception.code, vh.ERR_TIMEOUT)

    def test_an_axis_that_does_not_move_ends_on_the_vendors_time_limit(self):
        # The shoulder searches first and is type 16: the vendor has no stall check there, only MaxTime.
        with self.assertRaises(vh.HomeError) as caught:
            run(Plant(gain=0.0), cycle_s=0.1, max_cycles=5000)
        self.assertEqual((caught.exception.code, caught.exception.axis), (vh.ERR_TIMEOUT, vh.SHOULDER))
        self.assertNotIn(vh.SET_POSITION, [o.cmd for o in caught.exception.outs])

    def test_a_missing_shoulder_switch_ends_on_the_time_limit_and_zeroes_nothing(self):
        with self.assertRaises(vh.HomeError) as caught:
            run(Plant(bands={**Plant().bands, 1: (50000, 60000)}), cycle_s=0.1)
        self.assertEqual((caught.exception.code, caught.exception.axis), (vh.ERR_TIMEOUT, vh.SHOULDER))
        self.assertNotIn(vh.SET_POSITION, [o.cmd for o in caught.exception.outs])

    def test_a_type_15_reverse_wait_on_a_frozen_axis_times_out(self):
        with self.assertRaises(vh.HomeError) as caught:
            run(Plant(bands={}, frozen={vh.WRIST_M1}), axes=(vh.WRIST_M1,), cycle_s=0.1)
        self.assertEqual((caught.exception.code, caught.exception.axis), (vh.ERR_TIMEOUT, vh.WRIST_M1))
        self.assertNotIn(vh.SET_POSITION, [o.cmd for o in caught.exception.outs])

    def test_a_controller_that_answers_late_does_not_look_like_a_stall(self):
        # The controller may run about 47 messages behind (docs/protocol/BRING_UP_SEQUENCE.md): after a drive
        # command the replies can show no motion for that long. A healthy arm must not be stopped for it.
        def late(n, plant):
            plant.frozen = set(range(6)) if n < 60 else set()
        outs, result = run(Plant(), on_cycle=late)
        self.assertEqual(result.axes_done, vh.HOMING_SEQUENCE)

    def test_every_axis_uses_the_vendors_own_distance_and_time(self):
        self.assertEqual([a.max_distance for a in vh.AXES], [99999, 30000, 10000, 10000, 10000, 10000])
        self.assertEqual([a.max_time_s for a in vh.AXES], [110.0, 60.0, 90.0, 55.0, 75.0, 15.0])

    def test_a_creep_that_never_finds_the_edge_ends_on_the_time_limit(self):
        plant = Plant(bands={}, frozen={vh.SHOULDER})
        plant.mode[vh.SHOULDER] = "S"
        with self.assertRaises(vh.HomeError) as caught:
            run_generator(lambda first: vh._Run(first, 0).fine(vh.SHOULDER), plant, cycle_s=0.1)
        self.assertEqual(caught.exception.code, vh.ERR_TIMEOUT)

    def test_a_gripper_that_does_not_move_ends_its_drives_like_the_vendors(self):
        # The vendor has no minimum travel: a gripper that cannot move stalls at once and is zeroed where it is.
        # The lab-day ALIGNED check, not the home, is what catches that.
        outs, result = run(Plant(frozen={vh.GRIPPER}))
        self.assertEqual(result.axes_done, vh.HOMING_SEQUENCE)

    def test_a_gripper_stall_ends_like_the_vendor_clear_first_and_within_a_few_cycles(self):
        # The lab DLL checks every ImpactCondTicks (2) cycles for at most ImpactCondEnc (2) counts of motion,
        # then sends 47 before 4D 0 (trace05; docs/protocol/LEDGER.md). Half open to the open stop is 3000 counts.
        outs, _ = run_generator(lambda first: vh._Run(first, 0).gripper_drive(-165), Plant())
        cmds = [o.cmd for o in outs]
        drive, stop = cmds.index(vh.MOVE), len(cmds) - 1 - cmds[::-1].index(vh.MOVE)
        self.assertEqual(cmds[stop - 1], vh.CLEAR)
        stroke = -(-3000 // int(165 * 0.5))
        self.assertLessEqual(stop - drive, stroke + 8)

    def test_a_late_controller_does_not_make_a_gripper_look_stalled(self):
        plant = Plant()

        def late(n, p):
            p.frozen = {vh.GRIPPER} if n < 45 else set()     # the replies show no motion for the first 40 cycles
        run_generator(lambda first: vh._Run(first, 0).gripper_drive(-165), plant, on_cycle=late, lag=40)
        self.assertEqual(plant.reported(vh.GRIPPER), 3000)                   # half open to the open stop

    def test_one_quiet_check_ends_the_gripper_drive_as_the_vendors_does(self):
        frozen = set(range(20, 23))                  # 3 fresh replies standing still: one whole quiet 2-reply check
        plant = Plant()
        run_generator(lambda first: vh._Run(first, 0).gripper_drive(-165), plant,
                      on_cycle=lambda n, p: setattr(p, "frozen", {vh.GRIPPER} if n in frozen else set()))
        self.assertLess(plant.reported(vh.GRIPPER), 3000)

    def test_the_reply_carries_the_echoed_id(self):
        packet = bytearray(64)
        packet[0] = 77
        self.assertEqual(vh.decode_reply(bytes(packet), 0.0).echo, 77)

    def test_every_error_first_sends_the_stop_then_raises(self):
        plant = Plant()
        with self.assertRaises(vh.HomeError) as caught:
            run(plant, on_cycle=lambda n, p: setattr(p, "emergency", n > 50))
        outs = caught.exception.outs
        tail = outs[-10:]
        self.assertEqual([o.cmd for o in tail], [vh.CLEAR] + [vh.MOVE] * 6 + [vh.NOP, vh.NOP, vh.MODE])
        self.assertEqual([o.mask for o in tail[1:7]], [1 << n for n in range(6)])
        self.assertTrue(all(o.arg32 == 0 for o in tail[1:7]))
        self.assertEqual((tail[-1].mask, tail[-1].arg16), (0xFF, vh.MODE_S))

    def test_the_stop_after_an_error_holds_the_setpoints_at_the_measured_position(self):
        plant = Plant()
        with self.assertRaises(vh.HomeError) as caught:
            run(plant, on_cycle=lambda n, p: setattr(p, "emergency", n > 50))
        final = caught.exception.outs[-1].setpoints
        self.assertEqual(list(final), [plant.reported(n) for n in range(6)])

    def test_the_motors_are_never_commanded_after_an_error_because_the_generator_stops(self):
        plant = Plant()
        sent = []

        def watch(n, p):
            p.emergency = n > 50
            sent.append(n)
        with self.assertRaises(vh.HomeError):
            run(plant, on_cycle=watch)
        self.assertLess(len(sent), 200)


class SearchTimingTests(unittest.TestCase):
    @staticmethod
    def reply(axis, position=0, *, on=False, lag=0, echo=-1):
        counts = [0] * 6
        counts[axis] = position
        return vh.Reply(tuple(counts), (1 << axis) if on else 0, 0, lag=lag, echo=echo)

    def at_forward_drive(self, axis, *, mode_position=0):
        cfg = vh.AXES[axis]
        home = vh._Run(self.reply(axis), 0)
        search = home.COARSE[cfg.type](home, axis)
        out = next(search)
        while (out.cmd, out.mask) != (vh.MOVE, 1 << axis):
            out = search.send(self.reply(axis, mode_position))
        self.assertEqual(out.arg32, cfg.velocity)
        return search

    def advance_nops(self, search, out, replies):
        for reply in replies:
            self.assertEqual(out.cmd, vh.NOP)
            out = search.send(reply)
        return out

    def test_gripper_drain_waits_even_when_idle_ids_wrap_past_a_stale_echo(self):
        axis = vh.GRIPPER
        drive = vh._Run(self.reply(axis), 0).gripper_drive(-165)
        self.assertEqual(next(drive).cmd, vh.MOTORS)
        self.assertEqual(drive.send(self.reply(axis)).cmd, vh.MODE)
        self.assertEqual(drive.send(self.reply(axis)).cmd, vh.MOVE)
        out = drive.send(self.reply(axis, lag=2, echo=254))
        stale = [self.reply(axis, lag=(2 + i) % 255, echo=254) for i in range(1, 256)]
        out = self.advance_nops(drive, out, stale)
        out = self.advance_nops(drive, out, [self.reply(axis, lag=2, echo=255), self.reply(axis, lag=2, echo=1)])
        out = self.advance_nops(drive, out, [self.reply(axis, lag=2)] * 12)
        self.assertEqual(out.cmd, vh.CLEAR)

    def test_forward_drain_waits_for_drive_echo_then_five_replies(self):
        for axis in (vh.BASE, vh.WRIST_M1):
            with self.subTest(axis=axis):
                search = self.at_forward_drive(axis)
                # Last drive has ID 1 after wrap. A stale echo delays the drain even though
                # polling adds new idle packets and the live lag never reaches zero.
                out = search.send(self.reply(axis, lag=2, echo=254))
                for lag, echo in ((3, 254), (3, 255), (3, 1)):
                    out = self.advance_nops(search, out, [self.reply(axis, lag=lag, echo=echo)])
                stalled_passes = 5 if axis == vh.BASE else 2
                replies = 5 + stalled_passes * (1 + vh.AXES[axis].impact_ticks)
                out = self.advance_nops(search, out, [self.reply(axis, lag=3)] * replies)
                self.assertEqual(out.cmd, vh.CLEAR)

    def test_forward_drain_that_never_ends_hits_the_axis_time_limit(self):
        # The joint is already driving during the drain, so a controller whose echo never
        # advances must end in the MaxTime error, not an endless wait.
        axis = vh.BASE
        search = self.at_forward_drive(axis)
        late = vh.AXES[axis].max_time_s + 1
        stuck = vh.Reply((0,) * 6, 0, late, lag=2, echo=254)
        search.send(vh.Reply((0,) * 6, 0, 0, lag=2, echo=254))
        with self.assertRaises(vh.HomeError) as caught:
            for _ in range(5):
                search.send(stuck)
        self.assertEqual(caught.exception.code, vh.ERR_TIMEOUT)

    def test_forward_switch_off_is_followed_by_five_replies(self):
        for axis in (vh.BASE, vh.WRIST_M1):
            with self.subTest(axis=axis):
                search = self.at_forward_drive(axis)
                on = self.reply(axis, on=True)
                out = self.advance_nops(search, search.send(on), [on] * 5)
                out = self.advance_nops(search, out, [self.reply(axis)] * 6)
                self.assertEqual(out.cmd, vh.CLEAR)

    def test_type_14_distance_starts_after_grace(self):
        axis = vh.BASE
        far = vh.AXES[axis].max_distance
        search = self.at_forward_drive(axis)
        out = search.send(self.reply(axis))
        out = self.advance_nops(search, out, [self.reply(axis, -far)] * 5)
        out = self.advance_nops(search, out, [self.reply(axis, -far - 2)])
        self.assertEqual(out.cmd, vh.NOP)
        out = search.send(self.reply(axis, -2 * far - 1))
        self.assertEqual(out.cmd, vh.CLEAR)

    def test_type_15_distance_starts_before_drive(self):
        axis = vh.WRIST_M1
        far = vh.AXES[axis].max_distance
        search = self.at_forward_drive(axis, mode_position=-500)
        out = search.send(self.reply(axis, -500 - far + 4))
        out = self.advance_nops(search, out, [self.reply(axis, -500 - far + 4)] * 5)
        out = self.advance_nops(search, out, [self.reply(axis, -500 - far)])
        self.assertEqual(out.cmd, vh.NOP)
        self.assertEqual(search.send(self.reply(axis, -500 - far - 2)).cmd, vh.CLEAR)

    def test_type_15_stall_samples_each_pass_and_resets_on_motion(self):
        axis = vh.WRIST_M1
        search = self.at_forward_drive(axis)
        out = search.send(self.reply(axis))
        out = self.advance_nops(search, out, [self.reply(axis)] * 5)
        # Quiet pass (1), two wait replies (40, 50), moving pass (50, measured
        # from 1), then two quiet passes each followed by its two wait replies.
        positions = [1, 40, 50, 50, 51, 80, 100, 52, 90, 99]
        out = self.advance_nops(search, out, [self.reply(axis, p) for p in positions])
        self.assertEqual(out.cmd, vh.CLEAR)

    def test_fine_flag_alone_controls_fine_search(self):
        def reverse_completed(home, axis):
            yield from home.cycle()

        home = vh._Run(self.reply(vh.BASE, on=True), 0)
        with mock.patch.dict(home.COARSE, {14: reverse_completed}):
            search = home.axis(vh.BASE, slave=False, fine=True, offset=0)
            self.assertEqual(next(search).cmd, vh.NOP)
            sent = []
            while len(sent) < 2:          # fine search: 47 then Mode S, after it settles; the tail's 47 is followed by Mode T
                out = search.send(self.reply(vh.BASE, on=True))
                if out.cmd != vh.NOP:
                    sent.append((out.cmd, out.arg16))
            self.assertEqual(sent, [(vh.CLEAR, 0), (vh.MODE, vh.MODE_S)])

    def test_gripper_counts_down_from_drive_echo_and_samples_in_that_window(self):
        for moving, countdown in ((True, 120), (False, 12)):
            with self.subTest(moving=moving):
                axis = vh.GRIPPER
                home = vh._Run(self.reply(axis), 0).gripper_drive(-165)
                out = next(home)
                for command in (vh.MOTORS, vh.MODE):
                    self.assertEqual(out.cmd, command)
                    out = home.send(self.reply(axis))
                self.assertEqual(out.cmd, vh.MOVE)
                out = home.send(self.reply(axis, lag=2, echo=254))
                for lag, echo in ((3, 254), (3, 255), (3, 1)):
                    out = self.advance_nops(home, out, [self.reply(axis, lag=lag, echo=echo)])
                out = self.advance_nops(
                    home, out, [self.reply(axis, n * 3 if moving else 0, lag=3) for n in range(1, countdown + 1)])
                self.assertEqual(out.cmd, vh.MOVE if moving else vh.CLEAR)


class VariantTests(unittest.TestCase):
    def test_single_axis_runs_skip_the_prepass_and_the_sweep(self):
        outs, result = run(Plant(), axes=(vh.SHOULDER,))
        self.assertEqual(result.axes_done, (vh.SHOULDER,))
        sent = commands(outs)
        self.assertEqual(sent[0], [vh.MODE, 0x04, vh.MODE_S, 0])          # slave pairs first, coupled motors before the axis
        self.assertNotIn([vh.MOTORS, 0x20, 1, 0], sent)                   # the gripper was not touched
        self.assertEqual(sum(1 for c in sent if c[0] == vh.SET_POSITION), 4)   # elbow, m1, m2, shoulder

    def test_a_newer_controller_version_skips_the_extra_mode_messages_and_clears_after_each_48(self):
        old, _ = run(Plant(), version=0)
        new, _ = run(Plant(), version=9)
        self.assertGreater(sum(1 for o in old if o.cmd == vh.MODE and o.arg16 == vh.MODE_T),
                           sum(1 for o in new if o.cmd == vh.MODE and o.arg16 == vh.MODE_T))
        sent = commands(new)
        first_48 = next(i for i, c in enumerate(sent) if c[0] == vh.SET_POSITION)
        self.assertEqual(sent[first_48 + 1], [vh.CLEAR, 0, 0, 0])

    def test_starting_on_the_shoulder_switch_drives_off_it_first(self):
        # Shoulder switch band covers the start: the type 16 search must go the other way first.
        plant = Plant(bands={**Plant().bands, 1: (-100, 4500)})
        outs, _ = run(plant)
        first_moves = [c for c in commands(outs) if c[0] == vh.MOVE and c[3] != 0][:2]
        self.assertEqual(first_moves[0], [vh.MOVE, 0x04, 0, -45])          # coupled elbow first, then the shoulder (+V)


class ModuleHygieneTests(unittest.TestCase):
    def test_importing_the_module_loads_no_usb_and_no_legacy_code(self):
        code = ("import sys; import scorbot.vendor_home; "
                "bad = [m for m in sys.modules if m.split('.')[0] in ('usb', 'libdef', 'libcomm', 'numpy')]; "
                "print(bad)")
        out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True,
                             cwd=Path(__file__).resolve().parent.parent).stdout.strip()
        self.assertEqual(out, "[]")


if __name__ == "__main__":
    unittest.main()
