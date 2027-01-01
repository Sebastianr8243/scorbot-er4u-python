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


class LateArm(VersionArm):
    """``VersionArm`` whose every reply is ``late`` messages behind; the first ones are plain idle replies."""

    def __init__(self, version, late):
        self.late, self.answers = late, []      # Arm.__init__ already asks for a reply
        super().__init__(version)

    def _reply(self, out):
        self.answers.append(super()._reply(out))
        if len(self.answers) > self.late:
            return self.answers[-1 - self.late]
        idle = bytearray(self.answers[0])
        idle[1], idle[11:15] = 0x0D, bytes(4)
        return idle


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

    def test_a_late_72_reply_is_still_the_version(self):
        """Lab replies ran up to about 50 messages behind; the DLL reads the version whenever it arrives (PL123)."""
        for late in (0, 1, 6, 7, 8, 9, 20, 50, 89, 90):
            with self.subTest(late=late):
                self.assertEqual(self.connect(LateArm(14, late)), 14)

    def test_no_72_reply_leaves_it_unknown_and_connects(self):
        self.assertIsNone(self.connect(VersionArm(10, answer=False)))

    def test_the_handshake_bytes_do_not_change(self):
        plain, arm = Arm(), VersionArm(7)
        load_legacy()["libsync"].msg_start(plain, plain, bytearray(plain.reply))
        load_legacy()["libsync"].msg_start(arm, arm, bytearray(arm.reply))
        self.assertEqual(plain.sent, arm.sent)


if __name__ == "__main__":
    unittest.main()
