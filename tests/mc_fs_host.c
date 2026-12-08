/* Compile the real shim filesystem against read-only host file I/O. */
#include <stdio.h>
#include <stdlib.h>
#include "../shim/mc_fs.h"
static unsigned reads;
static int read_sector(void *ctx, unsigned block, uint8_t *out) {
    ++reads;
    return fseek(ctx, (long)block * MC_SECTOR, SEEK_SET) == 0 && fread(out, 1, MC_SECTOR, ctx) == MC_SECTOR;
}
int main(int argc, char **argv) {
    if (argc != 2) return 2;
    FILE *file = fopen(argv[1], "rb");
    if (!file || fseek(file, 0, SEEK_END)) return 2;
    long size = ftell(file);
    static McFs fs;
    static uint8_t work[MC_SECTOR], backup[MC_BACKUP_BYTES];
    McIO io = {read_sector, file, (unsigned)(size / MC_SECTOR)};
    const uint8_t id[6] = {'G','G','P','E','0','2'};
    int result = mcfs_mount(&fs, &io, work, id);
    if (result == MC_FS_FILE) result = mcfs_load(&fs, &io, work, backup);
    printf("{\"result\":%d,\"sequence\":%u,\"directory\":%u,\"bat\":%u,\"reads\":%u,\"meta_fallback\":%u,\"backup_fallback\":%u,\"card_crc32\":\"%08x\",\"backup_crc32\":\"%08x\"}\n",
           result, fs.meta.sequence, fs.directory, fs.bat, reads, fs.meta_fallback,
           fs.backup_fallback, mc_crc(fs.meta.tracks, 69), mc_crc(backup, sizeof(backup)));
    fclose(file);
    return 0;
}
