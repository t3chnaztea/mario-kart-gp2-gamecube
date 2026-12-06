#include "panel.h"
/* Software AM-baseboard SI transport; responses retain one transaction delay.
 * Protocol: pinned Dolphin SI_DeviceAMBaseboard.cpp and Nintendont GCAM.c.
 */
#include "baseboard.h"
static Alarm si_alarm;
static SiCallback pending;
static unsigned busy;
static uint8_t previous[128], current[128], tx[128];
static unsigned wheel_state, wheel_count;
static uint8_t wheel_rx[10], wheel_ack[3];
static unsigned wheel_ready, logged;
extern uint8_t shim_jvs_sense(void);
void shim_board_fail(const char *what, uint32_t value) {
    shim_report_impl("UNHANDLED: BB %s value=%08x\n", what, value);
    shim_panel_board(what, value);
}
void shim_wheel_reset(void) { wheel_state = wheel_count = wheel_ready = 0; }
static void wheel_write(const uint8_t *data, unsigned length) {
    while (length--) {
        wheel_rx[wheel_count++] = *data++;
        if (wheel_count < sizeof(wheel_rx)) continue;
        wheel_count = 0;
        if (wheel_rx[0] == 0xff && wheel_rx[1] == 0xff && wheel_rx[2] == 0xff && wheel_rx[3] == 1) {
            const char *ack = wheel_state == 0 ? "E00" : (wheel_state == 1 ? "C06" : "C01");
            for (unsigned i = 0; i < 3; ++i) wheel_ack[i] = ack[i];
            wheel_ready = 1; wheel_state = wheel_state == 1 ? 2 : 1;
        }
    }
}
static void append(unsigned *used, unsigned value) {
    if (*used >= 127) shim_board_fail("SI response overflow", *used);
    current[(*used)++] = value;
}
static void build_response(unsigned input_length) {
    unsigned limit = tx[1] + 2, p = 2, used = 2;
    if (limit > input_length) shim_board_fail("SI command length", limit);
    for (unsigned i = 0; i < sizeof(current); ++i) current[i] = 0;
    while (p < limit) {
        unsigned command = tx[p++];
        if (p >= limit) shim_board_fail("SI missing length", command);
        unsigned length = tx[p++];
        /* UART config 0x21 declares two bytes but sends three. */
        if (command == 0x21) length = 3;
        if (command == 0x1f) length = 4; /* region request declares zero, carries a word */
        if (p + length > limit) shim_board_fail("SI parameter length", command);
        switch (command) {
        case 0: break;
        case 0x10:
            append(&used, command); append(&used, 2);
            append(&used, 0xff); append(&used, shim_jvs_sense());
            break;
        case 0x11: {
            const char *serial = "AADE-01B98394904";
            append(&used, command); append(&used, 16);
            for (unsigned i = 0; i < 16; ++i) append(&used, serial[i]);
            break;
        }
        case 0x12: case 0x14:
            append(&used, command); append(&used, 0); break;
        case 0x15: case 0x16:
            append(&used, command); append(&used, 2);
            append(&used, command == 0x15 ? 0 : 7); append(&used, command == 0x15 ? 0x26 : 6);
            break;
        case 0x1f: {
            static const uint8_t region[] = {0,0,0x30,0,2,0xfd,0,0,0xff,0xff,0xff,0xff,0xff,0xff,0xff,0xff,0xff,0xff,0xff,0xff};
            append(&used, command); append(&used, sizeof(region));
            for (unsigned i = 0; i < sizeof(region); ++i) append(&used, region[i]);
            break;
        }
        case 0x21: case 0x22: case 0x60: break;
        case 0x23: case 0x24:
            append(&used, command); append(&used, 0); break;
        case 0x31: wheel_write(tx + p, length); break;
        case 0x32: shim_card_write(tx + p, length); break;
        case 0x40: case 0x41: {
            uint8_t response[120];
            unsigned count = shim_jvs_reply(tx + p, length, response, sizeof(response));
            if (count) {
                append(&used, command); append(&used, count);
                for (unsigned i = 0; i < count; ++i) append(&used, response[i]);
            }
            break;
        }
        default: shim_board_fail("SI board command", command);
        }
        p += length;
    }
    if (wheel_ready) {
        append(&used, 0x31); append(&used, 3);
        for (unsigned i = 0; i < 3; ++i) append(&used, wheel_ack[i]);
        wheel_ready = 0;
    }
    if (used + 2 < 127) {
        uint8_t reply[31];
        unsigned n = shim_card_read(reply, 127 - used - 2);
        if (n) {
            append(&used, 0x32); append(&used, n);
            for (unsigned i = 0; i < n; ++i) append(&used, reply[i]);
        }
    }
    current[0] = 1; current[1] = used - 2;
    unsigned sum = 0;
    for (unsigned i = 0; i < 127; ++i) sum += current[i];
    current[127] = ~sum;
}
static void si_complete(Alarm *alarm, void *context) {
    SiCallback callback = pending;
    (void)alarm;
    pending = 0; busy = 0;
    if (callback) callback(0, 0, context);
}
int shim_si_transfer(int channel, void *output, uint32_t output_length, void *input, uint32_t input_length, SiCallback callback, int64_t delay) {
    if (channel != 0) return shim_si_original(channel, output, output_length, input, input_length, callback, delay);
    if (busy) return 0;
    if (!output_length || output_length > sizeof(tx) || input_length > 128) shim_board_fail("SI transfer length", output_length);
    busy = 1;
    const uint8_t *src = output;
    uint8_t *dst = input;
    for (unsigned i = 0; i < output_length; ++i) tx[i] = src[i];
    for (unsigned i = 0; i < input_length; ++i) dst[i] = 0;
    if (logged < 12) { ++logged; shim_report_impl("BB: SI command=%02x out=%u in=%u\n", tx[0], output_length, input_length); }
    if (tx[0] == 0) {
        static const uint8_t id[] = {0x10,0x11,0x08,0};
        for (unsigned i = 0; i < input_length && i < sizeof(id); ++i) dst[i] = id[i];
    } else if (tx[0] == 0x70) {
        shim_pad_update();
        build_response(output_length);
        for (unsigned i = 0; i < input_length; ++i) dst[i] = previous[i];
        for (unsigned i = 0; i < sizeof(previous); ++i) previous[i] = current[i];
    } else if (tx[0] != 0x40 && tx[0] != 0x41 && tx[0] != 0x42) shim_board_fail("SI opcode", tx[0]);
    SDK_DC_FLUSH(input, input_length);
    pending = callback;
    SDK_CREATE_ALARM(&si_alarm);
    SDK_SET_ALARM(&si_alarm, delay > 0 ? delay : 4050, si_complete);
    return 1;
}
int shim_si_busy(int channel) { return channel == 0 ? (int)busy : shim_si_busy_original(channel); }
