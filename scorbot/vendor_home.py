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

The planner moves (fine back-off, offset and pre-pass pitch) are the DLL's ``OffsetAx`` S-curve
(``planner_setpoints``, ``docs/protocol/VENDOR_PLANNER_MOVE.md``), pinned message by message to the DLL's own
stream on the fake controller (``tests/fixtures/vendor_planner_moves.json``). After an interruption
or other ``HomeError``, keep driving the generator through its abort messages until it raises.

Counts here are the controller's: ``raw24 - 0x7FFFFF`` (``docs/protocol/VENDOR_DLL_PROTOCOL.md``
section 6), the same counts as ``scorbot.state``'s ``signed_encoder_counts`` since 2026-11-04.
"""

from collections.abc import Generator
from dataclasses import dataclass
from math import sqrt, trunc

from .pacing import ID_RING, PLANNER_PERIOD_S
from .vendor_profile import VendorProfile
from .packet import PENDANT_ABORT
from .state import COUNT_ZERO, ERROR_OFFSETS, IMPACT_DETECT_COUNTS, signed_error_word

ZERO24 = COUNT_ZERO
"""Raw 24-bit reading of a count of zero (``scorbot.state.COUNT_ZERO``, the one definition)."""
UNUSED_SLOT = 0
"""Unused setpoint slots 6 and 7: raw zero bytes in every PL51 OUT packet."""

NOP, CLEAR, MODE, SLAVE, MOVE, SET_POSITION = 0x0D, 0x47, 0x4F, 0x4C, 0x4D, 0x48
SETTLE_MAX_POLLS = 60
"""Most polls ``settle`` sends before a ``48`` (SCORBASE needed 3 to 22, PL137; the controller drops its queue at ~51)."""
REPLAY_JUMP = 20
REPLAY_ZERO_WINDOW = 50
CONTROL_OFF, MOTORS = 0x73, 0x42
MODE_T, MODE_H, MODE_S = 0x54, 0x48, 0x53

BASE, SHOULDER, ELBOW, WRIST_M1, WRIST_M2, GRIPPER = range(6)
NAMES = ("base", "shoulder", "elbow", "wrist_m1", "wrist_m2", "gripper")

PLANNER_FACTOR = 0.2
"""``OffsetAx``'s speed factor for every homing planner move (``docs/protocol/VENDOR_PLANNER_MOVE.md`` section 2)."""
PLANNER_TICK_S = PLANNER_PERIOD_S
"""The planner clock advances this much per message (``PCPeriod`` x ``USBCPeriod``), whatever the link's pace."""
PLANNER_SETTLE_CYCLES = 3
"""Messages ``OffsetAx`` waits after its queue has drained, before the caller goes on (section 6)."""
MAX_SPEED = (6500, 6500, 6500, 6500, 6500, 15000)
"""``ER4Ax1-6.ini`` ``MaxSpeed``, counts per second."""
MAX_ACCEL = (11000, 11000, 11000, 11000, 11000, 50000)
"""``ER4Ax1-6.ini`` ``MaxAccel``, counts per second squared."""
GRIPPER_MAX_CYCLES = 120
"""The vendor's gripper countdown, in processed replies (LEDGER PL20–PL23)."""

ERR_EMERGENCY, ERR_IMPACT, ERR_TIMEOUT = 300, 201, 561
ERR_TRAVEL = 572  # Used by the post-Home joint move.
ERR_BAD_REPLY, ERR_STOPPED = 575, 14
"""A reply that cannot be read; a stop or cancel asked for from outside (14 is the legacy ``STOPPED``)."""
ERR_REPLAY = 576
"""Home stopped after an echo jumped back at least 20 IDs within 50 messages of a ``48``."""
ERR_USB = 577
"""The USB link failed part-way (raised by the worker through ``VendorHomeSource.interrupt``)."""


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


def _accel_bound_seconds(distance, max_accel, *, accel, jerk):
    ratio = float(max_accel) / float(distance)
    return sqrt(1.5 / ((1.0 - jerk) * (1.0 - accel) * ratio * accel))


def planner_duration_ms(distance, factor, *, max_speed=MAX_SPEED, max_accel=MAX_ACCEL, accel=0.3, jerk=0.3):
    """The DLL's move duration in ms for per-motor ``distance`` in counts (``FUN_10010896``, LEDGER PL97, section 3
    of ``VENDOR_PLANNER_MOVE.md``); 0 when nothing moves. Also used by ``MoveJoint`` and ``JawMetric``."""
    distance = [abs(d) for d in distance]
    terms = [trunc(1.5 / ((1.0 - accel) * factor) * d) for d in distance]
    largest = max(terms, default=0)
    if largest == 0:
        return 0
    scale = float(0x7FFFFFF5 // largest)
    seconds = max(trunc(scale * t) // s for t, s in zip(terms, max_speed)) / scale + 0.001
    peak = 1.5 / ((1.0 - jerk) * (1.0 - accel) * seconds * seconds * accel)
    if any(trunc(peak * d) > a for d, a in zip(distance, max_accel)):
        accel_limit = min(a for d, a in zip(distance, max_accel) if d)
        seconds = _accel_bound_seconds(max(distance), accel_limit, accel=accel, jerk=jerk)
    return trunc(1000.0 * seconds + 1.0)


def planner_setpoints(start, target):
    """Every message of ``OffsetAx``'s planner move (state 4 of ``0x10025afc``, ``VENDOR_PLANNER_MOVE.md`` section 5):
    ``start + trunc((target - start) * s)`` per motor in whole counts, ``s`` the S-curve at 0, 24, 48 ms ... while
    the clock has not passed T, then the target. Empty when no motor moves."""
    start, target = [int(v) for v in start], [int(v) for v in target]
    delta = [t - s for s, t in zip(start, target)]
    total_ms = planner_duration_ms(delta, PLANNER_FACTOR)
    if total_ms == 0:
        return []
    profile = VendorProfile(total_ms / 1000.0, 0.3, 0.3)
    out, clock = [], 0.0
    while True:
        s = profile.sample(clock).position
        out.append(tuple(a + trunc(d * s) for a, d in zip(start, delta)))
        clock += PLANNER_TICK_S
        if profile.total_time < clock:
            break
    out.append(tuple(target))
    return out


@dataclass(frozen=True)
class ReplayEvent:
    jump: int
    counts: tuple
    messages_since_zero: int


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
    replay: ReplayEvent | None = None
    """Diagnostics carried with the first stop message; never encoded on the wire."""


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
    """The six signed 16-bit error words (``scorbot.state.ERROR_OFFSETS``). Moves and jogs check them
    (``motion_problem``); nothing in the home decides on them."""

    def motion_problem(self) -> str | None:
        """Why a move or jog must end with error 201, or None: the impact flag, or an arm motor's error word
        strictly above its ``ImpactDetect``, the DLL's own check (LEDGER PL98). The gripper may hold an object."""
        if self.impact:
            return f"impact flag {self.impact:#04x}"
        over = [f"{name} {error}" for (name, limit), error in zip(list(IMPACT_DETECT_COUNTS.items())[:5], self.errors)
                if abs(error) > limit]
        return f"position error above ImpactDetect: {', '.join(over)} counts" if over else None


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
        self.active_axis = None
        self.aborting = False
        self.newest_echo = None  # enabled by run() for Home, which owns replay detection
        self.last_zero = None

    # --- primitives ---------------------------------------------------------------------------
    def send(self, cmd, mask=0, arg16=0, arg32=0, *, replay=None):
        if cmd == SET_POSITION:
            self.last_zero = self.cycles + 1
        self.reply = yield Out(cmd, mask, arg16, arg32, tuple(self.setp), self.aborting, replay)
        self.cycles += 1
        if self.reply.emergency and not self.aborting:
            raise HomeError(ERR_EMERGENCY, "emergency input active")
        if self.reply.pendant_abort and not self.aborting:
            raise HomeError(ERR_STOPPED, "pendant Abort pressed")
        if not self.aborting and self.newest_echo is not None:
            jump = self.replay_jump(self.reply.echo)
            since_zero = None if self.last_zero is None else self.cycles - self.last_zero
            # A replay soon after a 48 can resend old-frame setpoints. PL140 also records a harmless jump.
            if jump >= REPLAY_JUMP and since_zero is not None and since_zero <= REPLAY_ZERO_WINDOW:
                yield from self.stop_replay(jump, since_zero)
        if self.version > 8 and self.active_axis is not None and not self.aborting:
            self.check_impact(self.active_axis)
        return self.reply

    def replay_jump(self, echo):
        if not 1 <= echo <= ID_RING:
            return 0
        advance = (echo - self.newest_echo) % ID_RING
        # Use the shorter direction around the ring. A small stale reply can't move the watermark back.
        if not 1 <= self.newest_echo <= ID_RING or advance <= ID_RING // 2:
            self.newest_echo = echo
            return 0
        return ID_RING - advance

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
        """Poll until the echo reaches the last message sent before this call, as SCORBASE does before every
        ``48`` that follows a ``47`` (40 of 40, PL137). A ``48`` sent before the controller has taken the CLEAR
        preceded the 2026-12-11 replay of pre-zero setpoints. Bounded by the axis's ``MaxTime`` and ``SETTLE_MAX_POLLS``."""
        polls = 0
        # A reply with no readable echo keeps the previous lag, so it proves nothing: poll again.
        while self.reply.echo == 0 or self.reply.lag is None or self.reply.lag > polls:
            if polls >= SETTLE_MAX_POLLS:
                raise HomeError(ERR_TIMEOUT, "the controller did not echo the CLEAR before a zero", axis)
            yield from self.cycle()
            if axis is not None:
                self.check_time(axis)
            polls += 1

    def zero(self, mask, axis=None, *, target_zero=False):
        """Settle, then ``48``. With ``target_zero`` the masked setpoints go to 0 only in the ``48`` itself: polls
        carrying 0 in the old encoder frame would drive the joint before it is zeroed."""
        yield from self.settle(axis)
        if target_zero:
            for motor in range(6):
                if mask >> motor & 1:
                    self.setp[motor] = 0
        yield from self.send(SET_POSITION, mask)

    def hold(self):
        self.setp = list(self.reply.counts)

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
        """``OffsetAx``: the planner move from the setpoints last sent to the measured counts plus ``deltas``
        (every motor, as the DLL copies all measured counts into the target), one setpoint per message. Then let
        the controller's queue drain and wait 3 cycles before the clear: a ``47`` sent earlier would throw away
        the end of the move still queued in the controller."""
        target = list(self.reply.counts)
        for m, d in deltas.items():
            target[m] += d
        for values in planner_setpoints(self.setp, target):
            self.setp = list(values)
            yield from self.cycle()
            self.check_time(axis)
        yield from self.drain(axis)
        yield from self.wait(PLANNER_SETTLE_CYCLES)
        yield from self.send(CLEAR)

    def fine(self, a):
        """Back off the switch in coarse steps, then creep back onto its edge."""
        cfg = AXES[a]
        back = max(10, abs(cfg.noenc90) // 450)
        creep = 1 if a in (WRIST_M1, WRIST_M2) else 2
        sign = 1 if cfg.velocity > 0 else -1
        back_dir, creep_dir = (1, -1) if cfg.type == 14 else (-1, 1)
        back_dir, creep_dir = back_dir * sign, creep_dir * sign
        self.hold()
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
            # As 0x1000a75c: drain until the step is consumed, then 3 cycles, then 47. A 47 sent while the step
            # is still queued races it, and the switch bit read next would predate it.
            yield from self.cycle()
            yield from self.drain(a)
            yield from self.wait(3)
            yield from self.send(CLEAR)
            self.check_impact(a)
            self.check_time(a)

    def tail(self, a, offset):
        newer = self.version > 8
        yield from self.wait(10)
        self.hold()
        yield from self.wait(1)
        yield from self.send(CLEAR)
        if offset or newer:
            yield from self.send(MODE, 0xFF, MODE_S)
        if offset:
            yield from self.ramp(position_vector(a, offset), a)
            self.check_impact(a)
        if not newer:
            yield from self.mode_t(a)
        zero_order = {SHOULDER: (ELBOW, WRIST_M1, WRIST_M2, SHOULDER), ELBOW: (WRIST_M1, WRIST_M2, ELBOW),
                      WRIST_M1: (WRIST_M2, WRIST_M1), WRIST_M2: (WRIST_M1, WRIST_M2)}.get(a, (a,))
        for motor in zero_order:
            yield from self.zero(1 << motor, a, target_zero=newer)
            if newer:
                # Let the controller consume the zero before clearing, even if the link reports no lag.
                yield from self.drain(a)
                yield from self.cycle()
                yield from self.send(CLEAR)
                yield from self.drain(a)
        if not newer:
            yield from self.drain(a)
        # Holding on a pre-zero reply would put the old count back in a zeroed motor's setpoint.
        self.hold()
        yield from self.wait(2)
        yield from self.send(MODE, 0xFF, MODE_S)
        self.check_impact(a)

    def axis(self, a, *, slave, fine, offset):
        self.active_axis = a
        self.axis_t0 = self.reply.now
        if slave:
            yield from self.slave_pairs(a)
        yield from self.COARSE[AXES[a].type](self, a)
        if AXES[a].type == 17:
            yield from self.zero(1 << a, a)
            yield from self.wait(20)
        else:
            if fine:
                yield from self.fine(a)
            yield from self.tail(a, offset)
        self.active_axis = None

    # --- the whole home --------------------------------------------------------------------------
    def prepass(self):
        """The ER-4u pre-pass: shoulder and elbow without offsets, close the gripper, then the wrists."""
        yield from self.axis(SHOULDER, slave=False, fine=False, offset=0)
        yield from self.axis(ELBOW, slave=False, fine=False, offset=0)
        yield from self.gripper_drive(-AXES[GRIPPER].velocity)
        yield from self.zero(1 << GRIPPER)
        yield from self.wait(20)
        yield from self.axis(WRIST_M2, slave=False, fine=False, offset=AXES[WRIST_M2].offset)
        yield from self.axis(WRIST_M1, slave=False, fine=False, offset=0)
        self.hold()
        yield from self.send(CLEAR)
        yield from self.send(MODE, 0xFF, MODE_S)
        yield from self.ramp(position_vector(WRIST_M1, PREPASS_PITCH_COUNTS), WRIST_M1)
        self.check_impact(WRIST_M1)

    def sweep(self):
        """End-of-group sweep: zero every axis again, one at a time, and switch the gripper off."""
        yield from self.wait(1)
        yield from self.send(CLEAR)
        self.hold()
        if self.version < 9:
            yield from self.send(MODE, 0x3F, MODE_T)
        for a in range(6):
            yield from self.zero(1 << a, target_zero=True)
            yield from self.wait(1)
            yield from self.send(CLEAR)
            yield from self.send(MODE, 1 << a, MODE_S)
            yield from self.wait(1)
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

    def stop_replay(self, jump, since_zero):
        event = ReplayEvent(jump, self.reply.counts, since_zero)
        self.aborting = True
        self.hold()
        # The legacy jog stop holds the same snapshot on every message (PL125).
        yield from self.send(CLEAR, replay=event)
        yield from self.send(MODE, 0x3F, MODE_S)
        yield from self.send(CONTROL_OFF, 0x20)
        yield from self.send(MOTORS, 0x20)
        raise HomeError(ERR_REPLAY, f"controller replayed old messages after a zero (echo jumped back {jump}); "
                        "the arm was held; re-run Home", self.active_axis)

    def run(self, axes):
        self.newest_echo = self.reply.echo
        try:
            if self.reply.pendant_abort:
                raise HomeError(ERR_STOPPED, "pendant Abort pressed")
            return (yield from self.home(axes))
        except HomeError as error:
            if error.code != ERR_REPLAY:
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
