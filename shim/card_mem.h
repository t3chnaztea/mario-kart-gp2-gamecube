#ifndef GP2_CARD_MEM_H
#define GP2_CARD_MEM_H
#include <stdint.h>
typedef struct {
    uint8_t tracks[3][69];
    uint8_t present, valid_tracks;
} ShimVirtualCard;
extern ShimVirtualCard shim_virtual_card;
uint32_t shim_card_crc32(const void *, unsigned);
unsigned shim_card_idle(void);
#endif
