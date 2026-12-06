#include "panel.h"
/* PowerPC-side media-board transport. No heap, threads or host services.
 * DI ABI: refs/mkgp2-decomp/src/triforce/dvdlow.c:229-327.
 * Status/protocol: pinned Dolphin DVD/AMMediaboard.cpp ExecuteCommand;
 * refs/Nintendont/kernel/DI.c Triforce command cases.
 */
#include "mediaboard.h"

static volatile uint32_t *const di = (volatile uint32_t *)0xcc006000;
static Alarm completion_alarm;
static DiCallback pending_callback;
static uint8_t media[0x220];
static uint8_t response1[0x20], response2[0x20];
static uint8_t network_config[0x80], network_control[0x20], extra[0x20];
/* G0 observed 64 command slots, stride 0x1000, with at most 0x200 bytes
 * transferred per slot. Preserve these bytes without storing unused gaps.
 */
static uint8_t network_commands[64][0x200], network_data[0x1000];
static unsigned config_pending;
static unsigned reads_logged;
static Alarm irq_alarm, test_alarm;
static BoardIrqCallback irq_callback;
static uint16_t irq_status, irq_mask;
static unsigned irq_scheduled, test_pending;

static void dispatch_irq(Alarm *alarm, void *context) {
    (void)alarm;
    irq_scheduled = 0;
    if (irq_callback && (irq_status & ~irq_mask)) irq_callback(2, context);
}
static void schedule_irq(void) {
    if (!irq_scheduled && irq_callback && (irq_status & ~irq_mask)) {
        irq_scheduled = 1;
        SDK_CREATE_ALARM(&irq_alarm);
        SDK_SET_ALARM(&irq_alarm, 41, dispatch_irq); /* deferred, about 1 us */
    }
}
static void raise_irq(uint16_t flags) {
    int enabled = SDK_DISABLE_INTERRUPTS();
    irq_status |= flags;
    schedule_irq();
    SDK_RESTORE_INTERRUPTS(enabled);
}
uint16_t shim_mb_irq_status(void) { return irq_status; }
uint16_t shim_mb_irq_mask(void) { return irq_mask; }
void shim_mb_irq_ack(uint16_t flags) {
    int enabled = SDK_DISABLE_INTERRUPTS();
    irq_status &= ~flags;
    SDK_RESTORE_INTERRUPTS(enabled);
}
void shim_mb_irq_set_mask(uint16_t mask) {
    int enabled = SDK_DISABLE_INTERRUPTS();
    irq_mask = mask;
    schedule_irq();
    SDK_RESTORE_INTERRUPTS(enabled);
}
void shim_mb_irq_set_callback(BoardIrqCallback callback) {
    int enabled = SDK_DISABLE_INTERRUPTS();
    irq_callback = callback;
    schedule_irq();
    SDK_RESTORE_INTERRUPTS(enabled);
}
void shim_mb_irq_control(uint16_t value) {
    /* refs/Nintendont/kernel/EXI.c:597-609 */
    if (value == 0x201) shim_mb_irq_ack(0xffff);
    else if (value == 0) raise_irq(2);
}

static void copy(uint8_t *dst, const uint8_t *src, uint32_t size) {
    while (size--) *dst++ = *src++;
}
static void fill(uint8_t *dst, unsigned value, uint32_t size) {
    while (size--) *dst++ = value;
}
static void put32(uint8_t *p, uint32_t value) {
    p[0] = value; p[1] = value >> 8; p[2] = value >> 16; p[3] = value >> 24;
}
static uint32_t get32(const uint8_t *p) {
    return p[0] | (uint32_t)p[1] << 8 | (uint32_t)p[2] << 16 | (uint32_t)p[3] << 24;
}
static void fail(const char *op, uint32_t offset, uint32_t size) {
    shim_report_impl("UNHANDLED: %s offset=%08x length=%08x\n", op, offset, size);
    shim_panel_board(op, offset);
}

/* The SDK queues one active DVD request. A separate alarm preserves deferred
 * completion and interrupt context without writing synthetic hardware status.
 * Clear pending before callback, since callback may enqueue the next request.
 */
static void completed(Alarm *alarm, void *context) {
    DiCallback callback = pending_callback;
    (void)alarm; (void)context;
    pending_callback = 0;
    di[6] = 0; /* high-level DVD state machine subtracts remaining DMA length */
    if (callback) callback(1);
}
static int complete(DiCallback callback) {
    if (pending_callback) fail("overlapping DI", 0, 0);
    pending_callback = callback;
    SDK_CREATE_ALARM(&completion_alarm);
    SDK_SET_ALARM(&completion_alarm, 4050, completed); /* 100 us at 40.5 MHz */
    return 1;
}

/* Called only on real-disc reads. The arcade key stream is bypassed. */
void shim_di_command_impl(uint32_t command, uint32_t offset, uint32_t length) {
    if (command != 0xa8) fail("physical DI opcode", command, length);
    di[2] = command << 24;
    di[3] = offset;
    di[4] = length;
}

uint8_t *shim_mb_span(uint32_t offset, uint32_t length) {
    uint32_t start;
    if ((offset >= 0x89040200 && offset < 0x89080200) ||
        (offset >= 0x1f800200 && offset < 0x1f840200)) {
        uint32_t relative = offset - (offset >= 0x89040200 ? 0x89040200 : 0x1f800200);
        uint32_t skip = relative & 0xfff;
        if (skip >= 0x200 || length > 0x200 - skip) fail("network slot bounds", offset, length);
        return network_commands[relative >> 12] + skip;
    }
    static const uint32_t data_aliases[] = {0x89100000, 0x89180000, 0x1fa00000, 0x1fd00000, 0x1fb00000};
    for (unsigned i = 0; i < sizeof(data_aliases) / sizeof(data_aliases[0]); ++i) {
        uint32_t skip = offset - data_aliases[i];
        if (skip < sizeof(network_data)) {
            if (length > sizeof(network_data) - skip) fail("network data bounds", offset, length);
            return network_data + skip;
        }
    }
    if (offset >= 0x84000000 && offset < 0x84000060) start = 0x84000000;
    else if (offset >= 0x89000000 && offset < 0x89000220) start = 0x89000000;
    else if (offset >= 0x1f900000 && offset < 0x1f900040) start = 0x1f900000;
    else return 0;
    if (length > sizeof(media) - (offset - start)) fail("buffer bounds", offset, length);
    return media + offset - start;
}

static void test_result(Alarm *alarm, void *context) {
    unsigned second = test_pending == 4;
    uint8_t *response = second ? response2 : response1;
    (void)alarm; (void)context;
    test_pending = 0;
    fill(response, 0, 0x20);
    /* Tagged Dolphin TestHwPhase2Callback: subcommand 0x0302, GOOD, 100%. */
    put32(response, 0x03020000);
    put32(response + 4, 2);
    put32(response + 8, 100);
    raise_irq(second ? 0x10 : 4);
}

static void reply_consumed(unsigned second) {
    /* The software DVD queue adds deferred completions. Arm phase 2 after
     * copying phase 1 to the game's DMA buffer, so an unread reply survives.
     */
    if (test_pending == second + 1) {
        test_pending += 2;
        SDK_CREATE_ALARM(&test_alarm);
        SDK_SET_ALARM(&test_alarm, 4050, test_result);
    }
}

static void execute(unsigned second) {
    static uint16_t seen[32];
    static unsigned seen_count;
    uint8_t request[0x20];
    uint8_t *src = media + (second ? 0x200 : 0x20);
    uint32_t command = src[2] | (uint32_t)src[3] << 8;
    copy(request, src, sizeof(request));
    fill(src, 0, 0x20);
    if (second) src[4] = 1;
    fill(media, 0, 0x20);
    copy(media, request, 4);
    media[3] |= 0x80;
    unsigned known = 0;
    for (unsigned i = 0; i < seen_count; ++i) if (seen[i] == command) known = 1;
    if (!known && seen_count < 32) {
        seen[seen_count++] = command;
        shim_report_impl("MB: execute%u command=%04x\n", second + 1, command);
    }
    switch (command) {
    case 0: put32(media + 4, 1); break;
    case 1: put32(media + 4, second ? 1 : 0x20000000); break;
    case 0x100: put32(media + 4, 5); put32(media + 8, 100); break;
    case 0x101:
        if (second) { put32(media + 4, 0x1305); media[6] = 1; }
        else { media[4] = 3; media[5] = 9; media[6] = 1; put32(media + 8, 1); put32(media + 16, 0xff); }
        break;
    case 0x102:
        media[4] = 1; media[6] = second ? 2 : 1;
        if (second) media[7] = 1; else media[5] = 1;
        break;
    case 0x103:
        if (!second) copy(media + 4, (const uint8_t *)"A89E-27A50364511", 16);
        break;
    case 0x104: media[4] = 1; if (second) config_pending = 1; break;
    case 0x204: case 0x601: case 0x700:
        /* NetworkReInit, InitLink, AllNetInit: pinned AMMediaboard.cpp. */
        break;
    case 0x301: {
        uint32_t pointer = get32(request + 8);
        if (test_pending) fail("overlapping hardware test", command, second);
        if (pointer) {
            if (pointer < 0x80000000 || pointer > 0x817ffff8) fail("test pointer", pointer, 8);
            uint8_t *dst = (uint8_t *)pointer;
            put32(dst, 0x54455354); put32(dst + 4, 0x204f4b00);
            SDK_DC_FLUSH(dst, 8);
        }
        put32(media + 4, get32(request + 4));
        test_pending = second + 1;
        break;
    }
    default:
        if (second && command >= 0x401 && command <= 0x415)
            shim_offline_network(command, request + 8, media);
        else if (!(command & 0x8000)) fail("board execute", command, second);
        break; /* high-bit cleanup acknowledgements */
    }
    copy(second ? response2 : response1, media, 0x20);
    raise_irq(second ? 0x10 : 4);
}

void shim_di_read_impl(void *buffer, uint32_t length, uint32_t offset, DiCallback callback) {
    uint8_t *dst = buffer, *src;
    if (reads_logged < 16) {
        shim_report_impl("DI: read offset=%08x length=%08x\n", offset, length);
        ++reads_logged;
    }
    if (offset < 0x1e000000 && !(offset == 0 && length == 0x80)) {
        /* Native read path retains the SDK's timeout, DMA and interrupt handler. */
        shim_read_original(buffer, length, offset, callback);
        return;
    }
    fill(dst, 0, length);
    if ((offset & 0x8fff0000) == 0x80000000) {
        if (length < 8) fail("short status", offset, length);
        switch (offset) {
        case 0x80000000: dst[1] = 1; break;
        case 0x80000020: break;
        case 0x80000040:
            fill(dst, 0xff, length); put32(dst, 0x20000000);
            copy(dst + 4, (const uint8_t *)"GCAM", 4); break;
        case 0x80000100: put32(dst, 0x001f1f1f); break;
        case 0x80000120: put32(dst, 0x01fa); break;
        case 0x80000140: put32(dst, 1); break;
        case 0x80000160: dst[2] = 0x1e; break;
        case 0x80000180: break;
        case 0x800001a0: put32(dst, 0xffffffff); break;
        default: fail("status read", offset, length);
        }
    } else if (offset == 0 && length == sizeof(network_config)) copy(dst, network_config, length);
    else if (offset == 0xffff0000 && length == sizeof(network_control)) copy(dst, network_control, length);
    else if (offset == 0x1ffeffe0 && length == sizeof(extra)) copy(dst, extra, length);
    else if (offset == 0x88000000 && length == 0x20) execute(1);
    else if (offset == 0x84000000 && length == 0x20) {
        copy(dst, response1, length); reply_consumed(0);
    } else if (offset == 0x89000000 && length == 0x20) {
        copy(dst, response2, length); reply_consumed(1);
    }
    else if ((src = shim_mb_span(offset, length))) {
        if (config_pending && length == 0x80) {
            copy(dst, network_config, length); if (!dst[0]) dst[0] = 2; config_pending = 0;
        } else copy(dst, src, length);
    } else fail("board read", offset, length);
    SDK_DC_FLUSH(buffer, length);
    complete(callback);
}

int shim_di_write_impl(void *buffer, uint32_t length, uint32_t offset, DiCallback callback) {
    uint8_t *src = buffer, *dst;
    if (offset == 0x84000040 && length == 0x20) { if (src[0] == 1) execute(0); }
    else if (offset == 0 && length == sizeof(network_config)) copy(network_config, src, length);
    else if (offset == 0xffff0000 && length == sizeof(network_control)) copy(network_control, src, length);
    else if (offset == 0x1ffeffe0 && length == sizeof(extra)) copy(extra, src, length);
    else if ((dst = shim_mb_span(offset, length))) copy(dst, src, length);
    else fail("board write", offset, length);
    return complete(callback);
}
int shim_di_inquiry_impl(DiCallback callback) {
    shim_report_impl("MB: inquiry Version2\n");
    di[8] = 0x29484100;
    return complete(callback);
}
int shim_di_execute_impl(uint32_t argument, DiCallback callback) {
    if (argument) fail("DI execute argument", argument, 0);
    execute(0);
    return complete(callback);
}
