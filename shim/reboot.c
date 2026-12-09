/* Retail warm restart. Only native A8 reads; no SegaBoot or heap.
 * Command encoding: refs/mkgp2-decomp/src/triforce/dvdlow.c:229-241.
 * Saved-region semantics: same repo, triforce/amboot.c; OpenGP/docs/triforce.md.
 * The cold loader clears .persist too. A warm restart keeps backup/settings,
 * its own stack and the test-menu toggle, then resets all other shim state.
 */
#include "baseboard.h"
#ifdef GP2_MEMCARD
#include "mc_exi.h"
#endif
static uint8_t saved_region[256] __attribute__((section(".persist")));
static unsigned test_mode __attribute__((section(".persist")));
static uint8_t bounce[0x8000] __attribute__((aligned(32)));
#ifdef GP2_MEMCARD
/* Only reboot_load uses bounce otherwise, after the bounded flush/cancel. */
uint8_t *shim_reboot_snapshot(void) { return bounce; }
#endif
static uint32_t header[64] __attribute__((aligned(32)));
extern uint8_t __shim_clear_begin[], __shim_clear_end[];
extern uint8_t __shim_persist_begin[], __shim_persist_end[];
extern void shim_reboot_switch_stack(void) __attribute__((noreturn));
static volatile uint32_t *const di = (volatile uint32_t *)0xcc006000;
static uint32_t tick(void) { uint32_t v; __asm__ volatile("mftb %0" : "=r"(v)); return v; }
static void caches(void *address, unsigned length, unsigned instruction) {
    uintptr_t end = ((uintptr_t)address + length + 31) & ~31u;
    for (uintptr_t p = (uintptr_t)address & ~31u; p < end; p += 32)
        __asm__ volatile("dcbf 0,%0" :: "r"(p) : "memory");
    __asm__ volatile("sync" ::: "memory");
    if (instruction) {
        for (uintptr_t p = (uintptr_t)address & ~31u; p < end; p += 32)
            __asm__ volatile("icbi 0,%0" :: "r"(p) : "memory");
        __asm__ volatile("sync; isync" ::: "memory");
    }
}
static void read_raw(void *buffer, unsigned length, uint32_t offset) {
    caches(buffer, length, 0);
    di[0] = 0x54; /* clear pending flags, disable interrupts */
    di[2] = 0xa8000000; di[3] = offset >> 2; di[4] = length;
    di[5] = (uintptr_t)buffer & 0x01ffffff; di[6] = length; di[7] = 3;
    uint32_t start = tick();
    while (di[7] & 1)
        if ((uint32_t)(tick() - start) > 405000000) shim_board_fail("reboot DI timeout", offset);
    if (di[0] & 4) shim_board_fail("reboot DI error", offset);
    for (unsigned p = 0; p < length; p += 32)
        __asm__ volatile("dcbi 0,%0" :: "r"((uintptr_t)buffer + p) : "memory");
    __asm__ volatile("sync" ::: "memory");
    di[0] = 0x54;
}
int shim_saved_region(void *buffer) {
    uint8_t *dst = buffer;
    if (!dst) return 2;
    for (unsigned i = 0; i < sizeof(saved_region); ++i) dst[i] = saved_region[i];
    return 0;
}
void shim_reboot(unsigned mode, const uint8_t *save) {
    (void)mode;
    for (unsigned i = 0; i < sizeof(saved_region); ++i) saved_region[i] = save ? save[i] : 0;
    test_mode ^= 1;
    *(uint32_t *)saved_region = test_mode;
    shim_report_impl("BB: retail warm reboot test=%u\n", test_mode);
    ((void (*)(void))0x80265f20)(); /* GXAbortFrame */
    ((void (*)(int))0x8025f7cc)(1); /* VISetBlack */
    ((void (*)(void))0x8025f630)(); /* VIFlush */
    ((void (*)(void))0x8025e940)(); /* VIWaitForRetrace */
    #ifdef GP2_MEMCARD
    shim_mc_before_reboot();
    #endif
    SDK_DISABLE_INTERRUPTS();
    shim_reboot_switch_stack();
}
void shim_reboot_load(void) {
    uint32_t start = tick();
    while (di[7] & 1)
        if ((uint32_t)(tick() - start) > 405000000) shim_board_fail("reboot busy DI", di[7]);
    read_raw(header, 32, 0x420);
    uint32_t dol = header[0];
    read_raw(header, sizeof(header), dol);
    for (unsigned section = 0; section < 18; ++section) {
        uint32_t offset = header[section], address = header[18 + section], size = header[36 + section];
        if (!size || address == 0x806f0000) continue; /* cold shim loader */
        if (address < 0x80003100 || address + size < address || address + size > 0x806dcbd0 || (offset & 31))
            shim_board_fail("reboot DOL section", section);
        for (unsigned copied = 0; copied < size;) {
            unsigned n = size - copied;
            if (n > sizeof(bounce)) n = sizeof(bounce);
            read_raw(bounce, (n + 31) & ~31u, dol + offset + copied);
            uint8_t *dst = (uint8_t *)(address + copied);
            for (unsigned i = 0; i < n; ++i) dst[i] = bounce[i];
            copied += n;
        }
        caches((void *)address, size, 1);
    }
    for (uint8_t *p = __shim_clear_begin; p < __shim_clear_end; ++p) *p = 0;
    caches(__shim_clear_begin, __shim_clear_end - __shim_clear_begin, 0);
    /* __start reinitializes caches. Keep settings on hardware too. */
    caches(__shim_persist_begin, __shim_persist_end - __shim_persist_begin, 0);
    /* __start resets the game stack and SDA bases before clearing game BSS. */
    ((void (*)(void))0x80003154)();
    for (;;) {}
}
