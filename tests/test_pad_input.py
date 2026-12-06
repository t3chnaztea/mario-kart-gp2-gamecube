"""Exercise the real C conversion against the game's pedal calibration."""
from pathlib import Path
import json
import re
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class PedalTests(unittest.TestCase):
    def test_input_telemetry_fits_fixed_logger(self):
        source = (ROOT / 'shim/telemetry.c').read_text()
        literal = re.search(r'shim_report_impl\(("INPUT:[^"]*")', source).group(1)
        text = json.loads(literal) % (0xffffffff, 0x1fff, 255, 255, 255, 255, 1,
                                     0xffffffff, 0xffffffff, 0xffffffff, 0xffffffff, 1)
        self.assertLessEqual(len(text), 126)
        self.assertTrue(text.endswith('assist=1\n'))

    def run_c(self, source):
        with tempfile.TemporaryDirectory() as folder:
            test = Path(folder) / 'pedals.c'
            binary = Path(folder) / 'pedals'
            test.write_text(source)
            subprocess.run(['cc', '-std=c11', '-Wall', '-Wextra', '-Werror',
                            '-I', str(ROOT / 'shim'), str(test), '-o', str(binary)], check=True)
            subprocess.run([str(binary)], check=True)

    def test_origin_subtraction_clamp_travel_and_digital_clicks(self):
        self.run_c(r'''
#include <assert.h>
#include "pad_input.h"
int main(void) {
    unsigned origins[] = {0, 26, 40, 100};
    for (unsigned i = 0; i < sizeof(origins) / sizeof(origins[0]); ++i) {
        unsigned origin = origins[i], previous = 0;
        for (unsigned raw = 0; raw <= 255; ++raw) {
            unsigned value = shim_pad_pedal(raw, 0, origin, 1);
            assert(value >= previous && value <= 0x4800);
            if (raw <= origin + 30) assert(value == 0);
            assert(shim_pad_pedal(raw, 1, origin, 1) == 0x4800);
            assert(shim_pad_pedal(raw, 0, origin, 0) == 0);
            assert(shim_pad_pedal(raw, 1, origin, 0) == 0x4800);
            previous = value;
        }
        assert(shim_pad_pedal(origin + 105, 0, origin, 1) == 0x2800);
        assert(shim_pad_pedal(origin + 31, 0, origin, 1) > 0x800);
        assert(shim_pad_pedal(256, 0, origin, 1) == shim_pad_pedal(255, 0, origin, 1));
        if (origin <= 75) assert(shim_pad_pedal(255, 0, origin, 1) == 0x4800);
    }
    /* A large stored origin reduces available analog travel, not click range. */
    assert(shim_pad_pedal(255, 0, 100, 1) == 0x800 + 125 * 0x4000 / 150);
    assert(shim_pad_pedal(0, 0x20, 100, 0) == 0x4800);
    assert(shim_pad_pedal(0, 0x40, 100, 0) == 0x4800);
    return 0;
}
''')

    def test_origin_decode_failure_disconnect_and_refresh(self):
        self.run_c(r'''
#include <assert.h>
#include "pad_input.h"
int main(void) {
    ShimPadOrigin origin = {0};
    assert(!origin.valid);
    /* C-stick bytes must not be mistaken for trigger origin bytes. */
    assert(shim_pad_origin_reply(&origin, 0x80000000, 0x80901a28));
    assert(origin.left == 26 && origin.right == 40);
    shim_pad_origin_poll(&origin, 1, 0x100);
    assert(origin.valid);
    shim_pad_origin_poll(&origin, 1, 0x2000 | 0x20);
    assert(!origin.valid);
    assert(!shim_pad_origin_reply(&origin, 0x20000000, 0x1122));
    assert(origin.left == 26 && origin.right == 40);
    assert(!shim_pad_origin_reply(&origin, 1, 0x3344));
    assert(!origin.valid);
    assert(shim_pad_origin_reply(&origin, 0, 0x2864));
    assert(origin.left == 40 && origin.right == 100);
    shim_pad_origin_poll(&origin, 0, 0);
    assert(!origin.valid);
    shim_pad_origin_poll(&origin, 1, 0);
    assert(!origin.valid);
    assert(shim_pad_origin_reply(&origin, 0, 0));
    assert(origin.valid && !origin.left && !origin.right);
    return 0;
}
''')

    def test_actual_jvs_channel_mapping_preserves_steering_and_items(self):
        self.run_c(r'''
#include <assert.h>
#include <stdint.h>
#include <stdlib.h>
#define GP2_GC_SDK_H
#include "baseboard.h"
Pad shim_pad = {.x = 128};
void shim_report_impl(const char *format, ...) { (void)format; }
void shim_board_fail(const char *reason, uint32_t value) { (void)reason; (void)value; abort(); }
unsigned shim_pad_test(void) { return 0; }
void shim_wheel_reset(void) {}
#include "jvs.c"
static void read_analog(unsigned gas, unsigned brake) {
    uint8_t request[] = {0xe0, 0xff, 3, 0x22, 3, 0x27};
    uint8_t wire[128], decoded[128];
    unsigned size = shim_jvs_reply(request, sizeof(request), wire, sizeof(wire)), n = 0;
    for (unsigned i = 1; i < size; ++i) {
        unsigned value = wire[i];
        if (value == 0xd0) value = wire[++i] + 1;
        decoded[n++] = value;
    }
    assert(n == 11 && decoded[2] == 1 && decoded[3] == 1);
    assert(decoded[4] == 0x80 && decoded[5] == 0);
    assert(((unsigned)decoded[6] << 8 | decoded[7]) == gas);
    assert(((unsigned)decoded[8] << 8 | decoded[9]) == brake);
}
int main(void) {
    shim_pad.origin = (ShimPadOrigin){26, 40, 1};
    shim_pad.left = 26; shim_pad.right = 145;
    shim_pad.buttons = 0x100; /* A still maps only to item, not throttle. */
    read_analog(0x2800, 0);
    uint8_t switches[] = {0xe0, 0xff, 4, 0x20, 1, 2, 0x26}, output[128];
    assert(shim_jvs_reply(switches, sizeof(switches), output, sizeof(output)) == 9);
    assert(output[6] == 0 && output[7] == 0x20);
    shim_pad.origin.valid = 0;
    read_analog(0, 0);
    shim_pad.buttons |= 0x20;
    read_analog(0x4800, 0);
    shim_pad.buttons = 0x40;
    read_analog(0, 0x4800);
    return 0;
}
''')


if __name__ == '__main__':
    unittest.main()
