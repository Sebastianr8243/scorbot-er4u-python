"""The velocity jog against the lab USBC.dll's own EnterManual / MoveManual / CloseManual (desk recording).

The golden fixture (``fixtures/dll_lab_manual.json``, made by ``tools/fixtures/make_manual_fixture.py``) holds what the lab
DLL wrote to a fake controller. Stack 2's side is the pure generator (``scorbot/vendor_manual.py``), the real
``Scorbot`` on the desk fake (``desk_wire.py``) and the simulator. The fake arm is our model: this compares messages
and setpoints and says nothing about how the arm moves.
"""

import json
import math
import struct
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from scorbot import ScorbotError, limits, nominal, vendor_home as vh, vendor_manual as vm
from scorbot import calibration, manual_jog, vendor_move
from scorbot.robot import MotionStopped
from scorbot.simulated import SimulatedScorbot
from scorbot.vendor_home_source import VendorHomeSource

try:
    from tests.controller_model import ControllerModel
    from tests.desk_wire import record_gripper
    from tests.vendor_home_plant import Plant
except ImportError:                                     # plain `unittest discover -s tests`
    from controller_model import ControllerModel
    from desk_wire import record_gripper
    from vendor_home_plant import Plant

FIXTURE = json.loads((Path(__file__).parent / "fixtures" / "dll_lab_manual.json").read_text(encoding="utf-8"))
CLOSE = ["0000004f3f530000000000", "0000007320000000000000", "0000004220000000000000"]   # CloseManual's end
LEGACY_STOP = ["47000000", "4f3f5300", "73200000", "42200000"]
OPEN = (-10 ** 6, 10 ** 6)
AXIS_FILES = ((-145, 145, -12770), (145, -145, -10216), (160, -160, 10216))


def slot(axis, speed, half_pi=1.5708):
    """VJ01: the lab axis files and the stored float32 divide."""
    negative, positive, noenc90 = AXIS_FILES[axis]
    manual = negative if speed < 0 else positive
    divided = struct.unpack("f", struct.pack("f", manual * (abs(speed) / 100) / 1000))[0]
    # Both pi constants match every fixture message; 1.5708 is the constant read in the DLL.
    return math.trunc(divided * (noenc90 / half_pi))


def curve(t):
    """VJ02: integrate the three acceleration segments in section 4."""
    velocity = 10 / 3
    acceleration = velocity / 0.285
    jerk = acceleration / 0.015
    if t <= 0:
        return 0.0
    if t < 0.015:
        return jerk * t ** 3 / 6
    if t < 0.285:
        return acceleration * (t * t / 2 - 0.015 * t / 2 + 0.015 ** 2 / 6)
    if t < 0.3:
        return 0.5 - velocity * (0.3 - t) + jerk * (0.3 - t) ** 3 / 6
    return 0.5 + (t - 0.3) * velocity


def trace_positions(axis, speed, close_at, *, half_pi=1.5708):
    """VJ02/VJ05: request close after zero-based message close_at."""
    scale = slot(axis, speed, half_pi)
    requested = close_at * 0.024
    end = requested + 0.3 if requested > 0.3 else 2 * requested
    positions = [math.trunc(scale * curve(k * 0.024)) for k in range(close_at + 1)]
    ramp = []
    k = close_at + 1
    while k * 0.024 <= end:
        t = k * 0.024
        if requested > 0.3:
            value = curve(requested) + 0.5 - curve(0.3 - (t - requested))
        else:
            value = 2 * curve(requested) - curve(2 * requested - t)
        ramp.append(math.trunc(scale * value))
        k += 1
    return (positions + ramp[:-1] if ramp else positions) + [(positions + ramp)[-1]] * 3


def steps(positions):
    return [b - a for a, b in zip(positions, positions[1:])]


def recorded_steps(sent, axis):
    """Consecutive differences from the opening 47, just like the raw fixture packets."""
    return steps([out.setpoints[axis] for out in sent])


def trace_commands(length, *, settled=True):
    return ([[0, "0000004700000000000000"]] if settled else []) + [
        [length - 3 + i, command] for i, command in enumerate(CLOSE)]


def reply(counts=(0,) * 6, **fields):
    return vh.Reply(counts=tuple(counts), switches=0, now=0.0, echo=1, **fields)


class Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


def drive(generator, *, follow=True, first=None, each=None, stop_at=None):
    """Run the generator against an arm that follows its setpoints (or holds still)."""
    sent, current = [], first or reply()
    try:
        out = next(generator)
        while True:
            sent.append(out)
            if len(sent) > 1600:
                raise AssertionError("jog did not close within 1600 messages")
            if each is not None:
                each(len(sent))
            if follow:
                current = reply(out.setpoints)
            if stop_at is not None and len(sent) == stop_at:
                out = generator.throw(vh.HomeError(vh.ERR_STOPPED, "a stop was requested"))
            else:
                out = generator.send(current)
    except StopIteration as done:
        return sent, done.value


def commands(sent):
    return [[i, vh.encode_out(o, 0)[1:12].hex()] for i, o in enumerate(sent) if o.cmd != vh.NOP]


def closed_jog(axis, speed, close_at, *, first=None, **kwargs):
    control = vm.JogControl(3.0, clock=Clock())
    return drive(vm.velocity_jog(first or reply(), axis, speed, control, OPEN, **kwargs),
                 each=lambda n: control.stop() if n == close_at + 1 else None)


class Planner(unittest.TestCase):
    def test_an_unlimited_elbow_stays_within_the_home_count_reach(self):
        """VJ10/CT14: with no vendor limit in the way, bisection has a finite count-frame bound."""
        now = dict.fromkeys(limits.RECORDED_MOTORS, 0)
        now["elbow"] = 100
        with mock.patch.object(nominal, "vendor_limit_problem", return_value=None):
            low, high = manual_jog._window(now, "elbow", dict(now))
        self.assertEqual(low, -(calibration.MAX_COUNTS_FROM_HOME + now["elbow"]))
        self.assertEqual(high, calibration.MAX_COUNTS_FROM_HOME - now["elbow"])

    def test_slot_matches_the_dll_formula(self):
        """VJ01: every offered axis, sign and whole percent, through its setpoints."""
        self.assertEqual(slot(0, 50), -589)
        mismatches = []
        for axis in range(3):
            for speed in (*range(-100, 0), *range(1, 101)):
                sent, _ = closed_jog(axis, speed, 24)
                actual = [out.setpoints[axis] for out in sent[:25]]
                expected = [math.trunc(slot(axis, speed) * curve(k * 0.024)) for k in range(25)]
                if actual != expected:
                    mismatches.append((axis, speed))
        self.assertEqual(len(mismatches), 0, f"axis/speed cases differ; first five: {mismatches[:5]}")

    def test_the_trace_table_speed_50(self):
        """VJ02: every row of section 4's k = 0..85 table."""
        expected = [0, -1, -5, -14, -27, -43, -64, -88, -117, -149, -186, -226, -271, -318, -365]
        expected += [math.trunc(-589 * (0.5 + (k * 0.024 - 0.3) * (10 / 3)))
                     for k in range(15, 72)]
        expected += [-3097, -3139, -3177, -3212, -3242, -3269, -3292, -3310,
                     -3325, -3335, -3342, -3345, -3345, -3345]
        candidates = [c for c in range(60, 80) if trace_positions(0, 50, c) == expected]
        self.assertEqual(candidates, [71], "request after k=71; ramp down starts at k=72")
        first = reply((100, -200, 300, -400, 500, -600))
        sent, run = closed_jog(0, 50, candidates[0], first=first)
        self.assertEqual(commands(sent), trace_commands(86))
        self.assertEqual([out.setpoints for out in sent],
                         [(100 + position, *first.counts[1:]) for position in expected])
        self.assertEqual((run.reason, run.end), ("stop", 100 - 3345))

    def test_every_recorded_jog_matches_exactly(self):
        """VJ03/VJ08: exact recordings, including ignored speed/sign re-sends.

        The fixture and ``recorded_steps`` both take consecutive differences from the opening 47.
        """
        for golden in FIXTURE["jogs"]:
            axis, speed = golden["axis"], golden["speed"]
            with self.subTest(axis=axis, speed=speed, label=golden["label"]):
                if golden["label"].startswith("Stop("):
                    # The Stop's own 47 holds the fake's measured counts (PL98, Stop copies them), not modelled.
                    before_stop = golden["commands"][1][0]
                    sent, _ = closed_jog(axis, speed, before_stop + 5)
                    self.assertEqual(commands(sent[:before_stop]), golden["commands"][:1])
                    self.assertEqual(recorded_steps(sent[:before_stop], axis),
                                     golden["steps"][:before_stop - 1])
                    continue
                candidates = []
                close_command = golden["commands"][1][0]
                close_range = range(max(0, close_command - 16), close_command)
                for c in close_range:
                    recorded = trace_positions(axis, speed, c)
                    if steps(recorded) == golden["steps"] and trace_commands(len(recorded)) == golden["commands"]:
                        candidates.append(c)
                self.assertEqual(len(candidates), 1, candidates)
                c = candidates[0]
                for half_pi in (1.5708, math.pi / 2):
                    self.assertEqual(steps(trace_positions(axis, speed, c, half_pi=half_pi)),
                                     golden["steps"])
                matches = []
                for candidate in close_range:
                    sent, _ = closed_jog(axis, speed, candidate)
                    if (commands(sent) == golden["commands"]
                            and recorded_steps(sent, axis) == golden["steps"]):
                        matches.append(candidate)
                self.assertEqual(matches, candidates, "exactly one close must reproduce commands and every step")
                sent, run = closed_jog(axis, speed, c)
                self.assertEqual(commands(sent), golden["commands"])
                self.assertEqual(recorded_steps(sent, axis), golden["steps"])
                self.assertTrue(all(out.setpoints[k] == 0 for out in sent for k in range(6) if k != axis))
                self.assertFalse(golden["other_slots_move"])
                self.assertEqual(run.reason, "stop")

    def test_no_47_when_not_settled(self):
        """VJ04, unverified case: follows the trace, no recording."""
        sent, _ = closed_jog(0, 50, 70, settled=False)
        expected = trace_positions(0, 50, 70)
        self.assertEqual(sent[0].cmd, vh.NOP)
        self.assertEqual(commands(sent), trace_commands(len(expected), settled=False))
        self.assertEqual([out.setpoints[0] for out in sent], expected)

    def test_close_after_the_ramp(self):
        """VJ05: cruise ends with the mirror ramp and a held three-message close.

        c=13/30 unverified case: follows the trace, no recording.
        """
        for c in (13, 30, 70):
            with self.subTest(close_at=c):
                sent, run = closed_jog(0, -50, c)
                expected = trace_positions(0, -50, c)
                self.assertEqual(commands(sent), trace_commands(len(expected)))
                self.assertEqual([out.setpoints[0] for out in sent], expected)
                self.assertEqual(run.end, expected[-1])
                self.assertEqual(run.reason, "stop")

    def test_close_during_the_ramp_is_reflected(self):
        """VJ05, unverified case: follows the trace, no recording."""
        for c in (0, 4, 10, 11):
            with self.subTest(close_at=c):
                sent, run = closed_jog(0, -50, c)
                expected = trace_positions(0, -50, c)
                self.assertEqual(commands(sent), trace_commands(len(expected)))
                self.assertEqual([out.setpoints[0] for out in sent], expected)
                self.assertEqual(run.end, math.trunc(2 * slot(0, -50) * curve(c * 0.024)))

    def test_keep_alive_runs_out_after_300_messages(self):
        """VJ06, unverified case: follows the trace, no recording.

        Off-by-one unverified: 300 messages (k=0..299) precede the ramp at k=300.
        """
        sent, run = drive(vm.velocity_jog(reply(), 0, -20, vm.JogControl(3.0, clock=Clock()), OPEN))
        expected = trace_positions(0, -20, 299)
        self.assertEqual(commands(sent), trace_commands(len(expected)))
        self.assertEqual([out.setpoints[0] for out in sent], expected)
        self.assertEqual(run.end, expected[-1])

    def test_renew_rearms_300_messages(self):
        """VJ06, unverified case: follows the trace, no recording.

        Off-by-one unverified: renew after k=199 gives k=200..499 before closing.
        """
        control = vm.JogControl(3.0, clock=Clock())
        sent, run = drive(vm.velocity_jog(reply(), 0, -20, control, OPEN),
                          each=lambda n: control.renew() if n == 200 else None)
        expected = trace_positions(0, -20, 499)
        self.assertEqual(commands(sent), trace_commands(len(expected)))
        self.assertEqual([out.setpoints[0] for out in sent], expected)
        self.assertEqual(run.end, expected[-1])

    def test_deadline_without_renew_closes(self):
        """VJ07: the wall clock closes even with messages left on the keep-alive."""
        clock = Clock()
        control = vm.JogControl(0.5, clock=clock)
        sent, run = drive(vm.velocity_jog(reply(), 0, -20, control, OPEN),
                          each=lambda n: setattr(clock, "now", n * 0.01))
        self.assertEqual(run.reason, "deadline")
        self.assertEqual([vh.encode_out(o, 0)[1:12].hex() for o in sent[-3:]], CLOSE)
        self.assertLess(len(sent), 70)           # 50 messages to the deadline, then the ramp-down

    def test_renew_keeps_it_going(self):
        """VJ07: renew also re-arms the wall-clock deadline."""
        clock = Clock()
        control = vm.JogControl(0.5, clock=clock)

        def tick(n):
            clock.now = n * 0.01
            if n < 200:
                control.renew()
        sent, run = drive(vm.velocity_jog(reply(), 0, -20, control, OPEN), each=tick)
        self.assertEqual(run.reason, "deadline")
        self.assertGreater(len(sent), 240)

    def test_renew_rejects_a_jog_already_ramping_down(self):
        clock = Clock()
        control = vm.JogControl(0.5, clock=clock)
        generator = vm.velocity_jog(reply(), 0, -20, control, OPEN)
        next(generator)
        for _ in range(25):
            generator.send(reply())
        clock.now = 0.6
        ramp_down = generator.send(reply())
        self.assertEqual(ramp_down.cmd, vh.NOP)
        with self.assertRaises(ScorbotError):
            control.renew()

    def test_renew_continues_past_30_seconds(self):
        """VJ07: repeated renewals allow a jog to continue until stopped."""
        clock = Clock()
        control = vm.JogControl(3.0, clock=clock)

        def tick(n):
            clock.now = n * 0.1
            if n < 400:
                control.renew()
            elif n == 400:
                control.stop()
        sent, run = drive(vm.velocity_jog(reply(), 0, -20, control, OPEN), each=tick)
        self.assertEqual(run.reason, "stop")
        self.assertGreater(len(sent), 400)

    def test_window_includes_the_ramp_down(self):
        """VJ07: the remaining close fits, including a close during acceleration."""
        for speed, window in ((-20, (-50, 600)), (20, (-600, 50)), (-5, (0, 40))):
            with self.subTest(speed=speed, window=window):
                sent, run = drive(vm.velocity_jog(reply(), 0, speed, vm.JogControl(3.0), window))
                self.assertEqual(run.reason, "limit")
                c = 0
                while True:
                    t = (c + 1) * 0.024
                    final = math.trunc(slot(0, speed) * (curve(t) + 0.5 if t > 0.3 else 2 * curve(t)))
                    if not window[0] <= final <= window[1]:
                        break
                    c += 1
                self.assertEqual([o.setpoints[0] for o in sent], trace_positions(0, speed, c))
                positions = [o.setpoints[0] for o in sent]
                self.assertTrue(all(window[0] <= p <= window[1] for p in positions), (min(positions), max(positions)))
                self.assertEqual([vh.encode_out(o, 0)[1:12].hex() for o in sent[-3:]], CLOSE)

    def test_at_the_edge_sends_nothing(self):
        """VJ07: an outward jog at the edge queues nothing."""
        sent, run = drive(vm.velocity_jog(reply(), 0, -20, vm.JogControl(), (-500, 0)))
        self.assertEqual((sent, run.reason), ([], "limit"))

    def test_a_stop_request_holds_the_measured_counts_with_the_legacy_stop(self):
        """VJ09: stopMov holds every slot at the last reply, without a ramp."""
        sent, run = drive(vm.velocity_jog(reply(), 0, -20, vm.JogControl(3.0), OPEN), follow=False, stop_at=30,
                          first=reply((5, 0, 0, 0, 0, 0)))
        self.assertTrue(run.stopped)
        self.assertEqual([vh.encode_out(o, 0)[4:8].hex() for o in sent[-4:]], LEGACY_STOP)
        self.assertEqual({o.setpoints for o in sent[-4:]}, {(5, 0, 0, 0, 0, 0)}, "the last reply's counts")

    def test_a_stop_holds_the_newest_measurement(self):
        """VJ09: the reply arriving with the stop supplies every held slot."""
        plant, stop = Plant(), threading.Event()
        source = VendorHomeSource(
            start=lambda first: vm.velocity_jog(first, 0, -20, vm.JogControl(3.0, clock=Clock()), OPEN),
            stop_event=stop, clock=Clock())
        packet = vh.encode_out(vh.Out(vh.NOP), 1)
        sent = []
        for n in range(40):
            plant.phys = [n * (axis + 1) - plant.off[axis] for axis in range(6)]
            answer = plant.reply(packet)
            if n == 10:
                stop.set()
                newest = vh.decode_reply(answer, 0).counts
            step = source(answer, packet[0] % 255 + 1)
            if step[0] != "send":
                break
            packet = step[1]
            sent.append(packet)
        else:
            self.fail("the stopped jog did not end")
        self.assertEqual(step, ("end",))
        self.assertIsNone(source.error)
        self.assertEqual(source.result.reason, "stopped")
        self.assertEqual([p[4:8].hex() for p in sent[-4:]], LEGACY_STOP)
        held = b"".join(int(v).to_bytes(4, "little", signed=True) for v in newest)
        self.assertEqual([p[12:36] for p in sent[-4:]], [held] * 4)

    def test_an_emergency_stops_then_faults(self):
        """VJ09: an emergency input sends the stop before raising."""
        alarm = reply(emergency=True)
        generator = vm.velocity_jog(reply(), 0, -20, vm.JogControl(3.0), OPEN)
        sent = [next(generator)]
        for _ in range(10):
            sent.append(generator.send(reply(sent[-1].setpoints)))
        with self.assertRaises(vh.HomeError) as caught:
            while True:
                sent.append(generator.send(alarm))
        self.assertEqual(caught.exception.code, vh.ERR_EMERGENCY)
        self.assertEqual([vh.encode_out(o, 0)[4] for o in sent[-4:]], [0x47, 0x4F, 0x73, 0x42])

    def test_an_impact_while_closing_or_stopping_still_closes_then_faults(self):
        """VJ09: an impact on the tail cannot cut its messages short."""
        for stop_at in (None, 30):
            with self.subTest(stop_at=stop_at):
                control = vm.JogControl(3.0, clock=Clock())
                generator = vm.velocity_jog(reply(), 0, -20, control, OPEN)
                sent = [next(generator)]
                with self.assertRaises(vh.HomeError) as caught:
                    while True:
                        if len(sent) == 40:
                            control.stop()
                        last = sent[-1]
                        hit = last.cmd != vh.NOP and last.cmd != vh.CLEAR or (stop_at and len(sent) > stop_at)
                        answer = reply(last.setpoints, impact=1 if hit else 0)
                        if stop_at and len(sent) == stop_at:
                            sent.append(generator.throw(vh.HomeError(vh.ERR_STOPPED, "a stop was requested")))
                        else:
                            sent.append(generator.send(answer))
                self.assertEqual(caught.exception.code, vh.ERR_IMPACT)
                self.assertEqual([vh.encode_out(o, 0)[4] for o in sent[-3:]], [0x4F, 0x73, 0x42])

    def test_a_position_error_past_70_faults_while_jogging_and_closing(self):
        """The DLL's 201 (LEDGER PL98): an arm motor's error word strictly above ImpactDetect, 70 counts."""
        def jog(value, closing, motor=0):
            control = vm.JogControl(3.0, clock=Clock())
            generator = vm.velocity_jog(reply(), 0, -20, control, OPEN)
            sent = [next(generator)]
            while True:
                if len(sent) == 40:
                    control.stop()
                last = sent[-1]
                hit = last.cmd in (vh.MODE, vh.CONTROL_OFF, vh.MOTORS) if closing else len(sent) == 20
                errors = tuple(value if hit and n == motor else 0 for n in range(6))
                try:
                    sent.append(generator.send(reply(last.setpoints, errors=errors)))
                except StopIteration as done:
                    return done.value

        for closing in (False, True):
            with self.subTest(closing=closing):
                with self.assertRaisesRegex(vh.HomeError, "position error") as caught:
                    jog(-71, closing)
                self.assertEqual(caught.exception.code, vh.ERR_IMPACT)
                self.assertEqual(jog(70, closing).reason, "stop")
                self.assertEqual(jog(999, closing, motor=5).reason, "stop")    # the gripper may hold an object

    def test_a_count_difference_alone_does_not_fault(self):
        """VJ09: a following-error fault comes from the controller's error word or impact bit."""
        _, run = drive(vm.velocity_jog(reply(), 0, -100, vm.JogControl(3.0, clock=Clock()), OPEN), follow=False)
        self.assertEqual(run.reason, "keepalive")
        self.assertGreater(run.end - run.start, 1000)

    def test_speed_and_axis_are_checked(self):
        """VJ07/VJ09: reject unsupported axes, speeds and deadlines before sending."""
        for axis, speed in ((0, 0), (0, 101), (0, 2.5), (0, True), (3, 20)):
            with self.subTest(axis=axis, speed=speed), self.assertRaises(ValueError):
                next(vm.velocity_jog(reply(), axis, speed, vm.JogControl(), OPEN))
        for deadline in (0.0, 5.0, float("nan"), True):
            with self.subTest(deadline=deadline), self.assertRaises(ValueError):
                vm.JogControl(deadline)


def ready():
    robot = SimulatedScorbot().connect()
    robot.enable()
    robot.vendor_home()
    return robot


class Simulated(unittest.TestCase):
    def setUp(self):
        self.robot = ready()
        self.addCleanup(self.robot.disconnect)

    def test_the_elbow_jogs_both_ways(self):
        """VJ10: the elbow's infinite travel cap allows both manual slot signs."""
        for speed in (5, -5):
            with self.subTest(speed=speed):
                before = self.robot.get_state().signed_encoder_counts["elbow"]
                jog = self.robot.start_velocity_jog("elbow", speed)
                time.sleep(0.2)
                after = jog.stop()
                moved = after.signed_encoder_counts["elbow"] - before
                self.assertGreater(moved * slot(2, speed), 0)
                self.assertEqual(jog.reason, "stop")
                self.assertIsNone(self.robot._fault)

    def test_a_jog_after_a_vendor_joint_move_drops_its_hold(self):
        """VJ10: a jog replaces the completed vendor move's target and idle hold."""
        target = list(vendor_move.home_joints())
        target[0] += math.radians(1)
        self.robot.move_joint_vendor(target, total_ms=3000)
        self.assertIsNotNone(self.robot._vendor_joint_target)
        self.assertIsNotNone(self.robot._vendor_joint_hold)
        jog = self.robot.start_velocity_jog("base", -5)
        time.sleep(0.2)
        jog.stop()
        self.assertIsNone(self.robot._vendor_joint_target)
        self.assertEqual(self.robot._vendor_joint_hold, self.robot.sim.vendor_packets[-1][12:32] + bytes(12))
        self.assertIsNone(self.robot._fault)

    def test_the_idle_hold_keeps_the_close_setpoint(self):
        """VJ15: close and request_stop leave a fixed hold even if the encoders drift."""
        for requested in (False, True):
            with self.subTest(request_stop=requested):
                jog = self.robot.start_velocity_jog("base", -20)
                time.sleep(0.2)
                if requested:
                    self.robot.request_stop()
                    with self.assertRaises(MotionStopped):
                        jog.stop()
                else:
                    jog.stop()
                last = self.robot.sim.vendor_packets[-1]
                expected = last[12:32] + bytes(12)
                self.assertEqual(self.robot._idle_setpoint(), expected)
                with self.robot.sim._lock:
                    self.robot.sim.counts["base"] += 25
                self.assertEqual(self.robot._idle_setpoint(), expected)

        with self.subTest(send_nothing=True):
            with mock.patch.object(manual_jog, "_window", side_effect=[OPEN, (0, 0)]):
                jog = self.robot.start_velocity_jog("base", -20)
                jog.stop()
            self.assertEqual(jog.reason, "limit")
            self.assertEqual(self.robot.sim.vendor_packets, [])
            start = jog._source.last_reply.counts[:5]
            expected = b"".join(int(v).to_bytes(4, "little", signed=True) for v in (*start, 0, 0, 0))
            self.assertEqual(self.robot._idle_setpoint(), expected)

    def test_stop_ramps_down_and_returns_the_state(self):
        """VJ05: stop collects the settled state after the close."""
        jog = self.robot.start_velocity_jog("base", -20)
        time.sleep(0.3)
        jog.renew()
        after = jog.stop()
        self.assertEqual(jog.reason, "stop")
        self.assertGreater(after.signed_encoder_counts["base"], 100)
        self.assertIsNone(self.robot._fault)
        packets = self.robot.sim.vendor_packets
        self.assertEqual(packets[0][4], 0x47)
        self.assertEqual([p[1:12].hex() for p in packets[-3:]], CLOSE)

    def test_the_deadline_ends_it_and_renew_then_says_so(self):
        """VJ07: an expired handle cannot renew; collecting it leaves no fault."""
        clock = ControllerModel()
        controller = vm.JogControl
        with mock.patch.object(vm, "JogControl", new=lambda deadline_s:
                               controller(deadline_s, clock=clock.monotonic)), \
                mock.patch("scorbot.simulated.time", SimpleNamespace(
                    monotonic_ns=time.monotonic_ns, sleep=clock.sleep)):
            jog = self.robot.start_velocity_jog("base", 20, deadline_s=0.2)
            deadline = time.monotonic() + 3
            while not jog.done and time.monotonic() < deadline:
                time.sleep(0)
            with self.assertRaisesRegex(ScorbotError, "deadline"):
                jog.renew()
            after = jog.stop()
        self.assertEqual(jog.reason, "deadline")
        self.assertLess(after.signed_encoder_counts["base"], -50)
        self.assertIsNone(self.robot._fault)

    def test_request_stop_and_the_pendant_abort_end_it_without_a_fault(self):
        """VJ09: both stop sources leave the vendor-homed session usable."""
        for stop in (self.robot.request_stop, self.robot._pendant_abort):
            with self.subTest(stop=stop.__name__):
                jog = self.robot.start_velocity_jog("base", 20)
                time.sleep(0.2)
                stop()
                with self.assertRaises(MotionStopped):
                    jog.stop()
                self.assertEqual(jog.reason, "stopped")
                self.assertIsNone(self.robot._fault)
                packets = self.robot.sim.vendor_packets
                self.assertEqual([p[4:8].hex() for p in packets[-4:]], LEGACY_STOP)
        self.robot.jog_joint("base", 1.0)        # the session still moves

    def test_the_joint_limit_ends_it(self):
        """VJ10: the vendor shoulder window ends the jog."""
        # Under 4 degrees up to the shoulder's vendor limit: each jog ends short of it, ramp-down included.
        for _ in range(3):
            jog = self.robot.start_velocity_jog("shoulder", 20, deadline_s=3.0)
            deadline = time.monotonic() + 10
            while jog.reason is None and time.monotonic() < deadline:
                time.sleep(0.05)
            after = jog.stop()
            self.assertEqual(jog.reason, "limit")
            self.assertGreater(after.signed_encoder_counts["shoulder"], 0)
            self.assertEqual(nominal.vendor_limit_excess(after.signed_encoder_counts), {})
        self.robot.start_velocity_jog("shoulder", -20).stop()       # away from it is still allowed

    def test_the_window_is_measured_from_where_the_worker_starts(self):
        """VJ10/VJ11: drift after the checks, from either side of zero, has no count offset."""
        real_settle = self.robot._settled_after_stop
        real_jog = vm.velocity_jog
        edge = 0
        while not nominal.vendor_limit_problem({**dict.fromkeys(limits.RECORDED_MOTORS, 0), "shoulder": edge + 1}):
            edge += 1
        for start in (-400, 100):
            with self.subTest(start=start):
                with self.robot.sim._lock:
                    self.robot.sim.counts["shoulder"] = start
                captured = []

                def settle_then_drift(*args, **kwargs):
                    state = real_settle(*args, **kwargs)
                    with self.robot.sim._lock:
                        self.robot.sim.counts["shoulder"] += 300
                    return state

                def capture(first, axis, speed, control, window, captured=captured, **kwargs):
                    captured.append((first.counts[axis], window))
                    return real_jog(first, axis, speed, control, window, **kwargs)

                with mock.patch.object(vm, "velocity_jog", side_effect=capture):
                    with mock.patch.object(self.robot, "_settled_after_stop", settle_then_drift):
                        jog = self.robot.start_velocity_jog("shoulder", 20, deadline_s=3.0)
                    deadline = time.monotonic() + 10
                    while jog.reason is None and time.monotonic() < deadline:
                        time.sleep(0.01)
                    after = jog.stop()
                self.assertEqual(jog.reason, "limit")
                self.assertEqual(captured[0][0], start + 300)
                self.assertEqual(captured[0][1][1], edge - (start + 300))
                last = int.from_bytes(self.robot.sim.vendor_packets[-1][16:20], "little", signed=True)
                self.assertEqual(after.signed_encoder_counts["shoulder"], last)
                self.assertLessEqual(last, edge)

    def test_refused_before_vendor_home(self):
        """VJ10: a legacy home cannot establish the vendor-limit zero."""
        robot = SimulatedScorbot().connect()
        self.addCleanup(robot.disconnect)
        robot.enable()
        robot.home(start_position_confirmed=True)
        queued = list(robot.sim.commands)
        with mock.patch.object(robot._commands, "put", wraps=robot._commands.put) as put:
            with self.assertRaisesRegex(ScorbotError, "vendor Home"):
                robot.start_velocity_jog("base", -5)
        put.assert_not_called()
        self.assertEqual(robot.sim.commands, queued)
        self.assertFalse(getattr(robot.sim, "vendor_packets", []))

    def test_the_vendor_limit_ends_it(self):
        """VJ10: vendor limits read absolute counts, even with a shifted session home."""
        now = dict.fromkeys(limits.RECORDED_MOTORS, 0)
        low, high = 0, 25001
        while high - low > 1:
            middle = (low + high) // 2
            if nominal.vendor_limit_problem({**now, "base": middle}):
                high = middle
            else:
                low = middle
        edge = low
        self.assertIsNone(nominal.vendor_limit_problem({**now, "base": edge}))
        self.assertIsNotNone(nominal.vendor_limit_problem({**now, "base": edge + 1}))
        with self.robot.sim._lock:
            self.robot.sim.counts["base"] = edge - 80
        self.robot._home_counts["base"] = (edge - 80) & 0xFFFF
        jog = self.robot.start_velocity_jog("base", -20, deadline_s=3.0)
        deadline = time.monotonic() + 10
        while jog.reason is None and time.monotonic() < deadline:
            time.sleep(0.01)
        after = jog.stop()
        self.assertEqual(jog.reason, "limit")
        self.assertGreater(after.signed_encoder_counts["base"], edge - 80)
        self.assertLessEqual(after.signed_encoder_counts["base"], edge)
        self.assertIsNone(nominal.vendor_limit_problem(after.signed_encoder_counts))
        self.assertIsNone(self.robot._fault)

    def test_past_a_vendor_limit_can_only_move_back(self):
        """VJ10: a pose past a vendor limit may recover, never worsen it."""
        with self.robot.sim._lock:
            self.robot.sim.counts["base"] = 25010
        self.robot._home_counts["base"] = 25010
        queued = list(self.robot.sim.commands)
        with mock.patch.object(self.robot._commands, "put", wraps=self.robot._commands.put) as put:
            with self.assertRaisesRegex(ValueError, "vendor limit"):
                self.robot.start_velocity_jog("base", -5)
        put.assert_not_called()
        self.assertEqual(self.robot.sim.commands, queued)
        jog = self.robot.start_velocity_jog("base", 5)
        time.sleep(0.1)
        after = jog.stop()
        self.assertLess(after.signed_encoder_counts["base"], 25010)
        self.assertIsNone(self.robot._fault)

    def test_refusals(self):
        """VJ09: bad input and concurrent streams queue no second motion."""
        with self.assertRaisesRegex(ValueError, "one of"):
            self.robot.start_velocity_jog("wrist_pitch", 10)
        with self.assertRaisesRegex(ValueError, "Speed"):
            self.robot.start_velocity_jog("base", 101)
        jog = self.robot.start_velocity_jog("base", -5)
        try:
            with self.assertRaisesRegex(ScorbotError, "active"):
                self.robot.start_velocity_jog("elbow", 5)
            with self.assertRaisesRegex(ScorbotError, "active"):
                self.robot.jog_joint("base", 1.0)
            with self.assertRaisesRegex(ScorbotError, "active"):
                self.robot.start_stream()
        finally:
            jog.stop()

    def test_refused_during_another_motion(self):
        """VJ09: the motion lock refuses a jog before it queues anything."""
        held, release = threading.Event(), threading.Event()

        def other():
            with self.robot._motion_lock:
                held.set()
                release.wait(5)
        thread = threading.Thread(target=other)
        thread.start()
        held.wait(5)
        try:
            with self.assertRaisesRegex(ScorbotError, "Another motion"):
                self.robot.start_velocity_jog("base", -5)
        finally:
            release.set()
            thread.join()

    def test_needs_enabled_and_homed(self):
        """VJ10: connection and motors alone do not permit a jog."""
        robot = SimulatedScorbot().connect()
        self.addCleanup(robot.disconnect)
        with self.assertRaisesRegex(ScorbotError, "Enable and home"):
            robot.start_velocity_jog("base", -5)
        robot.enable()
        with self.assertRaisesRegex(ScorbotError, "Enable and home"):
            robot.start_velocity_jog("base", -5)
        self.assertFalse(getattr(robot.sim, "vendor_packets", []))

    def test_a_stop_asked_before_refuses_once(self):
        """VJ09: a pending stop refuses one jog, then clears."""
        self.robot.request_stop()
        with self.assertRaises(MotionStopped):
            self.robot.start_velocity_jog("base", -5)
        self.robot.start_velocity_jog("base", -5).stop()

    def test_disconnect_ends_an_open_jog(self):
        """VJ09: disconnect collects the open jog."""
        robot = ready()
        robot.start_velocity_jog("base", -5)
        time.sleep(0.1)
        robot.disconnect()
        self.assertIsNone(robot._stream)


class DeskWire(unittest.TestCase):
    def test_the_real_scorbot_sends_the_dlls_commands(self):
        """VJ12: real workers on fake endpoints send the four-byte 42 tail."""
        def jog(robot):
            handle = robot.start_velocity_jog("base", -20)
            deadline = time.monotonic() + 30
            while handle._source.messages < 30 and handle.reason is None and time.monotonic() < deadline:
                time.sleep(0.01)
            return handle.stop(), handle._source.messages
        packets, outcome = record_gripper([("jog", 0, jog)])["jog"]
        self.assertNotIsInstance(outcome, Exception, outcome)
        self.assertGreaterEqual(outcome[1], 30)
        start = next(i for i, p in enumerate(packets) if p[4] == 0x47)
        end = next(i for i in range(start, len(packets)) if packets[i][4] == 0x42)
        ours = packets[start:end + 1]
        self.assertEqual([p[1:12].hex() for p in ours if p[4] != 0x0D][1:],
                         CLOSE)
        self.assertEqual(ours[-1][4:8], bytes.fromhex("42 20 00 00"))
        self.assertEqual({p[16:32] for p in ours}, {bytes(16)}, "only the base slot moves")
        self.assertGreater(int.from_bytes(ours[-1][12:16], "little", signed=True), 0)
        idle = [p for p in packets[end + 1:] if p[4] == vh.NOP]
        if not idle:
            self.skipTest("record_gripper recorded no idle packets after 42")
        self.assertEqual(idle[0][12:32], packets[end][12:32])


if __name__ == "__main__":
    unittest.main()
