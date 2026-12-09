/* Real queue + filesystem, simulated card bus. malloc/file I/O are host only. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdarg.h>
#include "../shim/mc_store.h"
static uint8_t *raw;
static unsigned blocks, frame, calls, total, erases, programs, cutoff, failed, max_calls;
static unsigned inject, present = 1;
static unsigned retrace_factor = 1;
static uint64_t clock_base = 1000000000000ull;
void shim_report_impl(const char *fmt, ...) { (void)fmt; }
static void command(void) {
    ++calls; ++total;
    if (calls > max_calls) max_calls = calls;
    if (calls > 1) { fprintf(stderr, "more than one command per tick\n"); exit(3); }
}
static int probe(void *p, unsigned slot, unsigned *size) {
    (void)p; command();
    if (!present || slot != 0) return -2;
    *size = blocks; return 1;
}
static int status(void *p, uint8_t *value) { (void)p; command(); *value = 0xc1; return 1; }
static int read512(void *p, uint32_t address, uint8_t *out) {
    (void)p; command();
    if (address > blocks * MC_SECTOR - 512) return -1;
    memcpy(out, raw + address, 512); return 1;
}
static int erase(void *p, unsigned block) {
    (void)p; command();
    if (block == 0 || block >= blocks) { fprintf(stderr, "bad erase %u\n", block); exit(4); }
    ++erases; memset(raw + block * MC_SECTOR, 255, MC_SECTOR); return 1;
}
static int program(void *p, uint32_t address, const uint8_t *data) {
    (void)p; command();
    if (address < MC_SECTOR || address > blocks * MC_SECTOR - 128 || (address & 127)) exit(4);
    if (inject && ++programs == inject) {
        for (unsigned i = 0; i < 63; ++i) raw[address + i] &= data[i];
        failed = 1; return -1;
    }
    if (!inject) ++programs;
    for (unsigned i = 0; i < 128; ++i) {
        if ((raw[address + i] & data[i]) != data[i]) { fprintf(stderr, "program without erase\n"); exit(5); }
        raw[address + i] &= data[i];
    }
    return 1;
}
static int clear(void *p) { (void)p; command(); return 1; }
static uint64_t now(void *p) { (void)p; return clock_base + (uint64_t)frame * 675000 * retrace_factor; }
static uint32_t retrace(void *p) { (void)p; return frame * retrace_factor; }
static int enter(void *p) { (void)p; return 1; }
static void leave(void *p, int n) { (void)p; (void)n; }
static int boot_read(void *p, unsigned b, uint8_t *out) {
    (void)p;
    if (b >= blocks) return 0;
    memcpy(out, raw + b * MC_SECTOR, MC_SECTOR); return 1;
}
int main(int argc, char **argv) {
    if (argc < 4) return 2;
    FILE *file = fopen(argv[1], "rb");
    if (!file || fseek(file, 0, SEEK_END)) return 2;
    long length = ftell(file); rewind(file);
    raw = malloc((size_t)length);
    if (!raw || fread(raw, 1, (size_t)length, file) != (size_t)length) return 2;
    fclose(file); blocks = (unsigned)length / MC_SECTOR;
    unsigned mode = (unsigned)strtoul(argv[3], 0, 0);
    if (mode == 55 || mode == 107) retrace_factor = 2; /*30Hz game,60Hz display. */
    if (argc > 4) cutoff = (unsigned)strtoul(argv[4], 0, 0);
    if (argc > 5) inject = (unsigned)strtoul(argv[5], 0, 0);
    static McStore store;
    static uint8_t work[MC_SECTOR], backup[MC_BACKUP_BYTES], snapshot[MC_BACKUP_BYTES];
    static ShimVirtualCard card;
    static const uint8_t id[6] = {'G','G','P','E','0','2'};
    static const McStoreOps ops = {probe,status,read512,erase,program,clear,now,retrace,enter,leave};
    McIO io = {boot_read, 0, blocks};
    int loaded = mcfs_mount(&store.fs, &io, work, id);
    if (loaded == MC_FS_FILE) loaded = mcfs_load(&store.fs, &io, work, backup);
    if (loaded == MC_FS_FILE) {
        memcpy(card.tracks, store.fs.meta.tracks, 207);
        card.present = !!(store.fs.meta.flags & 1); card.valid_tracks = (store.fs.meta.flags >> 8) & 7;
    }
    uint32_t loaded_crc = mc_crc(backup, MC_BACKUP_BYTES);
    unsigned loaded_fallback = store.fs.backup_fallback;
    mc_store_bind(&store, &ops, 0, work, &card, id, loaded >= 0, loaded == 1, 0);
    if (mode >= 100) {
        mc_store_bind_backup(&store, backup, snapshot);
        if (mode != 110) {
            for (unsigned i = 0; i < MC_BACKUP_BYTES; ++i) backup[i] = (uint8_t)(i * 17 + 5);
            if (mode == 116) backup[13] ^= 2;
            if (mode == 101) {
                /* Notify an identical write to the actual loaded backup. */
                if (loaded == MC_FS_FILE) mcfs_load(&store.fs, &io, work, backup);
            }
            mc_store_backup_changed(&store, 0, MC_BACKUP_BYTES);
        }
        if (mode == 105) store.reader_idle = 0;
    }
    if (mode == 77) { raw[0] ^= 1; mc_set_checksum(raw, 0, 0x1fc, 0x1fc); }
    if (mode == 78 && loaded == 1) {
        uint8_t *h = raw + store.fs.chain[0] * MC_SECTOR;
        h[72] ^= 1; mc_put32(h + MC_SECTOR - 4, mc_crc(h, MC_SECTOR - 4));
    }
    if (mode && mode < 100) {
        if (!card.present) {
            memset(card.tracks, 0, 207); memcpy(card.tracks[0], "MKA", 3);
            card.tracks[0][4] = 0x56; card.tracks[0][5] = 0x40;
        }
        card.tracks[0][12] = mode;
        card.tracks[0][3] = 0;
        unsigned sum = 0; for (unsigned i = 0; i < 69; ++i) sum += card.tracks[0][i];
        card.tracks[0][3] = sum;
        card.present = card.valid_tracks = 1;
        mc_store_changed(&store);
    }
    unsigned start = frame, second = 0, card_delay = 0;
    for (frame = 1; frame < 10000; ++frame) {
        calls = 0;
        if (mode == 104 && frame % 60 == 0) mc_store_backup_changed(&store, 0, 1);
        if (mode == 105 && frame == 300) store.reader_idle = 1;
        if ((mode == 102 || mode == 103 || mode == 106 || mode == 115) && store.backup_flushes == 1 && !second) {
            second = 1; backup[13] ^= 1; mc_store_backup_changed(&store, 13, 1);
            if (mode == 103) { store.backup_force = 2; store.reader_idle = 0; }
            if (mode == 106) clock_base += 24300000000ull;
        }
        if (((mode == 107 && programs == 1) || (mode == 115 && programs == 259)) && !store.generation) {
            card.tracks[0][12] ^= 1; card.tracks[0][3] = 0;
            unsigned sum = 0; for (unsigned i = 0; i < 69; ++i) sum += card.tracks[0][i];
            card.tracks[0][3] = sum; mc_store_changed(&store);
        }
        unsigned allowed = !(mode == 99 && frame >= 104 && frame < 204) &&
                           !(mode == 111 && frame >= 300 && frame < 400);
        mc_store_retrace_tick(&store, frame, allowed, 1);
        mc_store_retrace_tick(&store, frame, allowed, 1);
        if (!allowed && calls) exit(6);
        if (mode == 107 && store.durable && !card_delay) card_delay = frame * retrace_factor - store.requested_retrace;
        if ((cutoff && total >= cutoff) || failed) break;
        if (store.bound_file && !store.need_create && store.generation == store.durable && !store.phase &&
            !mc_store_backup_pending(&store) && !((mode == 102 || mode == 103 || mode == 106) && !second)) break;
        if (!store.available && !store.phase && frame > 2) break;
    }
    file = fopen(argv[2], "wb");
    if (!file || fwrite(raw, 1, (size_t)length, file) != (size_t)length) return 2;
    fclose(file); free(raw);
    printf("{\"frames\":%u,\"retraces\":%u,\"commands\":%u,\"max_commands_per_frame\":%u,\"erases\":%u,\"programs\":%u,\"generation\":%u,\"durable\":%u,\"sequence\":%u,\"available\":%u,\"failed\":%u,\"backup_flushes\":%u,\"backup_generation\":%u,\"backup_durable\":%u,\"loaded_backup_crc\":%u,\"loaded_backup_fallback\":%u,\"card_delay\":%u}\n",
           frame-start,(frame-start)*retrace_factor,total,max_calls,erases,programs,store.generation,store.durable,store.fs.meta.sequence,store.available,failed,store.backup_flushes,store.backup_generation,store.backup_durable,loaded_crc,loaded_fallback,card_delay);
    return 0;
}
