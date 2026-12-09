/* Software CRP-1231LR. State/protocol ported from Dolphin 2609b
 * HW/MagCard/MagneticCardReader.cpp and C1231LR.cpp (GPL-2.0-or-later),
 * Copyright 2026 Dolphin Emulator Project. Based on YACardEmu,
 * Copyright (C) 2020-2023 wutno (GXTX), GPL-2.0-or-later.
 * No heap, host files, printing or timer callbacks.
 */
#ifdef GP2_MEMCARD
#include "card_mem.h"
#include "mc_exi.h"
extern void shim_report_impl(const char *, ...);
extern void shim_board_fail(const char *, uint32_t);
#ifdef GP2_CARD_HOST
#define PERSIST
#else
#define PERSIST __attribute__((section(".persist")))
#endif
ShimVirtualCard shim_virtual_card PERSIST;
static uint8_t rx[260], tx[256], options[249];
static unsigned rx_used, tx_used, command, option_size, position, remove_after, write_polls, write_late;
static unsigned reader_active;
unsigned shim_card_idle(void) { return !rx_used && !tx_used && !reader_active; }

uint32_t shim_card_crc32(const void *data, unsigned length) {
    const uint8_t *p = data;
    uint32_t crc = ~0u;
    while (length--) {
        crc ^= *p++;
        for (unsigned i = 0; i < 8; ++i) crc = (crc >> 1) ^ (0xedb88320u & (0u - (crc & 1)));
    }
    return ~crc;
}
static void send(unsigned byte) {
    if (tx_used == sizeof(tx)) shim_board_fail("card TX overflow", tx_used);
    tx[tx_used++] = byte;
}
static unsigned track_mask(unsigned track) {
    static const uint8_t masks[] = {1, 2, 4, 3, 5, 6, 7};
    return track >= 0x30 && track <= 0x36 ? masks[track - 0x30] : 0;
}
static void record_track(unsigned track) {
    shim_report_impl("CARD: write 69 crc=%08x track=%u\n", shim_card_crc32(shim_virtual_card.tracks[track], 69), track);
    /* Fixed short log lines also provide a read-only RAM dump for host checks. */
    for (unsigned begin = 0; begin < 69; begin += 24) {
        char hex[49];
        unsigned n = 69 - begin;
        if (n > 24) n = 24;
        for (unsigned i = 0; i < n; ++i) {
            unsigned byte = shim_virtual_card.tracks[track][begin + i];
            hex[i * 2] = "0123456789abcdef"[byte >> 4];
            hex[i * 2 + 1] = "0123456789abcdef"[byte & 15];
        }
        hex[n * 2] = 0;
        shim_report_impl("CARD: track=%u offset=%u data=%s\n", track, begin, hex);
    }
}
static void enquiry(void) {
    static const char version[] = "AP:S1234-5678,OS:S9012-3456,0000";
    unsigned payload = 0, mask = 0, status = 0x30;
    if (remove_after && (!shim_mc_card_pending() || write_late) && !--remove_after) {
        position = 0;
        shim_report_impl("CARD: taken\n");
    }
    switch (command) {
    case 0x10:
        if (position && position != 4) { position = 4; remove_after = 2; }
        break;
    case 0x33:
        if (option_size >= 3 && options[0] == 0x32) {
            if (shim_virtual_card.present) {
                if (position != 1) shim_report_impl("CARD: capture\n");
                position = 1; remove_after = 0;
            } else status = 0x34;
        } else if (option_size >= 3 && shim_virtual_card.present) {
            mask = track_mask(options[2]);
        }
        break;
    case 0x35: mask = shim_virtual_card.present ? 7 : 0; break;
    case 0x53: {
        unsigned selected = option_size >= 3 ? track_mask(options[2]) : 0;
        unsigned count = !!(selected & 1) + !!(selected & 2) + !!(selected & 4);
        if (selected && option_size == 3 + count * 69 && position == 1) {
            unsigned offset = 3;
            for (unsigned track = 0; track < 3; ++track) if (selected & (1u << track)) {
                for (unsigned i = 0; i < 69; ++i) shim_virtual_card.tracks[track][i] = options[offset++];
                record_track(track);
            }
            shim_virtual_card.present = 1;
            shim_virtual_card.valid_tracks |= selected;
            shim_mc_card_changed(); write_polls = write_late = 0;
        }
        /* Repeated enquiries must not execute the write again. */
        option_size = 0;
        if (shim_mc_card_pending()) {
            if (++write_polls <= 4) status = 0x33;
            else if (!write_late) { write_late = 1; shim_report_impl("MC: commit late\n"); }
        }
        break;
    }
    case 0x80:
        if (position && position != 4) {
            position = 4; remove_after = 2;
            shim_report_impl("CARD: eject\n");
        }
        break;
    case 0xb0:
        if (!option_size || options[0] != 0x32) {
            if (position != 1) {
                for (unsigned t = 0; t < 3; ++t) for (unsigned i = 0; i < 69; ++i) shim_virtual_card.tracks[t][i] = 0;
                shim_virtual_card.present = shim_virtual_card.valid_tracks = 0;
                position = 1; remove_after = 0;
                shim_report_impl("CARD: dispense\n");
            }
        }
        break;
    case 0xf0: payload = sizeof(version) - 1; break;
    default: break; /* Print/font/clear/status/cancel finish on the first enquiry. */
    }
    if (mask) {
        for (unsigned t = 0; t < 3; ++t) if (mask & (1u << t)) payload += 69;
        shim_report_impl("CARD: read %u crc=%08x\n", payload, shim_card_crc32(shim_virtual_card.tracks[0], 69));
    }
    unsigned sum = payload + 6;
    send(2); send(sum); send(command); sum ^= command;
    send(0x30 + position); sum ^= 0x30 + position;
    send(0x30); sum ^= 0x30; send(status); sum ^= status;
    if (mask) {
        for (unsigned t = 0; t < 3; ++t) if (mask & (1u << t))
            for (unsigned i = 0; i < 69; ++i) { unsigned byte = shim_virtual_card.tracks[t][i]; send(byte); sum ^= byte; }
    } else for (unsigned i = 0; i < payload; ++i) { send(version[i]); sum ^= version[i]; }
    send(3); send(sum ^ 3);
    if (status != 0x33) reader_active = 0;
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
            command = packet[2]; option_size = size - 6;
            reader_active = 1;
            for (unsigned i = 0; i < option_size; ++i) options[i] = packet[i + 6];
            send(6);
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
