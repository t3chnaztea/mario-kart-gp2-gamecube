/* Read-only MC3 driver. SDK EXI ABI: pinned USA OpenGP symbols14940-14959.
 * Wire protocol: pinned dolsdk2004 CARDBios.c:163-181,440-477.
 * No DMA, interrupts, callbacks, heap, erase or program command. */
#ifdef GP2_MEMCARD
#include "sdk.h"
#include "mc_exi.h"
#include "mc_fs.h"
#include "card_mem.h"
#define GET_ID ((int (*)(int, unsigned, uint32_t *))0x80280624)
#define LOCK ((int (*)(int, unsigned, void *))0x80280414)
#define UNLOCK ((int (*)(int))0x80280508)
#define SELECT ((int (*)(int, unsigned, unsigned))0x8027fc54)
#define DESELECT ((int (*)(int))0x8027fd80)
#define IMM_EX ((int (*)(int, void *, int, unsigned))0x8027f47c)
/* USA VIWaitForRetrace loads retraceCount at -0x517c(r13),806d1804;
 * read-only address already verified by tools/run_reference.py:221. */
static uint32_t boot_started;
static uint32_t ticks(void);
static unsigned attract_logged __attribute__((section(".persist")));
void shim_mc_attract(void) {
    if (!attract_logged) {
        attract_logged = 1;
        shim_report_impl("MC: attract retrace=%u elapsed_ticks=%u\n", *(volatile uint32_t *)0x806d1804, (uint32_t)(ticks() - boot_started));
    }
}
static McDevice device;
static McFs filesystem;
static uint8_t sector[MC_SECTOR] __attribute__((aligned(32)));
static uint32_t ticks(void) { uint32_t n; __asm__ volatile("mftb %0" : "=r"(n)); return n; }
static int free_bus(unsigned channel) {
    volatile uint32_t *a = (volatile uint32_t *)0xcc006800;
    volatile uint32_t *b = a + channel * 5;
    return !(a[0] & 0x380) && !(a[3] & 1) && !(b[0] & 0x380) && !(b[3] & 1);
}
static int begin(McDevice *d, int *enabled) {
    *enabled = SDK_DISABLE_INTERRUPTS();
    if (!free_bus(d->channel) || !LOCK(d->channel, 0, 0)) { SDK_RESTORE_INTERRUPTS(*enabled); return 0; }
    if (!SELECT(d->channel, 0, 4)) { UNLOCK(d->channel); SDK_RESTORE_INTERRUPTS(*enabled); return -1; }
    return 1;
}
static int end(McDevice *d, int enabled, int ok) {
    ok &= DESELECT(d->channel); UNLOCK(d->channel); SDK_RESTORE_INTERRUPTS(enabled); return ok;
}
static int status(McDevice *d) {
    int enabled, result = begin(d, &enabled);
    if (result <= 0) return result;
    uint8_t command[2] = {0x83, 0};
    int ok = IMM_EX(d->channel, command, 2, 1) && IMM_EX(d->channel, &d->status, 1, 0);
    return end(d, enabled, ok) ? 1 : -1;
}
int mc_exi_probe(McDevice *d, unsigned channel) {
    d->channel = channel;
    volatile uint32_t *csr = (volatile uint32_t *)(0xcc006800u + channel * 20u);
    if (!(*csr & 0x1000)) return 0;
    /* SDK EXIBios.c:263-305 debounces insertion for three100ms units.
     * First backup connect precedes that deadline. Bound the cold probe. */
    uint32_t probe_start = ticks();
    int identified = 0;
    do {
        if (free_bus(channel)) identified = GET_ID(channel, 0, &d->id);
    } while (!identified && (uint32_t)(ticks() - probe_start) < 16200000);
    if (!identified) return 0;
    unsigned size = d->id & 0xfc;
    if (((d->id & 0xffff0000u) && d->id != 0x80000004u) || (d->id & 3) ||
        !size || (size & (size - 1)) || size > 128 || ((d->id >> 11) & 7)) {
        shim_report_impl("MC: unsupported slot=%s id=%08x\n", channel ? "B" : "A", d->id); return 0;
    }
    d->blocks = size * 16; d->latency = 4u << ((d->id >> 8) & 7);
    uint32_t start = ticks(); int result;
    do { result = status(d); } while (!result && (uint32_t)(ticks() - start) < 4050000);
    if (result <= 0) return 0;
    shim_report_impl("MC: slot=%s id=%08x sector=8192 status=%02x\n", channel ? "B" : "A", d->id, d->status);
    if (!(d->status & 0x40)) { shim_report_impl("MC: locked\n"); return 0; }
    return (d->status & 1) && !(d->status & 0x18);
}
static int read512(McDevice *d, uint32_t address, uint8_t *out) {
    int enabled, result = begin(d, &enabled);
    if (result <= 0) return result;
    uint8_t command[5] = {0x52, (address >> 17) & 0x7f, address >> 9, (address >> 7) & 3, address & 0x7f};
    uint32_t zero = 0;
    int ok = IMM_EX(d->channel, command, 5, 1);
    for (unsigned n = 0; ok && n < d->latency; n += 4) ok = IMM_EX(d->channel, &zero, 4, 1);
    if (ok) ok = IMM_EX(d->channel, out, 512, 0);
    return end(d, enabled, ok) ? 1 : -1;
}
int mc_exi_read_sector(void *context, unsigned block, uint8_t *out) {
    McDevice *d = context;
    if (block >= d->blocks) return 0;
    for (unsigned offset = 0; offset < MC_SECTOR; offset += 512) {
        uint32_t start = ticks(); int result;
        do { result = read512(d, block * MC_SECTOR + offset, out + offset); }
        while (!result && (uint32_t)(ticks() - start) < 4050000);
        if (result <= 0) return 0;
    }
    return 1;
}
void shim_mc_boot(uint8_t *backup) {
    uint32_t start = ticks();
    boot_started = start;
    shim_report_impl("MC: disc=%08x/%04x\n", *(volatile uint32_t *)0x80000000, *(volatile uint16_t *)0x80000004);
    shim_report_impl("MC: boot retrace=%u\n", *(volatile uint32_t *)0x806d1804);
    for (unsigned channel = 0; channel < 2; ++channel) {
        if (!mc_exi_probe(&device, channel)) continue;
        McIO io = {mc_exi_read_sector, &device, device.blocks};
        int result = mcfs_mount(&filesystem, &io, sector, (const uint8_t *)0x80000000);
        if (result == MC_FS_FILE) result = mcfs_load(&filesystem, &io, sector, backup);
        if (result == MC_FS_FILE) {
            for (unsigned i = 0; i < 207; ++i) ((uint8_t *)shim_virtual_card.tracks)[i] = filesystem.meta.tracks[i];
            shim_virtual_card.present = !!(filesystem.meta.flags & MC_PRESENT);
            shim_virtual_card.valid_tracks = (filesystem.meta.flags >> MC_TRACKS_SHIFT) & 7;
            shim_report_impl("MC: file blocks=11 seq=%u\n", filesystem.meta.sequence);
            if (filesystem.meta_fallback) shim_report_impl("MC: meta fallback\n");
            if (filesystem.backup_fallback) shim_report_impl("MC: backup fallback\n");
            shim_report_impl("MC: boot ticks=%u\n", (uint32_t)(ticks() - start)); return;
        }
        shim_report_impl("MC: read-only mount result=%d slot=%s\n", result, channel ? "B" : "A");
        /* Failed CRC reads must never leave a partial operator record in RAM. */
        for (unsigned i = 0; i < MC_BACKUP_BYTES; ++i) backup[i] = 0xff;
        if (result == MC_FS_EMPTY) break; /* Prefer usable A for later creation. */
    }
    shim_report_impl("MC: none\n");
    shim_report_impl("MC: boot ticks=%u\n", (uint32_t)(ticks() - start));
}
#endif
