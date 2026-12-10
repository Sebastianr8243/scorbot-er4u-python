"""The controller version from the handshake's ``72`` Get Version reply: IN bytes 11-14, little-endian. The lab
USBC.dll copies them into the link's version field (``+0xC0``, read by ``GetVersion``) in its USB loop
``0x1003ccc8``, case ``0x72`` of the command-echo table (``LEDGER.md`` PL123).
"""

from importlib.util import find_spec
import unittest
from types import SimpleNamespace
from unittest import mock

from tests.test_legacy_golden import Arm, load_legacy


class VersionArm(Arm):
    """``Arm`` that answers ``72`` with ``version`` in bytes 11-14, or with nothing at all."""

    def __init__(self, version, answer=True):
        super().__init__()
        self.version, self.answer = version, answer

    def _reply(self, out):
        reply = super()._reply(out)
        if out[4] == 0x72:
            if not self.answer:
                reply[1] = 0
            else:
                reply[11:15] = self.version.to_bytes(4, "little", signed=True)
        return reply


@unittest.skipUnless(find_spec("usb"), "PyUSB is needed to import the legacy modules")
class ControllerVersionTests(unittest.TestCase):
    def setUp(self):
        # The version and the bytes are the subject, not the pacing: skip the link gap
        # (checked in test_link_pacing) and the write/read sleeps (pinned in test_legacy_golden).
        libdef = load_legacy()["libdef"]
        self.enterContext(mock.patch.object(libdef, "CONTROLLER_PERIOD", 0))
        self.enterContext(mock.patch.object(libdef, "time", SimpleNamespace(sleep=lambda seconds: None)))

    def connect(self, arm):
        sync = load_legacy()["libsync"]
        sync.msg_start(arm, arm, bytearray(arm.reply))
        return sync.controller_version

    def test_the_72_reply_bytes_11_to_14_are_the_version(self):
        self.assertEqual(self.connect(VersionArm(10)), 10)

    def test_no_72_reply_leaves_it_unknown_and_connects(self):
        self.assertIsNone(self.connect(VersionArm(10, answer=False)))

    def test_the_handshake_bytes_do_not_change(self):
        plain, arm = Arm(), VersionArm(7)
        load_legacy()["libsync"].msg_start(plain, plain, bytearray(plain.reply))
        load_legacy()["libsync"].msg_start(arm, arm, bytearray(arm.reply))
        self.assertEqual(plain.sent, arm.sent)


if __name__ == "__main__":
    unittest.main()
