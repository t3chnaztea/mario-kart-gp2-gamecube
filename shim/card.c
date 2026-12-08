#ifndef GP2_MEMCARD
/* Empty CRP-1231LR reader. No magnetic-card data or persistence.
 * Protocol/status: pinned Dolphin MagCard/MagneticCardReader.cpp:600-889
 * and C1231LR.cpp. The game opens this UART even in NON CARD GAME mode.
 */
#include "baseboard.h"
static uint8_t rx[260], tx[128];
static unsigned rx_used, tx_used, command, logged;
static void send(unsigned byte) {
    if (tx_used == sizeof(tx)) shim_board_fail("card TX overflow", tx_used);
    tx[tx_used++] = byte;
}
static void enquiry(void) {
    static const char version[] = "AP:S1234-5678,OS:S9012-3456,0000";
    unsigned payload = command == 0xf0 ? sizeof(version) - 1 : 0;
    unsigned p = 0x30, s = 0x30;
    switch (command) {
    case 0: case 0x10: case 0x20: case 0x40: case 0x78:
    case 0x80: case 0xa0: case 0xc0: case 0xc1: case 0xf0: break;
    case 0x33: s = 0x34; break; /* waiting for a card, none inserted */
    case 0x35: case 0x53: p = 0x38; break; /* no card to read/write */
    case 0xb0: s = 0x35; break; /* empty dispenser */
    default: s = 0x32; break; /* reader's illegal-command status */
    }
    unsigned sum = payload + 6;
    send(2); send(sum);
    send(command); sum ^= command;
    send(0x30); sum ^= 0x30; /* NO_CARD */
    send(p); sum ^= p; send(s); sum ^= s;
    for (unsigned i = 0; i < payload; ++i) { send(version[i]); sum ^= version[i]; }
    send(3); send(sum ^ 3);
}
void shim_card_write(const uint8_t *data, unsigned length) {
    if (length > sizeof(rx) - rx_used) shim_board_fail("card RX overflow", length);
    for (unsigned i = 0; i < length; ++i) rx[rx_used++] = data[i];
    unsigned consumed = 0;
    while (consumed < rx_used) {
        const uint8_t *packet = rx + consumed;
        if (*packet == 5) { enquiry(); ++consumed; continue; }
        if (*packet != 2) { ++consumed; continue; }
        if (rx_used - consumed < 2 || rx_used - consumed < (unsigned)packet[1] + 2) break;
        unsigned size = packet[1], sum = size;
        for (unsigned i = 0; i < size; ++i) sum ^= packet[i + 2];
        if (size < 6 || packet[size] != 3 || sum) send(0x15);
        else {
            command = packet[2]; send(6);
            if (logged++ < 12) shim_report_impl("CARD: empty reader command=%02x\n", command);
        }
        consumed += size + 2;
    }
    for (unsigned i = consumed; i < rx_used; ++i) rx[i - consumed] = rx[i];
    rx_used -= consumed;
}
unsigned shim_card_read(uint8_t *dst, unsigned capacity) {
    unsigned count = tx_used < capacity ? tx_used : capacity;
    if (count > 31) count = 31;
    for (unsigned i = 0; i < count; ++i) dst[i] = tx[i];
    for (unsigned i = count; i < tx_used; ++i) tx[i - count] = tx[i];
    tx_used -= count;
    return count;
}

#endif
