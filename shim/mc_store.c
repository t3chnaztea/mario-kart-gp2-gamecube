/* Fixed-buffer card transaction queue. Hardware operations are supplied by
 * mc_exi.c; native tests run this same state machine against simulated flash.
 * Each tick performs at most one card command. No heap or callbacks from EXI. */
#if defined(GP2_MEMCARD) || defined(GP2_MC_HOST)
#include "mc_store.h"
extern void shim_report_impl(const char *, ...);
enum { IDLE, PROBE, STATUS, SCAN, FILE_ID, META_A, META_B, PREPARE,
       CREATE_NEXT, LOAD_BAT, WRITE_BAT, LOAD_DIR, WRITE_DIR, COMMIT, CLEAR,
       BACKUP_NEXT, BACKUP_META };
enum { JOB_CREATE, JOB_CARD, JOB_BACKUP };
static void bytes(void *to, const void *from, unsigned n) {
    uint8_t *d = to; const uint8_t *s = from; while (n--) *d++ = *s++;
}
static int same(const uint8_t *a, const uint8_t *b, unsigned n) {
    while (n--) { if (*a++ != *b++) return 0; } return 1;
}
static void zero(void *to, unsigned n) { uint8_t *d = to; while (n--) *d++ = 0; }
void mc_store_bind(McStore *s, const McStoreOps *ops, void *ctx, uint8_t *work,
                   ShimVirtualCard *card, const uint8_t id[6], unsigned usable,
                   unsigned loaded, unsigned slot) {
    s->ops = ops; s->context = ctx; s->work = work; s->card = card;
    bytes(s->disc_id, id, 6); s->initialized = 1; s->available = usable;
    s->bound_card = usable; s->bound_file = loaded; s->slot = slot;
    if (usable) bytes(s->owner_card, s->fs.card_id, 32);
    if (loaded) bytes(s->owner_file, s->fs.identity, 16);
    s->need_create = usable && !loaded;
    s->reader_idle = 1;
}
void mc_store_bind_backup(McStore *s, uint8_t *backup, uint8_t *snapshot) {
    s->backup = backup; s->snapshot = snapshot;
    s->backup_last_crc = mc_crc(backup, MC_BACKUP_BYTES);
    s->backup_good_index = s->bound_file ? s->fs.meta.backup_index : 0;
}
void mc_store_backup_changed(McStore *s, unsigned address, unsigned length) {
    if (!s->initialized || !s->backup || !length) return;
    ++s->backup_writes;
    if (address >= MC_BACKUP_BYTES) return;
    ++s->backup_generation;
    s->backup_last_retrace = s->ops->retrace(s->context);
}
unsigned mc_store_backup_pending(const McStore *s) {
    return s->backup && s->backup_generation != s->backup_durable;
}
void mc_store_changed(McStore *s) {
    if (!s->initialized) return;
    ++s->generation; s->requested_frame = s->frame;
    s->requested_retrace = s->ops->retrace(s->context);
    s->urgent = 1; s->retry_frame = s->frame;
    s->backup_force = 1; /* Result-screen exception to the regular wear limit. */
}
unsigned mc_store_pending(const McStore *s) {
    return s->initialized && s->available && s->generation != s->durable;
}
static void fail(McStore *s, const char *why) {
    shim_report_impl("MC: %s\n", why);
    s->phase = IDLE; s->write_active = 0; s->available = 0;
    s->urgent = 0; s->retry_frame = s->frame + 600;
    s->job_kind = JOB_CREATE;
}
static int read_part(McStore *s, unsigned block, unsigned length) {
    if (block >= s->blocks) { fail(s, "read bounds"); return -1; }
    int rc = s->ops->read(s->context, block * MC_SECTOR + s->offset, s->work + s->offset);
    if (rc < 0) { fail(s, "read failed"); return -1; }
    if (!rc) return 0;
    s->offset += 512;
    if (s->offset < length) return 1;
    s->offset = 0; return 2;
}
static int write_start(McStore *s, unsigned block) {
    if (block < 5 && block != 7 - s->fs.bat && block != 3 - s->fs.directory) {
        fail(s, "write bounds"); return 0;
    }
    if (block >= s->blocks) { fail(s, "write bounds"); return 0; }
    s->write_active = 1; s->write_phase = 0; s->write_block = block; s->page = 0;
    return 1;
}
static int blank_page(const uint8_t *p) {
    for (unsigned i = 0; i < 128; ++i) if (p[i] != 255) return 0;
    return 1;
}
static void write_tick(McStore *s) {
    int rc; uint8_t status;
    if (s->write_phase == 0) {
        rc = s->ops->erase(s->context, s->write_block);
        if (rc < 0) { fail(s, "erase failed"); return; }
        if (rc) { s->operation_started = s->ops->time(s->context); s->write_phase = 1; }
        return;
    }
    if (s->write_phase == 1 || s->write_phase == 3) {
        rc = s->ops->status(s->context, &status);
        if (rc < 0) { fail(s, "poll failed"); return; }
        if (!rc) return;
        if (status & 0x18) { s->write_active = 0; s->phase = CLEAR; return; }
        if (!(status & 0x40)) { fail(s, "locked"); return; }
        if (!(status & 1)) {
            uint64_t limit = s->write_phase == 1 ? 81000000u : 4050000u;
            if (s->ops->time(s->context) - s->operation_started > limit) fail(s, "write timeout");
            return;
        }
        if (s->write_phase == 3) ++s->page;
        while (s->page < 64 && blank_page(s->work + s->page * 128)) ++s->page;
        if (s->page == 64) { s->write_active = 0; return; }
        s->write_phase = 2; return;
    }
    rc = s->ops->program(s->context, s->write_block * MC_SECTOR + s->page * 128,
                         s->work + s->page * 128);
    if (rc < 0) { fail(s, "program failed"); return; }
    if (rc) { s->operation_started = s->ops->time(s->context); s->write_phase = 3; }
}
static void create_prepare(McStore *s) {
    if (s->create_index == 0) mc_file_header(s->work, s->owner_file);
    else if (s->create_index <= 2) {
        s->fs.meta.sequence = s->create_index == 1 ? 1 : 0;
        mc_meta_encode(s->work, &s->fs.meta);
    } else for (unsigned i = 0; i < MC_SECTOR; ++i) s->work[i] = 255;
    if (write_start(s, s->fs.chain[s->create_index])) s->phase = CREATE_NEXT;
}
static void create_begin(McStore *s) {
    if (s->fs.free_blocks < MC_FILE_BLOCKS || s->fs.free_entry == 127) { fail(s, "no space"); return; }
    if (!s->bound_card) { bytes(s->owner_card, s->fs.card_id, 32); s->bound_card = 1; }
    uint64_t now = s->ops->time(s->context);
    for (unsigned i = 0; i < 16; ++i) s->owner_file[i] = s->owner_card[i] ^ (uint8_t)(now >> ((i & 7) * 8));
    zero(&s->fs.meta, sizeof(s->fs.meta));
    for (unsigned i = 0; i < MC_SECTOR; ++i) s->work[i] = 255;
    uint32_t crc = ~0u;
    for (unsigned i = 0; i < 4; ++i) crc = mc_crc_update(crc, s->work, MC_SECTOR);
    s->fs.meta.flags = MC_BACKUP_VALID(0) | MC_BACKUP_VALID(1);
    s->fs.meta.backup_crc[0] = s->fs.meta.backup_crc[1] = ~crc;
    s->create_index = 0; create_prepare(s);
}
static int backup_ready(McStore *s) {
    if (!mc_store_backup_pending(s) || !s->bound_file) return 0;
    if (s->backup_force < 2 && (!s->reader_idle ||
        (uint32_t)(s->ops->retrace(s->context) - s->backup_last_retrace) < 120)) return 0;
    if (!s->backup_force && s->backup_flushes &&
        s->ops->time(s->context) - s->backup_last_flush < 24300000000ull) return 0;
    int enabled = s->ops->enter(s->context);
    bytes(s->snapshot, s->backup, MC_BACKUP_BYTES);
    s->backup_job_generation = s->backup_generation;
    s->ops->leave(s->context, enabled);
    s->backup_job_crc = mc_crc(s->snapshot, MC_BACKUP_BYTES);
    if (s->backup_job_crc == s->backup_last_crc) {
        s->backup_durable = s->backup_job_generation; s->backup_force = 0;
        return 0;
    }
    return 1;
}
static void backup_sector(McStore *s) {
    bytes(s->work, s->snapshot + s->backup_sector * MC_SECTOR, MC_SECTOR);
    if (write_start(s, s->fs.chain[3 + s->backup_target * 4 + s->backup_sector])) s->phase = BACKUP_NEXT;
}
void mc_store_retrace_tick(McStore *s, uint32_t frame, unsigned allowed, unsigned attract) {
    if (!s->initialized || !allowed) return;
    uint32_t retrace = s->ops->retrace(s->context);
    if (s->scheduled && s->scheduled_retrace == retrace) return;
    s->scheduled = 1; s->scheduled_retrace = retrace;
    mc_store_tick(s, frame, allowed, attract);
}
void mc_store_tick(McStore *s, uint32_t frame, unsigned allowed, unsigned attract) {
    if (!s->initialized) return;
    s->frame = frame;
    if (!allowed) return;
    /* An unpublished inactive backup can be abandoned between commands.
     * Finish an outstanding erase/program status first. Never abandon a
     * completed metadata publication before accounting for its durability. */
    if (s->job_kind == JOB_BACKUP && s->urgent && s->generation != s->durable &&
        !(s->phase == COMMIT && !s->write_active) &&
        (!s->write_active || s->write_phase == 0 || s->write_phase == 2)) {
        s->write_active = 0; s->phase = IDLE; s->offset = 0; s->job_kind = JOB_CREATE;
        shim_report_impl("MC: preempt backup\n");
    }
    if (s->write_active) { write_tick(s); return; }
    int rc;
    switch (s->phase) {
    case IDLE:
        if ((int32_t)(frame - s->retry_frame) < 0) return;
        s->job_kind = JOB_CREATE;
        if (!s->need_create) {
            if (s->generation != s->durable) {
                if (!s->urgent && !attract) return;
                s->job_kind = JOB_CARD;
            } else if (backup_ready(s)) s->job_kind = JOB_BACKUP;
            else return;
        }
        s->phase = PROBE; s->offset = 0;
        if (!s->bound_card) s->slot = 0;
        /* No command has run in this tick. */
        /* fall through */
    case PROBE:
        rc = s->ops->probe(s->context, s->slot, &s->blocks);
        if (!rc) return;
        if (rc < 0) {
            if (!s->bound_card && s->slot == 0) { s->slot = 1; return; }
            fail(s, "none"); return;
        }
        s->phase = STATUS; s->operation_started = s->ops->time(s->context); return;
    case STATUS: {
        uint8_t status;
        rc = s->ops->status(s->context, &status);
        if (rc < 0) { fail(s, "status failed"); return; }
        if (!rc) return;
        if (status & 0x18) { s->phase = CLEAR; return; }
        if (!(status & 0x40)) { fail(s, "locked"); return; }
        if (!(status & 1)) {
            if (s->ops->time(s->context) - s->operation_started > 81000000u) fail(s, "ready timeout");
            return;
        }
        mcfs_reset(&s->fs); s->scan_block = 0; s->phase = SCAN; return;
    }
    case SCAN:
        rc = read_part(s, s->scan_block, s->scan_block ? MC_SECTOR : 512);
        if (rc != 2) return;
        rc = mcfs_scan(&s->fs, s->scan_block, s->work, s->blocks, s->disc_id);
        if (rc < 0) { fail(s, "invalid filesystem"); return; }
        if (!s->scan_block && s->bound_card && !same(s->owner_card, s->fs.card_id, 32)) { fail(s, "foreign save"); return; }
        if (++s->scan_block < 5) return;
        if (rc == MC_FS_EMPTY) {
            if (s->bound_file) { fail(s, "missing file"); return; }
            create_begin(s); return;
        }
        if (!s->bound_file) { fail(s, "foreign save"); return; }
        s->phase = FILE_ID; return;
    case FILE_ID:
        if (read_part(s, s->fs.chain[0], 512) != 2) return;
        if (!same(s->work + 64, (const uint8_t *)"GP2S", 4) || mc_be32(s->work + 68) != 1 ||
            !same(s->work + 72, s->owner_file, 16)) { fail(s, "foreign save"); return; }
        s->phase = META_A; return;
    case META_A: case META_B: {
        unsigned n = s->phase == META_A ? 0 : 1;
        if (read_part(s, s->fs.chain[1 + n], MC_SECTOR) != 2) return;
        s->good[n] = mc_meta_decode(&s->copies[n], s->work);
        if (!n) { s->phase = META_B; return; }
        if (!s->good[0] && !s->good[1]) { fail(s, "invalid metadata"); return; }
        unsigned best = !s->good[0] || (s->good[1] && (int32_t)(s->copies[1].sequence - s->copies[0].sequence) > 0);
        bytes(&s->fs.meta, &s->copies[best], sizeof(s->fs.meta)); s->fs.meta_index = best;
        s->phase = PREPARE;
        /* CPU preparation may share the last read tick, but no second I/O. */
    }
    /* fall through */
    case PREPARE: {
        if (s->job_kind == JOB_BACKUP) {
            s->backup_target = s->backup_good_index ^ 1;
            s->backup_sector = 0; backup_sector(s); return;
        }
        ++s->fs.meta.sequence;
        int enabled = s->ops->enter(s->context);
        bytes(s->fs.meta.tracks, s->card->tracks, 207);
        s->fs.meta.flags = (s->fs.meta.flags & ~0x701u) | !!s->card->present |
                          ((s->card->valid_tracks & 7u) << MC_TRACKS_SHIFT);
        s->job_generation = s->generation;
        s->ops->leave(s->context, enabled);
        mc_meta_encode(s->work, &s->fs.meta);
        McMeta checked;
        if (!mc_meta_decode(&checked, s->work)) { fail(s, "invalid player card"); return; }
        if (write_start(s, s->fs.chain[1 + (s->fs.meta_index ^ 1)])) s->phase = COMMIT;
        return;
    }
    case COMMIT:
        s->available = 1; s->phase = IDLE;
        if (s->job_kind == JOB_BACKUP) {
            s->backup_durable = s->backup_job_generation; s->backup_last_crc = s->backup_job_crc;
            s->backup_good_index = s->backup_target; s->backup_last_flush = s->ops->time(s->context);
            ++s->backup_flushes;
            /* A card save may arrive while the final backup page is already
             * publishing. Preserve its result-screen wear-limit exception. */
            s->backup_force = s->backup_force > 1 && mc_store_backup_pending(s) ? 2 :
                              s->generation != s->durable;
            shim_report_impl("MC: backup ok seq=%u crc=%08x writes=%u flushes=%u\n", s->fs.meta.sequence,
                             s->backup_last_crc, s->backup_writes, s->backup_flushes);
        } else {
            s->durable = s->job_generation; s->urgent = s->generation != s->durable;
            shim_report_impl("MC: commit ok seq=%u waits=%u frames=%u\n", s->fs.meta.sequence, frame - s->requested_frame,
                             s->ops->retrace(s->context) - s->requested_retrace);
        }
        s->job_kind = JOB_CREATE;
        return;
    case BACKUP_NEXT:
        if (++s->backup_sector < 4) { backup_sector(s); return; }
        s->phase = BACKUP_META;
        /* CPU work only; metadata publication starts on the next tick. */
        return;
    case BACKUP_META:
        ++s->fs.meta.sequence;
        s->fs.meta.backup_index = s->backup_target;
        s->fs.meta.backup_crc[s->backup_target] = s->backup_job_crc;
        s->fs.meta.flags |= MC_BACKUP_VALID(s->backup_target);
        mc_meta_encode(s->work, &s->fs.meta);
        if (write_start(s, s->fs.chain[1 + (s->fs.meta_index ^ 1)])) s->phase = COMMIT;
        return;
    case CREATE_NEXT:
        if (++s->create_index < MC_FILE_BLOCKS) { create_prepare(s); return; }
        s->phase = LOAD_BAT; return;
    case LOAD_BAT:
        if (read_part(s, s->fs.bat, MC_SECTOR) != 2) return;
        if (!mc_checksum(s->work, 4, MC_SECTOR, 0) || mc_be16(s->work + 4) != s->fs.bat_counter) { fail(s, "map changed"); return; }
        for (unsigned i = 0; i < MC_FILE_BLOCKS; ++i) {
            unsigned at = 10 + (s->fs.chain[i] - 5) * 2;
            if (mc_be16(s->work + at)) { fail(s, "map changed"); return; }
            mc_put16(s->work + at, i + 1 < MC_FILE_BLOCKS ? s->fs.chain[i + 1] : 0xffff);
        }
        mc_put16(s->work + 4, s->fs.bat_counter + 1); mc_put16(s->work + 6, s->fs.free_blocks - MC_FILE_BLOCKS);
        mc_put16(s->work + 8, s->fs.chain[MC_FILE_BLOCKS - 1]); mc_set_checksum(s->work, 4, MC_SECTOR, 0);
        if (write_start(s, 7 - s->fs.bat)) s->phase = WRITE_BAT;
        return;
    case WRITE_BAT:
        s->phase = LOAD_DIR; return;
    case LOAD_DIR: {
        if (read_part(s, s->fs.directory, MC_SECTOR) != 2) return;
        if (!mc_checksum(s->work, 0, 0x1ffc, 0x1ffc) || mc_be16(s->work + 0x1ffa) != s->fs.dir_counter) { fail(s, "directory changed"); return; }
        uint8_t *e = s->work + s->fs.free_entry * 64;
        if (mc_be32(e) != ~0u) { fail(s, "directory changed"); return; }
        for (unsigned i = 0; i < 64; ++i) e[i] = 255;
        bytes(e, s->disc_id, 6); e[7] = 0;
        for (unsigned i = 8; i < 40; ++i) e[i] = 0;
        bytes(e + 8, "MKGP2GC", 7);
        mc_put32(e + 0x28, s->ops->time(s->context) / 40500000u); mc_put32(e + 0x2c, ~0u);
        mc_put16(e + 0x30, 0); mc_put16(e + 0x32, 0); e[0x34] = 4; e[0x35] = 0;
        mc_put16(e + 0x36, s->fs.chain[0]); mc_put16(e + 0x38, MC_FILE_BLOCKS); mc_put32(e + 0x3c, 0);
        mc_put16(s->work + 0x1ffa, s->fs.dir_counter + 1); mc_set_checksum(s->work, 0, 0x1ffc, 0x1ffc);
        if (write_start(s, 3 - s->fs.directory)) s->phase = WRITE_DIR;
        return;
    }
    case WRITE_DIR:
        s->bound_file = s->available = 1; s->need_create = 0; s->phase = IDLE;
        s->fs.meta.sequence = 1;
        shim_report_impl("MC: created blocks=11\n"); return;
    case CLEAR:
        rc = s->ops->clear(s->context);
        if (rc) fail(s, "card status error");
        return;
    default: fail(s, "queue state"); return;
    }
}
#endif
