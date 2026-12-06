#ifndef GP2_GC_PANEL_H
#define GP2_GC_PANEL_H
#include <stdint.h>
/* Terminal only. Assembly captures integer registers and uses a private stack. */
__attribute__((noreturn)) void shim_panel_board(const char *reason, uint32_t value);
__attribute__((noreturn)) void shim_panel_exception(const uint32_t *context);
void shim_panel_test_cpu(void);
void shim_panel_test_board(void);
#endif
