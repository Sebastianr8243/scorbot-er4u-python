# Lab record sheet

Numbers the desk cannot settle. None of these needs its own test: each comes from a command on the
[checklist](LAB_CHECKLIST.md) you are running anyway. Write the value, the log file and the time.
Until a dated line is filled in here, the matching claim stays unverified.

To fill it: `python scripts/lab_summary.py logs\*.jsonl --sheet` prints each row the logs can answer (value, record, file) and what to read by hand for the rest; check every value against what you saw.

| # | Unknown | Desk value (source) | How to read it at the lab | Value seen | Log |
|---|---|---|---|---|---|
| 1 | Parameter folder the lab PC loads | `ER4u\$Default`, and `$CURRENT` is the same bytes (ER4CONF.INI `CurrentParFolder`) | Open `ER4CONF.INI` beside USBC.dll on the lab PC; copy `CurrentParFolder`. Different folder: compare its `EncLimit_1`/`EncLimit_2` with `scorbot/nominal.py` `VENDOR_ENCODER_SOFT_LIMITS` before any Stack 2 move | | |
| 2 | Counts read 0 at the vendor Home pose | 0 on every axis: vendor Home ends with set-position `48` per axis (`scorbot/vendor_home.py`) | `scripts/arm.py` log (`logs/arm-real-*.jsonl`), first state after Home | | |
| 3 | Physical pose at zero | shoulder -120.28, elbow 95.02, pitch 88.81 degrees (vendor INI `HorizPos`); the shoulder is 3.7 degrees inside its -124 limit | Photo or protractor at Home | | |
| 4 | Wrist pitch counts per degree | 27.9 per motor (`NoEnc90 = 2511`, `$Default/ER4Ax4.ini:39`). The legacy 33.8 (676/20) has no vendor source | After Home, jog pitch a known angle; counts moved / degrees | | |
| 5 | Base counts per degree (gear ratio) | 141.9 (`NoEnc90 = -12770`, gear 127.7:1; the manual's 127.1 does not reproduce the INI) | Jog base 90 degrees against a mark; counts moved / 90 | | |
| 6 | Reply count sign and zero match the DLL's | **Desk, seen 2026-11-03:** same sign, scale and zero. The lab DLL reads count = (u32 at IN byte 19+5N & 0xFFFFFF) - 0x7FFFFF (decompile `FUN_1000b130`) and uses it unchanged for `GetCurrentPosition`, counts to joints and the 906/907 EncLimit compare. `vendor_home.decode_reply` equals it on all 27 rows of `tests/fixtures/dll_lab_xyz.json` (`tests/test_reply_decode_matches_dll.py`); after each `48` the DLL's next setpoint is 0 for raw `7FFFFF` (PL51 recording, 23 of 23). Known gap: the legacy decode PolicyArm and the stream pass to the limit check reads positive counts 1 low | Confirmation only: hand-over step X, Stack 1 pose then Stack 2 probe; the counts must agree | | |
| 7 | Idle creep with motors on | None expected; since PL98 the idle message holds a fixed setpoint (here the measured snapshot taken at enable), as the DLL holds its commanded setpoint | Motors on after Home, no command, 60 s probe log; drift of any axis in counts | | |
| 8 | Gripper stroke | `RangeEnc = 5000` counts for `RangeMM = 70` mm (ROB_4u.INI) | Gripper open and close after the vendor Home: the `gripper_complete` event in the run's log (`scripts/lab_summary.py --sheet` fills it; old `bench_gripper` logs still count): counts from closed to open | | |
| 9 | Driver read timeout | 5 s, not interruptible (ledger PL31) | Step T, `scripts/read_timeout_check.py` | | |
| 10 | Largest following error in a normal move | Under 70 counts per arm axis expected: the impact stop trips above `ImpactDetect` = 70 (vendor `ER4AxN.ini`, PL98), up from our old 40 | Every jog, vendor move and stream log: the largest abs error word per axis in moves with no contact. Within about 15 counts of 70 in a clean move: raise it before going faster | | |
| 11 | Joint direction check: +1 degree moves the way the vendor model expects (base, shoulder, elbow) | Vendor model direction (`scorbot/vendor_model.py` `joints_to_counts`; no measuring) | Read from the `--jog` run (`& $vpy scripts\arm.py --transport device_file --jog`) and its `jog_step` rows (`--report`): yes/no per joint (base, shoulder, elbow) | | |
| 12 | Reconnect count match (skip re-homing?) | Unknown | After Home, disconnect and reconnect, then read the counts; record whether they match | | |
| 13 | 20-minute timed teleop record session | Unknown | Write down minutes spent homing, encoding, resetting, redoing and recording | | |
| 14 | `lerobot-replay` encoder counts (3 episodes) | Unknown | Run `lerobot-replay` for 3 episodes and save the log to compare counts against the recording | | |
| 15 | Shoulder in Scorbase: (a) angle at home with sign, (b) count at home, (c) +5/-5 jog direction and count change | Model -120.28 deg (or +120.28), count 0, +5 deg about -567 counts, toward -124 stops after about 3.7 deg (vendor model, unverified) | After our Home, close our tools and open Scorbase; read shoulder angle and count at home, then jog +5 and -5 deg and note physical direction and count change | | |
| 16 | Base +5 deg jog count change in Scorbase | About -709 counts (vendor model, unverified) | In Scorbase after Home, jog base +5 deg and record the encoder count change with its sign | | |
| 17 | Build commit run at the lab | Unknown | `git rev-parse --short HEAD` on the lab PC before step 0 of checklist 3d; `git status --short` empty | | |
| 18 | Home lag max, 3 runs | 48 of 51 on the only success so far (`arm-real-20261210T030026.jsonl`); 45 to 50 is a warning | `scripts/arm.py --report` on each Home log: the `Lag max N of 51` line, runs 1, 2, 3 | | |
| 19 | Jog signed count deltas (base, shoulder, elbow) | Vendor model: base +1 deg about -141 counts (`scripts/arm.py --simulate --jog`) | `jog_step` rows of the `--jog` log: `expected` and `measured` per motor, `total_ms`, `ok`, out leg per joint | | |
| 20 | Stream follow | Unknown on the arm | `scripts/follow_report.py` on the `--stream` log: lag, peak speed, overshoot, settle, fault | | |
| 21 | LeRobot smoke episode, jaw held | Unknown on the arm | Checklist 3d step 5: episode ended without a fault; `scripts/dataset_audit.py` verdicts | | |
