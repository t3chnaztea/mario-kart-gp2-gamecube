#ifndef GP2_GC_BASEBOARD_H
#define GP2_GC_BASEBOARD_H
#include "sdk.h"
#include "pad_input.h"
typedef void (*SiCallback)(int, uint32_t, void *);
typedef struct {
    uint16_t buttons;
    uint8_t x, y, left, right;
    unsigned connected;
    ShimPadOrigin origin;
} Pad;
extern Pad shim_pad;
void shim_pad_update(void);
unsigned shim_pad_test(void);
unsigned shim_jvs_reply(const uint8_t *, unsigned, uint8_t *, unsigned);
void shim_board_fail(const char *, uint32_t);
void shim_card_write(const uint8_t *, unsigned);
unsigned shim_card_read(uint8_t *, unsigned);
int shim_si_original(int, void *, uint32_t, void *, uint32_t, SiCallback, int64_t);
int shim_si_busy_original(int);
#endif
