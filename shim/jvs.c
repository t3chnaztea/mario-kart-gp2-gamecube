/* Bounded Namco FCA-1 JVS replies. No dynamic storage.
 * Protocol/features: pinned Dolphin Triforce/JVSIO.cpp and Nintendont JVSIO.c.
 */
#include "baseboard.h"
#include "pad_input.h"
static uint8_t node_address;
static uint8_t sense = 0xff;
static uint16_t coins[2];
static uint16_t old_buttons;
static uint32_t logged;
/* Optional Double Dash layout, compiled only into shim-doubledash.bin:
 * A gas, B brake and cancel, X or Y item, D-pad Up coin. The default arcade
 * compile keeps the hardware-tested mapping unchanged. */
#ifdef GP2_LAYOUT_DOUBLEDASH
#define COIN_BUTTON 0x08
#define ITEM_BUTTONS 0x0c00
#define GAS_VALUE() ((shim_pad.buttons & 0x100) ? 0x4800u : 0u)
#define BRAKE_VALUE() ((shim_pad.buttons & 0x200) ? 0x4800u : 0u)
#else
#define COIN_BUTTON 0x800
#define ITEM_BUTTONS 0x100
#define GAS_VALUE() shim_pad_pedal(shim_pad.right, shim_pad.buttons & 0x20, \
    shim_pad.origin.right, shim_pad.origin.valid)
#define BRAKE_VALUE() shim_pad_pedal(shim_pad.left, shim_pad.buttons & 0x40, \
    shim_pad.origin.left, shim_pad.origin.valid)
#endif
/* Pinned Dolphin Common/BitUtils.h:250 and MarioKartGP.cpp:53-59.
 * ExpandValue extends the source LSB, rather than repeating the whole byte.
 * In particular neutral128 becomes0x8000, not0x8080. */
static unsigned expand_analog(unsigned value) {
    return (value << 8) | ((value & 1) ? 0xff : 0);
}
uint8_t shim_jvs_sense(void) { return sense; }
static void append(uint8_t *dst, unsigned *used, unsigned byte) {
    if (*used >= 116) shim_board_fail("JVS response overflow", *used);
    dst[(*used)++] = byte;
}
unsigned shim_jvs_reply(const uint8_t *wire, unsigned size, uint8_t *out, unsigned capacity) {
    uint8_t request[128], response[120];
    unsigned n = 0, escaped = 0;
    if (!size || wire[0] != 0xe0) shim_board_fail("JVS sync", size);
    for (unsigned i = 1; i < size; ++i) {
        unsigned value = wire[i];
        if (!escaped && value == 0xd0) { escaped = 1; continue; }
        if (escaped) { value = (value + 1) & 0xff; escaped = 0; }
        if (n >= sizeof(request)) shim_board_fail("JVS request length", n);
        request[n++] = value;
    }
    if (escaped || n < 4 || n != (unsigned)request[1] + 2) shim_board_fail("JVS frame length", n);
    unsigned sum = 0;
    for (unsigned i = 0; i < n - 1; ++i) sum += request[i];
    if ((uint8_t)sum != request[n - 1]) shim_board_fail("JVS checksum", sum);
    if (request[0] != 0xff && request[0] != node_address) return 0;
    if ((shim_pad.buttons & COIN_BUTTON) && !(old_buttons & COIN_BUTTON)) ++coins[0];
    old_buttons = shim_pad.buttons;
    unsigned used = 0, p = 2;
    append(response, &used, 1); /* transaction status */
    while (p < n - 1) {
        unsigned command = request[p++];
        if (command < 32 && !(logged & (1u << command))) {
            logged |= 1u << command;
            shim_report_impl("JVS: command=%02x\n", command);
        }
        append(response, &used, 1); /* per-command report */
        switch (command) {
        case 0x10: {
            const char *id = "namco ltd.;FCA-1;Ver1.01;JPN,Multipurpose + Rotary Encoder";
            do { append(response, &used, *id); } while (*id++);
            break;
        }
        case 0x11: append(response, &used, 0x11); break;
        case 0x12: append(response, &used, 0x20); break;
        case 0x13: append(response, &used, 0x10); break;
        case 0x14: {
            static const uint8_t features[] = {1,1,16,0,2,2,0,0,3,7,0,0,0x12,6,0,0,0x13,4,0,0,0};
            for (unsigned i = 0; i < sizeof(features); ++i) append(response, &used, features[i]);
            break;
        }
        case 0x15: while (p < n - 1 && request[p++]) {} break;
        case 0x20: {
            if (p + 2 > n - 1) shim_board_fail("JVS switches length", p);
            unsigned players = request[p++], bytes = request[p++];
            append(response, &used, shim_pad_test() ? 0x80 : 0);
            for (unsigned player = 0; player < players; ++player) {
                for (unsigned b = 0; b < bytes; ++b) {
                    unsigned value = 0;
                    if (!player && !b) {
                        if (shim_pad.buttons & 0x1000) value |= 0x80;
                        if (shim_pad.buttons & 0x400) value |= 0x40;
                    } else if (!player && b == 1) {
                        if (shim_pad.buttons & ITEM_BUTTONS) value |= 0x20;
                        if (shim_pad.buttons & 0x200) value |= 2;
                    }
                    append(response, &used, value);
                }
            }
            break;
        }
        case 0x21: {
            if (p >= n - 1) shim_board_fail("JVS coins length", p);
            unsigned count = request[p++];
            for (unsigned i = 0; i < count; ++i) {
                unsigned value = i < 2 ? coins[i] & 0x3fff : 0;
                append(response, &used, value >> 8); append(response, &used, value);
            }
            break;
        }
        case 0x22: {
            if (p >= n - 1) shim_board_fail("JVS analog length", p);
            unsigned count = request[p++];
            for (unsigned i = 0; i < count; ++i) {
                unsigned value = 0;
                if (i == 0) value = expand_analog(shim_pad.x);
                else if (i == 1) value = GAS_VALUE();
                else if (i == 2) value = BRAKE_VALUE();
                append(response, &used, value >> 8); append(response, &used, value);
            }
            break;
        }
        case 0x30: case 0x35: {
            if (p + 3 > n - 1) shim_board_fail("JVS coin adjust length", p);
            unsigned slot = request[p++], value = request[p++] << 8; value |= request[p++];
            if (slot && slot <= 2) {
                if (command == 0x35) coins[slot - 1] += value;
                else coins[slot - 1] = value > coins[slot - 1] ? 0 : coins[slot - 1] - value;
            }
            break;
        }
        case 0x32: case 0x33: {
            if (p >= n - 1) shim_board_fail("JVS output length", p);
            unsigned count = request[p++];
            if (command == 0x32 && count && p < n - 1 && (request[p] & 0x80)) {
                extern void shim_wheel_reset(void); shim_wheel_reset();
            }
            p += count * (command == 0x33 ? 2 : 1);
            break;
        }
        case 0x70:
            if (p + 5 > n - 1 || request[p] != 0x18) shim_board_fail("JVS Namco command", p);
            p += 5; append(response, &used, 0xff); break;
        case 0xf0:
            if (p >= n - 1 || request[p++] != 0xd9) shim_board_fail("JVS reset", p);
            node_address = 0xff; sense |= 1;
            shim_report_impl("JVS: reset\n");
            break;
        case 0xf1:
            if (p >= n - 1) shim_board_fail("JVS address length", p);
            node_address = request[p++]; sense &= ~1;
            shim_report_impl("JVS: address=%u\n", node_address);
            break;
        case 0xf2: if (p < n - 1) ++p; break;
        default: shim_board_fail("JVS command", command);
        }
        if (p > n - 1) shim_board_fail("JVS parameters exceed frame", p);
    }
    unsigned written = 0;
    if (!capacity) shim_board_fail("JVS output capacity", 0);
    out[written++] = 0xe0;
    sum = used + 1;
    for (unsigned i = 0; i < used + 3; ++i) {
        unsigned value = i == 0 ? 0 : (i == 1 ? used + 1 : (i < used + 2 ? response[i - 2] : sum & 0xff));
        if (i >= 2 && i < used + 2) sum += value;
        if (value == 0xd0 || value == 0xe0) {
            if (written >= capacity) shim_board_fail("JVS wire overflow", written);
            out[written++] = 0xd0; --value;
        }
        if (written >= capacity) shim_board_fail("JVS wire overflow", written);
        out[written++] = value;
    }
    return written;
}
