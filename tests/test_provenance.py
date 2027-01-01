import tempfile
import unittest
from pathlib import Path

from scorbot import provenance


def _write_tree(root: Path, newline: bytes) -> None:
    for index, relative in enumerate(provenance._SOURCE_FILES):
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(newline.join([b"line one", f"file {index}".encode(), b""]))


class MotionSourceFingerprintTests(unittest.TestCase):
    def test_vendor_travel_bounds_are_in_the_motion_fingerprint(self):
        self.assertIn("scorbot/nominal.py", provenance._SOURCE_FILES)

    def test_crlf_and_lf_checkouts_give_the_same_fingerprint(self):
        with tempfile.TemporaryDirectory() as lf, tempfile.TemporaryDirectory() as crlf:
            _write_tree(Path(lf), b"\n")
            _write_tree(Path(crlf), b"\r\n")
            self.assertEqual(provenance.motion_source_sha256(Path(lf)),
                             provenance.motion_source_sha256(Path(crlf)))

    def test_a_content_change_still_changes_the_fingerprint(self):
        with tempfile.TemporaryDirectory() as first, tempfile.TemporaryDirectory() as second:
            _write_tree(Path(first), b"\n")
            _write_tree(Path(second), b"\n")
            target = Path(second) / provenance._SOURCE_FILES[0]
            target.write_bytes(target.read_bytes() + b"changed\n")
            self.assertNotEqual(provenance.motion_source_sha256(Path(first)),
                                provenance.motion_source_sha256(Path(second)))

    def test_modules_split_out_of_robot_py_stay_in_the_fingerprint(self):
        # robot.py was split on 2026-10-12; code that decides what is sent must not leave the hash
        for name in ("scorbot/robot.py", "scorbot/errors.py", "scorbot/homing.py", "scorbot/gripper.py",
                     "scorbot/stream_control.py", "scorbot/packet.py", "scorbot/legacy_jog.py"):
            with self.subTest(name):
                self.assertIn(name, provenance._SOURCE_FILES)
                self.assertTrue((Path(provenance.__file__).resolve().parent.parent / name).is_file())

    def test_default_root_is_the_repository(self):
        self.assertEqual(len(provenance.motion_source_sha256()), 64)


if __name__ == "__main__":
    unittest.main()
