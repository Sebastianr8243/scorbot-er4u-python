# The DLL's planner point move (Issue #246 row 5)

Desk analysis of the lab `USBC.dll` (sha256 `6118465d...`, 2018 build) with REA/Ghidra, 2026-12-03. Nothing here was run on the arm. Labels as in `VENDOR_DLL_PROTOCOL.md` section 10: **V** read in the DLL, **I** inference. Every claim carries the address it comes from. Ghidra's function entries are 0x30 below the addresses the other docs use (`0x10009f52` is inside the function whose entry is `0x10009f22`; `0x1000d164` is `0x1000d134`; `0x1000b910` is `0x1000b8e0`). Both forms resolve to the same function in REA; this file gives Ghidra entries.

## 1. In five lines

1. The "planner point move" is `OffsetAx` (`0x10009f22`, log string "OffsetAx: Axis %d offset %d"). It builds an integer **encoder-count** target vector from the measured counts, calls the counts move set-up `0x1000d134`, then waits until the planner says it is done.
2. Set-up asks the duration routine `0x10010896` for T (speed factor **0.2**, A = J = **0.3**, MaxSpeed and MaxAccel from `ER4Ax*.ini`) and starts planner state 4 with the normalised double-S profile (`0x1001292d`, `0x10012e18`).
3. Every reply tick the clock advances by a fixed 24 ms, `s = profile(clock).position`, and the setpoint of each motor is `start + trunc((target - start) * s)` in int32 counts (state 4 of `0x10025afc`).
4. Once `clock > T` the next tick sends the target exactly and the state returns to idle; the caller then drains the queue, waits 3 cycles and goes on.
5. No mode, drive or end byte comes from the planner itself: it only fills the setpoint table, and the communication thread carries it out in ordinary `0D` messages.

Important difference from `scorbot/vendor_move.py`: the API `MoveJoint` (state 1) interpolates real-valued joint angles and truncates when converting to counts. This homing move (state 4) interpolates **integer counts** and truncates `delta * s`. Same profile, same clock, same duration routine; different rounding. See section 6.

## 2. Inputs and where they come from

| Input | Value | Source |
|---|---|---|
| Axis `a` and offset `n` (counts) | from the caller: back-off steps `0x1000ad0c`, offset move `0x1000823d`, ER-4u pre-pass `0x1000805b` | V, callers of `0x10009f22` |
| Start vector (int32 x 8) | `this+0xf70`, the planner's own copy of the last commanded setpoints. Case 3 sets it to the target at the end of every move | V `0x1000d134`, case 3 of `0x10025afc`. I: that the hold step before a homing move leaves it equal to the measured counts (not read) |
| Target vector | the **measured** counts (`this+0xe0`, copied into a local at the start of `0x10009f22`) with `n` added to axis `a` and the coupled motors changed by the rules below. Absolute (flag bit 1 set by `0x1001fc70`) | V `0x10009f22`, `0x1001fc70` |
| Speed factor | **0.2** (double `0x3FC999999999999A`). Passed directly; it is not `Speed()`'s 0.3 + 0.007 x percent and is below its 0.307 floor | V `0x10009f22` (locals at `local_6c/local_c`) |
| A (`AccelA`), J (`AccelAccelA`) | both **0.3** (double `0x3FD3333333333333`), constants in the function, equal to `ROB_4u.INI` lines 109-110 | V `0x10009f22`, `0x1001fc70` |
| MaxSpeed per motor | `ER4Ax1..5.ini` `MaxSpeed` = 6500 counts/s; `ER4Ax6.ini` (gripper) 15000 | V `0x10010896` (vector at `this+0x360`), INI read here |
| MaxAccel per motor | 11000 counts/s^2 for motors 1-5; 50000 for the gripper | V `0x10010896` (`this+0x10c0`), INI read here |
| Planner tick | `PCPeriod` x `USBCPeriod` = 16 x 1.5 = 24 ms per reply | `VENDOR_DLL_PROTOCOL.md` section 11.4, `0x10014eff` |
| `Offset` (INI) | -190 shoulder, 45 elbow, 850 wrist m1, -690 wrist m2, 0 base | `ER4Ax2..5.ini`; feeds the offset move, not the velocity or the time |

**Which ini fields feed velocity, acceleration and jerk.** None of them directly: there are no velocity, acceleration or jerk limits as such. The profile is fixed by A = J = 0.3 and the duration T. T comes from `MaxSpeed` (via the speed factor 0.2) and `MaxAccel` of the moving motors (section 3). `Gearing` decides the coupled-motor target vector (section 2.1). `TotalTimeA` (3.0 s) is **not** used here: this is speed mode, not time mode.

### 2.1 Target vector, per axis (V `0x10009f22`, switch on the axis index)

`/ 2` is C integer division (truncates toward zero). `G1`, `G2`, `G3` are the `Gearing` values at `0x1008abb0`, `0x1008abb4`, `0x1008abb6`.

| Axis | Changes (before the final `v[a] += n`) |
|---|---|
| 1 shoulder | `v[2] -= G1 * n` (G1 = -1: `+= n`; G1 = +1: `-= n`); wrist motors `v[3]`, `v[4]`: G2 = -1: `v[3] -= n/2`, `v[4] += n/2`; G2 = +1: `v[3] += n/2`, `v[4] += n/2` |
| 2 elbow | G2 = -1: `v[3] += n/2`, `v[4] -= n/2`; G2 = +1: `v[3] -= n/2`, `v[4] -= n/2` |
| 3 wrist m1 | G2 = -1: `v[4] -= n`; G2 = +1: `v[4] += n` |
| 4 wrist m2 | G3 = -1: `v[3] += n`, then `n = -n`; G3 = +1: `v[3] += n`. Then `v[4] += n` |
| 0 base, 5 gripper | none |

This is the table in `VENDOR_HOMING_TRACE.md` section 5 (shoulder -190 gives 0, -190, +190, +95, -95), read again from the code; the Gearing signs are the ones that table already used. Axis indices at or above `DAT_1007252a` (= 6, bytes at `0x10072528`: `01 05 06 08 08 05 02 01`) take the second-group path (`0x1000e866`, state 5); not used in homing (I).

## 3. Duration T (V `0x10010896`, same routine as the API `MoveJoint`, PL97)

Distance per motor `d[i] = |target[i] - start[i]|`, over the 6 axes `i < DAT_1007252a`.

```text
v[i]  = trunc( 1.5 / ((1 - A) * f) * d[i] )            # A = 0.3, f = 0.2  ->  1.5 / 0.14 = 10.714...
c     = trunc( 0x7ffffff5 / max(v) )                   # integer scale (1.0 if max(v) is 0)
T     = max_i( trunc(c * v[i]) // MaxSpeed[i] ) / c + 0.001        # seconds
peak  = 1.5 / ((1 - J) * (1 - A) * T^2 * A)
if any trunc(peak * d[i]) > MaxAccel[i]:                           # acceleration check, 0x100128ca
    T = sqrt( 1.5 / ((1 - J) * (1 - A) * (MaxAccel/D) * A) )       # D = largest d, MaxAccel = smallest of the moving motors
duration_ms = trunc(1000 * T + 1)                                  # int
T_planner   = duration_ms / 1000.0                                 # 0x1000d134: speed mode (flag bit 0 clear)
```

This is `scorbot/vendor_move.py::_duration_at` with `factor = 0.2` and per-motor MaxSpeed/MaxAccel (the repo version has the five equal arm values). If every `d[i]` is 0 the set-up in `0x1000e4e2` returns at once without starting a move (it only sets the done flag `this+0x458`), so a zero offset costs no `0D` ramp (V; I: the second zero test `0x1002fe2e`).

## 4. The profile and the clock (V)

- Profile object: `0x1001292d(T, A, J)` called from `0x1000e4e2` with T from `this+0xe50`, A from `this+0xe30`, J from `this+0xe38` (both 0.3, so the argument order cannot matter here). Rejects T < 0.001 s (error 0x24a). This is the double S in `VENDOR_DLL_PROTOCOL.md` section 11.1, implemented by `scorbot/vendor_profile.py::VendorProfile`; the evaluator `0x10012e18` returns position, velocity and acceleration as three doubles, and only the position `s` is used here.
- Boundaries for A = J = 0.3: jerk up to 0.09 T, constant acceleration to 0.21 T, jerk down to 0.3 T, cruise to 0.7 T, then the mirror image. Peak speed is `D / (0.7 T)`.
- Clock `this+0x7b8` is a double, 0 at the start (case 3 resets it to 0; I: it is still 0 when the next move starts). It grows by the fixed tick period after each sample.
- Group state `this+0x79e` is 4 for this move, set at the end of `0x1000e4e2` (`param_1 = 4`). The API `MoveJoint` is state 1.

## 5. Per-cycle setpoint formula and the end (V, `0x10025afc` case 4 and case 3)

```text
# once per reply tick, while group state == 4
s      = profile.position(clock)                          # 0x10012e18
delta  = target - start                                   # int32 x 8, stored at this+0x520 by 0x1000d134 (0x1003019b)
move   = [ trunc_toward_zero(delta[i] * s) for i in range(8) ]   # 0x1002ff65: FILD int * double, FISTP with chop (0x10042ef4)
setp   = [ start[i] + move[i] ]                           # 0x1002fe87, int32 add -> this+0x140, the setpoint table
clock += 24 ms (the tick)                                 # this+0x7b8
if T_planner < clock and keep-alive (this+0x4b6) == 0:  state = 3

# next tick, state == 3 ("MOVE_STOP A")
clock = 0
start = target            # this+0xf70 = this+0xf90
setp  = target            # this+0x140 = this+0xf90 (when this+0x833 == 0, this+0x408 == 0)
state = 0
```

- **Rounding:** truncation toward zero of `delta * s` (not of the sum), per motor, in whole counts. `FISTP` runs with the x87 control word set to round-toward-zero (`OR AH, 0xC`).
- **Message count:** first message has `s = 0`, i.e. the start. Samples are taken at `clock = 0, 24, 48 ms ...` while the clock before the sample is at most T; then the target. `n_messages = floor(T / 24 ms) + 2` (V by the compare order; matches the fixture message counts in section 6).
- **Which messages carry it:** slots 0-5 of the setpoint table go out in the ordinary `0D` stream. Slots of motors with `delta = 0` carry `start` (the hold value) unchanged. While the homing flag is set the queue limit is `HomingBuffers` = 20 (`0x1003ce38`, `VENDOR_HOMING_TRACE.md` section 3), which only paces the stream.
- **No guard against a changing target:** a second move while one is running is refused (error 911, `VENDOR_DLL_PROTOCOL.md` section 11.4). `OffsetAx` waits for the first to finish.
- **Not used:** the keep-alive counter `this+0x4b6` of the manual jog; the set-up of this move leaves it 0 (I: read, not traced to the end).

## 6. What is sent before, during and after (V, `0x10009f22` and its callers)

| When | What |
|---|---|
| Before | The caller has held the setpoints at the measured counts and sent `47` and `4F FF 53` (Mode S, all axes). `OffsetAx` itself logs "OffsetAx: Axis %d offset %d", builds the target, starts the move. A set-up error (non-zero return) logs "Axis %d Failed MoveJoint" and returns it |
| During | Only `0D` messages with the setpoints above, one per tick. The wait loop (`0x10009f22`, polling `0x10023b44` until the planner reports done) waits (I: 2 cycles, `0x1003fedb(_, 2)`) per pass, and per pass returns **300** if the emergency bit is set (`0x1000b210`), **0x239 = 569** if the homing flag was cleared, **0x231 = 561** when `MaxTime` ran out (`0x10007e3f`), and calls `0x1001471a` (I: yields the thread) |
| After | `0x1004004b` (I: drain), wait **3** cycles (`0x1003fedb`), `0x1004045c`, `0x1004004b`, then logs "End of Homing OffsetAx". The caller goes on with the impact check, `4F <mask> 54` (version below 9), and `48` (`VENDOR_HOMING_TRACE.md` section 5) |

The planner never waits for the arm to arrive. It stops when the profile ends. (Our `VendorHome.ramp` additionally waits until the measured counts are within `SETTLE_COUNTS`; the DLL does not, I: it relies on the 3 cycles and the next impact check.)

## 7. Checked against recordings

**Update 2026-12-08 (LEDGER PL120): a state-4 recording now exists and confirms sections 3 to 5.** The lab DLL's `Home('A')` on the fake sent 13 planner moves; `vendor_home.planner_setpoints` reproduces all 300 setpoint tables exactly, factor 0.2 durations and integer rounding included (`tests/fixtures/vendor_planner_moves.json`, `tests/test_vendor_planner_move.py`). `scorbot/vendor_home.py` now uses it. Two things the recording settles from section 10: the start equals the held table (on the fake, also the measured counts), and the planner ticks on every message, so the first samples can ride on the caller's `47` and `4F FF 53` (the lead). The text below is the earlier check, kept as written.

The fixtures `vendor_home_trace04/05.json` hold only commands (`cmd, mask, arg16, arg32`), no `0D` setpoints, so there is **no recording of a state-4 (homing) planner move**. The only recorded setpoint streams are the 26 API `MoveJoint` moves in `tests/fixtures/dll_lab_move_joint.json`, which are state 1 (real-valued joints). What they can confirm is everything the two states share: the profile, A = J = 0.3, the 24 ms clock, the message count, the end. What they cannot confirm is the state-4 rounding, which differs.

Throwaway script (not in the repo): `check_planner.py` in the session scratchpad. It builds `start + trunc((target - start) * s)` with `VendorProfile(T, 0.3, 0.3)`, `T = total_ms/1000`, tick 24 ms, then the target; targets are the fixture's `target_millideg` through `vendor_model.joints_to_counts`; it aligns by the fixture's `lead`. Output:

```text
a base +10      T= 1147 ms n= 46 lead=2 mismatching=17 maxdiff=1 DIFF
a base +40      T= 2808 ms n=114 lead=2 mismatching=84 maxdiff=1 DIFF
a base back     T= 3743 ms n=150 lead=4 mismatching=112 maxdiff=1 DIFF
a base +30      T= 1987 ms n= 79 lead=3 mismatching=28 maxdiff=1 DIFF
a base +2       T= 1920 ms n= 78 lead=2 mismatching=25 maxdiff=1 DIFF
a base back     T=  513 ms n= 19 lead=2 mismatching=14 maxdiff=1 DIFF
c base +30      T= 4572 ms n=182 lead=6 mismatching=62 maxdiff=1 DIFF
c base back     T= 4572 ms n=182 lead=5 mismatching=122 maxdiff=1 DIFF
c base +30      T= 4190 ms n=167 lead=5 mismatching=54 maxdiff=1 DIFF
c base back     T= 4190 ms n=166 lead=5 mismatching=109 maxdiff=1 DIFF
c base +30      T= 3190 ms n=127 lead=4 mismatching=45 maxdiff=1 DIFF
c base back     T= 3190 ms n=127 lead=4 mismatching=84 maxdiff=1 DIFF
c base +30      T= 2160 ms n= 86 lead=3 mismatching=28 maxdiff=1 DIFF
c base back     T= 2160 ms n= 86 lead=3 mismatching=54 maxdiff=1 DIFF
c base +30      T= 1987 ms n= 79 lead=3 mismatching=28 maxdiff=1 DIFF
c base back     T= 1987 ms n= 80 lead=2 mismatching=55 maxdiff=1 DIFF
c shoulder +10  T= 1027 ms n= 41 lead=2 mismatching=23 maxdiff=1 DIFF
c elbow -10     T= 1452 ms n= 59 lead=2 mismatching=53 maxdiff=1 DIFF
c five joints   T= 1623 ms n= 68 lead=1 mismatching=67 maxdiff=2 DIFF
c back          T= 1623 ms n= 66 lead=1 mismatching=66 maxdiff=2 DIFF
c roll +90      T= 1527 ms n= 62 lead=3 mismatching=0 maxdiff=0 OK
c back          T= 1527 ms n= 62 lead=1 mismatching=62 maxdiff=1 DIFF
b pitch +20     T=  719 ms n= 28 lead=2 mismatching=15 maxdiff=1 DIFF
b roll +30      T= 1138 ms n= 46 lead=3 mismatching=26 maxdiff=1 DIFF
b back          T=  882 ms n= 36 lead=1 mismatching=36 maxdiff=1 DIFF
b base +20      T= 3000 ms n=119 lead=4 mismatching=49 maxdiff=1 DIFF
counts-domain formula: 1/26 moves exact, 2355 recorded setpoints, max |difference| = 2 count

--- length / alignment / sign of the differences (counts-domain case-4 formula vs case-1 recordings)
message count equals fixture 'messages': 26 of 26
histogram of (formula - recorded) over all 5 slots: {-2: 2, -1: 852, 0: 10015, 1: 883, 2: 23}

--- same formula, real-valued (unrounded) counts for single-base moves from home (case-1 domain)
a base +10 T 1147 n 46 max|diff| 0 len_ok True
c base +30 T 4572 n 182 max|diff| 0 len_ok True

--- homing planner moves (speed factor 0.2, A = J = 0.3), start = measured = 0 counts
fine back-off, base, 84 counts (first step): T = 280 ms, 13 messages (24 ms apart), largest motor 0: first 8 = [0, 0, 4, 12, 23, 33, 43, 53] ... last 3 = [81, 83, 84]; max step 11 counts/message; straight ramp today: 14 cycles
fine back-off, base, 28 counts: T = 162 ms, 8 messages (24 ms apart), largest motor 0: first 8 = [0, 1, 5, 11, 17, 23, 27, 28] ... last 3 = [23, 27, 28]; max step 6 counts/message; straight ramp today: 5 cycles
offset move, shoulder -190 (sh,el,m1,m2 = -190,+190,+95,-95): T = 420 ms, 19 messages (24 ms apart), largest motor 1: first 8 = [0, 0, -3, -10, -22, -36, -52, -67] ... last 3 = [-188, -189, -190]; max step 16 counts/message; straight ramp today: 32 cycles
offset move, wrist m1 +850 (m1,m2 = +850,-850): T = 1403 ms, 60 messages (24 ms apart), largest motor 3: first 8 = [0, 0, 0, 1, 3, 6, 11, 18] ... last 3 = [849, 849, 850]; max step 21 counts/message; straight ramp today: 142 cycles
pre-pass pitch move +1050 (m1,m2 = +1050,-1050): T = 1732 ms, 74 messages (24 ms apart), largest motor 3: first 8 = [0, 0, 0, 0, 2, 4, 7, 12] ... last 3 = [1049, 1049, 1050]; max step 21 counts/message; straight ramp today: 175 cycles
```

Reading it:

- **Clock, profile, length and end are confirmed.** The message count equals the fixture's `messages` for 26 of 26 moves, and the formula is within 1 count (2 for the five-joint moves, where the coupled motors add two truncated terms) of every one of the 2355 recorded setpoints. Over all slots 10015 values are equal, 1735 differ by 1, 25 by 2, in both directions.
- **The rounding domain is not the same, as predicted.** The recordings round the unrounded joint-space path (state 1), my formula rounds an integer-count path (state 4). When I feed my formula real-valued counts instead (the second block: base from home, where counts = `trunc(k * s * delta_joint)`), it reproduces the recorded streams exactly: max |difference| 0 for both moves (`a base +10`, `c base +30`, 46 and 182 setpoints). So `trunc(delta * s)` on a number that is exactly the target change is verified; whether the target is an exact integer in state 4 rests on the code reading (`0x1002ff65` multiplies an int32 by the double and truncates), not on a recording.
- **Durations for T at factor 0.2 are not checked** (no recording at that factor; the lab recordings use 0.307 to 1.0 and the default 0.5, which `vendor_move.py` already reproduces for all 26). The last block is the formula applied to the homing moves, to show what the vendor would send versus the 6 counts per cycle ramp in `scorbot/vendor_home.py`: the vendor's peak step is 11 to 21 counts per message, so it needs 8 to 74 messages where the ramp needs 5 to 175 cycles, and the 28 to 84 count back-off steps take 8 to 13 messages (0.16 to 0.28 s of planner time).

## 8. Does it share code with the manual jog?

Yes for the profile object (`0x1001292d`, `0x10012e18`), the clock (`this+0x7b8`), the tick (`0x10025afc`) and the truncating scale-and-add (`0x1002ff65`, `0x1002fe87`); `scorbot/vendor_manual.py` already reproduces that path for the jog (A = 0.3, J = 0.05 there, T = 0.6 s with the cruise flag; here A = J = 0.3 and T from the duration routine, no cruise flag). The jog's per-axis `slot` is the same kind of int32 `delta`. A byte-exact planner move therefore needs the pieces `VendorProfile`, the 24 ms tick and `trunc(delta * s)`; it does not need a new profile.

## 9. What to copy into `vendor_home.py`

```python
def planner_move(start, target):            # int counts, 6 motors in axis order
    delta = [t - s for s, t in zip(start, target)]
    T_ms = duration_ms(delta, factor=0.2, A=0.3, J=0.3, max_speed=..., max_accel=...)   # section 3
    profile = VendorProfile(T_ms / 1000.0, 0.3, 0.3)
    clock = 0.0
    while True:
        s = profile.sample(clock).position
        yield [a + trunc(d * s) for a, d in zip(start, delta)]
        clock += 0.024
        if T_ms / 1000.0 < clock:
            break
    yield list(target)                       # then 3 cycles of hold before the next step
```

`start` must be our last commanded setpoint vector and `target` the measured counts plus the section 2.1 vector, **including the other motors at their measured counts** (the DLL copies all measured counts into the target, so a motor whose setpoint differs from its measured count by a few counts drifts to the measured value during the move; I: read in `0x10009f22`, the effect is not recorded).

## 10. Open gaps

The first and third gaps below are closed by the 2026-12-08 recording (section 7). Still read, not recorded: the 3 cycles after the drain (on the fake the DLL holds 10 messages before its `47`), and anything about how the real controller follows these setpoints.

- No recording of a state-4 move exists, so the integer rounding and the factor 0.2 durations are read, not measured. The cheapest check is a lab `0D` capture of one fine back-off step and one offset move from `Home('A')` on the fake controller (`tools/usbc_fake/pipe_server.py` already records the stream the DLL sends): compare with section 5.
- I: the start vector `this+0xf70` after the hold step is the measured counts. If it is the older commanded setpoint, motors with a tracking error start the ramp from there (trace in `0x1000826d`'s hold and `0x1003fedb`).
- I: the first message holds `start` (`s = 0`); whether the controller sees one or two identical setpoints before the first change depends on the tick the move is started on (the fixtures call this `lead`, a modelled value).
- `0x1002fe2e` (second "no motion" test), `0x1004004b`, `0x1004045c`, `0x1001471a` and the exact meaning of `this+0x833`, `this+0x408` in case 3 were not decoded further.
- The impact check inside the wait (`0x10009f22` does not call it itself; the caller does after return) and the `MaxTime` timeout are described in `VENDOR_HOMING_TRACE.md` section 3.
