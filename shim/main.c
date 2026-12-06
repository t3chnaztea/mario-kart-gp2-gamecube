/* Freestanding logger. Fixed storage, no heap or libogc.
 * IPL UART protocol: refs/mkgp2-decomp/src/dolphin/exi/EXIUart.c:157-183.
 * Immediate transfer encoding: the same repo, EXIBios.c:92-128.
 * Ring remains available on hardware even when no debug UART is attached.
 */
#include <stdarg.h>
#include <stdint.h>
#include "log.h"

static char lines[SHIM_LOG_LINES][SHIM_LOG_WIDTH];
static char formatted[SHIM_LOG_WIDTH];
static unsigned next_line;
static unsigned announced;
static volatile unsigned reporting;
static volatile uint32_t *const exi = (volatile uint32_t *)0xcc006800;

static void remember(const char *text) {
    unsigned used = 0;
    char *line = lines[next_line % SHIM_LOG_LINES];
    for (unsigned i = 0; text[i]; ++i) {
        if (text[i] == '\r' || text[i] == '\n') {
            line[used] = 0;
            ++next_line;
            used = 0;
            line = lines[next_line % SHIM_LOG_LINES];
            if (text[i] == '\r' && text[i + 1] == '\n') ++i;
        } else if (used < SHIM_LOG_WIDTH - 1) line[used++] = text[i];
    }
    /* emit() also terminates a report that has no final newline. */
    if (used) { line[used] = 0; ++next_line; }
}

unsigned shim_log_copy(char output[SHIM_LOG_LINES][SHIM_LOG_WIDTH]) {
    unsigned count = next_line < SHIM_LOG_LINES ? next_line : SHIM_LOG_LINES;
    for (unsigned i = 0; i < count; ++i) {
        const char *source = lines[(next_line - count + i) % SHIM_LOG_LINES];
        unsigned j = 0;
        do { output[i][j] = source[j]; } while (source[j] && ++j < SHIM_LOG_WIDTH - 1);
        output[i][SHIM_LOG_WIDTH - 1] = 0;
    }
    return count;
}

static int transfer(uint32_t word, unsigned bytes) {
    unsigned limit = 10000;
    exi[4] = word;
    exi[3] = ((bytes - 1) << 4) | 5;
    while ((exi[3] & 1) && --limit) {}
    return limit != 0;
}

static void emit(const char *text) {
    uint32_t saved = exi[0];
    /* Do not disturb an existing EXI transaction. Logging is best effort. */
    if ((saved & 0x380) || (exi[3] & 1)) return;
    exi[0] = (saved & 0x405) | 0x130;
    if (transfer(0xa0010000, 4)) {
        unsigned i = 0;
        while (text[i] && i < 127) {
            unsigned char ch = (unsigned char)text[i++];
            if (ch == '\n') ch = '\r';
            if (!transfer((uint32_t)ch << 24, 1)) break;
        }
        if (i && text[i - 1] != '\n' && text[i - 1] != '\r')
            transfer((uint32_t)'\r' << 24, 1);
    }
    exi[0] = saved & 0x2475; /* preserve masks/clock/ROMDIS, no W1C flags */
}

static void put(char *out, unsigned *used, char ch) {
    if (*used < 126) out[(*used)++] = ch;
}

static void number(char *out, unsigned *used, unsigned value, unsigned base, unsigned width) {
    char digits[32];
    unsigned n = 0;
    do { digits[n++] = "0123456789abcdef"[value % base]; value /= base; } while (value);
    while (width > n) { put(out, used, '0'); --width; }
    while (n) put(out, used, digits[--n]);
}

void shim_report_impl(const char *fmt, ...) {
    va_list args;
    char *out;
    unsigned used = 0;
    if (reporting) return;
    reporting = 1;
    if (!announced) { announced = 1; emit("gp2-gc M5 shim v0.5\n"); }
    out = formatted;
    va_start(args, fmt);
    while (*fmt && used < 126) {
        unsigned width = 0;
        if (*fmt != '%') { put(out, &used, *fmt++); continue; }
        ++fmt;
        while (*fmt >= '0' && *fmt <= '9') { width = width * 10 + *fmt++ - '0'; }
        if (width > 16) width = 16;
        if (*fmt == 's') {
            const char *s = va_arg(args, const char *);
            if (!s) s = "(null)";
            while (*s && used < 126) put(out, &used, *s++);
        } else if (*fmt == 'x' || *fmt == 'u' || *fmt == 'd') {
            unsigned value = va_arg(args, unsigned);
            if (*fmt == 'd' && (int)value < 0) { put(out, &used, '-'); value = 0u - value; }
            number(out, &used, value, *fmt == 'x' ? 16 : 10, width);
        } else if (*fmt == '%') put(out, &used, '%');
        else { put(out, &used, '%'); if (*fmt) put(out, &used, *fmt); }
        if (*fmt) ++fmt;
    }
    va_end(args);
    out[used] = 0;
    remember(out);
    emit(out);
    reporting = 0;
}

