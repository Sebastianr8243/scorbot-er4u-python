"""Vendor-style read-delay pacing from the echoed message ID. Pure: stdlib only, no USB, no sleeps.

The vendor DLL waits 1 ms before the next message when (sent ID minus the ID the reply echoes) is below
the queue limit, and about half the PCPeriod otherwise. Two users: the stream, only when ``Scorbot.start_stream``
is given ``adaptive_pacing=True``, and the vendor Home (always, at ``HOMING_BUFFERS``, through
``VendorHomeSource.pace``; docs/requirements/home-pacing.md). The numbers are the vendor's
(docs/design/STACK2_RESEARCH.md), unverified on the arm.
"""

# ours: the arm's controller dropped its backlog at about 51 (PL117), so a larger lag is a bad echo, not a backlog, and a
# lead check would compare against a guess: fault (PL125). Pacing keeps 21 or fewer in flight at the measured 24 ms
# (PL118), but a controller slower than its 30 ms wait builds more (lag 26 at 31 ms, desk), so the cap is not 21.
MAX_TRUSTED_LAG = 50
ID_RING = 255
"""The legacy message IDs run 1 to 255 and wrap to 1 (``libdef.countByte1``); an IN packet's byte 0 echoes the ID it answers."""
QUEUE_LIMIT = 45
"""The vendor INI's ``Buffers`` for normal moves (HomingBuffers 20, TPBuffers 6, ManualBuffers 4)."""
HOMING_BUFFERS = 20
"""The vendor INI's ``HomingBuffers``: the queue limit while homing (LEDGER PL03)."""
PC_PERIOD_S = 0.016
"""The vendor's ``PCPeriod``: the controller takes one message about every 16 ms (LEDGER PL05)."""
FAST_DELAY_S = 0.001
CONTROLLER_PERIOD_S = 0.030
"""The slowest write-to-write time once ``LINK_QUEUE_LIMIT`` are in flight. The arm's controller took one message per
23.8 to 23.9 ms in three Home runs on 2026-12-07 (the vendor INI's 24 ms cycle); pacing at exactly that left no
margin (a 26 ms controller overflowed on the desk), so this is set above it. Below the limit nothing waits."""
LINK_QUEUE_LIMIT = HOMING_BUFFERS
"""Messages in flight above which ``libdef.check`` sends no faster than ``CONTROLLER_PERIOD_S``, for every order.
The controller held at most 51 and then dropped its backlog (2026-12-07, LEDGER PL07)."""


def echo_lag(sent_id, reply):
    """Sent ID minus the ID the reply echoes, on the 1..255 ring; ``None`` if the reply echoes nothing usable."""
    echo = reply[0] if reply else 0
    if not 1 <= echo <= ID_RING:
        return None
    return (sent_id - echo) % ID_RING


def next_read_delay(lag, limit, period_s):
    """Seconds to wait before the next message: 1 ms while the controller is within ``limit``, else half the period.

    An unknown lag (``None``) gets the slow wait: never faster than the vendor when the echo is unreadable.
    """
    if lag is not None and lag < limit:
        return FAST_DELAY_S
    return period_s / 2


def make_pace(limit=QUEUE_LIMIT, period_s=PC_PERIOD_S):
    """A ``pace(sent_id, reply) -> seconds`` for the stream order; ``period_s`` is the controller's PCPeriod."""
    return lambda sent_id, reply: next_read_delay(echo_lag(sent_id, reply), limit, period_s)
