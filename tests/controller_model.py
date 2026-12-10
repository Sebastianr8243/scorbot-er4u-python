"""Packet endpoints and a fake clock for the controller pacing tests."""

from collections import deque

from scorbot import pacing
from scorbot import vendor_home as vh


CONTROLLER_PERIOD_S = 0.024  # measured on the arm, 2026-12-07 (23.8 to 23.9 ms in all three runs)
CONTROLLER_HOLDS = 51  # largest lag seen before the controller dropped its backlog
USB_S = 0.0025  # one transfer each way
# SCORBASE follows CLEAR in 1.2–1.5 ms, versus 31–47 ms before the nine replays. A Windows clock tick is 15.6 ms.
STALE_REPLAY_AFTER_S = 0.020
# The write after that one is late too (#304, lab 2026-12-10): 5 of 8 such gaps of 47-172 ms replayed, and SCORBASE
# keeps it at 14.3 ms median, 29.4 ms at most, over 630 CLEARs with no replay.
STALE_REPLAY_AFTER_SECOND_S = 0.030


class ControllerModel:
    """Drain a FIFO on the fake clock and echo the ID last applied.

    A zero period gives an immediate reply. The DLL trace tests apply to the
    plant on write while lagging only the echo, and the starvation tests can
    defer CLEAR until it reaches the head of the queue.
    """

    def __init__(self, plant=None, first_id=0, *, period_s=CONTROLLER_PERIOD_S, usb_s=USB_S,
                 apply_on_write=False, defer_clear=False):
        self.plant = plant
        self.period_s = period_s
        self.usb_s = usb_s
        self.apply_on_write = apply_on_write
        self.defer_clear = defer_clear
        self.now = 0.0
        self.next_take = period_s
        self.echo = first_id
        self.echo_readable = True
        self.reply = plant.exchange(vh.encode_out(vh.Out(vh.NOP), first_id)) if plant is not None else b""
        self.queue = deque()
        self.sent = []
        self.write_starts = []
        self.waits = []
        self.waiting = 0.0
        self.lags = []
        self.drops = 0
        self.starved = []
        self.replays = []
        self.last_setpoints = None
        self.on_write = None
        self.on_sleep = None

    @property
    def max_lag(self):
        return max(self.lags, default=0)

    def sleep(self, seconds):
        if self.on_sleep is not None:
            self.on_sleep(self, seconds)
        self.now += max(0.0, seconds)
        self.waiting += seconds

    def spin(self, seconds):
        """A busy wait: the fake clock moves as with ``sleep``, but ``on_sleep`` (a late OS wakeup) is not called."""
        self.now += max(0.0, seconds)
        self.waiting += seconds

    def monotonic(self):
        return self.now

    def _take(self, data):
        self.echo = data[0]
        if data[4] != vh.CLEAR:
            self.last_setpoints = data[12:36]
        if self.plant is not None and not self.apply_on_write:
            if data[4] == vh.CLEAR and self.period_s:
                self.plant.drive[:] = [0] * 6
            self.reply = self.plant.exchange(data)

    def _run(self):
        while self.period_s and self.now >= self.next_take:
            if not self.queue:
                if self.plant is not None:
                    break
                self.next_take += self.period_s
                continue
            self._take(self.queue.popleft())
            self.next_take += self.period_s
            if not self.queue and self.plant is not None and self.period_s and not self.apply_on_write:
                for axis, (mode, drive) in enumerate(zip(self.plant.mode, self.plant.drive)):
                    if mode in "TH" and drive:
                        self.starved.append((vh.NAMES[axis], self.plant.reported(axis)))
                        self.plant.drive[axis] = 0

    def write(self, data, timeout=None):
        data = bytes(data)
        start = self.now
        self.now += self.usb_s
        self._run()
        late_first = (self.sent and self.sent[-1][4] == vh.CLEAR
                      and start - self.write_starts[-1] > STALE_REPLAY_AFTER_S)
        late_second = (len(self.sent) > 1 and self.sent[-2][4] == vh.CLEAR
                       and start - self.write_starts[-1] > STALE_REPLAY_AFTER_SECOND_S)
        if (late_first or late_second) and self.last_setpoints is not None:
            self.replays.append(self.last_setpoints)
            if self.plant is not None:
                nop = vh.encode_out(vh.Out(vh.NOP), self.echo)
                packet = nop[:12] + self.last_setpoints + nop[36:]
                self.reply = self.plant.exchange(packet)
        self.write_starts.append(start)
        self.waits.append(self.waiting)
        self.waiting = 0.0
        self.sent.append(data)
        if self.apply_on_write:
            self.reply = self.plant.exchange(data)
        if not self.period_s or (data[4] == vh.CLEAR and not self.defer_clear):
            self.queue.clear()
            self._take(data)
        else:
            if len(self.queue) >= CONTROLLER_HOLDS:
                self.queue.clear()
                self.drops += 1
            if not self.queue and self.plant is not None:
                self.next_take = self.now + self.period_s
            self.queue.append(data)
        if self.on_write is not None:
            self.on_write(self)
        return len(data)

    def read(self, buffer, timeout=None):
        self.now += self.usb_s
        self._run()
        echo = bytes([self.echo])
        self.lags.append(pacing.echo_lag(self.sent[-1][0], echo) or 0)
        self.waiting = 0.0
        payload = self.reply[1:] if self.reply else bytes(len(buffer) - 1)
        reply = (echo if self.echo_readable else b"\x00") + payload
        buffer[:len(reply)] = reply
        return len(reply)
