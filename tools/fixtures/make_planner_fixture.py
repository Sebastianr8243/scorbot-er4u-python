"""Pull every planner move out of a fake-controller recording of the vendor's Home, as the setpoints it sent.

    python tools/fixtures/make_planner_fixture.py DLL_PIPE.jsonl tests/fixtures/vendor_planner_moves.json

The recording is what ``tools/usbc_fake/pipe_server.py`` wrote while Intelitek's ``USBC.dll`` ran ``Home('A')``
(``tools/usbc_fake/README.md``). A planner move is a run of messages whose setpoints change at least
``MIN_CHANGES`` times, starting from a held table and ending once the table holds for ``HOLD_MESSAGES``
messages. The DLL's planner ticks on every message it sends, so a move's first samples can ride on the ``47``
and ``4F`` its caller queued; only a change carried by a ``47`` is never a move's first (that is the hold that
sets its start). Runs that change the gripper slot are its mode-T drives, where the table follows the measured
counts: no homing planner move moves the gripper. For each one the fixture keeps the held table before it
(``start``), the table it settles on
(``target``) and every table from the first change to the first message that carries the target
(``setpoints``, six motors each). Standard library only; the DLL, its ini files and the raw recording are never
committed. ``planner_moves`` is reused by ``tests/test_vendor_planner_move.py`` on Python's own stream.
"""

import json
import sys

CLEAR = 0x47
GRIPPER = 5
MIN_CHANGES = 3
"""Fewer changes is a hold or a ``48`` zeroing step, not a planner move."""
HOLD_MESSAGES = 5
"""Equal tables in a row that end a move. A move's own plateaus (truncation at its ends) are at most 2 long."""


def tables(path):
    """``(cmd, six setpoints)`` per OUT packet, in order."""
    rows = []
    with open(path, encoding="utf-8") as handle:
        for line in handle:
            row = json.loads(line) if line.strip() else {}
            if "out" in row:
                data = bytes.fromhex(row["out"])
                rows.append((data[4], tuple(int.from_bytes(data[12 + 4 * k:16 + 4 * k], "little", signed=True)
                                            for k in range(6))))
    return rows


def planner_moves(rows):
    """Every planner move in ``rows`` (``(cmd, setpoints)`` pairs) as ``{"start", "target", "setpoints"}``."""
    moves, i = [], 1
    while i < len(rows):
        cmd, table = rows[i]
        if cmd == CLEAR or table == rows[i - 1][1]:
            i += 1
            continue
        start, end, held = rows[i - 1][1], i, 0
        for j in range(i + 1, len(rows)):
            held = held + 1 if rows[j][1] == rows[j - 1][1] else 0
            if held >= HOLD_MESSAGES:
                break
            if held == 0:
                end = j
        sent = [list(t) for _, t in rows[i:end + 1]]
        changes = sum(1 for a, b in zip([list(start), *sent], sent) if a != b)
        if changes >= MIN_CHANGES and sent[-1][GRIPPER] == start[GRIPPER]:
            moves.append({"start": list(start), "target": sent[-1], "setpoints": sent})
        i = end + 1
    return moves


def main():
    source, out = sys.argv[1], sys.argv[2]
    moves = planner_moves(tables(source))
    fixture = {
        "source": "lab USBC.dll (sha256 6118465d...) Home('A') against tools/usbc_fake/pipe_server.py "
                  "--roll-width 800, 2026-12-08",
        "fields": ["base", "shoulder", "elbow", "wrist_m1", "wrist_m2", "gripper"],
        "moves": moves,
    }
    with open(out, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(fixture, separators=(",", ":")) + "\n")
    print(f"{len(moves)} planner moves, {sum(len(m['setpoints']) for m in moves)} setpoint tables")


if __name__ == "__main__":
    main()
