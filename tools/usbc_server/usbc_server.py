"""Keep one vendor USBC.dll session open and run arm commands sent over a local socket. Lab tool, standard library only.

Requirements: docs/requirements/arm-api.md. Needs a 32-bit Python. The Python API (scorbot/bridge.py, any Python) is the
client. One session: Initialization, Control on, Home, then serve commands until "quit"; Control off and CloseUSBC
on every exit (tools/usbc_home run()). A client that disconnects leaves the session open for the next one, so the
arm homes once and many scripts can follow.

    python32 usbc_server.py --dll-dir DIR --probe
    python32 usbc_server.py --dll-dir DIR --simulate
    python32 usbc_server.py --dll-dir DIR --online [--no-home] [--port 8765]

Protocol: one JSON object per line, each with an "op" and an optional "id" that the reply echoes.
    ping | where | home | speed {percent} | move_by {dx, dy, dz} | move_to {x, y, z[, pitch, roll]}
    gripper {open: true|false} | stop | quit
Distances are mm (sent to Teach as micrometres, the decided unit). pitch and roll are passed through in the DLL's
own units. Every reply after a DLL call carries the encoder, joint and xyz arrays. move_to is refused until this
session has homed and when the target is outside the box in --box (calibration/arm.json): no absolute move before
the frame is measured. With a measured box file, move_by is refused when it would end further outside the box than it starts. A "stop" line during a move calls Stop. --online energises the motors and moves the arm;
Stop here is not an emergency stop, the physical stop is. The log goes to logs\\ unless --output names a file.
"""

import argparse
import ctypes
import importlib.util
import json
import os
import socket
import sys
import time

_HERE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location("usbc_move", os.path.join(_HERE, "..", "usbc_move", "usbc_move.py"))
move = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(move)
home, jog = move.home, move.jog

PORT = 8765
HOST = "127.0.0.1"              # never another interface: anyone who can connect can move the arm
MAX_STEP_MM = 50.0              # largest move_by on one axis
MAX_JOINT_STEP_MDEG = 10000     # largest move_joints change per joint from the current reading, millidegrees (10 degrees)
ABS_JOINT = 0                   # SetJoints' point type for absolute joints (USBCDEF.h)
MAX_WRIST_UNITS = 10000         # largest wrist_by on one axis, DLL units (probably 0.001 degree each; unverified on the arm)
GRIPPER_CALL_S = 10.0           # whether OpenGripper returns before the jaws stop is unread
IDLE_POLL_S = 0.2
MAX_TURNED_AWAY = 4       # busy refusals per idle poll
REPLY_LOGGED = ("id", "ok", "code", "error", "timing_s", "xyz")      # the reply fields the log keeps: enough to read a run back
UM_PER_MM = 1000                # Teach's unit, micrometres (RobotDll.h; decided 2026-10-20, unverified on the arm)

SIGNATURES = {**{name: home.SIGNATURES[name] for name in
                 ("Initialization", "IsEmergency", "Control", "Home", "Stop", "CloseUSBC")},
              **{name: move.SIGNATURES[name] for name in ("GetCurrentPosition", "DefineVector", "Teach", "MoveJoint")},
              # read from the lab build's export table (SHA-256 6118465d...), not called before this tool
              "OpenGripper": ("?OpenGripper@@YAHXZ", (), home._int),
              "CloseGripper": ("?CloseGripper@@YAHXZ", (), home._int),
              "Speed": ("?Speed@@YAHEJ@Z", (home._uc, ctypes.c_long), home._int),
              # joint millidegrees into a stored point; sends nothing until MoveJoint (LEDGER PL109)
              "SetJoints": ("?SetJoints@@YAHPADFPAJFJ@Z",
                            (move._pchar, move._short, ctypes.POINTER(move._long * 5), move._short, move._long), home._int)}


class ServerDll(move.MoveDll):
    signatures = SIGNATURES

    def set_joints(self, name, point, values):
        array = (ctypes.c_long * 5)(*values)
        return bool(self._fn["SetJoints"](name.encode("ascii"), point, ctypes.pointer(array), 5, ABS_JOINT))

    def teach_absolute(self, name, point, values):
        array = (ctypes.c_long * 5)(*values)
        return bool(self._fn["Teach"](name.encode("ascii"), point, ctypes.pointer(array), 5, move.ABSOLUTE_FLAG))

    def gripper(self, opening):
        return bool(self._fn["OpenGripper" if opening else "CloseGripper"]())

    def speed(self, percent):
        return bool(self._fn["Speed"](ord(home.HOME_GROUP), percent))


class Refused(Exception):
    """A command the server will not run; the reply says why and nothing was sent to the DLL."""


class Channel:
    """JSON lines on one client socket. Lines that arrive during a move wait in `pending`."""

    def __init__(self, conn):
        self.conn, self.buffer, self.pending = conn, b"", []

    def _read(self, timeout):
        self.conn.settimeout(timeout)
        try:
            data = self.conn.recv(4096)
        except (BlockingIOError, socket.timeout):
            return True
        except OSError:
            return False
        if not data:
            return False
        self.buffer += data
        while b"\n" in self.buffer:
            line, self.buffer = self.buffer.split(b"\n", 1)
            if line.strip():
                self.pending.append(line)
        return True

    def next_line(self, timeout):
        """The next line, None when nothing came in `timeout`; raises EOFError when the client has gone."""
        if not self.pending and not self._read(timeout):
            raise EOFError
        return self.pending.pop(0) if self.pending else None

    def stop_waiting(self):
        """True (and the line consumed) if a stop arrived, or the client went away (Ctrl+C in a script)."""
        if not self._read(0):
            return True
        for index, line in enumerate(self.pending):
            try:
                if json.loads(line).get("op") == "stop":
                    del self.pending[index]
                    return True
            except (ValueError, AttributeError):
                continue
        return False

    def send(self, reply):
        try:
            self.conn.sendall((json.dumps(reply, allow_nan=False) + "\n").encode("utf-8"))
        except OSError:
            pass        # the client went away; the next read ends this connection


class ServerConsole(home.Console):
    """The stop key, or a "stop" line from the client, while a move or Home runs."""

    def __init__(self, keys):
        self.keys, self.channel = keys, None

    def stop_pressed(self):
        return self.keys.stop_pressed() or bool(self.channel and self.channel.stop_waiting())


def _number(command, key, default=None):
    value = command.get(key, default)
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value != value or abs(value) == float("inf"):
        raise Refused(f"{key} must be a finite number")
    return float(value)


def load_box(path):
    """The measured working box {x: [min, max], y: ..., z: ...} in mm, or None when there is no file yet."""
    try:
        with open(path, encoding="utf-8") as handle:
            box = json.load(handle)["box_mm"]
        return {axis: (float(box[axis][0]), float(box[axis][1])) for axis in "xyz"}
    except FileNotFoundError:
        return None
    except (ValueError, KeyError, TypeError, IndexError) as error:
        raise Refused(f"{path} is not a valid box file: {error!r}") from None


def _measured(path):
    """Whether arm_characterise.py measured the box in this file (load_box has already read it successfully)."""
    with open(path, encoding="utf-8") as handle:
        return json.load(handle).get("measured") is True


class Server:
    def __init__(self, dll, log, console, state, box_path, homed, simulated=False):
        self.dll, self.log, self.console, self.state = dll, log, console, state
        self.box_path, self.homed, self.simulated = box_path, homed, simulated
        state.setdefault("call_open", 0)

    def handle(self, command):
        """Run one command. Returns (reply fields, exit code or None to keep serving)."""
        op = command.get("op")
        if op == "ping":
            return {"homed": self.homed, "simulated": self.simulated}, None
        if op == "quit":
            return {}, 0
        if op == "stop":
            home.request_stop(self.dll, self.log, self.state)
            return {}, None
        if op == "where":
            return self._position(), None
        if op == "home":
            code = home._home(self.dll, self.log, self.console, self.state)
            self.homed = self.homed or code == 0    # a failed re-home leaves the frame as the last good Home set it
            return self._result(code), None
        if op == "speed":
            percent = _number(command, "percent")
            if not 1 <= percent <= 100 or percent != int(percent):
                raise Refused("percent must be a whole number from 1 to 100")
            return {"ok": jog.call(lambda: self.dll.speed(int(percent)), self.state)}, None
        if op == "gripper":
            if not isinstance(command.get("open"), bool):
                raise Refused("gripper needs open: true or false")
            return self._gripper(command["open"]), None
        if op == "move_by":
            return self._move_by(command), None
        if op == "move_to":
            return self._move_to(command), None
        if op == "wrist_by":
            return self._wrist_by(command), None
        if op == "move_joints":
            return self._move_joints(command), None
        raise Refused(f"unknown op {op!r}")

    def _position(self):
        return jog.call(self.dll.position, self.state)

    def _result(self, code):
        reply = {"ok": code == 0, "code": code}
        if self.state.get("position"):
            reply.update({key: self.state["position"][key] for key in ("encoder", "joint", "xyz")})
        if self.state.get("timing_s"):
            reply["timing_s"] = self.state["timing_s"]
        return reply

    def _check_emergency(self):
        if jog.call(self.dll.emergency, self.state):
            raise Refused("the emergency stop is active")

    def _move(self, teach, taught, start):
        self._check_emergency()
        self.state["position"] = self.state["timing_s"] = None
        code = move.move_point(self.dll, self.log, self.console, self.state, teach, taught, start,
                               define=not self.state.get("vector_defined"))    # once per session: a second define is unread
        return self._result(code)

    def _move_by(self, command):
        delta = [_number(command, key, 0) for key in ("dx", "dy", "dz")]
        if not any(delta):
            raise Refused("move_by needs a non-zero dx, dy or dz")
        if max(abs(d) for d in delta) > MAX_STEP_MM:
            raise Refused(f"each of dx, dy, dz must be at most {MAX_STEP_MM:g} mm")
        self._check_box_for_step(delta)
        values = [round(d * UM_PER_MM) for d in delta] + [0, 0]
        return self._move(lambda: self.dll.teach_relative(move.VECTOR, move.POINT, values),
                          {"delta_um": values, "relative": True}, {"op": "move_by", "mm": delta})

    def _wrist_by(self, command):
        """A relative pitch and roll step in the DLL's own units; the tool tip stays put. The box does not apply."""
        values = [round(_number(command, key, 0)) for key in ("dpitch", "droll")]
        if not any(values):
            raise Refused("wrist_by needs a dpitch or droll of at least one whole unit")
        if max(abs(v) for v in values) > MAX_WRIST_UNITS:
            raise Refused(f"dpitch and droll must each be at most {MAX_WRIST_UNITS} units")
        return self._move(lambda: self.dll.teach_relative(move.VECTOR, move.POINT, [0, 0, 0, *values]),
                          {"delta_units": values, "relative": True}, {"op": "wrist_by", "units": values})

    def _move_joints(self, command):
        """Absolute joint targets in the DLL's joint millidegrees (base, shoulder, elbow, pitch, roll), at most
        ``MAX_JOINT_STEP_MDEG`` from the current reading on each joint. The DLL's own limits still apply."""
        if not self.homed:
            raise Refused("move_joints needs a Home in this session first")
        values = command.get("millideg")
        if not isinstance(values, list) or len(values) != 5 or any(
                isinstance(v, bool) or not isinstance(v, (int, float)) or v != v or abs(v) == float("inf")
                or v != int(v) or not -2 ** 31 <= v < 2 ** 31 for v in values):
            raise Refused("millideg must be five whole numbers that fit 32 bits: base, shoulder, elbow, pitch, roll")
        values = [int(v) for v in values]
        self._check_emergency()
        now = jog.call(self.dll.position, self.state)
        if not now["ok"]:
            raise Refused("could not read the current joints")
        far = [i for i, (v, here) in enumerate(zip(values, now["joint"])) if abs(v - here) > MAX_JOINT_STEP_MDEG]
        if far:
            raise Refused(f"joints {far} are more than {MAX_JOINT_STEP_MDEG} millidegrees from {now['joint'][:5]}")
        return self._move(lambda: self.dll.set_joints(move.VECTOR, move.POINT, values),
                          {"millideg": values, "absolute": True}, {"op": "move_joints", "millideg": values})

    def _check_box_for_step(self, delta):
        """With a box file, a step may not end further outside it than it starts (no box file: the step cap only)."""
        box = load_box(self.box_path)
        if box is None or not _measured(self.box_path):     # taught points alone are not a measured box
            return
        now = jog.call(self.dll.position, self.state)
        if not now["ok"]:
            raise Refused("could not read the current position to check the box")
        outside = []
        for axis, d, units in zip("xyz", delta, now["xyz"]):
            low, high = box[axis]
            here = units / UM_PER_MM
            if max(low - (here + d), here + d - high, 0) > max(low - here, here - high, 0):
                outside.append(axis)
        if outside:
            raise Refused(f"step ends outside the box on {', '.join(outside)}: at {[u / UM_PER_MM for u in now['xyz'][:3]]} mm, "
                          f"step {delta} mm, box {box} (to measure elsewhere, delete {self.box_path})")

    def _move_to(self, command):
        if not self.homed:
            raise Refused("move_to needs a Home in this session first")
        box = load_box(self.box_path)
        if box is None:
            raise Refused(f"no box file at {os.path.abspath(self.box_path)}: run examples/arm_characterise.py first (the server and the script must start in the same folder)")
        target = {axis: _number(command, axis) for axis in "xyz"}
        outside = [axis for axis in "xyz" if not box[axis][0] <= target[axis] <= box[axis][1]]
        if outside:
            raise Refused(f"target outside the box on {', '.join(outside)}: {target} vs {box}")
        now = jog.call(self.dll.position, self.state)
        if not now["ok"]:
            raise Refused("could not read the current pitch and roll")
        pitch = round(_number(command, "pitch", now["xyz"][3]))
        roll = round(_number(command, "roll", now["xyz"][4]))
        values = [round(target[axis] * UM_PER_MM) for axis in "xyz"] + [pitch, roll]
        if not all(-2 ** 31 <= value < 2 ** 31 for value in values):    # ctypes would wrap it to another target
            raise Refused("target does not fit the DLL's 32-bit units")
        return self._move(lambda: self.dll.teach_absolute(move.VECTOR, move.POINT, values),
                          {"point_um": values, "relative": False}, {"op": "move_to", "mm": target})

    def _gripper(self, opening):
        self._check_emergency()
        self.state["busy"] = True
        self.state["call_open"] += 1
        started = time.monotonic()
        finished, ok, error = home.bounded(lambda: self.dll.gripper(opening), GRIPPER_CALL_S)
        if not finished:
            self.log.event("gripper_call_hang", seconds=GRIPPER_CALL_S)
            self.state["busy_note"] = "A GRIPPER CALL DID NOT RETURN: the gripper may still be moving. USE THE PHYSICAL STOP NOW."
            return {"ok": False, "code": 8}
        self.state["call_open"] -= 1
        if error is not None:
            raise error
        self.log.event("gripper", open=opening, ok=ok)
        called = time.monotonic()
        self.state["position"] = move._settle(self.dll, self.log) if ok else None
        self.state["timing_s"] = {"call": round(called - started, 4), "settle": round(time.monotonic() - called, 4)}
        self.state["busy"] = self.state["stop_open"] > 0 or self.state["call_open"] > 0
        return self._result(0 if ok else 7)


def serve(server, listener, log):
    """Accept clients one at a time until quit. Returns the exit code for home.run()."""
    while True:
        try:
            conn, peer = listener.accept()
        except socket.timeout:
            if server.console.keys.stop_pressed():       # s with no client: nothing moving, nothing to stop
                log.event("stop_key_idle")
            continue
        log.event("client_connected", peer=list(peer))
        channel = Channel(conn)
        server.console.channel = channel
        try:
            code = _serve_client(server, channel, log, listener)
        finally:
            server.console.channel = None
            conn.close()
        log.event("client_disconnected")
        if code is not None:
            return code


def _turn_away_waiting_clients(listener, log):
    """Between commands only: a second client gets one busy line and is closed. Never while a DLL call runs.

    At most MAX_TURNED_AWAY per call so reconnecting clients cannot keep the first one waiting, and any accept
    error (a client that gave up while connecting) just ends the call: it must never end the first client's session."""
    listener.settimeout(0)
    try:
        for _ in range(MAX_TURNED_AWAY):
            try:
                conn, peer = listener.accept()
            except OSError:         # nothing waiting (BlockingIOError, timeout) or a client that already left
                return
            with conn:
                Channel(conn).send({"ok": False, "busy": True, "error": "busy: another client is connected to this arm server"})
                try:
                    conn.shutdown(socket.SHUT_WR)
                    conn.settimeout(0.01)
                    conn.recv(4096)         # read what it already sent, so closing does not reset the connection before it reads the line
                except OSError:
                    pass
            try:
                log.event("client_turned_away", peer=list(peer))
            except OSError as error:        # a full disk must not cost the first client its session
                print(f"warning: could not log a turned-away client: {error}", file=sys.stderr)
    finally:
        listener.settimeout(IDLE_POLL_S)


def _serve_client(server, channel, log, listener):
    while True:
        try:
            line = channel.next_line(IDLE_POLL_S)
        except EOFError:
            return None
        if line is None:
            _turn_away_waiting_clients(listener, log)
            continue
        request_id = None
        log.event("command", line=line.decode("utf-8", "replace"))     # raw: client fields never reach event()'s kwargs
        try:
            command = json.loads(line)
            if not isinstance(command, dict):
                raise Refused("each line must be a JSON object")
            request_id = command.get("id")
            reply, code = server.handle(command)
        except Refused as error:
            log.event("command_refused", reason=str(error))
            reply, code = {"ok": False, "error": str(error)}, None
        except ValueError as error:
            reply, code = {"ok": False, "error": f"not JSON: {error}"}, None
        except jog.Hung:
            server.state["busy_note"] = "A DLL CALL DID NOT RETURN: the arm may still be moving. USE THE PHYSICAL STOP NOW."
            reply, code = {"ok": False, "code": 8, "error": "a DLL call did not return"}, 8
        reply.setdefault("ok", True)
        if request_id is not None:
            reply["id"] = request_id
        try:
            log.event("reply", **{key: reply[key] for key in REPLY_LOGGED if key in reply})     # before the send: the log never lags the client
        except OSError as error:        # a full disk must not cost the client its reply: the arm may already have moved
            print(f"warning: could not log a reply: {error}", file=sys.stderr)
        channel.send(reply)
        if server.state["busy"]:        # a call may still run inside the DLL: stop serving, run() skips shutdown
            log.event("serve_ended_busy")
            return 8
        if code is not None:
            return code


def make_action(port, box_path, do_home, ready=None, simulated=False):
    def action(dll, log, console, state):
        state["call_open"] = 0
        homed = False
        if do_home:
            code = home._home(dll, log, console, state)
            if code != 0:
                return code
            homed = True
        listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            listener.bind((HOST, port))
            listener.listen(1)
            listener.settimeout(IDLE_POLL_S)
            log.event("serving", host=HOST, port=listener.getsockname()[1], homed=homed, box=box_path)
            if ready:
                ready(listener.getsockname()[1])
            server = Server(dll, log, ServerConsole(console), state, box_path, homed, simulated)
            return serve(server, listener, log)
        finally:
            listener.close()
    return action


def probe(dll_dir, log):
    lib, path = home.load_library(dll_dir)
    log.event("dll", **home.file_facts(path), python=sys.version.split()[0], ini=home.ini_facts(dll_dir))
    ServerDll(lib)
    log.event("exports_resolved", names=list(SIGNATURES))
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description="Serve arm commands through the vendor's USBC.dll (lab tool)")
    parser.add_argument("--dll-dir", required=True, help="folder holding USBC.dll and its ini files")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--probe", action="store_true")
    mode.add_argument("--simulate", action="store_true")
    mode.add_argument("--online", action="store_true")
    parser.add_argument("--output", help="JSONL log to create (refuses to overwrite); default logs/server-<time>.jsonl")
    parser.add_argument("--operator", help="initials, written to the log")
    parser.add_argument("--port", type=int, default=PORT)
    parser.add_argument("--box", default=os.path.join("calibration", "arm.json"),
                        help="measured working box for move_to (default calibration/arm.json)")
    parser.add_argument("--no-home", action="store_true",
                        help="skip the Home at start; move_to stays refused until a home command")
    args = parser.parse_args(argv)
    box_path = os.path.abspath(args.box)        # load_library changes directory to the DLL's folder
    if not args.probe and not args.output:
        args.output = home.default_output("server", args.simulate)
    log = home.EventLog(args.output, "vendor_dll_simulated" if args.simulate else "vendor_dll")
    try:
        log.event("start", mode="probe" if args.probe else "simulate" if args.simulate else "online",
                  operator=args.operator)
        if args.probe:
            return probe(args.dll_dir, log)
        lib, path = home.load_library(args.dll_dir)
        facts = home.file_facts(path)
        log.event("dll", **facts, python=sys.version.split()[0], ini=home.ini_facts(args.dll_dir))
        if args.online:
            home.check_fingerprint(facts["sha256"], log)
        return home.run(ServerDll(lib), log, args.simulate, home.Console(),
                        action=make_action(args.port, box_path, not args.no_home, simulated=args.simulate))
    except home.ToolError as error:
        log.event("error", message=str(error))
        return 1
    finally:
        log.close()


if __name__ == "__main__":
    sys.exit(main())
