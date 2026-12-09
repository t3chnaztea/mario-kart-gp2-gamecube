/* Baseboard EXI API stand-in. Optional memory-card persistence is queued;
 * these game callbacks only copy RAM and mark dirty generations.
 * API/ABI: refs/mkgp2-decomp/src/triforce/amexi.c.
 * Backup size/erased value: refs/Nintendont/kernel/EXI.c:128.
 */
#include "mediaboard.h"
#ifdef GP2_MEMCARD
#include "mc_exi.h"
#endif
static uint8_t backup[0x10000] __attribute__((section(".persist")));
static unsigned initialized __attribute__((section(".persist")));
extern int shim_coin_original(void *, void *, void *);
int shim_coin_init(void *config, void *slots, void *stats) {
    int result = shim_coin_original(config, slots, stats);
    /* Use the SDK's explicit flag, retaining valid operator cost fields.
     * refs/mkgp2-decomp/include/triforce/coin_config.h:14;
     * src/triforce/amcoin.c:5-17, AmCoin_CanStart/StartGame. */
    *(volatile uint8_t *)0x80690aa7 = 1;
    shim_report_impl("BB: free play enabled\n");
    return result;
}
static int valid(int channel, unsigned device) { return channel == 0 && device == 2; }
int shim_exi_connect(int channel, unsigned device) {
    if (!valid(channel, device)) return 0;
    if (!initialized) {
        for (unsigned i = 0; i < sizeof(backup); ++i) backup[i] = 0xff;
        initialized = 1;
        shim_report_impl("BB: EXI backup ready, 65536 erased bytes\n");
#ifdef GP2_MEMCARD
        shim_mc_boot(backup);
#endif
    }
    return 1;
}
int shim_exi_disconnect(int channel) { return channel == 0; }
int shim_exi_write_reg(int channel, unsigned device, uint16_t address, uint8_t value) {
    if (!valid(channel, device)) return 0;
    backup[address] = value;
#ifdef GP2_MEMCARD
    shim_mc_backup_changed(address, 1);
#endif
    return 1;
}
int shim_exi_read_reg(int channel, unsigned device, uint16_t address, uint8_t *value) {
    if (!valid(channel, device) || !value) return 0;
    *value = backup[address]; return 1;
}
int shim_exi_write_block(int channel, unsigned device, uint16_t address, void *buffer, uint32_t length, int sync) {
    const uint8_t *src = buffer; (void)sync;
    if (!valid(channel, device) || length > sizeof(backup) - address) return 0;
    for (unsigned i = 0; i < length; ++i) backup[address + i] = src[i];
#ifdef GP2_MEMCARD
    shim_mc_backup_changed(address, length);
#endif
    return 1;
}
int shim_exi_read_block(int channel, unsigned device, uint16_t address, void *buffer, uint32_t length, int sync) {
    uint8_t *dst = buffer; (void)sync;
    if (!valid(channel, device) || length > sizeof(backup) - address) return 0;
    for (unsigned i = 0; i < length; ++i) dst[i] = backup[address + i];
    SDK_DC_FLUSH(buffer, length);
    return 1;
}
void shim_exi_wait(int channel) { (void)channel; } /* copies finish before return */
int shim_exi_irq_status(int channel, unsigned device, uint16_t *value) {
    if (!valid(channel, device) || !value) return 0;
    *value = shim_mb_irq_status(); return 1;
}
int shim_exi_irq_ack(int channel, unsigned device, uint16_t value) {
    if (!valid(channel, device)) return 0;
    shim_mb_irq_ack(value); return 1;
}
int shim_exi_irq_mask_write(int channel, unsigned device, uint16_t value) {
    if (!valid(channel, device)) return 0;
    shim_mb_irq_set_mask(value); return 1;
}
int shim_exi_irq_mask_read(int channel, unsigned device, uint16_t *value) {
    if (!valid(channel, device) || !value) return 0;
    *value = shim_mb_irq_mask(); return 1;
}
int shim_exi_control(int channel, unsigned device, uint16_t value) {
    if (!valid(channel, device)) return 0;
    shim_mb_irq_control(value); return 1;
}
void shim_exi_callback(int channel, BoardIrqCallback callback) {
    if (channel == 2) shim_mb_irq_set_callback(callback);
}
