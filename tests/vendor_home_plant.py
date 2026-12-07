"""Test helpers for ``scorbot.vendor_home``: drive the generator against the arm model through real packets.

The model itself lives in ``scorbot/vendor_home_model.py`` (the simulator uses it too), so the recording
test pins the same model the simulator runs.
"""

import dataclasses

from scorbot import vendor_home as vh
from scorbot.vendor_home_model import BANDS, DRIVE_GAIN, FOLLOW_STEP, Plant, s32  # noqa: F401


def run_generator(make, plant, *, cycle_s=0.016, max_cycles=200000, on_cycle=None, lag=0):
    """Drive any ``vendor_home`` generator (``make(first_reply)``) against ``plant`` through real packets.

    Returns ``(outs, result)``. If the generator raises ``HomeError`` the error gets an ``outs``
    attribute with every message sent up to and including the stop it yielded first.
    ``on_cycle(n, plant)`` runs before each exchange so a test can inject a fault. ``lag`` is how many
    messages late the controller answers (what ``VendorHomeSource`` would measure from the echoed IDs).
    """
    now = 0.0
    first = dataclasses.replace(vh.decode_reply(plant.exchange(vh.encode_out(vh.Out(vh.NOP), 1)), now), lag=lag)
    home = make(first)
    outs, sequence = [], 1
    out = next(home)
    while True:
        if len(outs) >= max_cycles:
            raise AssertionError("home did not finish")
        if on_cycle:
            on_cycle(len(outs), plant)
        outs.append(out)
        sequence = sequence % 255 + 1
        now += cycle_s
        try:
            out = home.send(dataclasses.replace(
                vh.decode_reply(plant.exchange(vh.encode_out(out, sequence)), now), lag=lag))
        except StopIteration as stop:
            return outs, stop.value
        except vh.HomeError as error:
            error.outs = outs
            raise


def run(plant, *, version=0, axes=None, cycle_s=0.016, max_cycles=200000, on_cycle=None, lag=0):
    """Drive the whole ``vendor_home`` against ``plant``. Returns ``(outs, result)``."""
    return run_generator(lambda first: vh.vendor_home(first, version=version, axes=axes), plant,
                         cycle_s=cycle_s, max_cycles=max_cycles, on_cycle=on_cycle, lag=lag)


class LaggedPlant(Plant):
    """A ``Plant`` that works off a queue, as the arm did in the 2026-12-07 Home log.

    A message is carried out ``lag`` messages after it is sent, and a reply's counts are one carried-out
    message older than the ID it echoes. ``worst_gap`` is the largest |setpoint - count| a mode ``S`` motor
    was given. ``47`` is carried out at once and drops what is still queued: on 2026-12-07 the echoed ID jumped
    from 107 to the ``47``'s 140.

    With ``replay_every`` = k, every k-th ``47`` instead makes it re-run the last 49 messages sent, one per
    exchange, as the arm did three times on 2026-12-07 (the echo went back to 49 below the last ID sent).
    ``replay_after_drives=False`` skips the re-run when those 49 hold a drive (``4D`` not 0).
    """

    REPLAYED = 49

    def __init__(self, lag, replay_every=0, replay_after_drives=True):
        super().__init__()
        self.lag, self.queue, self.worst_gap = lag, [], 0
        self.done = vh.encode_out(vh.Out(vh.NOP), 1)
        self.replay_every, self.clears, self.replays, self.replaying, self.sent = replay_every, 0, 0, 0, []
        self.replay_after_drives = replay_after_drives

    def exchange(self, data):
        if data[4] == vh.CLEAR:
            self.clears += 1
            drives = any(m[4] == vh.MOVE and s32(m, 8) for m in self.sent)
            if self.replay_every and self.clears % self.replay_every == 0 and (self.replay_after_drives or not drives):
                self.queue = self.sent[-self.REPLAYED:]
                self.replays += 1
                self.replaying = len(self.queue)
            else:
                self.queue = []
        self.sent = (self.sent + [data])[-self.REPLAYED:]
        self.queue.append(data)
        before = self.reply(self.done)
        if self.replaying or data[4] == vh.CLEAR and not self.replays_pending() or len(self.queue) > self.lag:
            self.replaying = max(0, self.replaying - 1)
            self.done = self.queue.pop(0)
            for n in range(6):
                zeroing = self.done[4] == vh.SET_POSITION and self.done[5] >> n & 1   # zeroed before it follows
                if self.mode[n] == "S" and self.done[4] != vh.MODE and not zeroing:
                    self.worst_gap = max(self.worst_gap, abs(s32(self.done, 12 + 4 * n) - self.reported(n)))
            self.on_out(self.done)
        packet = bytearray(self.reply(self.done))
        packet[5:59] = before[5:59]
        return bytes(packet)

    def replays_pending(self):
        return self.replaying > 0


def commands(outs):
    """The non-0D commands, consecutive repeats collapsed, as ``[cmd, mask, arg16, arg32]`` lists."""
    items = [[o.cmd, o.mask, o.arg16, o.arg32] for o in outs if o.cmd != vh.NOP]
    return [item for i, item in enumerate(items) if i == 0 or item != items[i - 1]]
