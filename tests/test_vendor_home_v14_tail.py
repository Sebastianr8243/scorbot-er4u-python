"""Check the version-14 shoulder pre-pass against SCORBASE on the real controller (PL127)."""

import json
from pathlib import Path

import pytest

from scorbot import vendor_home as vh
from tests.vendor_home_plant import Backlog, Plant, run

FIXTURE = json.loads((Path(__file__).parent / "fixtures" / "scorbase_home_tail_v14.json").read_text(encoding="utf-8"))
MODE_S = [vh.MODE, 0xFF, vh.MODE_S, 0]


def shoulder_tail_bounds(outs):
    # The default plant starts off the shoulder switch. Its first clear stops the shoulder;
    # the next nonzero drive starts the elbow group.
    first = next(i for i, out in enumerate(outs) if out.cmd == vh.CLEAR)
    last = next(i for i in range(first + 1, len(outs)) if outs[i].cmd == vh.MOVE and outs[i].arg32)
    return first, last


@pytest.fixture(scope="module", params=[0, 3], ids=["no-lag", "backlog"])
def home(request):
    depth = request.param
    plant = Backlog(Plant(), depth) if depth else Plant()
    outs, _ = run(plant, version=14, lag=depth)
    return outs, depth


@pytest.fixture
def shoulder_tail(home):
    outs, _ = home
    first, last = shoulder_tail_bounds(outs)
    return outs[first:last + 1]


def test_shoulder_tail_has_the_captured_non_nop_sequence(shoulder_tail):
    steps = [[out.cmd, out.mask, out.arg16, out.arg32] for out in shoulder_tail if out.cmd != vh.NOP]
    assert steps == FIXTURE["steps"]


def test_each_48_carries_zero_for_its_motor(shoulder_tail):
    motors = [mask.bit_length() - 1 for cmd, mask, _, _ in FIXTURE["steps"] if cmd == vh.SET_POSITION]
    zeroed = [out for out in shoulder_tail if out.cmd == vh.SET_POSITION]
    assert [out.mask for out in zeroed] == [1 << motor for motor in motors]
    for motor, out, captured in zip(motors, zeroed, FIXTURE["setpoints_on_48"]):
        assert out.setpoints[motor] == captured[motor] == 0


def test_each_48_is_consumed_before_its_clear(home, shoulder_tail):
    _, depth = home
    zeros = [i for i, out in enumerate(shoulder_tail) if out.cmd == vh.SET_POSITION]
    for i, captured in zip(zeros, FIXTURE["nops_before_clear"]):
        clear = next(j for j in range(i + 1, len(shoulder_tail)) if shoulder_tail[j].cmd != vh.NOP)
        assert shoulder_tail[clear].cmd == vh.CLEAR
        assert captured > 0
        # Backlog applies the 48 and echoes it on the depth-th subsequent exchange.
        assert clear - i - 1 >= max(1, depth)


def test_mode_s_precedes_the_first_48_at_zero_offset(shoulder_tail):
    first_zero = next(i for i, out in enumerate(shoulder_tail) if out.cmd == vh.SET_POSITION)
    assert MODE_S in [[out.cmd, out.mask, out.arg16, out.arg32] for out in shoulder_tail[:first_zero]]


def test_nonzero_offset_move_finishes_before_the_first_48():
    outs, _ = run(Plant(), version=14, axes=(vh.SHOULDER,))
    first_zero = next(i for i, out in enumerate(outs) if out.cmd == vh.SET_POSITION)
    mode = next(out for out in reversed(outs[:first_zero]) if out.cmd == vh.MODE)
    assert [mode.cmd, mode.mask, mode.arg16, mode.arg32] == MODE_S
    clear = outs[first_zero - 1]
    assert clear.cmd == vh.CLEAR
    offset = vh.position_vector(vh.SHOULDER, vh.AXES[vh.SHOULDER].offset)
    assert clear.setpoints == tuple(count + offset.get(motor, 0) for motor, count in enumerate(mode.setpoints))


def assert_impact_aborts_at(index, axis, depth):
    plant = Plant()

    def impact(n, _):
        # A single bad reply catches checks that only inspect the final reply of a wait.
        plant.impact = 0x02 if n == index else 0

    with pytest.raises(vh.HomeError) as caught:
        run(Backlog(plant, depth) if depth else plant, version=14, on_cycle=impact, lag=depth)
    error = caught.value
    assert (error.code, error.axis) == (vh.ERR_IMPACT, axis)
    assert error.outs[index + 1].aborting
    assert error.outs[index + 1].cmd == vh.CLEAR


def test_any_impact_reply_during_the_tail_aborts_immediately(home):
    outs, depth = home
    first, last = shoulder_tail_bounds(outs)
    final_mode = next(i for i in range(last - 1, first, -1)
                      if [outs[i].cmd, outs[i].mask, outs[i].arg16, outs[i].arg32] == MODE_S)
    for index in range(first, final_mode + 1):
        assert_impact_aborts_at(index, vh.SHOULDER, depth)


def test_impact_during_search_waits_and_drains_aborts_immediately(home):
    outs, depth = home
    shoulder_wait = next(i for i, out in enumerate(outs) if out.cmd == vh.NOP)
    elbow_drive = next(i for i, out in enumerate(outs) if out.cmd == vh.MOVE and out.arg32 == 100)
    assert outs[elbow_drive + 1].cmd == vh.NOP  # Drain with lag, the settle wait without it.
    assert_impact_aborts_at(shoulder_wait, vh.SHOULDER, depth)
    assert_impact_aborts_at(elbow_drive + 1, vh.ELBOW, depth)
