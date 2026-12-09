#ifndef GP2_MC_STORE_H
#define GP2_MC_STORE_H
#include "mc_fs.h"
#include "card_mem.h"
typedef struct {
    int (*probe)(void *, unsigned, unsigned *); /*1ready,0wait,-1bad,-2absent*/
    int (*status)(void *, uint8_t *);
    int (*read)(void *, uint32_t, uint8_t *); /*512bytes*/
    int (*erase)(void *, unsigned);
    int (*program)(void *, uint32_t, const uint8_t *); /*128bytes*/
    int (*clear)(void *);
    uint64_t (*time)(void *); /*40.5MHz ticks*/
    uint32_t (*retrace)(void *);
    int (*enter)(void *);
    void (*leave)(void *, int);
} McStoreOps;
typedef struct {
    McFs fs;
    McMeta copies[2];
    const McStoreOps *ops;
    void *context;
    uint8_t *work;
    ShimVirtualCard *card;
    uint8_t disc_id[6], owner_card[32], owner_file[16];
    unsigned initialized, bound_card, bound_file, available, slot, blocks;
    volatile uint32_t generation, durable;
    uint32_t frame, requested_frame, requested_retrace, job_generation, retry_frame;
    unsigned phase, scan_block, offset, good[2], create_index, need_create, urgent;
    unsigned write_active, write_phase, write_block, page;
    unsigned scheduled;
    uint32_t scheduled_retrace;
    uint64_t operation_started;
    uint8_t *backup, *snapshot;
    volatile uint32_t backup_generation, backup_writes;
    uint32_t backup_durable, backup_last_retrace, backup_job_generation;
    uint32_t backup_last_crc, backup_job_crc, backup_flushes;
    uint64_t backup_last_flush;
    unsigned reader_idle, backup_force, job_kind, backup_sector, backup_target, backup_good_index;
} McStore;
void mc_store_bind(McStore *, const McStoreOps *, void *, uint8_t *, ShimVirtualCard *,
                   const uint8_t[6], unsigned, unsigned, unsigned);
void mc_store_changed(McStore *);
unsigned mc_store_pending(const McStore *);
void mc_store_tick(McStore *, uint32_t, unsigned, unsigned);
void mc_store_retrace_tick(McStore *, uint32_t, unsigned, unsigned);
void mc_store_bind_backup(McStore *, uint8_t *, uint8_t *);
void mc_store_backup_changed(McStore *, unsigned, unsigned);
unsigned mc_store_backup_pending(const McStore *);
#endif
