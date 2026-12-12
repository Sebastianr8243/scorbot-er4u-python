"""Home once, then jog from a focused Windows console."""

import argparse
import ctypes
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from ctypes import wintypes

from scorbot import MotionStopped, ScorbotError, vendor_manual

if __package__:
    from . import arm
else:
    import arm


JOG_KEYS = {"1": ("base", 1), "Q": ("base", -1),
            "2": ("shoulder", 1), "W": ("shoulder", -1),
            "3": ("elbow", 1), "E": ("elbow", -1)}
SPEEDS = (1, 2, 5, 10, 20, 30, 50, 75, vendor_manual.MAX_SPEED)
POLL_S = 0.025
STOP_KEYS = ("SPACE", "ESC", "CTRL_C")
GRIPPER_KEYS = ("G", "H")
MOTION_KEYS = JOG_KEYS.keys() | set(GRIPPER_KEYS)
MOTION_CODES = {ord(key) for key in MOTION_KEYS} | {0x61, 0x62, 0x63}
HELP = """Hold 1/Q for base, 2/W for shoulder, 3/E for elbow (+/- counts).
G/H open/close the gripper. +/- select speed for the next jog (starts at 20%).
Space stops motion. Esc or Ctrl+C stops and disconnects. Keep this console focused."""


class KeyEvent(ctypes.Structure):
    _fields_ = [("down", wintypes.BOOL), ("repeat", wintypes.WORD),
                ("virtual_key", wintypes.WORD), ("scan", wintypes.WORD),
                ("char", wintypes.WORD), ("modifiers", wintypes.DWORD)]


class InputEvent(ctypes.Union):
    _fields_ = [("key", KeyEvent), ("focus", wintypes.BOOL)]


class InputRecord(ctypes.Structure):
    _anonymous_ = ("event",)
    _fields_ = [("kind", wintypes.WORD), ("event", InputEvent)]


class ConsoleKeys:
    """Drain the queued (action, virtual key, down) events once per poll."""

    def __init__(self):
        if sys.platform != "win32" or sys.stdin is None or not sys.stdin.isatty():
            raise OSError("Keyboard control requires an interactive Windows console.")
        win = ctypes.WinDLL("kernel32", use_last_error=True)
        win.GetStdHandle.argtypes = [wintypes.DWORD]
        win.GetStdHandle.restype = wintypes.HANDLE
        win.GetConsoleMode.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
        win.SetConsoleMode.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        win.GetNumberOfConsoleInputEvents.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
        win.ReadConsoleInputW.argtypes = [wintypes.HANDLE, ctypes.POINTER(InputRecord), wintypes.DWORD,
                                         ctypes.POINTER(wintypes.DWORD)]
        win.FlushConsoleInputBuffer.argtypes = [wintypes.HANDLE]
        win.GetConsoleWindow.argtypes = []
        win.GetConsoleWindow.restype = wintypes.HWND
        self.handle = win.GetStdHandle(-10)  # STD_INPUT_HANDLE
        if not win.GetConsoleMode(self.handle, ctypes.byref(wintypes.DWORD())):
            raise OSError("Keyboard control requires an interactive Windows console.")
        self.win = win
        self.user = ctypes.WinDLL("user32", use_last_error=True)
        self.user.GetAsyncKeyState.argtypes = [ctypes.c_int]
        self.user.GetAsyncKeyState.restype = ctypes.c_short
        self.user.GetForegroundWindow.argtypes = []
        self.user.GetForegroundWindow.restype = wintypes.HWND
        self.user.IsWindowVisible.argtypes = [wintypes.HWND]
        window = win.GetConsoleWindow()
        # ConPTY has a hidden console HWND. Use the launching foreground window as
        # a cross-window check and the console's focus records for tabs and panes.
        self.window = window if window and self.user.IsWindowVisible(window) else self.user.GetForegroundWindow()

    def __enter__(self):
        mode = wintypes.DWORD()
        if not self.win.GetConsoleMode(self.handle, ctypes.byref(mode)):
            raise ctypes.WinError(ctypes.get_last_error())
        self.saved_mode = mode.value
        self.next_poll = time.monotonic()
        # ENABLE_EXTENDED_FLAGS with Quick Edit off. Raw records carry Ctrl+C.
        self.set_mode(0x0080)
        return self

    def __exit__(self, *_exc):
        self.set_mode(self.saved_mode)

    def set_mode(self, mode):
        if not self.win.SetConsoleMode(self.handle, mode):
            raise ctypes.WinError(ctypes.get_last_error())

    def key_down(self, code):
        return bool(self.user.GetAsyncKeyState(code) & 0x8000)

    def foreground(self):
        return bool(self.window and self.user.GetForegroundWindow() == self.window)

    def clear(self):
        # Ignore keys typed during Home, before the movement help is shown.
        if not self.win.FlushConsoleInputBuffer(self.handle):
            raise ctypes.WinError(ctypes.get_last_error())

    def read(self):
        now = time.monotonic()
        if now < self.next_poll:
            time.sleep(self.next_poll - now)
        self.next_poll = max(now, self.next_poll) + POLL_S
        queued, received = wintypes.DWORD(), wintypes.DWORD()
        if not self.win.GetNumberOfConsoleInputEvents(self.handle, ctypes.byref(queued)):
            raise ctypes.WinError(ctypes.get_last_error())
        if not queued.value:
            return []
        records = (InputRecord * queued.value)()
        if not self.win.ReadConsoleInputW(self.handle, records, len(records), ctypes.byref(received)):
            raise ctypes.WinError(ctypes.get_last_error())
        if not received.value:
            raise EOFError
        events = []
        for record in records[:received.value]:
            if record.kind == 0x10:  # FOCUS_EVENT
                events.append(("FOCUS", 0, bool(record.focus)))
            elif record.kind == 1:  # KEY_EVENT
                event = record.key
                code, char = event.virtual_key, chr(event.char)
                key = {0x1B: "ESC", 0x20: "SPACE"}.get(code, char.upper())
                if char == "\x03" or (code == ord("C") and event.modifiers & 0x000C):  # either Ctrl key
                    key = "CTRL_C"
                events.append((key, code, bool(event.down)))
        return events


class KeyboardJog:
    def __init__(self, robot):
        self.robot = robot
        self.speed = SPEEDS.index(20)
        self.pressed = {}
        self.key = None
        self.jog = None
        self.gripper = None
        self.gripper_stop = False
        self.interrupted = False

    def finish(self):
        if self.jog is None:
            return
        jog, self.jog = self.jog, None
        (key, _code), self.key = self.key, None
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

    def finish_gripper(self):
        key, future = self.gripper
        self.gripper = None
        try:
            state = future.result().state
        except (Exception, KeyboardInterrupt) as exc:
            if not (isinstance(exc, MotionStopped) and self.gripper_stop):
                self.robot._record("key_jog", key=key, joint="gripper", speed=None, result="error", error=str(exc))
                raise
            result = "stopped"
        else:
            result = "opened" if key == "G" else "closed"
            print(f"gripper (vendor speed). Counts: {state.signed_encoder_counts or state.encoder_counts}")
        self.robot._record("key_jog", key=key, joint="gripper", speed=None, result=result)

    def stop_gripper(self):
        if not self.gripper_stop and not self.gripper[1].done():
            self.robot.request_stop()
            self.gripper_stop = True

    def interrupt(self):
        self.interrupted = True
        if self.gripper is None:
            self.robot.request_stop()
        else:
            self.stop_gripper()

    def action(self, key, code, down, allow_motion, executor):
        if not down:
            return "released"
        if key == "CTRL_C":
            self.interrupt()
            return "ctrl_c"
        if key in ("SPACE", "ESC"):
            if self.gripper is not None:
                self.stop_gripper()
            else:
                self.finish()
            return "escape" if key == "ESC" else "stop"
        if not allow_motion:
            return "ignored"
        if key in ("+", "-"):
            step = 1 if key == "+" else -1
            self.speed = min(len(SPEEDS) - 1, max(0, self.speed + step))
            print(f"Next jog speed: {SPEEDS[self.speed]}%")
            return "speed"
        if self.jog is not None or self.gripper is not None:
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
                print(arm.format_guidance(arm.guidance_for(str(exc))))
                return "refused"
            self.key = key, code
            return "started"
        if key in GRIPPER_KEYS:
            move = self.robot.open_gripper if key == "G" else self.robot.close_gripper
            self.gripper_stop = False
            self.gripper = key, executor.submit(move)
            return "started"
        return "ignored"

    def dispatch(self, key, code, down, allow_motion, executor):
        if not down:
            key = self.pressed.pop(code, None) or key
        elif code in self.pressed and key != "CTRL_C":
            return None  # queued autorepeat, even if Shift changed the translated character
        else:
            self.pressed[code] = key
        if key not in JOG_KEYS and key not in (*STOP_KEYS, *GRIPPER_KEYS, "+", "-"):
            return None
        active = self.jog
        joint = JOG_KEYS[key][0] if key in JOG_KEYS else None
        if key in GRIPPER_KEYS or (key in STOP_KEYS and self.gripper is not None):
            joint = "gripper"
        elif key in STOP_KEYS and active is not None:
            joint = active.joint
        speed = None if joint == "gripper" else SPEEDS[self.speed]
        if active is not None and joint == active.joint:
            speed = abs(active.speed)
        try:
            result = self.action(key, code, down, allow_motion, executor)
        except (Exception, KeyboardInterrupt) as exc:
            self.robot._record("key_jog", key=key, joint=joint, speed=speed, result="error", down=down, error=str(exc))
            raise
        self.robot._record("key_jog", key=key, joint=joint,
                           speed=SPEEDS[self.speed] if result == "speed" else speed, result=result, down=down)
        return result

    def poll_jog(self, console, events, focused):
        if self.jog is None:
            return
        _, owner = self.key
        released = any(key != "FOCUS" and code == owner and not down for key, code, down in events)
        if self.jog.done or not focused or released or not console.key_down(owner):
            self.finish()
        else:
            try:
                self.jog.renew()
            except ScorbotError:  # the worker committed to ending between polls
                self.finish()

    def run(self, console):
        print(HELP)
        focused = True
        self.pressed = {code: "" for code in MOTION_CODES if console.key_down(code)}
        with ThreadPoolExecutor(max_workers=1) as executor:
            try:
                while True:
                    # Drain one poll after completion before accepting another move.
                    gripper_done = self.gripper is not None and self.gripper[1].done()
                    events = console.read()
                    focus = [down for key, _, down in events if key == "FOCUS"]
                    if focus:
                        focused = focus[-1]
                    can_move = focused and False not in focus and console.foreground()
                    stopping = any(down and (key == "CTRL_C" or (key in STOP_KEYS and code not in self.pressed))
                                   for key, code, down in events)
                    if not stopping:
                        self.poll_jog(console, events, can_move)
                    for key, code, down in events:
                        if key == "FOCUS":
                            continue
                        allowed = can_move and not stopping and (key not in MOTION_KEYS or console.key_down(code))
                        result = self.dispatch(key, code, down, allowed, executor)
                        if result in ("escape", "ctrl_c"):
                            return result
                    # A release outside the console may never produce a key-up here.
                    self.pressed = {code: key for code, key in self.pressed.items() if console.key_down(code)}
                    if not can_move:
                        self.pressed.update((code, "") for code in MOTION_CODES
                                            if code not in self.pressed and console.key_down(code))
                    if gripper_done:
                        self.finish_gripper()
            except EOFError:
                return "eof"
            except KeyboardInterrupt:
                self.interrupt()
                return "ctrl_c"
            finally:
                if self.gripper is not None:
                    self.stop_gripper()
                    self.finish_gripper()
                try:
                    self.finish()
                except MotionStopped:
                    if not self.interrupted:
                        raise


def main(argv=None, ask=input, console=None):
    parser = argparse.ArgumentParser(description=__doc__)
    arm.add_session_arguments(parser)
    args = parser.parse_args(argv)
    if console is None:
        try:
            console = ConsoleKeys()
        except OSError as exc:
            print(exc)
            return 1
    def after_home(robot, _home):
        with console as input_source:
            input_source.clear()
            outcome = KeyboardJog(robot).run(input_source)
        arm.record_end(robot, outcome)

    return arm.run_session(args, ask, after_home)


if __name__ == "__main__":
    raise SystemExit(main())
