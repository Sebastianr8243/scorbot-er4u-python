"""Home once, then jog from a focused Windows console."""

import argparse
import ctypes
import sys
from ctypes import wintypes

from scorbot import ScorbotError, vendor_manual

if __package__:
    from . import arm
else:
    import arm


JOG_KEYS = {"1": ("base", 1), "Q": ("base", -1),
            "2": ("shoulder", 1), "W": ("shoulder", -1),
            "3": ("elbow", 1), "E": ("elbow", -1)}
SPEEDS = (1, 2, 5, 10, 20, 30, 50, 75, vendor_manual.MAX_SPEED)
HELP = """Hold 1/Q for base, 2/W for shoulder, 3/E for elbow (+/- counts).
G/H open/close the gripper. +/- select speed for the next jog (starts at 10%).
Space stops the jog. Esc stops and disconnects. Keep this console focused."""


class KeyEvent(ctypes.Structure):
    _fields_ = [("down", wintypes.BOOL), ("repeat", wintypes.WORD),
                ("virtual_key", wintypes.WORD), ("scan", wintypes.WORD),
                ("char", wintypes.WORD), ("modifiers", wintypes.DWORD)]


class InputRecord(ctypes.Structure):
    # KEY_EVENT_RECORD is the largest member of the INPUT_RECORD event union.
    _fields_ = [("kind", wintypes.WORD), ("key", KeyEvent)]


class ConsoleKeys:
    """Return (key, down) from the console, or None on a poll timeout."""

    def __init__(self):
        if sys.platform != "win32" or sys.stdin is None or not sys.stdin.isatty():
            raise OSError("Keyboard control requires an interactive Windows console.")
        win = ctypes.WinDLL("kernel32", use_last_error=True)
        win.GetStdHandle.argtypes = [wintypes.DWORD]
        win.GetStdHandle.restype = wintypes.HANDLE
        win.GetConsoleMode.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
        win.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        win.WaitForSingleObject.restype = wintypes.DWORD
        win.ReadConsoleInputW.argtypes = [wintypes.HANDLE, ctypes.POINTER(InputRecord), wintypes.DWORD,
                                         ctypes.POINTER(wintypes.DWORD)]
        win.FlushConsoleInputBuffer.argtypes = [wintypes.HANDLE]
        self.handle = win.GetStdHandle(-10)  # STD_INPUT_HANDLE
        if not win.GetConsoleMode(self.handle, ctypes.byref(wintypes.DWORD())):
            raise OSError("Keyboard control requires an interactive Windows console.")
        self.win = win
        self.pressed = {}

    def clear(self):
        # Ignore keys typed during Home, before the movement help is shown.
        if not self.win.FlushConsoleInputBuffer(self.handle):
            raise ctypes.WinError(ctypes.get_last_error())

    def read(self):
        wait = self.win.WaitForSingleObject(self.handle, 50)
        if wait == 258:  # WAIT_TIMEOUT
            return None
        if wait != 0:
            raise ctypes.WinError(ctypes.get_last_error())
        record, received = InputRecord(), wintypes.DWORD()
        if not self.win.ReadConsoleInputW(self.handle, ctypes.byref(record), 1, ctypes.byref(received)):
            raise ctypes.WinError(ctypes.get_last_error())
        if not received.value:
            raise EOFError
        if record.kind != 1:  # KEY_EVENT
            return None
        event = record.key
        code = event.virtual_key
        if code in self.pressed:
            key = self.pressed[code] if event.down else self.pressed.pop(code)
            return key, bool(event.down)
        key = {"\x1b": "ESC", " ": "SPACE"}.get(chr(event.char), chr(event.char).upper())
        if key in JOG_KEYS or key in ("ESC", "SPACE", "G", "H", "+", "-"):
            if event.down:
                self.pressed[code] = key
            return key, bool(event.down)
        return None


class KeyboardJog:
    def __init__(self, robot):
        self.robot = robot
        self.speed = SPEEDS.index(10)
        self.pressed = set()
        self.key = None
        self.jog = None

    def finish(self):
        if self.jog is None:
            return
        jog, self.jog = self.jog, None
        key, self.key = self.key, None
        try:
            state = jog.stop()
        except (Exception, KeyboardInterrupt) as exc:
            self.robot._record("key_jog", key=key, joint=jog.joint, speed=abs(jog.speed),
                               result=jog.reason or "error", error=str(exc))
            raise
        measured = state.signed_encoder_counts or state.encoder_counts
        self.robot._record("key_jog", key=key, joint=jog.joint, speed=abs(jog.speed),
                           result=jog.reason, counts=measured)
        print(f"{jog.joint} {abs(jog.speed)}% ({jog.reason}). Counts: {measured}")

    def action(self, key, down):
        if not down:
            self.pressed.discard(key)
            if key == self.key:
                self.finish()
            return "released"

        repeat = key in self.pressed
        self.pressed.add(key)
        if key in ("SPACE", "ESC"):
            self.finish()
            return "escape" if key == "ESC" else "stop"
        if key == self.key:
            try:
                self.jog.renew()
            except ScorbotError:  # the worker can finish between polling and renew
                if not self.jog.done:
                    raise
                self.finish()
                return "ignored"
            return "renewed"
        if repeat:
            return "ignored"
        if key in ("+", "-"):
            step = 1 if key == "+" else -1
            self.speed = min(len(SPEEDS) - 1, max(0, self.speed + step))
            print(f"Next jog speed: {SPEEDS[self.speed]}%")
            return "speed"
        if self.jog is not None:
            return "ignored"
        if key in JOG_KEYS:
            joint, direction = JOG_KEYS[key]
            speed = SPEEDS[self.speed]
            # The axis-file manual slot gives the DLL's count direction for positive speed.
            if vendor_manual.slot(vendor_manual.AXES[joint], speed) < 0:
                direction = -direction
            try:
                self.jog = self.robot.start_velocity_jog(joint, direction * speed, deadline_s=0.6)
            except ValueError as exc:
                print(exc)
                return "refused"
            self.key = key
            return "started"
        if key in ("G", "H"):
            move = self.robot.open_gripper if key == "G" else self.robot.close_gripper
            state = move().state
            print(f"gripper (vendor speed). Counts: {state.signed_encoder_counts or state.encoder_counts}")
            return "opened" if key == "G" else "closed"
        return "ignored"

    def run(self, read):
        print(HELP)
        try:
            while True:
                try:
                    event = read()
                except EOFError:
                    return "eof"
                if self.jog is not None and self.jog.done:
                    self.finish()
                if event is None:
                    continue
                key, down = event
                active = self.jog
                joint = JOG_KEYS[key][0] if key in JOG_KEYS else None
                if key in ("G", "H"):
                    joint = "gripper"
                if key in ("SPACE", "ESC") and active is not None:
                    joint = active.joint
                speed = SPEEDS[self.speed]
                if active is not None and joint == active.joint:
                    speed = abs(active.speed)
                if joint == "gripper":
                    speed = None  # The gripper uses its own vendor profile, with no speed selection.
                try:
                    result = self.action(key, down)
                except (Exception, KeyboardInterrupt) as exc:
                    self.robot._record("key_jog", key=key, joint=joint, speed=speed,
                                       result="error", down=down, error=str(exc))
                    raise
                self.robot._record("key_jog", key=key, joint=joint,
                                   speed=SPEEDS[self.speed] if result == "speed" else speed,
                                   result=result, down=down)
                if result == "escape":
                    return result
        finally:
            self.finish()


def main(argv=None, ask=input, read=None):
    parser = argparse.ArgumentParser(description=__doc__)
    arm.add_session_arguments(parser)
    args = parser.parse_args(argv)
    console = None
    if read is None:
        try:
            console = ConsoleKeys()
        except OSError as exc:
            print(exc)
            return 1
        read = console.read

    def after_home(robot, _home):
        if console is not None:
            console.clear()
        arm.record_end(robot, KeyboardJog(robot).run(read))

    return arm.run_session(args, ask, after_home)


if __name__ == "__main__":
    raise SystemExit(main())
