"""Connect and vendor Home against desk fakes, with the real handshake and idle worker."""

from array import array
from unittest import mock

import pytest

from scorbot import ScorbotError, pacing
from scorbot.lab.dry_link import DryScorbot
from scorbot.simulated import SimulatedScorbot
from scorbot.vendor_home_source import VENDOR_HOME_ORDER
from tests.test_controller_version import VersionArm
from tests.test_link_pacing import FakeLink


class ConnectLink(FakeLink):
    """Keep the status bytes fresh, but lag the echo byte using FakeLink's queue."""

    wMaxPacketSize = 64

    def __init__(self):
        super().__init__()
        self.endpoint_in = self.endpoint_out = self
        self.arm = VersionArm(14)
        self.lags = []
        self.echo_override = None

    def write(self, data, timeout=None):
        self.arm.write(data, timeout)
        return super().write(data, timeout)

    def read(self, buffer, timeout=None):
        reply = bytearray(len(buffer))
        size = super().read(reply, timeout)
        reply[1:] = self.arm.reply[1:]
        if self.echo_override is not None:
            reply[0] = self.echo_override(self.sent)
        self.lags.append(pacing.echo_lag(self.sent, reply))
        buffer[:] = array("B", reply)
        return size

    def close(self):
        pass


class OnePerReceivedLink(ConnectLink):
    """A new arrival can take one queued message, with at least 24 ms between takes, even for a 47."""

    def _run(self):
        pass  # a read or elapsed time alone cannot advance the controller

    def write(self, data, timeout=None):
        size = super().write(data, timeout)
        if self.now >= self.next_take:
            self.echo = self.queue.pop(0)
            self.next_take = self.now + self.period_s
        return size


@pytest.fixture
def connected(monkeypatch):
    robots = []

    def connect(link):
        robot = DryScorbot(link=link)
        lib = robot._legacy("libdef")
        lib.pace_reset()
        monkeypatch.setattr(lib, "time", link)
        monkeypatch.setattr(lib, "_clock", link.monotonic)
        robots.append((robot, lib))
        robot.connect()
        return robot

    yield connect
    for robot, lib in robots:
        try:
            robot.disconnect()
        finally:
            lib.pace_reset()


@pytest.mark.parametrize("link_type", [ConnectLink, OnePerReceivedLink], ids=["periodic", "one_per_received"])
def test_connect_leaves_no_backlog(connected, link_type):
    link = link_type()
    robot = connected(link)
    assert robot.controller_version == 14
    start = len(link.lags)
    # A snapshot's index counts complete replies. Wait for at least 200 more, then inspect every one.
    robot._input.snapshot(after_index=start + 199, timeout=5)
    assert link.lags[start - 1] <= 3, f"lag at connect was {link.lags[start - 1]}"
    assert max(link.lags[start:start + 200]) <= 3
    assert link.drops == 0


@pytest.mark.parametrize("lag", [4, 43, None])
def test_home_refuses_backlog(connected, lag):
    link = ConnectLink()
    robot = connected(link)
    robot.enable()
    link.echo_override = lambda sent: 0 if lag is None else (sent - lag - 1) % pacing.ID_RING + 1
    robot.get_state(after_index=len(link.lags) + 1)
    with mock.patch.object(robot, "_command", side_effect=AssertionError("Home sent an order")) as command, \
            mock.patch.object(robot, "_record") as record:
        detail = "unreadable" if lag is None else str(lag)
        with pytest.raises(ScorbotError, match=rf"lag.*{detail}"):
            robot.vendor_home()
        command.assert_not_called()
        assert [call.args[0] for call in record.call_args_list] == ["home_refused"]
        assert record.call_args.kwargs["lag"] == lag


@pytest.mark.parametrize(("read_version", "override", "expected"), [(14, {}, 14), (None, {}, 0), (14, {"controller_version": 0}, 0)])
def test_home_uses_the_controller_version(read_version, override, expected):
    with SimulatedScorbot() as robot:
        robot.enable()
        robot.controller_version = read_version
        with mock.patch.object(robot, "_record", wraps=robot._record) as record:
            robot.vendor_home(**override)
        start = next(call for call in record.call_args_list if call.args == ("home_start",))
        home = next(command for command in robot.sim.commands if command[0] == VENDOR_HOME_ORDER)
        assert home[1].version == start.kwargs["controller_version"] == expected
