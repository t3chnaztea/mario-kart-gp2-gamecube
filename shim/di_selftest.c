/* Isolated DI integration test, entered only by patches/di-selftest.toml.
 * Addresses and FNV checksums below describe the supported input; no payload.
 * This diagnostic does not stand in for the full-game M2 acceptance gate.
 */
#include "mediaboard.h"
#include "baseboard.h"
static uint8_t buffer[512] __attribute__((aligned(32)));
static uint8_t request[512] __attribute__((aligned(32)));
static volatile unsigned done, cause;
static volatile unsigned irq_count, irq_flags;
static uint8_t test_message[8];
static unsigned restart_phase __attribute__((section(".persist")));
static volatile unsigned transient_marker;
extern int shim_exi_connect(int, unsigned);
extern int shim_exi_read_block(int, unsigned, uint16_t, void *, uint32_t, int);
extern int shim_exi_write_block(int, unsigned, uint16_t, void *, uint32_t, int);
extern void shim_reboot(unsigned, const uint8_t *);
static void callback(uint32_t value) { cause = value; done = 1; }
static void irq_callback(int channel, void *context) {
    (void)context;
    irq_flags = channel == 2 ? shim_mb_irq_status() : 0xffff;
    shim_mb_irq_ack(irq_flags);
    ++irq_count;
}
static uint32_t ticks(void) { uint32_t value; __asm__ volatile("mftb %0" : "=r"(value)); return value; }
static void stop(const char *text) {
    shim_report_impl("FAIL: DI selftest %s\n", text);
    for (;;) __asm__ volatile("nop");
}
static void wait(void) {
    uint32_t start = ticks();
    while (!done) if ((uint32_t)(ticks() - start) > 202500000) stop("callback timeout");
    if (cause != 1) stop("callback cause");
}
static void read(uint32_t offset) {
    done = 0;
    shim_di_read_impl(buffer, 32, offset, callback);
    if (done) stop("read callback ran before request returned");
    wait();
}
static void write(uint32_t offset) {
    done = 0;
    shim_di_write_impl(request, 32, offset, callback);
    if (done) stop("write callback ran before request returned");
    wait();
}
static void wait_irq(unsigned count, unsigned flags) {
    uint32_t start = ticks();
    while (irq_count < count) if ((uint32_t)(ticks() - start) > 202500000) stop("board IRQ timeout");
    if (irq_count != count || irq_flags != flags || shim_mb_irq_status()) stop("board IRQ state");
}
static uint32_t get32(const uint8_t *p) {
    return p[0] | (uint32_t)p[1] << 8 | (uint32_t)p[2] << 16 | (uint32_t)p[3] << 24;
}
static void put32(uint8_t *p, uint32_t value) {
    p[0] = value; p[1] = value >> 8; p[2] = value >> 16; p[3] = value >> 24;
}
static void test_hardware(unsigned second) {
    unsigned count = irq_count, flag = second ? 0x10 : 4;
    for (unsigned i = 0; i < 32; ++i) request[i] = 0;
    request[0] = 9 + second; request[2] = 1; request[3] = 3;
    put32(request + 4, 7 + second);
    put32(request + 8, (uint32_t)test_message);
    write(second ? 0x89000200 : 0x84000020);
    if (second) read(0x88000000);
    else {
        for (unsigned i = 0; i < 32; ++i) request[i] = 0;
        request[0] = 1; write(0x84000040);
    }
    wait_irq(count + 1, flag);
    read(second ? 0x89000000 : 0x84000000);
    if (buffer[2] != 1 || buffer[3] != 0x83 || get32(buffer + 4) != 7 + second)
        stop("hardware test phase1");
    if (get32(test_message) != 0x54455354 || get32(test_message + 4) != 0x204f4b00)
        stop("hardware test message");
    wait_irq(count + 2, flag);
    read(second ? 0x89000000 : 0x84000000);
    if (get32(buffer) != 0x03020000 || get32(buffer + 4) != 2 || get32(buffer + 8) != 100)
        stop("hardware test phase2");
    shim_report_impl("PASS: DI execute%u hardware test has two replies and IRQs\n", second + 1);
}
static uint32_t network_command(unsigned command, const uint32_t *args, unsigned count) {
    static unsigned sequence = 20;
    unsigned irqs = irq_count;
    for (unsigned i = 0; i < 32; ++i) request[i] = 0;
    request[0] = ++sequence; request[2] = command; request[3] = command >> 8;
    for (unsigned i = 0; i < count; ++i) put32(request + 8 + i * 4, args[i]);
    write(0x89000200); read(0x88000000);
    wait_irq(irqs + 1, 0x10); read(0x89000000);
    return get32(buffer + 4);
}
static void test_network(void) {
    uint32_t args[6] = {2, 1, 0, 0, 0, 0};
    uint32_t socket = network_command(0x40b, args, 2);
    if (socket != 1) stop("offline socket allocation");
    args[0] = socket; args[1] = 2000; args[2] = 2000; args[3] = 2000;
    if (network_command(0x410, args, 4)) stop("offline timeouts");
    args[1] = 0x89040200; args[2] = 16;
    if (network_command(0x404, args, 3) != 0xffffffff) stop("offline connect");
    if (network_command(0x411, args, 1) != 61) stop("offline refused error");
    if (network_command(0x401, args, 3) != 0xffffffff) stop("offline accept");
    if (network_command(0x411, args, 1) != 70) stop("offline would-block error");
    for (unsigned i = 0; i < 512; ++i) request[i] = 0;
    static const char address[] = "192.168.29.104";
    for (unsigned i = 0; i < sizeof(address); ++i) request[i] = address[i];
    write(0x89040200);
    args[0] = 0x89040200;
    if (network_command(0x406, args, 1) != 0x681da8c0) stop("IPv4 byte order");
    for (unsigned i = 0; i < 512; ++i) request[i] = 0;
    request[0x80] = request[0xa0] = request[0xc0] = 2; /* fd 1 */
    done = 0; shim_di_write_impl(request, 512, 0x89040200, callback); wait();
    args[0] = 2; args[1] = 0x89040280; args[2] = 0x890402a0; args[3] = 0x890402c0; args[4] = 0;
    if (network_command(0x40c, args, 5)) stop("offline select result");
    done = 0; shim_di_read_impl(buffer, 512, 0x89040200, callback); wait();
    for (unsigned i = 0x80; i < 0xe0; ++i) if (buffer[i]) stop("offline select fdsets");
    args[0] = socket;
    if (network_command(0x403, args, 1)) stop("offline close");
    if (network_command(0x404, args, 3) != 0xffffffff) stop("closed socket connect");
    if (network_command(0x411, args, 1) != 9) stop("closed socket error");
    shim_report_impl("PASS: DI offline sockets, errors, select and IPv4 byte order\n");
}
static void test_network_slots(void) {
    for (unsigned slot = 0; slot < 64; ++slot) {
        done = 0; shim_di_read_impl(buffer, 512, 0x89040200 + slot * 0x1000, callback); wait();
        for (unsigned i = 0; i < 512; ++i) if (buffer[i]) stop("network BSS initialization");
    }
    for (unsigned slot = 0; slot < 64; ++slot) {
        for (unsigned i = 0; i < 512; ++i) request[i] = slot * 17 + i;
        done = 0; shim_di_write_impl(request, 512, 0x89040200 + slot * 0x1000, callback); wait();
    }
    for (unsigned slot = 0; slot < 64; ++slot) {
        done = 0; shim_di_read_impl(buffer, 512, 0x89040200 + slot * 0x1000, callback); wait();
        for (unsigned i = 0; i < 512; ++i)
            if (buffer[i] != (uint8_t)(slot * 17 + i)) stop("network slot separation");
    }
    for (unsigned i = 0; i < 32; ++i) request[i] = 0x80 + i;
    write(0x89100000); read(0x89180000);
    for (unsigned i = 0; i < 32; ++i) if (buffer[i] != request[i]) stop("network data alias");
    shim_report_impl("PASS: DI 64 separate network slots and shared data aliases\n");
}
static void test_empty_card(void) {
    uint8_t frame[] = {2,6,0x10,0,0,0,3,0x15}, reply[48];
    shim_card_write(frame, 4);
    if (shim_card_read(reply, sizeof(reply))) stop("partial card frame acknowledged");
    shim_card_write(frame + 4, 4);
    if (shim_card_read(reply, sizeof(reply)) != 1 || reply[0] != 6) stop("card init ACK");
    uint8_t enq = 5;
    shim_card_write(&enq, 1);
    if (shim_card_read(reply, sizeof(reply)) != 8 || reply[0] != 2 || reply[1] != 6 ||
        reply[2] != 0x10 || reply[3] != 0x30 || reply[4] != 0x30 || reply[5] != 0x30 || reply[6] != 3)
        stop("empty card status");
    unsigned checksum = 0;
    for (unsigned i = 1; i < 8; ++i) checksum ^= reply[i];
    if (checksum) stop("card status checksum");
    frame[7] ^= 1; shim_card_write(frame, sizeof(frame));
    if (shim_card_read(reply, sizeof(reply)) != 1 || reply[0] != 0x15) stop("card bad checksum NACK");
    frame[2] = 0xf0; frame[7] = 6 ^ 0xf0 ^ 3;
    shim_card_write(frame, sizeof(frame));
    if (shim_card_read(reply, sizeof(reply)) != 1 || reply[0] != 6) stop("card version ACK");
    shim_card_write(&enq, 1);
    unsigned count = shim_card_read(reply, sizeof(reply));
    if (count != 31) stop("card UART chunk limit");
    count += shim_card_read(reply + count, sizeof(reply) - count);
    if (count != 40 || reply[1] != 38 || reply[2] != 0xf0) stop("card version payload");
    checksum = 0;
    for (unsigned i = 1; i < count; ++i) checksum ^= reply[i];
    if (checksum) stop("card version checksum");
    shim_report_impl("PASS: empty card reader fragmented frames, checksum, status and UART limits\n");
}
static void test_backup(unsigned retained) {
    if (!shim_exi_connect(0, 2)) stop("EXI backup connect");
    if (!shim_exi_read_block(0, 2, 0xffc0, buffer, 32, 1)) stop("EXI backup read");
    for (unsigned i = 0; i < 32; ++i)
        if (buffer[i] != (retained ? (uint8_t)(0x71 + i) : 0xff)) stop("EXI backup contents");
    if (retained) return;
    for (unsigned i = 0; i < 32; ++i) request[i] = 0x71 + i;
    if (!shim_exi_write_block(0, 2, 0xffc0, request, 32, 1)) stop("EXI backup write");
    if (shim_exi_read_block(0, 2, 0xfff0, buffer, 32, 1) ||
        shim_exi_write_block(0, 2, 0xfff0, request, 32, 1) ||
        shim_exi_read_block(1, 2, 0xffc0, buffer, 32, 1)) stop("EXI backup bounds/channel guard");
    shim_report_impl("PASS: EXI erased backup, writes and bounds/channel guards\n");
}
void shim_di_selftest_impl(void *unused) {
    static const struct { uint32_t offset, checksum; } files[] = {
        {0x016fafc0, 0x73e3fcb7}, /* absorp_belt.dat */
        {0x1693496c, 0x2780030e}, /* sounddata.samp */
        {0x1dfffff4, 0xae619e63}, /* final 12 input bytes + 20 zero bytes */
    };
    (void)unused;
    if (restart_phase) {
        if (transient_marker) stop("warm transient BSS not cleared");
        test_backup(1);
        shim_report_impl("PASS: warm restart clears transient BSS and retains EXI backup\n");
        shim_report_impl("PASS: isolated retail DI integration test at 24 MiB\n");
        for (;;) __asm__ volatile("nop");
    }
    shim_report_impl("DI selftest: begin (isolated from JVS initialization)\n");
    /* This diagnostic replaces HSD before it initializes VI. The reboot
     * path uses VISetBlack, whose timing pointer is installed by VIInit. */
    ((void (*)(void))0x8025e490)(); /* VIInit */
    ((void (*)(void))0x80295440)(); /* DVDInit */
    ((void (*)(int))0x802851c8)(0); /* DI_InitMediaBoardCommands */
    shim_mb_irq_set_callback(irq_callback);
    test_empty_card();
    test_backup(0);
    for (unsigned n = 0; n < sizeof(files) / sizeof(files[0]); ++n) {
        uint32_t hash = 2166136261u;
        read(files[n].offset);
        for (unsigned i = 0; i < 32; ++i) hash = (hash ^ buffer[i]) * 16777619u;
        if (hash != files[n].checksum) stop("file checksum");
        shim_report_impl("PASS: DI file sample offset=%08x checksum=%08x\n", files[n].offset, hash);
    }
    done = 0;
    shim_di_inquiry_impl(callback);
    if (done) stop("inquiry callback ran before request returned");
    wait();
    if (*(volatile uint32_t *)0xcc006020 != 0x29484100) stop("Version2 inquiry");
    shim_report_impl("PASS: DI Version2 inquiry with deferred callback\n");
    for (unsigned i = 0; i < 32; ++i) request[i] = 0;
    request[0] = 7; request[2] = 1;
    write(0x84000020);
    request[0] = 1; request[2] = 0;
    write(0x84000040);
    wait_irq(1, 4);
    read(0x84000000);
    if (buffer[0] != 7 || buffer[3] != 0x80 || buffer[7] != 0x20) stop("execute1 reply");
    shim_report_impl("PASS: DI execute1 DIMM size reply\n");
    request[0] = 8; request[2] = 1; request[3] = 1;
    write(0x89000200);
    read(0x88000000);
    wait_irq(2, 0x10);
    read(0x89000000);
    if (buffer[0] != 8 || buffer[3] != 0x81 || buffer[4] != 5 || buffer[5] != 0x13 || buffer[6] != 1)
        stop("execute2 reply");
    shim_report_impl("PASS: DI execute2 network firmware reply\n");
    shim_mb_irq_set_mask(0xffff);
    for (unsigned i = 0; i < 32; ++i) request[i] = 0;
    request[2] = 1; write(0x84000020);
    request[0] = 1; request[2] = 0; write(0x84000040);
    if (irq_count != 2 || shim_mb_irq_status() != 4 || shim_mb_irq_mask() != 0xffff)
        stop("masked IRQ retention");
    shim_mb_irq_set_mask(0);
    wait_irq(3, 4);
    shim_report_impl("PASS: DI board IRQ mask, pending delivery and acknowledgement\n");
    test_hardware(0);
    test_hardware(1);
    test_network_slots();
    test_network();
    transient_marker = 0xcafef00d;
    restart_phase = 1;
    shim_report_impl("DI selftest: all cold checks passed; checking warm restart\n");
    shim_reboot(0, 0);
    for (;;) __asm__ volatile("nop");
}
