"""Pytest-only safety net for tests/ and tests_extra/: the suite never reaches the real arm.

Real USB discovery raises. Tests that stand in a fake usb package through
sys.modules are not affected; anything that reaches the real pyusb is. It does
not cover a ctypes DLL load or a plain `python -m unittest` run (no conftest there).

A child process escapes that backstop. Starting ``arm.py`` without ``--simulate``
or starting an explicit ``--online`` hardware tool through ``subprocess`` fails
the test before the process starts.

A test that leaves a legacy worker thread running fails: the worker keeps sending
and sleeping into the next test on the same xdist worker, where a patched
`time.sleep` or `set_msg` records its calls.
"""

import os
import subprocess
import threading
import time

import pytest

# How long a test's own workers get to finish their exit after it returns.
WORKER_GRACE_S = 2.0


def pytest_configure(config):
    # Create the git-ignored data.json once, before xdist starts its workers: workers that
    # create it together can read a half-written file.
    from openScorbot import conf
    conf.setup()
    _cache_config_reads()


def _cache_config_reads():
    """Parse data.json once per test process instead of on every USB message.

    The legacy code re-reads the file for each message (on purpose: that read sits in the
    write-to-read gap on the real arm). Under the fake clock it only burns CPU, about half
    of a Home test. The suite never writes data.json after ``setup``, so a cache is exact.
    Each call returns a fresh copy, as the real read does, so a caller can mutate it, and
    still yields the GIL in worker threads as the file read did: tests that stub the worker
    loops' sleeps out rely on that yield, or a worker spins and starves the test thread.
    Both module copies are patched: ``openScorbot.conf`` and the bare ``conf`` that
    ``Scorbot._legacy`` imports.
    """
    import copy
    import importlib
    import json
    import sys
    from pathlib import Path

    real_sleep = time.sleep  # captured before any test patches time.sleep

    directory = str(Path(__file__).resolve().parent / "openScorbot")
    if directory not in sys.path:
        sys.path.insert(0, directory)
    for name in ("openScorbot.conf", "conf"):
        module = importlib.import_module(name)
        if getattr(module.readData, "cached_for_tests", False):
            continue
        data = json.loads(module.CONFIG_PATH.read_text(encoding="utf-8"))

        def read(a, b, data=data):
            if threading.current_thread() is not threading.main_thread():
                real_sleep(1e-5)   # only worker threads; sleep(0) is no real yield on macOS, and the worker
                                   # starved the test (2 s became minutes)
            return copy.deepcopy(data[a][b])

        read.cached_for_tests = True
        module.readData = read


def _no_real_usb(*args, **kwargs):
    raise AssertionError("a test reached real USB discovery (conftest.py backstop)")


HARDWARE_TOOLS = ("read_timeout_check.py", "scorbot.transport.probe", "scorbot", "scorbot.exe")


def _hardware_online(args):
    """Whether a subprocess argv would start one of our hardware tools on the real controller."""
    words = args.split() if isinstance(args, (str, bytes)) else [os.fsdecode(a) for a in args]
    words = [os.fsdecode(w).replace("\\", "/") for w in words]
    names = [w.strip('"').rsplit("/", 1)[-1] for w in words]
    if "arm.py" in names:
        return "--simulate" not in words and "--help" not in words and "-h" not in words
    return "--online" in words and any(n in HARDWARE_TOOLS for n in names)


@pytest.fixture(autouse=True)
def _block_online_children(monkeypatch):
    real_init = subprocess.Popen.__init__

    def guarded(self, args, *rest, **kwargs):
        if _hardware_online(args):
            raise AssertionError(f"a test started a hardware tool in real mode (conftest.py backstop): {args!r}")
        real_init(self, args, *rest, **kwargs)

    monkeypatch.setattr(subprocess.Popen, "__init__", guarded)


@pytest.fixture(autouse=True)
def _block_real_usb(monkeypatch):
    for module in ("usb.core", "libusb_package"):
        try:
            mod = __import__(module, fromlist=["find"])
        except ImportError:
            continue
        monkeypatch.setattr(mod, "find", _no_real_usb)


def _is_legacy_worker(thread):
    # Scorbot and SimulatedScorbot name theirs; a bare Thread(target=libcomm.execute) is "Thread-N (execute)".
    return thread.name.startswith("scorbot-") or thread.name.endswith(("(execute)", "(syncro)"))


@pytest.fixture(autouse=True)
def _no_leftover_workers():
    before = set(threading.enumerate())
    yield
    deadline = time.monotonic() + WORKER_GRACE_S
    started = [t for t in threading.enumerate() if t not in before and _is_legacy_worker(t)]
    for thread in started:
        thread.join(max(0.0, deadline - time.monotonic()))
    alive = [t.name for t in started if t.is_alive()]
    if alive:
        pytest.fail(f"the test left legacy worker threads running: {alive}; "
                    "disconnect the robot or send EXIT and join the worker")
