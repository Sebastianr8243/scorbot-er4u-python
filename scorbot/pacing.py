"""Vendor-style read-delay pacing from the echoed message ID. Pure: stdlib only, no USB, no sleeps.

The vendor DLL waits 1 ms before the next message when (sent ID minus the ID the reply echoes) is below
the queue limit, and about half the PCPeriod otherwise. Two users: the stream, only when ``Scorbot.start_stream``
is given ``adaptive_pacing=True``, and the vendor Home (always, at ``HOMING_BUFFERS``, through
``VendorHomeSource.pace``; docs/requirements/home-pacing.md). The numbers are the vendor's
(docs/design/STACK2_RESEARCH.md), unverified on the arm.
"""

# ours: the arm's controller dropped its backlog at about 51 (PL117), so a larger lag is a bad echo, not a backlog, and a
# lead check would compare against a guess: fault (PL125). A controller slower than the 35 ms write gap can still
# build a backlog.
MAX_TRUSTED_LAG = 50
ID_RING = 255
"""The legacy message IDs run 1 to 255 and wrap to 1 (``libdef.countByte1``); an IN packet's byte 0 echoes the ID it answers."""
QUEUE_LIMIT = 45
"""The vendor INI's ``Buffers`` for normal moves (HomingBuffers 20, TPBuffers 6, ManualBuffers 4)."""
HOMING_BUFFERS = 20
"""The vendor INI's ``HomingBuffers``: the queue limit while homing (LEDGER PL03)."""
MOTION_BUFFERS = 4
"""The vendor INI's ``ManualBuffers``: the queue kept during a vendor joint move (PL130). Not the vendor's
``Buffers`` (45): the controller dropped its backlog at about 51 and Home already peaked at 48."""
PC_PERIOD_S = 0.016
"""The vendor's ``PCPeriod``: the controller takes one message about every 16 ms (LEDGER PL05)."""
FAST_DELAY_S = 0.001
PLANNER_PERIOD_S = 0.024
"""The vendor planner tick, ``PCPeriod`` x ``USBCPeriod`` = 16 x 1.5 ms: the stream period and the clock step of the
vendor Home, move, gripper and manual planners. The one place this number lives; the others are aliases."""
CONTROLLER_PERIOD_S = 0.035
"""Minimum time between write starts in ``libdef.check`` while no stop is pending (PL126). 35 ms since #304: on the
coarse clock 30 ms ran 31-47 ms; on ``perf_counter`` an exact 30 ms rebuilt the connect backlog on 31 ms fakes (PL134)."""
HOME_START_MAX_LAG = 3
"""Maximum reply lag accepted before starting a vendor Home (CQ04)."""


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
