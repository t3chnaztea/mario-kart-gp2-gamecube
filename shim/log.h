#ifndef GP2_GC_LOG_H
#define GP2_GC_LOG_H
#define SHIM_LOG_LINES 20
#define SHIM_LOG_WIDTH 128
/* Caller stops interrupts before copying a fault snapshot. */
unsigned shim_log_copy(char output[SHIM_LOG_LINES][SHIM_LOG_WIDTH]);
#endif
