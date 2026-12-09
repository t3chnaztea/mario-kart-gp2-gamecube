/* Exact free-payload low-water mark after every successful allocation.
 * Freeing cannot lower this quantity. Same free-cell sum as OSCheckHeap,
 * without walking allocated objects or emitting per-allocation UART traffic.
 * refs/mkgp2-decomp/src/game/OSAlloc_Game.c:43-52,109-126.
 */
#include "baseboard.h"
#include "panel.h"
extern const volatile uint32_t shim_panel_test_mode;
typedef struct Cell { struct Cell *prev, *next; uint32_t size; } Cell;
typedef struct HeapDesc { uint32_t size; Cell *free, *allocated; } HeapDesc;
static uint32_t low_water = 0xffffffffu, allocations, failures, waits;
static uint32_t last_state = 0xffffffffu;
#ifdef GP2_MEMCARD
#include "mc_exi.h"
void *shim_card_flow;
static unsigned card_results, card_last_state = ~0u;
static uint32_t last_card_stage = ~0u, last_card_page = ~0u;
#endif
extern void shim_vi_original(void);
extern void *shim_result_original(void);
void *shim_result_create(void) {
    void *result = shim_result_original();
    #ifdef GP2_MEMCARD
    card_results = 1;
    #endif
    shim_report_impl("RESULT: scene created wait=%u object=%08x\n", waits, (uintptr_t)result);
    return result;
}
static int in_ram(const void *p, unsigned size) {
    uintptr_t address = (uintptr_t)p;
    return address >= 0x806ecbe0 && address <= 0x81760000 - size;
}
static void drive_observation(uint32_t state) {
    if ((state != 44 && state != 45) || waits % 6 || !*(volatile uint8_t *)0x806d0ec0) return;
    /* USA InputMgr_GetPlayer and verified getter loads at80038B84/8C/94.
     * Read the game's converted inputs, not just commands sent to the pad. */
    void *manager = *(void *volatile *)0x806d0c78;
    if (in_ram(manager, 4)) {
        const uint8_t *input = *(const uint8_t *volatile *)manager;
        if (in_ram(input, 0x28))
            shim_report_impl("INPUT: w=%u b=%04x r=%u l=%u or=%u ol=%u ov=%u steer=%08x gas=%08x brake=%08x speed=%08x assist=%u\n",
                waits, shim_pad.buttons, shim_pad.right, shim_pad.left,
                shim_pad.origin.right, shim_pad.origin.left, shim_pad.origin.valid,
                *(const uint32_t *)(input + 0x1c), *(const uint32_t *)(input + 0x20),
                *(const uint32_t *)(input + 0x24), *(volatile uint32_t *)0x806d10d0,
                *(volatile uint8_t *)0x806d0fdc != 0);
    }
    void *car = *(void *volatile *)0x805d2740;
    void *paths = *(void *volatile *)0x806d0fc4;
#ifdef GP2_MEMCARD
    /* USA TaMode_FrameUpdate800A2DB0 loads -0x597c(r13) before
     * PathManager_UpdateAll8003B0AC; r13=806D6980. GP uses a separate
     * manager. This changes read-only driving observations only. */
    if (*(volatile uint32_t *)0x806d0ef4 == 1) paths = *(void *volatile *)0x806d1004;
#endif
    if (!in_ram(car, 16) || !in_ram(paths, 0x100)) return;
    void *kart = ((void *(*)(void *))0x8004eb24)(car);
    if (!in_ram(kart, 0x2d4)) return;
    const uint32_t *matrix = ((void *(*)(void *))0x80041130)(kart);
    const uint32_t *point = ((void *(*)(void *, int, int))0x8003ae3c)(paths, 0, 1);
    const uint8_t *entry = ((void *(*)(void *, int))0x8003afdc)(paths, 0);
    if (!in_ram(matrix, 48) || !in_ram(point, 16) || !in_ram(entry, 0x98)) return;
    /* Read-only samples for an external controller driver. No game state,
     * position, lap count or physics input is changed here. See the pure
     * lookup helpers in PathManager.cpp and CalcSoundDirection.c's math. */
    shim_report_impl("DRIVE: w=%u lap=%u node=%u max=%u total=%u goal=%u x=%08x z=%08x tx=%08x tz=%08x\n", waits,
        *(const uint32_t *)(entry + 0x50), *(const uint32_t *)(entry + 4),
        *(const uint32_t *)(entry + 0x70), *(const uint32_t *)paths,
        ((const uint8_t *)kart)[0x2b8], matrix[3], matrix[11], point[1], point[3]);
#ifdef GP2_MEMCARD
    /* USA g_totalLaps806D0FA8, symbols38329; RaceScene_RenderPass.cpp611. */
    shim_report_impl("AXIS: w=%u m00=%08x m02=%08x m20=%08x m22=%08x expected=%u\n", waits,
                     matrix[0], matrix[2], matrix[8], matrix[10], *(volatile uint32_t *)0x806d0fa8);
#else
    shim_report_impl("AXIS: w=%u m00=%08x m02=%08x m20=%08x m22=%08x\n", waits,
                     matrix[0], matrix[2], matrix[8], matrix[10]);
#endif
}
void shim_heap_observe(HeapDesc *heap) {
    int enabled = SDK_DISABLE_INTERRUPTS();
    uint32_t free = 0, count = 0;
    if ((uintptr_t)heap < 0x806ecbe0 || (uintptr_t)heap >= 0x81760000 - sizeof(*heap))
        shim_board_fail("heap descriptor", (uintptr_t)heap);
    for (const Cell *cell = heap->free; cell; cell = cell->next) {
        uintptr_t address = (uintptr_t)cell;
        if (++count > 4096 || address < 0x806ecbe0 || address >= 0x81760000 - 32 || (address & 31) ||
            cell->size < 64 || (cell->size & 31) || cell->size > 0x81760000 - address)
            shim_board_fail("heap free cell", address);
        free += cell->size - 32;
    }
    if (free < low_water) low_water = free;
    ++allocations;
    SDK_RESTORE_INTERRUPTS(enabled);
}
void shim_heap_failed(void) { ++failures; shim_report_impl("FAIL: game heap allocation failed\n"); }
/* Work on both sides of the sleep: rendering can consume a retrace before
 * the game next calls VIWaitForRetrace. The queue deduplicates by the SDK's
 * actual retrace counter, so this still issues at most one command per frame.
 * SDK vi.c:527 sleeps until that counter changes. Both calls are thread code. */
#ifdef GP2_MEMCARD
static void card_tick(void) {
    uint32_t state = *(volatile uint32_t *)0x806ced74;
    if (state == 44 && card_last_state != 44) card_results = 0;
    card_last_state = state;
    shim_mc_tick(waits, (state != 44 && state != 45) || card_results, state == 4);
}
#endif
void shim_vi_wait(void) {
#ifdef GP2_MEMCARD
    card_tick();
#endif
    shim_vi_original();
    ++waits;
    uint32_t state = *(volatile uint32_t *)0x806ced74;
#ifdef GP2_MEMCARD
    card_tick();
    if (state == 4) shim_mc_attract();
    if (state == 9 && in_ram(shim_card_flow, 0x20)) {
        const uint8_t *flow = shim_card_flow;
        uint32_t stage = *(const uint32_t *)(flow + 0x1c), page = ~0u;
        const uint8_t *check = *(const uint8_t *const *)(flow + 0x18);
        if (stage == 3 && in_ram(check, 12)) page = *(const uint32_t *)(check + 8);
        if (stage != last_card_stage || page != last_card_page || waits % 300 == 0) {
            shim_report_impl("CARD FLOW: wait=%u stage=%u page=%u\n", waits, stage, page);
            last_card_stage = stage; last_card_page = page;
        }
    }
#endif
    if (state == 4 && shim_panel_test_mode == 1) shim_panel_test_cpu();
    if (state == 4 && shim_panel_test_mode == 2) shim_panel_test_board();
    drive_observation(state);
    if (state != last_state || waits % 300 == 0) {
        last_state = state;
        shim_report_impl("RUN: wait=%u state=%u cup=%u round=%u start=%u end=%u\n", waits, state,
                         *(volatile uint32_t *)0x806ced68, *(volatile uint32_t *)0x806d0ef8,
                         *(volatile uint8_t *)0x806d0ec0, *(volatile uint8_t *)0x806d0ee9);
        shim_report_impl("HEAP: minimum=%u allocations=%u failures=%u\n", low_water, allocations, failures);
#ifdef GP2_MEMCARD
        shim_mc_backup_stats();
#endif
    }
}
