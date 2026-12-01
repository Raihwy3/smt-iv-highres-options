/* Compact automatic controller for the native page. The native constructor
 * clears the whole owner object. Generic transactional controller tests remain
 * in options.c; this adapter never allocates or frees renderer resources. */
#include "options.h"
extern bool smt_renderer_apply(SmtMode mode);
const char *smt_mode_label(SmtMode mode) {
    static const char *const labels[] = {
        "Original", "Native 2D", "High-res 2D", "Supersample 2D", "Supersample 3D"
    };
    return labels[(unsigned)mode < SMT_MODE_COUNT ? mode : SMT_ORIGINAL];
}
void smt_options_init(SmtOptions *o,const SmtOptionsBackend *unused,SmtMode mode) {
    (void)unused;
    o->active = o->selected = mode;
}
bool smt_options_open(SmtOptions *o,uintptr_t owner,bool ready,uint32_t held) {
    (void)ready;
    o->opened = true;
    o->owner = owner;
    o->previous_buttons = held;
    return true;
}
uint32_t smt_options_input(SmtOptions *o,uintptr_t owner,bool ready,
                          uint32_t held,uint32_t repeat) {
    uint32_t fresh = (held & ~o->previous_buttons) | (repeat & held);
    o->previous_buttons = held;
    if (!ready || owner != o->owner || (fresh & SMT_BACK)) {
        o->opened = false;
        return held;
    }
    unsigned direction = fresh & (SMT_LEFT|SMT_RIGHT);
    SmtMode next = o->active;
    if (direction == SMT_RIGHT)
        next = next == SMT_MODE_COUNT-1 ? SMT_ORIGINAL : next+1;
    if (direction == SMT_LEFT)
        next = next == SMT_ORIGINAL ? SMT_MODE_COUNT-1 : next-1;
    if (next != o->active && smt_renderer_apply(next))
        o->selected = o->active = next;
    return held;
}
