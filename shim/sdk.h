/* USA SDK ABI, pinned OpenGP symbols; no libogc runtime. */
#ifndef GP2_GC_SDK_H
#define GP2_GC_SDK_H
#include <stdint.h>
typedef void (*DiCallback)(uint32_t cause);
typedef struct Alarm Alarm;
struct Alarm {
    void (*handler)(Alarm *, void *);
    uint32_t tag;
    int64_t fire;
    Alarm *prev, *next;
    int64_t period, start;
};
/* refs/mkgp2-decomp/include/dolphin/os/OSAlarm.h:15-26 */
_Static_assert(sizeof(Alarm) == 40, "SDK OSAlarm ABI");
#define SDK_CREATE_ALARM ((void (*)(Alarm *))0x80255eec)
#define SDK_SET_ALARM ((void (*)(Alarm *, int64_t, void (*)(Alarm *, void *)))0x8025614c)
#define SDK_DC_FLUSH ((void (*)(void *, uint32_t))0x80256910)
#define SDK_DISABLE_INTERRUPTS ((int (*)(void))0x80259404)
#define SDK_RESTORE_INTERRUPTS ((int (*)(int))0x8025942c)
void shim_report_impl(const char *, ...);
void shim_read_original(void *, uint32_t, uint32_t, DiCallback);
#endif
