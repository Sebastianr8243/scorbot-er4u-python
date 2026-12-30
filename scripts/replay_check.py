"""Did a Home log pause right after a ``47``, and did the controller replay old messages?

``47`` clears the controller's queue. In the 10-11 December lab logs a host pause in the few messages
after one was followed by the echoed message ID jumping about 45 back, to old messages (LEDGER PL142).
This counts both for each log, so lab Home runs are read the same way.

Reads files only; never opens USB or commands the arm. Stdlib only.

    python scripts/replay_check.py logs/arm-real-*.jsonl

Exit 0: no log has either. 1: at least one does. 2: a log has no Home packet trace, or no log was found.
"""

import argparse
import glob
import json
from pathlib import Path
import sys

CLEAR = 0x47
ID_RING = 255          # scorbot.pacing.ID_RING: the host's message IDs run 1..255
JUMP = 20              # scorbot.vendor_home.REPLAY_JUMP: a backward jump this big is a replay
PAUSE_MS = 20.0        # SCORBASE's next message follows a 47 within 1.5 ms (PL129)
AFTER_CLEAR = 8        # writes after a 47 that a pause can spoil


def analyse(packets):
    """Return ``(stop commands, stop commands followed by a pause or None, replays)``."""
    timed = all("perf_start_ns" in packet for packet in packets)
    clears, spoiled, replays = [], set(), 0
    writes, newest, jumped, last_end = 0, None, False, None
    for packet in packets:
        data = bytes.fromhex(packet["hex"])
        if timed:
            start, end = packet["perf_start_ns"], packet["perf_end_ns"]
            stall = max(end - start, 0 if last_end is None else start - last_end) / 1e6
            last_end = end
            # A pause before or inside this call, measured before this packet's own 47 is counted.
            if stall > PAUSE_MS and clears and writes - clears[-1] < AFTER_CLEAR:
                spoiled.add(clears[-1])
        if packet["direction"] == "out":
            writes += 1
            if data[4] == CLEAR:
                clears.append(writes)
        elif 1 <= data[0] <= ID_RING:
            back = 0 if newest is None else (newest - data[0]) % ID_RING
            if newest is None or back == 0 or back > ID_RING // 2:
                newest, jumped = data[0], False
            elif back >= JUMP and not jumped:
                replays, jumped = replays + 1, True
    return len(clears), len(spoiled) if timed else None, replays


def read(path):
    """The last vendor Home packet trace in a log and how that Home ended."""
    trace, outcome = None, "no result row"
    with open(path, encoding="utf-8") as handle:
        for line in handle:
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if row.get("event") == "motion_trace" and row.get("joint") == "vendor_home":
                trace = row
            elif row.get("event") == "home_complete":
                outcome = "Home completed"
            elif row.get("event") == "home_failed":
                outcome = str(row.get("error"))[:100]
    return trace, outcome


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("logs", nargs="+")
    code = 0
    paths = []
    for name in parser.parse_args(argv).logs:      # PowerShell does not expand wildcards
        found = sorted(glob.glob(name)) if "*" in name else [name]
        if not found:
            print(f"no log matches {name}")
            code = 2
        paths += map(Path, found)
    for path in paths:
        trace, outcome = read(path)
        if trace is None:
            print(f"{path.name}: no vendor Home packet trace")
            code = 2
            continue
        clears, paused, replays = analyse(trace["packets"])
        after = "pauses not measured (no call timing)" if paused is None else f"{paused} followed by a pause"
        cut = f"; {trace['dropped_packets']} earlier packets not kept" if trace.get("dropped_packets") else ""
        print(f"{path.name}: {outcome}\n    {clears} stop commands (47), {after}, {replays} replays{cut}")
        if replays or paused:
            code = max(code, 1)
    return code


if __name__ == "__main__":
    sys.exit(main())
