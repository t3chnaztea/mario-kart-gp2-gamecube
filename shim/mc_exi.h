#ifndef GP2_MC_EXI_H
#define GP2_MC_EXI_H
#include <stdint.h>
typedef struct { uint32_t id; unsigned blocks, latency, channel; uint8_t status; } McDevice;
int mc_exi_probe(McDevice *, unsigned);
int mc_exi_read_sector(void *, unsigned, uint8_t *);
void shim_mc_boot(uint8_t *);
void shim_mc_attract(void);
void shim_mc_tick(uint32_t, unsigned, unsigned);
void shim_mc_card_changed(void);
unsigned shim_mc_card_pending(void);
void shim_mc_before_reboot(void);
void shim_mc_backup_changed(unsigned, unsigned);
void shim_mc_backup_stats(void);
uint8_t *shim_reboot_snapshot(void);
#endif
