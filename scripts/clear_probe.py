"""Which message timing makes the controller re-run old messages after a 47? Motors stay OFF.

    python scripts/clear_probe.py              # real arm: about 6 minutes, nothing moves

There is no --simulate: the simulator does not run raw message sources. tests/test_clear_probe.py runs the probe
through the real worker loop against a fake controller.

On 2026-12-07 the arm's controller re-ran its last 49 messages right after a 47 four times in Home runs 4 and 5
(LEDGER PL119), every time with 19 or 20 messages queued under the link pacing (PL118); 36 47s in runs 1 to 3,
without that pacing, never did. This connects, leaves the motors off (the connect switches them off; nothing here
switches them on), and under each timing below sends plain holds (0D) with a 47 every HOLDS_PER_CLEAR messages:

    old        the legacy timing, no link pacing (runs 1 to 3): expect overflows
    home       link pacing at 20 plus the Home's 8 ms wait (runs 4 and 5)
    link4      link pacing at 4
    drain      as home, but before each 47 send slowly until at most 1 message is queued

It prints, per timing, the 47s sent, how many emptied the queue, how many were followed by a re-run (echo goes
back), and how many overflows (echo leaps ahead with no 47). Every message and reply goes to the log.
With the motors off the controller's queue may behave differently from when they are on: unverified.
"""

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

from scorbot import Scorbot
from scorbot import vendor_home as vh
from scorbot.pacing import ID_RING

ORDER = 22                  # the worker's source-driven order (libcomm.VENDOR_HOME); it switches nothing on
HOLDS_PER_CLEAR = 120      # long enough for the link pacing to hold the queue at its limit before each 47, as in Home
CLEARS = 30
DRAIN_LAG = 1
DRAIN_WAIT_S = 0.1
HOME_WAIT_S = 0.008         # the Home's HP01 wait at 20 queued
TIMINGS = {                 # name: (link pacing limit in libdef, Home-style 8 ms wait at 20, drain before each 47)
    "old": (10 ** 6, False, False),
    "home": (20, True, False),
    "link4": (4, False, False),
    "drain": (20, True, True),
}


def lag_of(sent, echo):
    return (sent - echo) % ID_RING if 1 <= echo <= ID_RING and 1 <= sent <= ID_RING else None


def classify(rows):
    """Count what followed each 47 and the overflows. ``rows`` are dicts with sent, echo, cmd (one per message)."""
    clears = flushed = replays = overflows = 0
    lags = []
    last_echo = None
    since_clear = None
    for row in rows:
        echo = row["echo"]
        if row["cmd"] == vh.CLEAR:
            clears += 1
            since_clear = 0
            lags.append(row["lag_before"])
            replayed = emptied = False
        elif since_clear is not None:
            since_clear += 1
        if echo and last_echo:
            step = (echo - last_echo) % ID_RING
            back = (last_echo - echo) % ID_RING
            near_clear = since_clear is not None and since_clear <= 3
            if 0 < back < ID_RING // 2:
                if near_clear and not replayed:
                    replays += 1
                    replayed = True
            elif step > 20 and not near_clear:
                overflows += 1
        if since_clear is not None and since_clear <= 3 and echo == row.get("clear_id") and not emptied:
            flushed += 1
            emptied = True
        if echo:
            last_echo = echo
    return {"clears": clears, "emptied": flushed, "re_runs": replays, "overflows": overflows,
            "lag_at_47_min": min(lags, default=None), "lag_at_47_max": max(lags, default=None)}


class ProbeSource:
    """The worker's source protocol (``libcomm.vendor_home_run``): called with the last reply and the next ID,
    answers ("send", packet) or ("end",). Never raises. Sends holds of the measured counts, a 47 every
    ``HOLDS_PER_CLEAR`` messages, and in ``drain`` mode slows down before each 47 until the queue is nearly empty."""

    def __init__(self, home_wait, drain, clears=CLEARS, holds=HOLDS_PER_CLEAR):
        self.home_wait, self.drain, self.clears_left, self.holds = home_wait, drain, clears, holds
        self.count = 0
        self.draining = False
        self.rows = []
        self.lag = None
        self.clear_id = None
        self.error = None
        self.pace = self._pace

    def _pace(self, sent_id, reply):
        try:
            lag = lag_of(sent_id, reply[0])
            if self.draining:
                return DRAIN_WAIT_S
            if self.home_wait and lag is not None and lag >= 20:
                return HOME_WAIT_S
            return 0.0
        except Exception:
            return 0.0

    def __call__(self, reply, following):
        try:
            return self._step(bytes(reply), following)
        except Exception as exc:          # the worker must never see an exception
            self.error = self.error or exc
            return ("end",)

    def _step(self, reply, following):
        sent = following - 1 if following > 1 else ID_RING
        self.lag = lag_of(sent, reply[0])
        if self.rows:
            self.rows[-1]["echo"] = reply[0]
            self.rows[-1]["lag_after"] = self.lag
        if self.clears_left <= 0 and self.count >= self.holds - 1:     # the holds after the last 47 are sent
            return ("end",)
        counts = vh.decode_reply(reply, 0.0).counts
        cmd = vh.NOP
        self.count += 1
        if self.count >= self.holds:
            if self.drain and (self.lag is None or self.lag > DRAIN_LAG) and self.count < self.holds + 80:
                self.draining = True
            else:
                self.draining = False
                cmd = vh.CLEAR
                self.count = 0
                self.clears_left -= 1
                self.clear_id = following
        self.rows.append({"sent": following, "cmd": cmd, "lag_before": self.lag, "echo": 0,
                          "clear_id": self.clear_id})
        return ("send", vh.encode_out(vh.Out(cmd, setpoints=counts), following))


def run_timing(robot, name, libdef, clears):
    limit, home_wait, drain = TIMINGS[name]
    saved = libdef.LINK_QUEUE_LIMIT if libdef is not None else None
    source = ProbeSource(home_wait, drain, clears=clears)
    try:
        if libdef is not None:
            libdef.LINK_QUEUE_LIMIT = limit
        robot._command([ORDER, source, 0], timeout=600.0)
    finally:
        if libdef is not None:
            libdef.LINK_QUEUE_LIMIT = saved
    return source


def main(argv=None, ask=input):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--transport", choices=("auto", "device_file", "pyusb"), default="auto")
    parser.add_argument("--clears", type=int, default=CLEARS, help="47s per timing")
    parser.add_argument("--only", choices=tuple(TIMINGS), action="append", help="run just these timings")
    parser.add_argument("--logs", default="logs")
    args = parser.parse_args(argv)
    label = "REAL"
    stamp = f"{datetime.now(timezone.utc):%Y%m%dT%H%M%S}"
    log = Path(args.logs) / f"clear-probe-{label.lower()}-{stamp}.jsonl"
    log.parent.mkdir(parents=True, exist_ok=True)
    print(f"{label}: motors stay OFF; nothing should move. Red stop within reach anyway.")
    robot = Scorbot(log_path=log.with_suffix(".controller.jsonl"), transport=args.transport)
    names = args.only or list(TIMINGS)
    results = {}
    try:
        with robot:
            if robot.get_state().enabled:
                raise RuntimeError("motors report enabled after connect; not probing")
            ask(f"Connected, motors off. Press Enter to run {len(names)} timings (about 90 s each; Ctrl+C stops): ")
            libdef = robot._legacy("libdef")
            with log.open("w", encoding="utf-8") as out:
                for name in names:
                    print(f"  {name} ...", flush=True)
                    source = run_timing(robot, name, libdef, args.clears)
                    summary = classify(source.rows)
                    summary["error"] = repr(source.error) if source.error else None
                    results[name] = summary
                    out.write(json.dumps({"timing": name, "summary": summary, "rows": source.rows}) + "\n")
                    out.flush()
    except (Exception, KeyboardInterrupt) as exc:
        print(f"{label} STOPPED: {type(exc).__name__}: {exc}")
        print(f"Log: {log}")
        return 1
    print(f"\n{'timing':<8} {'47s':>4} {'emptied':>8} {'re-runs':>8} {'overflows':>10} {'queued at 47':>13}")
    for name, s in results.items():
        span = f"{s['lag_at_47_min']}-{s['lag_at_47_max']}"
        print(f"{name:<8} {s['clears']:>4} {s['emptied']:>8} {s['re_runs']:>8} {s['overflows']:>10} {span:>13}"
              + (f"  error {s['error']}" if s["error"] else ""))
    print(f"Log: {log}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
