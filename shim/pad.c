/* Poll a real controller on SI channel 0, independently of the virtual board.
 * Transfer register layout: refs/mkgp2-decomp/src/dolphin/si/SIBios.c.
 * Normal read: command 40 03 00, eight-byte controller response.
 */
#include "baseboard.h"
Pad shim_pad = {.x = 128, .y = 128};
static volatile uint32_t *const si = (volatile uint32_t *)0xcc006400;
static uint32_t test_start;
static unsigned test_held;
static unsigned last_buttons = 0xffff, changes;
static unsigned skipped;
static uint32_t ticks(void) { uint32_t value; __asm__ volatile("mftb %0" : "=r"(value)); return value; }
void shim_pad_update(void) {
    int enabled = SDK_DISABLE_INTERRUPTS();
    uint32_t saved = si[13];
    /* Leave any native SDK transaction or pending completion alone. */
    if (saved & 0x80000001) {
        SDK_RESTORE_INTERRUPTS(enabled);
        if (skipped++ < 3) shim_report_impl("PAD: native SI pending=%08x\n", saved);
        return;
    }
    si[14] = 0x0f000000;
    si[32] = 0x40030000;
    si[13] = (saved & 0x08000000) | 0x80030801;
    uint32_t start = ticks();
    while ((si[13] & 1) && (uint32_t)(ticks() - start) < 81000) {}
    uint32_t status = si[13], first = si[32], second = si[33];
    if (!(status & 0x20000001)) {
        shim_pad.buttons = (first >> 16) & 0x1fff;
        shim_pad.x = first >> 8; shim_pad.y = first;
        shim_pad.left = second >> 8; shim_pad.right = second;
        shim_pad.connected = 1;
    } else {
        shim_pad.buttons = 0; shim_pad.x = shim_pad.y = 128;
        shim_pad.left = shim_pad.right = 0; shim_pad.connected = 0;
    }
    si[13] = (saved & 0x48000000) | 0x80000000;
    si[14] = 0x0f000000;
    SDK_RESTORE_INTERRUPTS(enabled);
    if (changes < 32 && shim_pad.buttons != last_buttons) {
        shim_report_impl("PAD: connected=%u buttons=%04x x=%u gas=%u brake=%u\n",
                         shim_pad.connected, shim_pad.buttons, shim_pad.x, shim_pad.right, shim_pad.left);
        last_buttons = shim_pad.buttons; ++changes;
    }
    if (shim_pad.buttons & 0x10) {
        if (!test_held) { test_held = 1; test_start = ticks(); }
    } else test_held = 0;
}
unsigned shim_pad_test(void) {
    return test_held && (uint32_t)(ticks() - test_start) >= 81000000;
}
