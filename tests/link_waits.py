"""Skip the legacy link waits in tests whose subject is bytes or order, not timing.

Every ``libdef.check`` waits out the 30 ms link gap since the last write, then sleeps the
write and read delays. A real ``connect`` handshake is 144 messages, about 5 s of waiting.
The gap is checked against a fake controller in test_link_pacing and the sleeps are pinned
in test_legacy_golden; a test about something else does not need to wait them out.
"""

import time
from types import SimpleNamespace
from unittest import mock

from scorbot.vendor_home_source import VendorHomeSource

try:
    from tests.controller_model import ControllerModel
except ImportError:
    from controller_model import ControllerModel

_real_sleep = time.sleep  # captured before any test patches time.sleep


def skip_link_waits(case, libdef):
    """For the rest of ``case``: no link gap, and ``libdef``'s sleeps only yield, so worker
    threads still take turns without spinning the test thread out."""
    case.enterContext(mock.patch.object(libdef, "CONTROLLER_PERIOD", 0))
    case.enterContext(mock.patch.object(libdef, "time", SimpleNamespace(sleep=lambda seconds: _real_sleep(0))))


def use_dry_clock(case, robot):
    """Run the fake wire and its controller deadlines on packet time."""
    wire = ControllerModel()
    libdef = robot._legacy("libdef")
    case.enterContext(mock.patch.object(libdef, "time", wire))
    case.enterContext(mock.patch.object(libdef, "_clock", wire.monotonic))
    case.enterContext(mock.patch("scorbot.dry_link.time", wire))
    for name in ("libcomm", "libsync"):
        # Keep yielding at the handoff between command and idle workers.
        case.enterContext(mock.patch.object(robot._legacy(name), "time", SimpleNamespace(
            monotonic=wire.monotonic, sleep=lambda seconds: _real_sleep(0))))
    case.enterContext(mock.patch("scorbot.homing.VendorHomeSource", new=lambda **kwargs:
        VendorHomeSource(clock=wire.monotonic, **kwargs)))
    case.enterContext(mock.patch("scorbot.streaming.time", wire))
    case.enterContext(mock.patch("scorbot.stream_control.time", wire))
