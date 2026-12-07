"""The vendor's Home as a pure state machine: commands in, replies out. Never imports ``usb``.

``vendor_home(first_reply)`` is a generator. It yields one ``Out`` (a command plus the setpoint
table every message carries), receives the controller's ``Reply``, and returns a ``HomeResult``
when the home is done or raises ``HomeError``. It sends nothing, sleeps nowhere and knows no
transport; ``encode_out`` and ``decode_reply`` turn the two ends into the 64-byte packets.

Where it comes from. The order, the per-axis search types, the coupled-motor drives and the ``48``
zeroing follow ``docs/protocol/VENDOR_HOMING_TRACE.md``. The command sequence was checked against a
recording of Intelitek's own ``USBC.dll`` running ``Home('A')`` against a fake controller
(``tests/fixtures/vendor_home_trace05.json``, ``tests/test_vendor_home.py``). The OUT bytes are the
vendor's; the replies in that recording were a model of the arm, and the real controller's
acceptance is unverified (root ``CONTRIBUTING.md``, changed 2026-10-08).

The planner moves (fine back-off, offset and pre-pass pitch) use straight ramps of at most
``RAMP_COUNTS_PER_CYCLE`` per cycle. The DLL uses its jerk-limited planner. After an interruption
or other ``HomeError``, keep driving the generator through its abort messages until it raises.

Counts here are the controller's: ``raw24 - 0x7FFFFF`` (``docs/protocol/VENDOR_DLL_PROTOCOL.md``
section 6), the same counts as ``scorbot.state``'s ``signed_encoder_counts`` since 2026-11-04.
"""

from collections.abc import Generator
from dataclasses import dataclass

from .pacing import ID_RING
from .packet import PENDANT_ABORT
from .state import COUNT_ZERO, ERROR_OFFSETS, signed_error_word

ZERO24 = COUNT_ZERO
"""Raw 24-bit reading of a count of zero (``scorbot.state.COUNT_ZERO``, the one definition)."""
UNUSED_SLOT = 0
"""Unused setpoint slots 6 and 7: raw zero bytes in every PL51 OUT packet."""

NOP, CLEAR, MODE, SLAVE, MOVE, SET_POSITION = 0x0D, 0x47, 0x4F, 0x4C, 0x4D, 0x48
CONTROL_OFF, MOTORS = 0x73, 0x42
MODE_T, MODE_H, MODE_S = 0x54, 0x48, 0x53

BASE, SHOULDER, ELBOW, WRIST_M1, WRIST_M2, GRIPPER = range(6)
NAMES = ("base", "shoulder", "elbow", "wrist_m1", "wrist_m2", "gripper")

RAMP_COUNTS_PER_CYCLE = 6
"""Largest setpoint change per cycle in any planner move (about 370 counts/s at 16 ms a cycle)."""
GRIPPER_MAX_CYCLES = 120
"""The vendor's gripper countdown, in processed replies (LEDGER PL20–PL23)."""

ERR_EMERGENCY, ERR_IMPACT, ERR_TIMEOUT = 300, 201, 561
ERR_TRAVEL = 572  # Used by the post-Home joint move.
ERR_BAD_REPLY, ERR_STOPPED = 575, 14
"""A reply that cannot be read; a stop or cancel asked for from outside (14 is the legacy ``STOPPED``)."""
ERR_USB = 577
"""The USB link failed part-way (raised by the worker through ``VendorHomeSource.interrupt``)."""
ERR_REPLAY = 578
"""Ours: the controller re-ran old messages (its echoed ID went back) while they were not all plain holds."""
REPLAY_DEPTH = 50
"""How far back the controller can re-run: on 2026-12-07 the echoed ID went back to 49 below the last ID sent
(five times, three right after a ``47``), and the arm followed the old setpoints. ``settle`` waits until this many
plain holds (``0D``, setpoints unchanged) in a row have been sent, so a re-run repeats only the hold."""
REPLAY_SAFE_COUNTS = 35
"""A re-run message is harmless if its setpoints are within this of the current ones (half of ImpactDetect 70)
and its command does nothing when repeated (``0D``, ``47``, a mode, ``4D`` 0)."""


class HomeError(Exception):
    """The home must stop and the motors go off. ``code`` follows the vendor's error numbers."""

    def __init__(self, code, message, axis=None):
        super().__init__(f"{code}: {message}")
        self.code = code
        self.axis = axis


@dataclass(frozen=True)
class AxisConfig:
    """One axis' ``[Homing]`` settings (``ER4Ax1-6.ini``, ``docs/protocol/VENDOR_HOMING_TRACE.md``)."""
    name: str
    type: int
    velocity: int
    impact_enc: int
    impact_ticks: int
    max_time_s: float
    max_distance: int
    offset: int
    noenc90: int


AXES = (
    AxisConfig("base", 14, 110, 2, 5, 110.0, 99999, 0, -12770),
    AxisConfig("shoulder", 16, 90, 2, 10, 60.0, 30000, -190, -10216),
    AxisConfig("elbow", 14, 100, 2, 10, 90.0, 10000, 45, 10216),
    AxisConfig("wrist_m1", 15, 90, 2, 2, 55.0, 10000, 850, 2511),
    AxisConfig("wrist_m2", 16, -90, 5, 10, 75.0, 10000, -690, 2511),
    AxisConfig("gripper", 17, -165, 2, 2, 15.0, 10000, 0, 0),
)
"""Every number is the vendor file's, including the base's 99,999 counts: a base that grinds on its stop is
caught by the vendor's stall reversal (``impact_enc`` in ``impact_ticks``), not by a distance of our own."""
HOMING_SEQUENCE = (SHOULDER, ELBOW, WRIST_M2, WRIST_M1, BASE, GRIPPER)
"""``HomingSeq`` 2, 3, 5, 4, 1, 6 of ``ROB_4u.INI`` (1-based) as axis numbers."""
PREPASS_PITCH_COUNTS = 1050
"""The ER-4u pre-pass moves wrist m1 by its offset + 200 once the wrists are zeroed."""

COUPLED = {BASE: (), SHOULDER: (ELBOW, WRIST_M1, WRIST_M2), ELBOW: (WRIST_M1, WRIST_M2),
           WRIST_M1: (WRIST_M2,), WRIST_M2: (WRIST_M1,), GRIPPER: ()}
"""Motors the vendor drives and zeroes together with each axis, in its order."""


def _trunc_div(value, divisor):
    return int(value / divisor)


def drive_values(axis, value):
    """``4D`` value for ``axis`` and for each coupled motor (truncating toward zero)."""
    table = {SHOULDER: {ELBOW: -_trunc_div(value, 2), WRIST_M1: -_trunc_div(value, 4),
                        WRIST_M2: _trunc_div(value, 4)},
             ELBOW: {WRIST_M1: _trunc_div(value, 2), WRIST_M2: -_trunc_div(value, 2)},
             WRIST_M1: {WRIST_M2: -value},
             WRIST_M2: {WRIST_M1: value}}
    return {axis: value, **table.get(axis, {})}


def position_vector(axis, delta):
    """Count change of ``axis`` and of each coupled motor for a move of ``delta`` counts."""
    table = {SHOULDER: {ELBOW: -delta, WRIST_M1: -_trunc_div(delta, 2), WRIST_M2: _trunc_div(delta, 2)},
             ELBOW: {WRIST_M1: _trunc_div(delta, 2), WRIST_M2: -_trunc_div(delta, 2)},
             WRIST_M1: {WRIST_M2: -delta},
             WRIST_M2: {WRIST_M1: delta}}
    return {axis: delta, **table.get(axis, {})}


@dataclass(frozen=True)
class Out:
    """One message to the controller; the setpoint table rides along on every one."""
    cmd: int
    mask: int = 0
    arg16: int = 0
    arg32: int = 0
    setpoints: tuple = (0, 0, 0, 0, 0, 0)
    aborting: bool = False
    """True for every message of an abort (the home's own, after a fault): the caller must not throw a
    second error into it, or the stop messages are cut short."""


@dataclass(frozen=True)
class Reply:
    """What the home needs from one IN packet. ``now`` is a monotonic time in seconds."""
    counts: tuple
    switches: int
    now: float
    impact: int = 0
    emergency: bool = False
    lag: int = 0
    """How many messages the controller is behind (sent ID minus the ID this reply echoes), measured by the caller."""
    echo: int = -1
    """The message ID this reply echoes (IN byte 0). The same ID twice in a row is a repeated, stale reply."""
    command: int = 0
    """The command this reply answers (IN byte 1, the controller's echo)."""
    result: int = 0
    """The command's 32-bit result, signed (IN bytes 11-14): the ``57`` torque reading, the ``72`` version."""
    pendant_abort: bool = False
    errors: tuple = ()
    """The six signed 16-bit error words (``scorbot.state.ERROR_OFFSETS``). Read for the impact message only;
    nothing in the home decides on them."""


@dataclass(frozen=True)
class HomeResult:
    axes_done: tuple
    cycles: int
    seconds: float


def encode_out(out, sequence):
    """The 64-byte OUT packet: ID, command, mask, 16-bit and 32-bit arguments, eight setpoint slots."""
    packet = bytearray(64)
    packet[0] = sequence & 0xFF
    packet[4] = out.cmd
    packet[5] = out.mask & 0xFF
    packet[6:8] = (out.arg16 & 0xFFFF).to_bytes(2, "little")
    packet[8:12] = out.arg32.to_bytes(4, "little", signed=True)
    slots = [*out.setpoints, UNUSED_SLOT, UNUSED_SLOT]
    for index, value in enumerate(slots[:8]):
        packet[12 + 4 * index:16 + 4 * index] = int(value).to_bytes(4, "little", signed=True)
    return bytes(packet)


REPLY_MIN_LENGTH = 60
"""An IN packet shorter than this cannot be decoded at all (``decode_reply`` raises)."""


def decode_reply(packet, now):
    """Parse an IN packet: byte 1 command echo, byte 2 bit 0 emergency, byte 5 switches, bytes 11-14 result,
    24-bit counts, byte 59 impact."""
    if len(packet) < 60:
        raise ValueError(f"reply too short: {len(packet)} bytes")
    counts = tuple(int.from_bytes(packet[19 + 5 * n:22 + 5 * n], "little") - ZERO24 for n in range(6))
    return Reply(counts=counts, switches=packet[5], now=now, impact=packet[59], emergency=bool(packet[2] & 1),
                 echo=packet[0], command=packet[1], result=int.from_bytes(packet[11:15], "little", signed=True),
                 pendant_abort=packet[3] in PENDANT_ABORT,
                 errors=tuple(signed_error_word(int.from_bytes(packet[o:o + 2], "little")) for o in ERROR_OFFSETS))


class _Run:
    """The state of one home. All its methods are generators to be driven with ``yield from``."""

    def __init__(self, first, version):
        self.reply = first
        self.version = version
        self.setp = list(first.counts)
        self.cycles = 0
        self.t0 = first.now
        self.axis_t0 = first.now
        self.aborting = False
        self.quiet = 0                    # plain holds in a row, the last message included
        self.last_setp = None
        self.recent = []                  # (cmd, arg32, setpoints) of the last REPLAY_DEPTH messages sent
        self.last_echo = first.echo if first.echo > 0 else None
        self.replays = 0                  # harmless re-runs seen (the echo went back over plain holds only)

    # --- primitives ---------------------------------------------------------------------------
    def send(self, cmd, mask=0, arg16=0, arg32=0):
        setp = tuple(self.setp)
        same = setp == self.last_setp
        self.quiet = self.quiet + 1 if cmd == NOP and same else 0
        self.recent = (self.recent + [(cmd, arg32, setp)])[-REPLAY_DEPTH:]
        self.last_setp = setp
        self.reply = yield Out(cmd, mask, arg16, arg32, setp, self.aborting)
        self.cycles += 1
        echo = self.reply.echo
        if echo > 0:
            back = (self.last_echo - echo) % ID_RING if self.last_echo is not None else 0
            self.last_echo = echo
            if 0 < back < ID_RING // 2:
                if not self.replay_was_harmless() and not self.aborting:
                    raise HomeError(ERR_REPLAY, f"the controller re-ran old messages (echo went back {back}) "
                                                f"that were not all holds near the current setpoints")
                self.replays += 1
        if self.reply.emergency and not self.aborting:
            raise HomeError(ERR_EMERGENCY, "emergency input active")
        if self.reply.pendant_abort and not self.aborting:
            raise HomeError(ERR_STOPPED, "pendant Abort pressed")
        return self.reply

    def replay_was_harmless(self):
        """A re-run repeats the last messages sent. Harmless if every one up to the latest ``47`` repeats to no
        effect: no zero, drive, motor or slave command, and setpoints within ``REPLAY_SAFE_COUNTS`` of the current
        ones (a setpoint from before a ``48`` is far off). What came after that ``47`` runs again in order."""
        if len(self.recent) < REPLAY_DEPTH:
            return False
        clears = [i for i, (cmd, _, _) in enumerate(self.recent) if cmd == CLEAR]
        window = self.recent[:clears[-1] + 1] if clears else self.recent
        for cmd, arg32, setp in window:
            if cmd in (SET_POSITION, SLAVE, MOTORS, CONTROL_OFF) or (cmd == MOVE and arg32 != 0):
                return False
            if max(abs(a - b) for a, b in zip(setp, self.setp)) > REPLAY_SAFE_COUNTS:
                return False
        return True

    def cycle(self):
        return self.send(NOP)

    def wait(self, count):
        for _ in range(count):
            yield from self.cycle()

    def drain(self, axis=None):
        """Wait for the last queued command's echo, excluding idle polls from the boundary.

        With ``axis``, the axis's ``MaxTime`` bounds the wait: the DLL's own wait can fail
        (the gripper drive checks its result), and the joint is already driving here."""
        polls = 0
        while self.reply.echo == 0:
            yield from self.cycle()
            if axis is not None:
                self.check_time(axis)
            polls += 1
        pending = self.reply.lag - polls
        echo = self.reply.echo
        while pending > 0:
            yield from self.cycle()
            if axis is not None:
                self.check_time(axis)
            if self.reply.echo != 0:
                # Only controller progress counts, even if our idle poll IDs wrap.
                pending -= (self.reply.echo - echo) % ID_RING
                echo = self.reply.echo

    def settle(self, axis=None):
        """Wait until the replies' counts include everything sent. The arm answers about 30 messages late
        (2026-12-07), so counts read earlier are old ones (pre-zero ones after ``48``), and a ``47`` sent earlier
        drops what is still queued: the echoed ID jumped from 107 to the ``47``'s 140, and the setpoint jumped
        with it. Every ``47`` that ends a setpoint move and every ``hold`` comes after this; the ``47`` that stops
        a drive or an abort does not wait.

        Then it keeps holding until the last ``REPLAY_DEPTH`` messages are all plain holds: the controller can
        re-run its last 49 messages (2026-12-07), and must then find nothing but this hold to repeat."""
        yield from self.drain(axis)
        yield from self.wait(2)           # the counts are one reply behind the echoed ID
        yield from self.quiet_down(axis)

    def quiet_down(self, axis=None):
        """Hold until the last ``REPLAY_DEPTH`` messages are plain holds of the current setpoints."""
        while self.quiet < REPLAY_DEPTH:
            yield from self.cycle()
            if axis is not None:
                self.check_time(axis)

    def hold_settled(self, axis=None):
        """``settle``, take the measured counts as the setpoints, then hold them ``REPLAY_DEPTH`` messages."""
        yield from self.settle(axis)
        self.hold()
        yield from self.quiet_down(axis)

    def hold(self):
        self.setp = list(self.reply.counts)
        if tuple(self.setp) != self.last_setp:
            self.quiet = 0                # the next messages carry a new setpoint

    def on(self, axis):
        return bool(self.reply.switches >> axis & 1)

    def check_time(self, axis):
        if self.reply.now - self.axis_t0 > AXES[axis].max_time_s:
            raise HomeError(ERR_TIMEOUT, f"homing time elapsed on {NAMES[axis]}", axis)

    def impact_text(self):
        """``0x02 (shoulder)`` plus the error words and counts of that reply: evidence for the lab log, no decision."""
        reply = self.reply
        motors = ", ".join(NAMES[n] for n in range(6) if reply.impact >> n & 1)
        return f"{reply.impact:#04x} ({motors}); error words {list(reply.errors)}; counts {list(reply.counts)}"

    def check_impact(self, axis):
        if self.reply.impact:
            raise HomeError(ERR_IMPACT, f"impact flag {self.impact_text()} on {NAMES[axis]}", axis)

    # --- mode, drive, stop --------------------------------------------------------------------
    def modes(self, letter, axes):
        for a in axes:
            yield from self.send(MODE, 1 << a, letter)

    def mode_t(self, axis):
        yield from self.modes(MODE_T, (axis, *COUPLED[axis]))

    def mode_h(self, axis):
        yield from self.modes(MODE_H, (axis,))

    def drive(self, axis, value, axis_first):
        values = drive_values(axis, value)
        order = (axis, *COUPLED[axis]) if axis_first else (*COUPLED[axis], axis)
        for a in order:
            yield from self.send(MOVE, 1 << a, 0, values[a])

    def stop(self, axis, *, clear=True):
        if clear:
            yield from self.send(CLEAR)
        for a in (*COUPLED[axis], axis):
            yield from self.send(MOVE, 1 << a, 0, 0)

    def slave_pairs(self, axis):
        for a in (*COUPLED[axis], axis):
            yield from self.send(MODE, 1 << a, MODE_S)
            yield from self.send(SLAVE, 1 << a)

    # --- waiting for a switch ------------------------------------------------------------------
    def wait_switch(self, axis, want):
        while self.on(axis) != want:
            yield from self.cycle()
            self.check_time(axis)

    def forward_search(self, axis):
        """Search through the switch for types 14 and 15, or return early to reverse."""
        cfg = AXES[axis]
        limit = 4 if cfg.type == 14 else 1
        yield from self.mode_t(axis)
        start = self.reply.counts[axis]
        yield from self.drive(axis, cfg.velocity, axis_first=False)
        yield from self.drain(axis)
        yield from self.wait(5)
        if cfg.type == 14:
            start = self.reply.counts[axis]
        prev = start
        stalls = 0
        while not self.on(axis):
            # The DLL pumps while its comm thread runs. The generator samples on each idle reply.
            yield from self.cycle()
            self.check_time(axis)
            cur = self.reply.counts[axis]
            if abs(cur - prev) < cfg.impact_enc:
                stalls += 1
                yield from self.wait(cfg.impact_ticks)
            else:
                stalls = 0
            if stalls > limit or abs(self.reply.counts[axis] - start) > cfg.max_distance:
                return
            prev = cur
        yield from self.wait_switch(axis, False)
        yield from self.wait(5)

    # --- the four search types -----------------------------------------------------------------
    def coarse_16(self, a):
        v = AXES[a].velocity
        yield from self.mode_t(a)
        if self.on(a):
            yield from self.drive(a, v, axis_first=False)
            yield from self.wait_switch(a, False)
            yield from self.stop(a, clear=False)
        yield from self.mode_h(a)
        yield from self.drive(a, -v, axis_first=True)
        yield from self.wait_switch(a, True)
        yield from self.stop(a)

    def coarse_14(self, a):
        v = AXES[a].velocity
        yield from self.forward_search(a)
        yield from self.stop(a)
        yield from self.mode_h(a)
        yield from self.drive(a, -v, axis_first=True)
        yield from self.wait_switch(a, True)
        yield from self.mode_t(a)
        yield from self.drive(a, -v, axis_first=False)
        yield from self.wait_switch(a, False)
        yield from self.stop(a)
        yield from self.mode_h(a)
        yield from self.drive(a, v, axis_first=True)
        yield from self.wait_switch(a, True)
        yield from self.stop(a)

    def coarse_15(self, a):
        v = AXES[a].velocity
        yield from self.forward_search(a)
        yield from self.stop(a)
        yield from self.mode_h(a)
        yield from self.drive(a, -v, axis_first=True)
        yield from self.wait_switch(a, True)
        yield from self.stop(a)

    def gripper_drive(self, value):
        """Drive until the vendor's stall check or countdown ends (LEDGER PL20–PL25)."""
        yield from self.send(MOTORS, 1 << GRIPPER, 1)
        yield from self.modes(MODE_T, (GRIPPER,))
        yield from self.send(MOVE, 1 << GRIPPER, 0, value)
        yield from self.drain()
        cfg = AXES[GRIPPER]
        sample = self.reply.counts[GRIPPER]
        for remaining in range(GRIPPER_MAX_CYCLES - 1, -1, -1):
            yield from self.cycle()
            if remaining > 109:
                sample = self.reply.counts[GRIPPER]
            elif remaining >= 4 and remaining % cfg.impact_ticks == 0:
                position = self.reply.counts[GRIPPER]
                if abs(position - sample) <= cfg.impact_enc:
                    yield from self.send(CLEAR)
                    break
                sample = position
        yield from self.send(MOVE, 1 << GRIPPER, 0, 0)
        yield from self.gripper_off()

    def gripper_off(self):
        yield from self.send(CONTROL_OFF, 1 << GRIPPER)
        yield from self.send(MOTORS, 1 << GRIPPER)

    def coarse_17(self, a):
        """Open, wait, close; the gripper has no switch. As the vendor's: whatever ends each drive ends it."""
        v = AXES[a].velocity
        yield from self.gripper_drive(v)
        yield from self.wait(15)
        yield from self.gripper_drive(-v)

    COARSE = {14: coarse_14, 15: coarse_15, 16: coarse_16, 17: coarse_17}

    # --- planner moves, fine search, tail -------------------------------------------------------
    def ramp(self, deltas, axis):
        """Send the planner setpoints and clear the queue."""
        targets = {m: self.reply.counts[m] + d for m, d in deltas.items()}
        start = {m: self.setp[m] for m in deltas}
        longest = max((abs(targets[m] - start[m]) for m in deltas), default=0)
        steps = max(1, -(-longest // RAMP_COUNTS_PER_CYCLE))
        for k in range(1, steps + 1):
            for m in deltas:
                self.setp[m] = start[m] + (targets[m] - start[m]) * k // steps
            yield from self.cycle()
            self.check_time(axis)
        yield from self.settle(axis)
        yield from self.send(CLEAR)

    def fine(self, a):
        """Back off the switch in coarse steps, then creep back onto its edge."""
        cfg = AXES[a]
        back = max(10, abs(cfg.noenc90) // 450)
        creep = 1 if a in (WRIST_M1, WRIST_M2) else 2
        sign = 1 if cfg.velocity > 0 else -1
        back_dir, creep_dir = (1, -1) if cfg.type == 14 else (-1, 1)
        back_dir, creep_dir = back_dir * sign, creep_dir * sign
        yield from self.hold_settled(a)
        yield from self.send(CLEAR)
        yield from self.send(MODE, 0xFF, MODE_S)
        first = True
        while self.on(a):
            step = 3 * back if first else back
            first = False
            yield from self.ramp(position_vector(a, back_dir * step), a)
            self.check_impact(a)
        yield from self.send(MODE, 0xFF, MODE_S)
        while not self.on(a):           # the vendor's creep: bounded by MaxTime, not by a count of creeps
            for motor, delta in position_vector(a, creep_dir * creep).items():
                self.setp[motor] += delta
            yield from self.wait(3)
            yield from self.send(CLEAR)
            self.check_impact(a)
            self.check_time(a)

    def tail(self, a, offset):
        yield from self.wait(10)
        yield from self.hold_settled(a)
        yield from self.wait(1)
        yield from self.send(CLEAR)
        if offset:
            yield from self.send(MODE, 0xFF, MODE_S)
            yield from self.ramp(position_vector(a, offset), a)
            self.check_impact(a)
        if self.version < 9:
            yield from self.mode_t(a)
        zero_order = {SHOULDER: (ELBOW, WRIST_M1, WRIST_M2, SHOULDER), ELBOW: (WRIST_M1, WRIST_M2, ELBOW),
                      WRIST_M1: (WRIST_M2, WRIST_M1), WRIST_M2: (WRIST_M1, WRIST_M2)}.get(a, (a,))
        for motor in zero_order:
            self.setp[motor] = 0          # as in the sweep: no later message may carry the pre-zero setpoint
            yield from self.send(SET_POSITION, 1 << motor)
            if self.version > 8:
                yield from self.settle(a)
                yield from self.send(CLEAR)
        yield from self.hold_settled(a)
        yield from self.wait(2)
        yield from self.send(MODE, 0xFF, MODE_S)
        self.check_impact(a)

    def axis(self, a, *, slave, fine, offset):
        self.axis_t0 = self.reply.now
        if slave:
            yield from self.slave_pairs(a)
        yield from self.COARSE[AXES[a].type](self, a)
        if AXES[a].type == 17:
            yield from self.send(SET_POSITION, 1 << a)
            yield from self.wait(20)
            return
        if fine:
            yield from self.fine(a)
        yield from self.tail(a, offset)

    # --- the whole home --------------------------------------------------------------------------
    def prepass(self):
        """The ER-4u pre-pass: shoulder and elbow without offsets, close the gripper, then the wrists."""
        yield from self.axis(SHOULDER, slave=False, fine=False, offset=0)
        yield from self.axis(ELBOW, slave=False, fine=False, offset=0)
        yield from self.gripper_drive(-AXES[GRIPPER].velocity)
        yield from self.send(SET_POSITION, 1 << GRIPPER)
        yield from self.wait(20)
        yield from self.axis(WRIST_M2, slave=False, fine=False, offset=AXES[WRIST_M2].offset)
        yield from self.axis(WRIST_M1, slave=False, fine=False, offset=0)
        yield from self.hold_settled(WRIST_M1)
        yield from self.send(CLEAR)
        yield from self.send(MODE, 0xFF, MODE_S)
        yield from self.ramp(position_vector(WRIST_M1, PREPASS_PITCH_COUNTS), WRIST_M1)
        self.check_impact(WRIST_M1)

    def sweep(self):
        """End-of-group sweep: zero every axis again, one at a time, and switch the gripper off."""
        yield from self.wait(1)
        yield from self.settle()
        yield from self.send(CLEAR)
        self.hold()
        if self.version < 9:
            yield from self.send(MODE, 0x3F, MODE_T)
        for a in range(6):
            self.setp[a] = 0
            yield from self.send(SET_POSITION, 1 << a)
            yield from self.settle()
            yield from self.send(CLEAR)
            yield from self.send(MODE, 1 << a, MODE_S)
            yield from self.settle()
        self.hold()
        yield from self.gripper_off()

    def abort(self):
        """Stop every motor, hold the setpoints at the measured position and go back to mode S."""
        self.aborting = True
        yield from self.send(CLEAR)
        for a in range(6):
            yield from self.send(MOVE, 1 << a, 0, 0)
        yield from self.wait(2)
        self.hold()                       # after the drives are off, so the setpoints do not pull anything back
        yield from self.send(MODE, 0xFF, MODE_S)

    def run(self, axes):
        try:
            if self.reply.pendant_abort:
                raise HomeError(ERR_STOPPED, "pendant Abort pressed")
            return (yield from self.home(axes))
        except HomeError:
            yield from self.abort()
            raise

    def home(self, axes):
        if axes is None:
            yield from self.prepass()
            order = HOMING_SEQUENCE
        else:
            order = tuple(axes)
        done = []
        for a in order:
            yield from self.axis(a, slave=True, fine=a != GRIPPER, offset=AXES[a].offset)
            done.append(a)
        if axes is None:
            yield from self.sweep()
            yield from self.gripper_off()
        return HomeResult(tuple(done), self.cycles, self.reply.now - self.t0)


def vendor_home(first, *, version=0, axes=None) -> Generator:
    """Home the arm the vendor's way. ``first`` is the latest reply; ``axes=None`` runs everything.

    ``version`` is the controller version from the ``72`` reply (below 9 sends the extra mode
    messages and skips the per-``48`` clears). ``axes`` homes just those axes, without the pre-pass
    or the sweep, the way the vendor's ``Home(axis_number)`` does.
    """
    return (yield from _Run(first, version).run(axes))
