"""Skip the legacy link waits in tests whose subject is bytes or order, not timing.

Every ``libdef.check`` waits out the 30 ms link gap since the last write, then sleeps the
write and read delays. A real ``connect`` handshake is 144 messages, about 5 s of waiting.
The gap is checked against a fake controller in test_link_pacing and the sleeps are pinned
in test_legacy_golden; a test about something else does not need to wait them out.
"""

import time
from types import SimpleNamespace
from unittest import mock

_real_sleep = time.sleep  # captured before any test patches time.sleep


def skip_link_waits(case, libdef):
    """For the rest of ``case``: no link gap, and ``libdef``'s sleeps only yield, so worker
    threads still take turns without spinning the test thread out."""
    case.enterContext(mock.patch.object(libdef, "CONTROLLER_PERIOD", 0))
    case.enterContext(mock.patch.object(libdef, "time", SimpleNamespace(sleep=lambda seconds: _real_sleep(0))))
