#ifndef GP2_MC_FS_H
#define GP2_MC_FS_H
#include <stdint.h>
#define MC_SECTOR 8192u
#define MC_FILE_BLOCKS 11u
#define MC_BACKUP_BYTES 0x8000u
#define MC_PRESENT 1u
#define MC_TRACKS_SHIFT 8u
#define MC_BACKUP_VALID(i) (0x10000u << (i))
enum { MC_FS_EMPTY = 0, MC_FS_FILE = 1, MC_FS_IO = -1,
       MC_FS_BROKEN = -2, MC_FS_META = -3, MC_FS_BACKUP = -4 };
typedef struct {
    int (*read)(void *, unsigned, uint8_t *);
    void *context;
    unsigned blocks;
} McIO;
typedef struct {
    uint32_t sequence, flags, backup_index, backup_crc[2];
    uint8_t tracks[207];
} McMeta;
typedef struct {
    uint16_t chain[MC_FILE_BLOCKS], starts[127], lengths[127];
    uint16_t dir_counter, bat_counter, free_blocks;
    unsigned directory, bat, entry_index, has_file, free_entry, chain_valid;
    uint8_t entry[64], card_id[32], identity[16];
    McMeta meta;
    unsigned meta_index, meta_fallback, backup_fallback;
} McFs;
uint16_t mc_be16(const uint8_t *);
uint32_t mc_be32(const uint8_t *);
void mc_put16(uint8_t *, uint16_t);
void mc_put32(uint8_t *, uint32_t);
uint32_t mc_crc_update(uint32_t, const void *, unsigned);
uint32_t mc_crc(const void *, unsigned);
int mc_checksum(const uint8_t *, unsigned, unsigned, unsigned);
int mcfs_mount(McFs *, const McIO *, uint8_t *, const uint8_t disc_id[6]);
int mcfs_load(McFs *, const McIO *, uint8_t *, uint8_t backup[MC_BACKUP_BYTES]);
void mcfs_reset(McFs *);
int mcfs_scan(McFs *, unsigned, const uint8_t *, unsigned, const uint8_t[6]);
void mc_set_checksum(uint8_t *, unsigned, unsigned, unsigned);
void mc_meta_encode(uint8_t *, const McMeta *);
void mc_file_header(uint8_t *, const uint8_t[16]);
int mc_meta_decode(McMeta *, const uint8_t *);
#endif
