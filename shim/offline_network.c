#include "panel.h"
/* Offline NAMCO network-board replies. No host or console network activity.
 * Socket opcodes/layout: pinned Dolphin AMMediaboard.cpp:1041-1350,1660-1804.
 * Errors: pinned Dolphin AMMediaboard.h SSC_*; disconnected peers are refused.
 */
#include "mediaboard.h"
static uint8_t sockets[64];
static uint32_t last_error = 70;
static uint32_t get32(const uint8_t *p) {
    return p[0] | (uint32_t)p[1] << 8 | (uint32_t)p[2] << 16 | (uint32_t)p[3] << 24;
}
static void put32(uint8_t *p, uint32_t value) {
    p[0] = value; p[1] = value >> 8; p[2] = value >> 16; p[3] = value >> 24;
}
static uint8_t *buffer(uint32_t offset, uint32_t length) {
    return offset ? shim_mb_span(offset, length) : 0;
}
static uint32_t inet_address(const uint8_t *text) {
    uint32_t result = 0;
    unsigned used = 0;
    if (!text) return 0xffffffff;
    for (unsigned part = 0; part < 4; ++part) {
        unsigned value = 0, digits = 0;
        while (used < 16 && text[used] >= '0' && text[used] <= '9') {
            value = value * 10 + text[used++] - '0';
            if (++digits > 3 || value > 255) return 0xffffffff;
        }
        if (!digits || used >= 16 || text[used] != (part == 3 ? 0 : '.')) return 0xffffffff;
        ++used;
        result = result << 8 | value;
    }
    /* inet_addr's result is consumed without a byte swap by the game. */
    return __builtin_bswap32(result);
}
void shim_offline_network(unsigned command, const uint8_t *params, uint8_t *reply) {
    uint32_t arg[6], result = 0;
    for (unsigned i = 0; i < 6; ++i) arg[i] = get32(params + i * 4);
    unsigned socket = arg[0], valid = socket > 0 && socket < 64 && sockets[socket];
    switch (command) {
    case 0x40b: /* Socket */
        reply[1] = 0;
        result = 0xffffffff;
        if (arg[0] == 2 && (arg[1] == 1 || arg[1] == 2)) {
            for (unsigned i = 1; i < 64; ++i) if (!sockets[i]) {
                sockets[i] = 1; result = i; break;
            }
        }
        last_error = result == 0xffffffff ? 24 : 70;
        break;
    case 0x403: /* Close */
        result = valid ? 0 : 0xffffffff;
        if (valid) sockets[socket] = 0;
        last_error = valid ? 70 : 9;
        break;
    case 0x402: /* Bind */
    case 0x408: /* Listen */
    case 0x40e: /* SetSockOpt */
    case 0x410: /* SetTimeOuts */
        result = valid ? 0 : 0xffffffff;
        last_error = valid ? 70 : 9;
        break;
    case 0x404: /* Connect: no other cabinets or camera are present. */
        result = 0xffffffff; last_error = valid ? 61 : 9; break;
    case 0x401: /* Accept: no pending peer. */
        result = 0xffffffff; last_error = valid ? 70 : 9; break;
    case 0x409: /* Recv */
    case 0x40a: /* Send */
        result = 0xffffffff; last_error = valid ? 57 : 9; break;
    case 0x40c: /* Select: all sockets are disconnected or listening. */
        reply[1] = 0;
        for (unsigned i = 1; i <= 3; ++i) if (arg[i]) {
            uint8_t *set = buffer(arg[i], 32);
            if (!set) { result = 0xffffffff; last_error = 14; break; }
            for (unsigned j = 0; j < 32; ++j) set[j] = 0;
        }
        if (!result) last_error = 70;
        break;
    case 0x406: /* InetAddr */
        result = inet_address(buffer(arg[0], 16));
        break;
    case 0x411: result = last_error; break;
    case 0x414: reply[1] = 0; break; /* DHCP query: offline success. */
    case 0x415: return; /* Own IP is metadata; no network is opened. */
    default:
        shim_report_impl("UNHANDLED: offline network command=%04x\n", command);
        shim_panel_board("offline network command", command);
    }
    if (command != 0x40b && command != 0x40c && command != 0x414 &&
        command != 0x401 && command != 0x402 && command != 0x403)
        reply[1] = (uint8_t)arg[0];
    put32(reply + 4, result);
}
