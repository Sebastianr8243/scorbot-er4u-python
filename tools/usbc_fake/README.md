# Running the vendor DLL against a fake controller

Intelitek's `USBC.dll` talks to its controller through the file named in `USBC.INI` (`DriverLink`). Point that at a Windows named pipe and a Python fake can stand in for the arm. This is how the vendor home was recorded (327 commands) and how its needs were measured. **The DLL never touches USB.** The arm model is a guess, so what this proves is what the vendor's code does, not what the controller accepts.

Only `pipe_server.py`, the fake controller, stays here: `scripts/stream_soak.py` reuses its model and `tests_extra/test_usbc_fake.py` tests it. The scripts that load the DLL against it (`fake_home.py`, `fake_jog.py`, `fake_move.py`, `fake_oracle.py`, `fake_xyz.py`), its guards and the step-by-step setup moved with Stack 1 to its own repository (#292): `git clone -b stack1 https://github.com/Sebastianr8243/scorbot-er4u-stack1`, `tools/usbc_fake/README.md` there.

`pipe_server.py` refuses to run if a ScorBot USB device (`VID_09F1`) is present, or if that cannot be checked. Never commit the DLL, its ini files or its logs.

`--echo-lag N` makes the fake a controller N messages behind (each message applied and echoed N messages late), and `--version N` sets the `72` Get Version result; both are models. `--band-width` sets every switch's width in counts (default 2000), `--roll-width` the wrist roll's. A run with a good switch takes about 10 seconds. A run that misses a switch ends 80 seconds later with the vendor's own error 561.

## Results

- Desk results of the 44-move run: `docs/DESK_FINDINGS.md` (in git history).
- The earlier Home recording (2008 build, one fake arm model, 2026-10-12) is on the `stack2` branch.
