/* Terminal CPU-rendered fault screen. No GX, heap, FPU or asynchronous game
 * callbacks. SDK VI math/ABI: pinned vi.c:694-865 and GXStruct.h:11-25.
 * Retrace is polled with interrupts and scheduling stopped. The SDK's own
 * retrace handler installs its shadow registers; it cannot resume the game.
 */
#include "sdk.h"
#include "panel.h"
#include "log.h"

#define WIDTH 640
#define HEIGHT 480
#define XFB 0x81600000u
#define COLUMNS 100
uint32_t shim_panel_registers[38]; /* GPR0..31, CR/LR/CTR/XER, PC/MSR */
static char saved_lines[SHIM_LOG_LINES][SHIM_LOG_WIDTH];
static uint32_t vi_context[178] __attribute__((aligned(32)));
static unsigned entered;
static unsigned row;
static uint32_t dar, dsisr;
static volatile uint8_t *const pixels = (volatile uint8_t *)(XFB | 0x40000000u);

/* Original 5x7 column glyphs, with lowercase rendered as uppercase. */
static const uint8_t digits[10][5] = {
 {62,81,73,69,62},{0,66,127,64,0},{98,81,73,73,70},{34,65,73,73,54},
 {24,20,18,127,16},{39,69,69,69,57},{60,74,73,73,48},{1,113,9,5,3},
 {54,73,73,73,54},{6,73,73,41,30}};
static const uint8_t letters[26][5] = {
 {126,17,17,17,126},{127,73,73,73,54},{62,65,65,65,34},{127,65,65,34,28},
 {127,73,73,73,65},{127,9,9,9,1},{62,65,73,73,122},{127,8,8,8,127},
 {0,65,127,65,0},{32,64,65,63,1},{127,8,20,34,65},{127,64,64,64,64},
 {127,2,12,2,127},{127,4,8,16,127},{62,65,65,65,62},{127,9,9,9,6},
 {62,65,81,33,94},{127,9,25,41,70},{38,73,73,73,50},{1,1,127,1,1},
 {63,64,64,64,63},{31,32,64,32,31},{63,64,56,64,63},{99,20,8,20,99},
 {3,4,120,4,3},{97,81,73,69,67}};
static uint8_t glyph(char c, unsigned x) {
    if (c >= 'a' && c <= 'z') c -= 'a' - 'A';
    if (c >= '0' && c <= '9') return digits[c - '0'][x];
    if (c >= 'A' && c <= 'Z') return letters[c - 'A'][x];
    switch (c) {
    case ' ': return 0;
    case ':': return x == 2 ? 0x36 : 0;
    case '=': return x > 0 && x < 4 ? 0x14 : 0;
    case '-': return x > 0 && x < 4 ? 8 : 0;
    case '_': return 64;
    case '.': return x == 2 ? 64 : 0;
    case ',': return x == 2 ? 96 : 0;
    case '/': return (uint8_t)(64u >> x);
    case '(': return x == 1 ? 28 : x == 2 ? 34 : 0;
    case ')': return x == 2 ? 34 : x == 3 ? 28 : 0;
    case '[': return x == 1 ? 127 : x == 2 ? 65 : 0;
    case ']': return x == 2 ? 65 : x == 3 ? 127 : 0;
    case '>': return x == 1 ? 65 : x == 2 ? 34 : x == 3 ? 28 : 0;
    case '<': return x == 1 ? 28 : x == 2 ? 34 : x == 3 ? 65 : 0;
    case '!': return x == 2 ? 95 : 0;
    default: return x == 0 || x == 4 ? 127 : 65;
    }
}
static void text(const char *line) {
    unsigned column = 0;
    do {
        if (row >= 57) return;
        while (*line && column < COLUMNS) {
            for (unsigned x = 0; x < 5; ++x) {
                uint8_t bits = glyph(*line, x);
                for (unsigned y = 0; y < 7; ++y)
                    if (bits & (1u << y)) {
                        unsigned pixel = (12 + row * 8 + y) * WIDTH + 20 + column * 6 + x;
                        volatile uint32_t *pair = (volatile uint32_t *)pixels + pixel / 2;
                        unsigned shift = (pixel & 1) ? 8 : 24;
                        /* The uncached MEM1 bus requires a full word store. */
                        *pair = (*pair & ~(255u << shift)) | (235u << shift);
                    }
            }
            ++column; ++line;
        }
        ++row;
        column = 0;
    } while (*line);
}
static char *hex(char *p, uint32_t value) {
    for (unsigned i = 0; i < 8; ++i) *p++ = "0123456789ABCDEF"[(value >> (28 - i * 4)) & 15];
    return p;
}
static void pair(const char *a, uint32_t av, const char *b, uint32_t bv) {
    char line[80], *p = line;
    while (*a) *p++ = *a++;
    p = hex(p, av); *p++ = ' '; *p++ = ' ';
    while (*b) *p++ = *b++;
    p = hex(p, bv); *p = 0; text(line);
}
static uint32_t ticks(void) { uint32_t v; __asm__ volatile("mftb %0" : "=r"(v)); return v; }
static __attribute__((noreturn)) void panel(const char *reason, uint32_t value, unsigned cpu) {
    if (entered) for (;;) __asm__ volatile("nop");
    entered = 1;
    __asm__ volatile("mfspr %0,19; mfspr %1,18" : "=r"(dar), "=r"(dsisr));
    unsigned count = shim_log_copy(saved_lines);
    ((void (*)(void))0x8025b5f8)(); /* OSDisableScheduler; stays disabled. */
    /* No later DMA may overwrite the terminal framebuffer. Stop DI and GX
     * command processing. PI abort sequence: GXMisc.c:89-99. */
    *(volatile uint32_t *)0xcc00601c = 0;
    *(volatile uint16_t *)0xcc000002 = 0; /* CP control: stop FIFO reads */
    *(volatile uint32_t *)0xcc003018 = 1;
    uint32_t start = ticks();
    while ((uint32_t)(ticks() - start) < 1000) {}
    *(volatile uint32_t *)0xcc003018 = 0;
    start = ticks();
    while ((uint32_t)(ticks() - start) < 1000) {}
    /* The framebuffer deliberately replaces dead game heap only after a
     * terminal failure. Flush old dirty aliases before uncached CPU writes. */
    for (uint32_t address = XFB; address < XFB + WIDTH * HEIGHT * 2; address += 32)
        __asm__ volatile("dcbf 0,%0" :: "r"(address) : "memory");
    __asm__ volatile("sync" ::: "memory");
    volatile uint32_t *frame = (volatile uint32_t *)pixels;
    for (unsigned i = 0; i < WIDTH * HEIGHT / 2; ++i) frame[i] = 0x10801080;
    text("GP2-GC M5 FAULT - PHOTOGRAPH THIS SCREEN");
    text(reason);
    pair(cpu ? "CONTEXT=" : "VALUE=", value, "DAR=", dar);
    pair("PC=", shim_panel_registers[36], "MSR=", shim_panel_registers[37]);
    pair("DSISR=", dsisr, "LR=", shim_panel_registers[33]);
    pair("CR=", shim_panel_registers[32], "CTR=", shim_panel_registers[34]);
    pair("XER=", shim_panel_registers[35], "SP=", shim_panel_registers[1]);
    for (unsigned i = 0; i < 32; i += 4) {
        char line[80], *p = line;
        for (unsigned j = i; j < i + 4; ++j) {
            *p++ = 'R'; *p++ = '0' + j / 10; *p++ = '0' + j % 10; *p++ = '=';
            p = hex(p, shim_panel_registers[j]); *p++ = ' '; *p++ = ' ';
        }
        *p = 0; text(line);
    }
    text("LAST 20 LOG LINES (WRAPPED AT 100 COLUMNS)");
    for (unsigned i = 0; i < count; ++i) text(saved_lines[i]);
    __asm__ volatile("sync" ::: "memory");
    /* Only fields through xFBmode are read by VIConfigure (vi.c:694-812). */
    static const struct {
        uint32_t tv; uint16_t width, efb, xfb, x, y, viwidth, viheight, pad;
        uint32_t mode;
    } mode = {0, 640, 480, 480, 40, 0, 640, 480, 0, 1};
    ((void (*)(void))0x8025e490)(); /* VIInit */
    ((void *(*)(void *))0x8025e168)(0);
    ((void *(*)(void *))0x8025e1ac)(0);
    /* Disable optional position interrupts; the game cannot call back. */
    *(volatile uint16_t *)0xcc002038 = 0;
    *(volatile uint16_t *)0xcc00203c = 0;
    ((void (*)(const void *))0x8025ee08)(&mode);
    ((void (*)(void *))0x8025f760)((void *)XFB);
    ((void (*)(int))0x8025f7cc)(0);
    ((void (*)(void))0x8025f630)();
    /* Service the SDK's shadow-register install synchronously, with EE=0.
     * Scheduler is disabled and both game retrace callbacks are detached.
     * This avoids the hooked VIWait and all game/DI/alarm interrupts. */
    start = ticks();
    unsigned retraces = 0;
    while (retraces < 4 && (uint32_t)(ticks() - start) < 40500000u) {
        if ((*(volatile uint16_t *)0xcc002030 | *(volatile uint16_t *)0xcc002034) & 0x8000) {
            ((void (*)(int, void *))0x8025def4)(24, vi_context);
            ++retraces;
        }
    }
    volatile uint16_t *vi = (volatile uint16_t *)0xcc002000;
    shim_report_impl("PANELVI: timing=%04x cfg=%04x top=%04x%04x bottom=%04x%04x pic=%04x\n",
        vi[0], vi[1], vi[14], vi[15], vi[18], vi[19], vi[36]);
    shim_report_impl("PANELMEM: first=%08x cached=%08x text=%08x next=%08x\n", frame[0],
        *(volatile uint32_t *)XFB, frame[(12 * WIDTH + 20) / 2], frame[(12 * WIDTH + 22) / 2]);
    shim_report_impl("PANEL: ready cpu=%u pc=%08x dar=%08x logs=%u retraces=%u\n",
                     cpu, shim_panel_registers[36], dar, count, retraces);
    __asm__ volatile(".global shim_panel_stopped\nshim_panel_stopped:");
    for (;;) __asm__ volatile("nop");
}
void shim_panel_exception_impl(const uint32_t *context) {
    for (unsigned i = 0; i < 36; ++i) shim_panel_registers[i] = context[i];
    shim_panel_registers[36] = context[408 / 4];
    shim_panel_registers[37] = context[412 / 4];
    panel("UNHANDLED CPU EXCEPTION", (uintptr_t)context, 1);
}
void shim_panel_board_impl(const char *reason, uint32_t value) { panel(reason, value, 0); }

static void test_logs(void) {
    for (unsigned i = 0; i < 25; ++i) shim_report_impl("FAULT TEST LOG %02u\n", i);
}
extern void shim_panel_test_dsi(void);
void shim_panel_test_cpu(void) { test_logs(); shim_panel_test_dsi(); }
/* Exercise the actual unsupported SI opcode path, rather than drawing directly. */
extern int shim_si_transfer(int, void *, uint32_t, void *, uint32_t, void *, int64_t);
void shim_panel_test_board(void) {
    uint8_t command = 0x7f, answer[4];
    test_logs();
    shim_si_transfer(0, &command, 1, answer, 4, 0, 0);
}
