/* Byte-oriented GameCube filesystem. No hardware, heap or native-endian casts.
 * Layout: pinned Dolphin GCMemcard.h:160-385. Checksums: SDK CARDCheck.c:16.
 * GP2S/GP2M format is owned by this project; see docs/memory-card-plan.md. */
#if defined(GP2_MEMCARD) || defined(GP2_MC_HOST)
#include "mc_fs.h"
uint16_t mc_be16(const uint8_t *p) { return (uint16_t)((p[0] << 8) | p[1]); }
uint32_t mc_be32(const uint8_t *p) { return ((uint32_t)mc_be16(p) << 16) | mc_be16(p + 2); }
void mc_put16(uint8_t *p, uint16_t n) { p[0] = n >> 8; p[1] = n; }
void mc_put32(uint8_t *p, uint32_t n) { mc_put16(p, n >> 16); mc_put16(p + 2, n); }
static void copy(void *to, const void *from, unsigned n) {
    uint8_t *d = to; const uint8_t *s = from; while (n--) *d++ = *s++;
}
static int equal(const uint8_t *a, const uint8_t *b, unsigned n) {
    while (n--) { if (*a++ != *b++) return 0; }
    return 1;
}
uint32_t mc_crc_update(uint32_t crc, const void *data, unsigned n) {
    const uint8_t *p = data;
    while (n--) {
        crc ^= *p++;
        for (unsigned i = 0; i < 8; ++i) crc = (crc >> 1) ^ (0xedb88320u & (0u - (crc & 1)));
    }
    return crc;
}
uint32_t mc_crc(const void *p, unsigned n) { return ~mc_crc_update(~0u, p, n); }
int mc_checksum(const uint8_t *p, unsigned start, unsigned end, unsigned at) {
    uint16_t sum = 0, inv = 0;
    for (unsigned i = start; i < end; i += 2) { uint16_t word = mc_be16(p + i); sum += word; inv += (uint16_t)~word; }
    if (sum == 0xffff) sum = 0;
    if (inv == 0xffff) inv = 0;
    return mc_be16(p + at) == sum && mc_be16(p + at + 2) == inv;
}
static int newer16(unsigned a, unsigned b) { return (int16_t)(a - b) > 0; }
static void directory(McFs *fs, const uint8_t *p, const uint8_t *id) {
    static const uint8_t name[8] = {'M','K','G','P','2','G','C',0};
    fs->has_file = 0; fs->free_entry = 127;
    for (unsigned i = 0; i < 127; ++i) {
        const uint8_t *e = p + i * 64;
        fs->starts[i] = fs->lengths[i] = 0;
        if (mc_be32(e) == ~0u) { if (fs->free_entry == 127) fs->free_entry = i; continue; }
        fs->starts[i] = mc_be16(e + 0x36); fs->lengths[i] = mc_be16(e + 0x38);
        /* Only an erased game code is unused. An active zero-length entry
         * must not look like the zeroed descriptors used for erased slots. */
        if (!fs->lengths[i]) fs->lengths[i] = 0xffff;
        if (equal(e, id, 6) && equal(e + 8, name, 8)) {
            ++fs->has_file; fs->entry_index = i; copy(fs->entry, e, 64);
        }
    }
}
static int chains(McFs *fs, const McIO *io, const uint8_t *map) {
    uint8_t seen[256];
    for (unsigned i = 0; i < sizeof(seen); ++i) seen[i] = 0;
    unsigned free = 0, used = 0;
    for (unsigned b = 5; b < io->blocks; ++b) if (!mc_be16(map + 10 + (b - 5) * 2)) ++free;
    if (free != mc_be16(map + 6) || fs->has_file > 1) return 0;
    fs->free_blocks = free;
    for (unsigned e = 0; e < 127; ++e) {
        if (!fs->starts[e] && !fs->lengths[e]) continue;
        unsigned b = fs->starts[e], length = fs->lengths[e];
        if (!length || length > io->blocks - 5) return 0;
        if (fs->has_file && e == fs->entry_index && length != MC_FILE_BLOCKS) return 0;
        for (unsigned j = 0; j < length; ++j) {
            if (b < 5 || b >= io->blocks || (seen[b >> 3] & (1u << (b & 7)))) return 0;
            seen[b >> 3] |= 1u << (b & 7); ++used;
            if (fs->has_file && e == fs->entry_index) fs->chain[j] = b;
            b = mc_be16(map + 10 + (b - 5) * 2);
        }
        if (b != 0xffff) return 0;
    }
    if (used + free != io->blocks - 5) return 0;
    if (!fs->has_file) {
        unsigned n = 0;
        for (unsigned b = 5; b < io->blocks && n < MC_FILE_BLOCKS; ++b)
            if (!mc_be16(map + 10 + (b - 5) * 2)) fs->chain[n++] = b;
    }
    return 1;
}
void mcfs_reset(McFs *fs) {
    for (unsigned i = 0; i < sizeof(*fs); ++i) ((uint8_t *)fs)[i] = 0;
}
int mcfs_scan(McFs *fs, unsigned block, const uint8_t *p, unsigned blocks, const uint8_t id[6]) {
    if (blocks < 16 || blocks > 2048) return MC_FS_BROKEN;
    if (block == 0) {
        if (!mc_checksum(p, 0, 0x1fc, 0x1fc) || mc_be16(p + 0x22) * 16u != blocks ||
            mc_be16(p + 0x20) != 0 || mc_be16(p + 0x24) > 1) return MC_FS_BROKEN;
        copy(fs->card_id, p, 32);
    } else if (block <= 2) {
        if (mc_checksum(p, 0, 0x1ffc, 0x1ffc)) {
            unsigned counter = mc_be16(p + 0x1ffa);
            if (!fs->directory || newer16(counter, fs->dir_counter)) {
                fs->directory = block; fs->dir_counter = counter; directory(fs, p, id);
            }
        }
    } else if (block <= 4) {
        if (mc_checksum(p, 4, MC_SECTOR, 0)) {
            unsigned counter = mc_be16(p + 4);
            if (!fs->bat || newer16(counter, fs->bat_counter)) {
                McIO io = {0, 0, blocks};
                fs->bat = block; fs->bat_counter = counter; fs->chain_valid = chains(fs, &io, p);
            }
        }
    }
    if (block == 4) {
        if (!fs->directory || !fs->bat || !fs->chain_valid) return MC_FS_BROKEN;
        return fs->has_file ? MC_FS_FILE : MC_FS_EMPTY;
    }
    return MC_FS_FILE;
}
int mcfs_mount(McFs *fs, const McIO *io, uint8_t *work, const uint8_t id[6]) {
    mcfs_reset(fs);
    int result = MC_FS_IO;
    for (unsigned b = 0; b < 5; ++b) {
        if (!io->read(io->context, b, work)) return MC_FS_IO;
        result = mcfs_scan(fs, b, work, io->blocks, id);
        if (result < 0) return result;
    }
    return result;
}
void mc_set_checksum(uint8_t *p, unsigned start, unsigned end, unsigned at) {
    uint16_t sum = 0, inv = 0;
    for (unsigned i = start; i < end; i += 2) { uint16_t w = mc_be16(p + i); sum += w; inv += (uint16_t)~w; }
    mc_put16(p + at, sum == 0xffff ? 0 : sum);
    mc_put16(p + at + 2, inv == 0xffff ? 0 : inv);
}
void mc_meta_encode(uint8_t *p, const McMeta *m) {
    /* Keep reserved bytes erased. Only three128-byte pages contain data;
     * programming zero padding would add122 needless queue commands. The
     * CRC still covers every byte, including the erased padding. */
    for (unsigned i = 0; i < MC_SECTOR; ++i) p[i] = 255;
    copy(p, "GP2M", 4); mc_put32(p + 4, 1); mc_put32(p + 8, m->sequence);
    mc_put32(p + 12, m->flags); mc_put32(p + 16, m->backup_index); mc_put32(p + 20, MC_BACKUP_BYTES);
    mc_put32(p + 24, m->backup_crc[0]); mc_put32(p + 28, m->backup_crc[1]);
    copy(p + 32, m->tracks, 207); mc_put32(p + MC_SECTOR - 4, mc_crc(p, MC_SECTOR - 4));
}
void mc_file_header(uint8_t *p, const uint8_t identity[16]) {
    for (unsigned i = 0; i < MC_SECTOR; ++i) p[i] = 0;
    copy(p, "Mario Kart Arcade GP 2", sizeof("Mario Kart Arcade GP 2") - 1); copy(p + 32, "Card and settings", 17);
    copy(p + 64, "GP2S", 4); mc_put32(p + 68, 1); copy(p + 72, identity, 16);
    mc_put32(p + MC_SECTOR - 4, mc_crc(p, MC_SECTOR - 4));
}
int mc_meta_decode(McMeta *m, const uint8_t *p) {
    if (!equal(p, (const uint8_t *)"GP2M", 4) || mc_be32(p + 4) != 1 ||
        mc_crc(p, MC_SECTOR - 4) != mc_be32(p + MC_SECTOR - 4) ||
        mc_be32(p + 20) != MC_BACKUP_BYTES) return 0;
    m->sequence = mc_be32(p + 8); m->flags = mc_be32(p + 12); m->backup_index = mc_be32(p + 16);
    m->backup_crc[0] = mc_be32(p + 24); m->backup_crc[1] = mc_be32(p + 28);
    if (m->backup_index > 1 || (m->flags & ~0x30701u) || !(m->flags & MC_BACKUP_VALID(m->backup_index))) return 0;
    copy(m->tracks, p + 32, sizeof(m->tracks));
    if (m->flags & MC_PRESENT) {
        const uint8_t *t = m->tracks; unsigned sum = 0;
        for (unsigned i = 0; i < 69; ++i) if (i != 3) sum += t[i];
        if (!(m->flags & (1u << MC_TRACKS_SHIFT)) || !equal(t, (const uint8_t *)"MKA", 3) ||
            (sum & 255) != t[3] || (t[4] >> 5) != 2 || !(t[4] & 0x10)) return 0;
    }
    return 1;
}
static int backup(McFs *fs, const McIO *io, uint8_t *out, unsigned which) {
    uint32_t crc = ~0u;
    for (unsigned i = 0; i < 4; ++i) {
        if (!io->read(io->context, fs->chain[3 + which * 4 + i], out + i * MC_SECTOR)) return -1;
        crc = mc_crc_update(crc, out + i * MC_SECTOR, MC_SECTOR);
    }
    return ~crc == fs->meta.backup_crc[which];
}
int mcfs_load(McFs *fs, const McIO *io, uint8_t *work, uint8_t out[MC_BACKUP_BYTES]) {
    if (!fs->has_file) return MC_FS_EMPTY;
    if (!io->read(io->context, fs->chain[0], work)) return MC_FS_IO;
    if (!equal(work + 64, (const uint8_t *)"GP2S", 4) || mc_be32(work + 68) != 1 ||
        mc_crc(work, MC_SECTOR - 4) != mc_be32(work + MC_SECTOR - 4)) return MC_FS_BROKEN;
    copy(fs->identity, work + 72, 16);
    McMeta copies[2]; int good[2];
    for (unsigned i = 0; i < 2; ++i) {
        if (!io->read(io->context, fs->chain[1 + i], work)) return MC_FS_IO;
        good[i] = mc_meta_decode(&copies[i], work);
    }
    if (!good[0] && !good[1]) return MC_FS_META;
    unsigned selected = !good[0] || (good[1] && (int32_t)(copies[1].sequence - copies[0].sequence) > 0);
    copy(&fs->meta, &copies[selected], sizeof(fs->meta)); fs->meta_index = selected;
    fs->meta_fallback = !good[0] || !good[1];
    unsigned which = fs->meta.backup_index;
    int result = backup(fs, io, out, which);
    if (result < 0) return MC_FS_IO;
    if (!result && (fs->meta.flags & MC_BACKUP_VALID(which ^ 1))) {
        result = backup(fs, io, out, which ^ 1);
        if (result < 0) return MC_FS_IO;
        if (result) { fs->meta.backup_index ^= 1; fs->backup_fallback = 1; }
    }
    return result ? MC_FS_FILE : MC_FS_BACKUP;
}
#endif
