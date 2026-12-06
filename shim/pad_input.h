#ifndef GP2_GC_PAD_INPUT_H
#define GP2_GC_PAD_INPUT_H
/* Native mode3 triggers need origin subtraction before trigger clamping.
 * libogc2-compatible clamp policy (__pad_clampregion = {30,180,...}):
 * https://github.com/extremscorner/libogc2/blob/master/libogc/pad.c
 * SPEC2_MakeStatus, __pad_clampU8, __pad_clamptrigger: origin bytes6/7,
 * saturating subtraction, then clamp30..180 to pressure0..150.
 * clInputJAMMA.cpp uses rest+0x800 and range0x4000 for both pedals. */
typedef struct { unsigned left, right, valid; } ShimPadOrigin;
static inline void shim_pad_origin_poll(ShimPadOrigin *origin, unsigned connected,
                                        unsigned buttons) {
    if (!connected || (buttons & 0x2000)) origin->valid = 0;
}
static inline unsigned shim_pad_origin_reply(ShimPadOrigin *origin, unsigned status,
                                             unsigned second) {
    origin->valid = !(status & 0x20000001);
    if (origin->valid) {
        origin->left = (second >> 8) & 255;
        origin->right = second & 255;
    }
    return origin->valid;
}
static inline unsigned shim_pad_pedal(unsigned raw, unsigned clicked,
                                      unsigned origin, unsigned valid) {
    if (clicked) return 0x4800;
    if (!valid) return 0;
    if (raw > 255) raw = 255;
    unsigned corrected = raw > origin ? raw - origin : 0;
    if (corrected <= 30) return 0;
    if (corrected > 180) corrected = 180;
    return 0x800 + (corrected - 30) * 0x4000 / 150;
}
#endif
