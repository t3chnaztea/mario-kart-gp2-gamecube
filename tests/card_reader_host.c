#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <stdarg.h>
void shim_card_write(const uint8_t *, unsigned);
unsigned shim_card_read(uint8_t *, unsigned);
static unsigned backend_pending, backend_writes;
void shim_mc_card_changed(void) { ++backend_writes; }
unsigned shim_mc_card_pending(void) { return backend_pending; }
void shim_report_impl(const char *s, ...) { (void)s; }
void shim_board_fail(const char *s, uint32_t n) { fprintf(stderr, "%s %u\n", s, n); exit(99); }
int main(void) {
    char line[1024];
    while (fgets(line, sizeof(line), stdin)) {
        uint8_t bytes[260]; unsigned n = 0, v;
        if (line[0] == 'P') { backend_pending = (unsigned)strtoul(line + 1, 0, 0); }
        else if (line[0] == 'C') { printf("%u\n", backend_writes); }
        else if (line[0] == 'W') {
            for (char *p = line + 2; p[0] && p[1] && sscanf(p, "%2x", &v) == 1; p += 2) bytes[n++] = v;
            shim_card_write(bytes, n);
        } else {
            n = shim_card_read(bytes, 260);
            for (unsigned i = 0; i < n; ++i) printf("%02x", bytes[i]);
            puts("");
        }
    }
}
