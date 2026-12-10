"""Extract the v14 shoulder pre-pass tail from a ``usb_trace.py export`` JSONL.

Capture: ``origin/lab-2026-12-09:logs/intelitek-home-controller.pcap``, USB device 9.
The window starts at the clear after the shoulder switch hits and ends at the elbow
group's first drive. Values are command fields, six-slot tables on the zero commands,
and the number of idle messages before each zero command's clear.

    python tools/fixtures/make_scorbase_tail_fixture.py cap.jsonl tests/fixtures/scorbase_home_tail_v14.json
"""

import argparse
import json
import struct
from pathlib import Path


def extract(path):
    with path.open(encoding="utf-8") as handle:
        packets = [struct.unpack_from("<BBHi6i", bytes.fromhex(row["hex"]), 4)
                   for line in handle if (row := json.loads(line))["direction"] == "out"
                   and 13.49 <= row["t_s"] < 15.34]

    sent = [(i, packet) for i, packet in enumerate(packets) if packet[0] != 0x0D]
    steps = [list(packet[:4]) for _, packet in sent]
    if not steps or steps[0] != [0x47, 0, 0, 0] or steps[-1] != [0x4D, 0x08, 0, 50]:
        raise ValueError("missing the shoulder-tail capture boundaries")

    tables, polls = [], []
    for (i, packet), (j, following) in zip(sent, sent[1:]):
        if packet[0] == 0x48:
            if following[0] != 0x47 or j == i + 1:
                raise ValueError("expected idle messages and a clear after each zero command")
            tables.append(list(packet[4:]))
            polls.append(j - i - 1)
    if len(tables) != 4:
        raise ValueError("expected four shoulder-group zero commands")
    return {"steps": steps, "setpoints_on_48": tables, "nops_before_clear": polls}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trace", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    args.out.write_text(json.dumps(extract(args.trace), indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
