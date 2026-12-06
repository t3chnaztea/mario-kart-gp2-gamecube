"""Regression for the address gap between scene and race global blocks."""
from pathlib import Path
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from run_reference import decode_globals, observe_drive


class NativeObservationTests(unittest.TestCase):
    def test_separate_global_blocks_keep_race_fields_at_their_real_addresses(self):
        scene = bytearray(16)
        race = bytearray(0x108)
        struct.pack_into('>I', scene, 0, 7)
        struct.pack_into('>I', scene, 12, 44)
        race[0] = 1
        race[0x29] = 1
        struct.pack_into('>I', race, 0x38, 2)
        struct.pack_into('>I', race, 0x104, 0x81001200)
        self.assertEqual(decode_globals(scene, race),
                         {'cup': 7, 'state': 44, 'start': 1, 'end': 1,
                          'round': 2, 'paths': 0x81001200})

    def test_short_snapshot_is_rejected(self):
        with self.assertRaisesRegex(ValueError, 'incomplete'):
            decode_globals(bytes(16), bytes(0x100))

    def test_cached_root_matrix_and_wrapped_waypoint_produce_straight_input(self):
        memory = {}
        def write(address, data):
            memory.update({address + i: byte for i, byte in enumerate(data)})
        def word(address, value):
            write(address, struct.pack('>I', value))
        class ReadOnlyRemote:
            def read(self, address, size):
                return bytes(memory[address + i] for i in range(size))
        car, kart, model, joint, paths, points = [0x81000000 + 0x10000 * i for i in range(6)]
        word(0x805d2740, car)
        word(car + 0x2c, kart)
        word(kart, model)
        word(model + 0x18, 0)
        word(model + 0x2c, joint)
        write(joint + 0x44, struct.pack('>12f', 1,0,0,0, 0,1,0,0, 0,0,1,0))
        write(paths, bytes(0xa8))
        word(paths, 3)
        word(paths + 12, points)
        word(paths + 0x14, 2)  # next point wraps to0
        word(paths + 0x60, 1)
        write(kart + 0x2b8, b'\0')
        write(points, struct.pack('>I3f', 0, 0, 0, 100))
        observation = observe_drive(ReadOnlyRemote(), paths, 60)
        self.assertEqual((observation['lap'], observation['node']), (1, 2))
        self.assertEqual((observation['steer'], observation['gas']), (0, 1))
