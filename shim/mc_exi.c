/* Memory card EXI driver. SDK EXI ABI: pinned USA OpenGP symbols14940-14959.
 * Wire protocol: pinned dolsdk2004 CARDBios.c:163-181,440-477.
 * Program/erase: CARDBios.c:480-517,554-590. No DMA, callbacks or heap. */
#ifdef GP2_MEMCARD
#include "sdk.h"
#include "mc_exi.h"
#include "mc_fs.h"
#include "card_mem.h"
#include "mc_store.h"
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
static McDevice device __attribute__((section(".persist")));
static McStore store __attribute__((section(".persist")));
#define filesystem store.fs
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
static int native_probe(void *context, unsigned channel, unsigned *blocks) {
    McDevice *d = context;
    volatile uint32_t *csr = (volatile uint32_t *)(0xcc006800u + channel * 20u);
    if (!(*csr & 0x1000)) return -2;
    if (!free_bus(channel)) return 0;
    d->channel = channel;
    if (!GET_ID(channel, 0, &d->id)) return 0;
    unsigned size = d->id & 0xfc;
    if (((d->id & 0xffff0000u) && d->id != 0x80000004u) || (d->id & 3) ||
        !size || (size & (size - 1)) || size > 128 || ((d->id >> 11) & 7)) return -1;
    d->blocks = *blocks = size * 16; d->latency = 4u << ((d->id >> 8) & 7);
    return 1;
}
static int native_status(void *context, uint8_t *out) {
    McDevice *d = context; int rc = status(d); if (rc > 0) *out = d->status; return rc;
}
static int native_read(void *context, uint32_t address, uint8_t *out) {
    McDevice *d = context;
    if ((address & 511) || address >= d->blocks * MC_SECTOR) return -1;
    return read512(d, address, out);
}
static int native_erase(void *context, unsigned block) {
    McDevice *d = context;
    if (!block || block >= d->blocks) return -1;
    int enabled, rc = begin(d, &enabled);
    if (rc <= 0) return rc;
    uint32_t address = block * MC_SECTOR;
    uint8_t command[3] = {0xf1, (address >> 17) & 0x7f, address >> 9};
    return end(d, enabled, IMM_EX(d->channel, command, 3, 1)) ? 1 : -1;
}
static int native_program(void *context, uint32_t address, const uint8_t *data) {
    McDevice *d = context;
    if (address < MC_SECTOR || address >= d->blocks * MC_SECTOR || (address & 127)) return -1;
    int enabled, rc = begin(d, &enabled);
    if (rc <= 0) return rc;
    uint8_t command[5] = {0xf2, (address >> 17) & 0x7f, address >> 9, (address >> 7) & 3, address & 0x7f};
    int ok = IMM_EX(d->channel, command, 5, 1) && IMM_EX(d->channel, (void *)data, 128, 1);
    return end(d, enabled, ok) ? 1 : -1;
}
static int native_clear(void *context) {
    McDevice *d = context;
    int enabled, rc = begin(d, &enabled);
    if (rc <= 0) return rc;
    uint8_t command = 0x89;
    return end(d, enabled, IMM_EX(d->channel, &command, 1, 1)) ? 1 : -1;
}
static uint64_t native_time(void *context) {
    (void)context; return ((uint64_t (*)(void))0x8025c650)();
}
static uint32_t native_retrace(void *context) { (void)context; return *(volatile uint32_t *)0x806d1804; }
static int native_enter(void *context) { (void)context; return SDK_DISABLE_INTERRUPTS(); }
static void native_leave(void *context, int enabled) { (void)context; SDK_RESTORE_INTERRUPTS(enabled); }
static const McStoreOps operations = {native_probe,native_status,native_read,native_erase,
    native_program,native_clear,native_time,native_retrace,native_enter,native_leave};
void shim_mc_tick(uint32_t frame, unsigned allowed, unsigned attract) {
    if (frame < store.frame) {
        store.retry_frame = frame; store.urgent = store.generation != store.durable;
        store.backup_last_retrace = native_retrace(0); store.scheduled = 0;
    }
    store.reader_idle = shim_card_idle();
    mc_store_retrace_tick(&store, frame, allowed, attract);
}
void shim_mc_card_changed(void) { mc_store_changed(&store); }
unsigned shim_mc_card_pending(void) { return mc_store_pending(&store); }
void shim_mc_backup_changed(unsigned address, unsigned length) { mc_store_backup_changed(&store, address, length); }
void shim_mc_backup_stats(void) {
    uint64_t now = native_time(0);
    shim_report_impl("BACKUP: writes=%u flushes=%u dirty=%u time_hi=%08x time_lo=%08x retrace=%u\n",
                     store.backup_writes, store.backup_flushes, store.backup_generation != store.backup_durable,
                     (uint32_t)(now >> 32), (uint32_t)now, native_retrace(0));
}
void shim_mc_before_reboot(void) {
    if (!store.initialized || (!store.phase && !store.available)) return;
    store.reader_idle = 1; store.backup_force = 2; store.retry_frame = store.frame;
    uint64_t start = native_time(0);
    while (store.phase || store.need_create || store.generation != store.durable || mc_store_backup_pending(&store)) {
        mc_store_tick(&store, store.frame, 1, 1);
        if ((!store.phase && !store.available) || native_time(0) - start > 405000000u) break;
    }
    if (store.phase || store.write_active) {
        shim_report_impl("MC: reboot flush timeout\n");
        store.phase = store.write_active = 0; store.available = 0; store.retry_frame = 0;
        store.job_kind = store.offset = 0;
    }
    /* The exception ends at this restart, including a clean no-op drain. */
    store.backup_force = 0;
}
void shim_mc_boot(uint8_t *backup) {
    uint32_t start = ticks();
    boot_started = start;
    shim_report_impl("MC: disc=%08x/%04x\n", *(volatile uint32_t *)0x80000000, *(volatile uint16_t *)0x80000004);
    shim_report_impl("MC: boot retrace=%u\n", *(volatile uint32_t *)0x806d1804);
    unsigned usable = 0;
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
            mc_store_bind(&store, &operations, &device, sector, &shim_virtual_card, (const uint8_t *)0x80000000, 1, 1, channel);
            mc_store_bind_backup(&store, backup, shim_reboot_snapshot());
            shim_report_impl("MC: boot ticks=%u\n", (uint32_t)(ticks() - start)); return;
        }
        shim_report_impl("MC: read-only mount result=%d slot=%s\n", result, channel ? "B" : "A");
        /* Failed CRC reads must never leave a partial operator record in RAM. */
        for (unsigned i = 0; i < MC_BACKUP_BYTES; ++i) backup[i] = 0xff;
        if (result == MC_FS_EMPTY) {
            if (filesystem.free_blocks >= MC_FILE_BLOCKS && filesystem.free_entry < 127) { usable = 1; break; }
            /* A full card without our file cannot save. Try usable B at boot. */
            shim_report_impl("MC: no space slot=%s\n", channel ? "B" : "A");
        }
    }
    mc_store_bind(&store, &operations, &device, sector, &shim_virtual_card, (const uint8_t *)0x80000000, usable, 0, device.channel);
    mc_store_bind_backup(&store, backup, shim_reboot_snapshot());
    shim_report_impl("MC: none\n");
    shim_report_impl("MC: boot ticks=%u\n", (uint32_t)(ticks() - start));
}
#endif
