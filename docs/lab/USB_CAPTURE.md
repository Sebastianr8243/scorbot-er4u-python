# USB capture: Intelitek software vs. this Python code

Goal: record the USB packets the **original Intelitek software** exchanges with the ER-4U controller (USB ID `09F1:0007`) and the packets this Python code sends for the same actions, then compare them offline. This is the "golden trace" from [ARCHITECTURE.md §11](../design/ARCHITECTURE.md#11-known-gaps-and-roadmap).

**Analysis is offline.** `scripts/usb_trace.py` only reads capture files that were saved earlier. It never opens USB, never talks to the controller, and never commands the arm. Only the capture sessions themselves involve the robot, and those follow the normal supervised-bench rules (emergency stop in reach, operator present).

## 1. Install Wireshark with USBPcap

1. Download Wireshark for Windows from [wireshark.org](https://www.wireshark.org/download.html).
2. In the installer, tick **Install USBPcap** (on the "Packet Capture" page). Accept its driver install. Reboot when asked; USBPcap does not work until after the reboot.
3. After rebooting, Wireshark lists interfaces named `USBPcap1`, `USBPcap2`, ... (one per root hub). Run Wireshark as Administrator if they do not appear.

USBPcap is a capture filter driver; it sits above the device driver and does not replace it. It works whichever driver the controller currently uses.

## 2. Driver caveat: capture the Intelitek session first

The Intelitek software needs its **own** USB driver for the controller. PyUSB needs **WinUSB/libusb**, which is installed with Zadig (see [START_HERE_WINDOWS.md](../../START_HERE_WINDOWS.md) and [WINDOWS_BENCH_RUN.md §2](WINDOWS_BENCH_RUN.md#2-usb-driver-and-read-only-preflight)). After a Zadig swap the Intelitek software may no longer see the controller. Stack 2's default `--transport auto` opens Intelitek's own driver, so the lab keeps that driver and does not run Zadig (see [LAB_CHECKLIST.md](LAB_CHECKLIST.md) section 1).

- **Capture the Intelitek session FIRST**, before any driver swap on that PC.
- If the driver has already been swapped, write down which driver is bound (Device Manager → controller → Properties → Driver → Driver Provider / Driver Details) in the capture notes, and restore the original driver before the Intelitek capture.
- Record the driver for every capture file (e.g. `intelitek_driver-<name>.pcapng`, `python_driver-winusb.pcapng`).
- **Only one program talks to the controller at a time.** Close the Intelitek software completely before running Python, and vice versa.

## 3. Capture recipes

For each capture: in Wireshark pick the `USBPcapN` interface for the hub the controller is on (if unsure, capture on each until `summary` shows the device), start the capture, perform the actions, stop, and **File → Save As** `.pcapng`. Plug the controller in before starting so its device number is stable. Note the start pose and anything unusual.

**A. Intelitek software** (`intelitek.pcapng`):
1. Start the capture. Launch the Intelitek software and connect to the controller.
2. Leave it idle for 10 s.
3. Home the arm.
4. One small base jog (about 1 degree, to match the Python run), noting the direction.
5. Disconnect / close the software. Stop the capture.

**B. Python** (`python.pcapng`), same steps with the repository tools:
1. Start the capture.
2. Idle: `python examples/record_raw_state.py --output idle.jsonl --robot-id ... --arm-label ... --controller-label ... --driver ... --operator ... --pose-note "..." --seconds 10 --acknowledge-connect-handshake`
3. Home and jog: `python examples/bench_joint.py --output bench.jsonl --robot-id ... --arm-label ... --controller-label ... --driver ... --operator ... --start-pose-note "..." --joint base --delta 1 --acknowledge-supervised-motion` (the script prompts before homing; `--delta` is at most 1 degree)
4. Stop the capture after the script disconnects.

Keep the JSONL logs from the Python scripts next to the capture; they give the host-side view of the same session.

### Lab PC (2026-12-09): USBPcapCMD route

On the lab PC, Wireshark's `dumpcap` does not list USBPcap interfaces because the USBPcap extcap is not installed, so capture with `C:\Program Files\USBPcap\USBPcapCMD.exe` from an Administrator terminal:

1. Close SCORBASE first.
2. Run `powershell -ExecutionPolicy Bypass -File scripts\capture_intelitek_home.ps1`.
3. Open SCORBASE, connect, run Home, wait 5 s, close SCORBASE, then press Enter in the terminal to stop the capture.

The controller was USB device address 9 on `\\.\USBPcap1`. Filter to the controller before committing, because the raw capture also contains keyboard traffic:

```powershell
tshark -r IN.pcap -Y "usb.device_address == 9" -w OUT.pcap
python scripts/usb_trace.py export OUT.pcap --device 9 --out OUT.jsonl
```

First captures: `logs/intelitek-home-controller.pcap` and `logs/intelitek-home-controller-20261209T163812.pcap` on branch `lab-2026-12-09`. SCORBASE's Home ends with the shoulder home switch OFF (switch byte `0x09`), so both captures start from that state.

## 4. Find the device, export, compare

Copy the `.pcapng` files to any machine with this repository (the analysis does not need the robot).

```
python scripts/usb_trace.py summary intelitek.pcapng
```

Lists every bus/device/endpoint with packet counts and payload sizes. The ER-4U is the device with a bulk OUT endpoint carrying 64-byte payloads (`openScorbot/libdef.py:set_msg` pads each message to 128 hex characters, which `bytes.fromhex` turns into 64 bytes; see [PROTOCOL.md](../protocol/PROTOCOL.md)) and an IN endpoint returning state packets of at least 49 bytes. `--device N` limits the listing to one device. Device numbers can change after re-plugging, so run `summary` on each file.

```
python scripts/usb_trace.py export intelitek.pcapng --device 5 --out intelitek.jsonl
python scripts/usb_trace.py export python.pcapng    --device 7 --out python.jsonl
```

One JSONL row per bulk/interrupt transfer with payload: `t_s` (relative seconds), `direction`, `endpoint`, `length`, `hex`. OUT rows add `byte0`..`byte7` (byte0 is the sequence byte, bytes 1-3 are normally zero, byte4 is the command, per `openScorbot/libhex.py`). IN rows of 49+ bytes add the fields from `scorbot.state.decode_state` (encoder counts, sign bytes, signed counts, error counts, `home_switch_bits`) or `decode_error` if decoding refuses the packet. Use `--bus` only if two buses have the same device number.

```
python scripts/usb_trace.py compare intelitek.jsonl python.jsonl [--header-bytes 4] [--header-skip 1]
```

Plain-text side-by-side table. OUT "headers" are bytes `header-skip .. header-skip+header-bytes-1`; byte0 is skipped by default because the sequence byte changes on every packet.

```
python scripts/usb_trace.py setpoints intelitek_B_goto.jsonl [--tolerance 20] [--follow-window 2] [--csv timeline.csv]
```

Checks whether the arm follows the per-joint OUT region (bytes 12-35, [PROTOCOL.md 2.3](../protocol/PROTOCOL.md#23-encoder--setpoint-region-offsets-12-35)). Each OUT value is compared with the latest IN encoder count for that joint, wrap-aware. Within `--tolerance` counts it is an **echo** of the measured position; beyond it, a **lead**. Consecutive leads form an episode; **reached** counts episodes whose final target a later IN count came within tolerance of, and `follow ms` times that from the last target change. The summary also counts OUT messages with two or more joints leading at once. `--csv` writes one row per OUT message for plotting. The captures with multi-joint go-to moves are the ones this is for.

Run it on our own capture first. The legacy code leads with one joint during a jog and echoes the others, so `python_A_basic` should show exactly that; if it does not, fix the analysis before reading the Intelitek result. Two known blind spots: the legacy echo is a smoothed position, so during fast motion an echo can exceed the tolerance and read as a lead; and jog steps are at most 20 counts, so a target the arm tracks closely may never exceed it. Compare `max |gap|` between the two captures and rerun with another `--tolerance` if the self-check looks off. The output is heuristic evidence, not proof of setpoint semantics. `--csv` refuses to overwrite an existing file.

### Without Wireshark: the SDK's own packet trace

Since 2026-10-01 the SDK copies every packet in both directions while a jog
runs (`scorbot/packet.py:PacketTrace`, wrapped around both endpoints in
`Scorbot.connect`) and logs them as one `motion_trace` event per jog in the
`.controller.jsonl` event log. Packets are copied, never changed, and the
legacy sleeps are untouched. Recording is bounded (4000 packets per jog,
`dropped_packets` counts the rest). Times are host times right after each
write or read, not USB bus times, and the simulator records none.

```
python scripts/usb_trace.py from-log logs\<session>.controller.jsonl --out ours_trace.jsonl
python scripts/usb_trace.py setpoints ours_trace.jsonl
```

`from-log` writes the same row format as `export` (endpoint is unknown, so
`null`), so `setpoints` and `compare` work on it. Every real jog from now on
therefore carries packet-by-packet evidence of whether the arm follows the
stepped targets, even on a visit without a capture. It covers our code only;
Intelitek's traffic still needs Wireshark.

## 5. What each comparison answers

| Question | Where to look |
| --- | --- |
| Packet semantics: does Python send the same message types? | `OUT headers` table; headers marked "only in" one file are messages the other program never sends. Inspect those rows' `hex` in the JSONL. |
| Sequence byte: does it ever send 0, and how does it wrap? | `seq byte0 min / zero_seen / wraps`. Python counts 1..255 then wraps to 1 (`libdef.countByte1`, `MAX_COUNT` 256). A `255->0` wrap or `zero_seen > 0` in the Intelitek trace means the original treats 0 as valid. `other_steps` shows repeats or jumps. |
| Encoder wrap at 0/65535: two's or ones' complement? | Export rows for the jog: watch `encoder_counts` and `encoder_sign_bytes` while the base crosses zero. `scorbot.state` assumes sign byte 128/127 and `count - 65535` (ones' complement style); if the Intelitek trace shows e.g. 65535 followed by 0 with a sign-byte change, compare against both conventions. `decode_errors` and `encoder sign bytes` flag unexpected sign values. |
| Braking after the homing switch | `home_switch_bits` values, then the OUT rows just after the bit changes in the Intelitek trace: which command bytes it sends, and how fast encoder counts settle. |
| Stop / disable packets | The last OUT rows of each file (disconnect) and any header only in one file; compare with `libhex.motorsoff` and `get_scorbotoff`. |
| Setpoints: does the controller act on the per-joint region, and for several joints at once? | `setpoints` on the Intelitek go-to captures: leads that the measured position then reaches, and messages with 2+ joints leading. Only echoes means the original software does not drive motion through the region. |
| Timing | `OUT->OUT interval` median/p95 (polling period) and `OUT->IN latency`. Python sleeps `WRITE`/`READ` between write and read in `libdef.check`. |

Findings belong in the lab notes with the capture file names, driver names, and start poses. Do not change the protocol code from a single capture; confirm on a second session first.
