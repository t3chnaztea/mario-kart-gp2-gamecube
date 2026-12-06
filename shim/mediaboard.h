#ifndef GP2_GC_MEDIABOARD_H
#define GP2_GC_MEDIABOARD_H
#include "sdk.h"
typedef void (*BoardIrqCallback)(int, void *);
void shim_di_read_impl(void *, uint32_t, uint32_t, DiCallback);
int shim_di_write_impl(void *, uint32_t, uint32_t, DiCallback);
int shim_di_inquiry_impl(DiCallback);
/* Media-board IRQ state. The EXI transport will bind these in M3. */
uint16_t shim_mb_irq_status(void);
uint16_t shim_mb_irq_mask(void);
void shim_mb_irq_ack(uint16_t);
void shim_mb_irq_set_mask(uint16_t);
void shim_mb_irq_set_callback(BoardIrqCallback);
void shim_mb_irq_control(uint16_t);
uint8_t *shim_mb_span(uint32_t, uint32_t);
void shim_offline_network(unsigned, const uint8_t *, uint8_t *);
#endif
