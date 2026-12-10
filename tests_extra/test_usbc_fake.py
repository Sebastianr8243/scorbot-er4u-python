"""tools/usbc_fake: the fake controller's model (pipe_server.Plant, used by scripts/stream_soak.py)."""

import importlib.util
import sys
import unittest
from pathlib import Path

FOLDER = Path(__file__).resolve().parent.parent / "tools" / "usbc_fake"
sys.path.insert(0, str(FOLDER))


def load(name):
    spec = importlib.util.spec_from_file_location(name, FOLDER / f"{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


pipe_server = load("pipe_server")


def out_packet(command, mask, *, value=0, letter=0, first=1):
    packet = bytearray(64)
    packet[0], packet[4], packet[5], packet[6] = first, command, mask, letter
    packet[8:12] = value.to_bytes(4, "little", signed=True)
    return bytes(packet)


class PlantTests(unittest.TestCase):
    def test_the_roll_band_has_its_own_width(self):
        plant = pipe_server.Plant(width=2000, roll_width=300)
        self.assertEqual(plant.bands[4], (-2800, -2500))
        self.assertEqual(plant.bands[0], (-4500, -2500))
        self.assertEqual(plant.bands[1], (2500, 4500))

    def test_the_roll_bit_follows_the_mean_of_the_two_wrist_motors(self):
        plant = pipe_server.Plant(width=2000, roll_width=300)
        plant.phys[3] = plant.phys[4] = -2600
        self.assertTrue(plant.switch_bits() & 16)
        plant.phys[3] = plant.phys[4] = -2900
        self.assertFalse(plant.switch_bits() & 16)

    def test_a_drive_moves_the_axis_and_set_position_rezeroes_it(self):
        plant = pipe_server.Plant()
        plant.on_out(out_packet(0x4F, 0x01, letter=ord("H")))
        plant.on_out(out_packet(0x4D, 0x01, value=100))
        self.assertLess(plant.reported(0), 0)                  # a positive drive lowers the counts
        plant.on_out(out_packet(0x4D, 0x01, value=0))          # stop driving, then zero
        plant.on_out(out_packet(0x48, 0x01, value=0))
        self.assertEqual(plant.reported(0), 0)
        self.assertEqual(plant.events[-1]["event"], "set_position")

    def test_the_reply_echoes_the_id_and_carries_the_switch_bits(self):
        plant = pipe_server.Plant()
        plant.phys[3] = plant.phys[4] = -3000
        reply = plant.reply(out_packet(0x0D, 0, first=77))
        self.assertEqual(reply[0], 77)
        self.assertEqual(reply[5] & 16, 16)


if __name__ == "__main__":
    unittest.main()
