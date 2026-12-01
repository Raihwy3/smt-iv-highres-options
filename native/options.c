/* Display page controller. Native menu and renderer adapters supply services;
 * this module is intentionally not installed by the fixed-mode IPS builder. */
#include "options.h"

static bool valid(SmtMode mode) {
    return (unsigned)mode < SMT_MODE_COUNT;
}

const char *smt_mode_label(SmtMode mode) {
    static const char *const labels[] = {
        "Original", "Native 2D", "High-res 2D", "Supersample 2D", "Supersample 3D"
    };
    return valid(mode) ? labels[mode] : "Unavailable";
}

const char *smt_options_status(const SmtOptions *o) {
    if (o->selected == o->active)
        return o->unsaved ? "Save failed. A: retry" : "Active";
    if (!(o->backend.available_modes & (1u << o->selected)))
        return "Unavailable";
    if (o->result == SMT_BUSY) return "Busy. A: retry";
    if (o->result == SMT_FAILED) return "Could not apply. A: retry";
    return "A: apply";
}

void smt_options_init(SmtOptions *o, const SmtOptionsBackend *backend, SmtMode active) {
    if (backend) o->backend = *backend;
    else {
        o->backend.user = 0;
        o->backend.available_modes = 0;
        o->backend.wait = 0;
        o->backend.prepare = 0;
        o->backend.commit = 0;
        o->backend.discard = 0;
        o->backend.save = 0;
    }
    o->active = o->selected = valid(active) ? active : SMT_ORIGINAL;
    o->result = SMT_APPLIED;
    o->previous_buttons = 0;
    o->owner = 0;
    o->opened = o->unsaved = o->automatic = false;
}

bool smt_options_open(SmtOptions *o, uintptr_t owner, bool native_ready, uint32_t buttons) {
    if (!owner || !native_ready || o->opened) return false;
    o->owner = owner;
    o->opened = true;
    o->selected = o->active;
    o->previous_buttons = buttons;
    o->result = o->unsaved ? SMT_UNSAVED : SMT_APPLIED;
    return true;
}

#ifndef SMT_NATIVE_MENU
static void save(SmtOptions *o) {
    o->unsaved = !o->backend.save || !o->backend.save(o->backend.user, o->active);
    o->result = o->unsaved ? SMT_UNSAVED : SMT_APPLIED;
}
#endif

void smt_options_close(SmtOptions *o) {
    o->opened = false;
    o->owner = 0;
    o->previous_buttons = 0;
    o->selected = o->active;
}

static void apply(SmtOptions *o) {
#ifdef SMT_NATIVE_MENU
    /* These native modes reuse existing storage; there is no candidate
     * allocation, resource disposal or SD save transaction. */
    extern bool smt_renderer_apply(SmtMode mode);
    if (smt_renderer_apply(o->selected)) o->active = o->selected;
#else
    SmtOptionsBackend *b = &o->backend;
    if (o->selected == o->active) {
        if (o->unsaved) save(o);
        return;
    }
    if (!(b->available_modes & (1u << o->selected))) {
        o->result = SMT_UNAVAILABLE;
        return;
    }
    if (!b->wait || !b->prepare || !b->commit || !b->discard) {
        o->result = SMT_UNAVAILABLE;
        return;
    }
    if (!b->wait(b->user)) {
        o->result = SMT_BUSY;
        return;
    }
    void *candidate = 0;
    if (!b->prepare(b->user, o->selected, &candidate) || !candidate) {
        if (candidate) b->discard(b->user, candidate);
        o->result = SMT_FAILED;
        return;
    }
    if (!b->commit(b->user, candidate)) {
        b->discard(b->user, candidate);
        o->result = SMT_FAILED;
        return;
    }
    o->active = o->selected;
    save(o);
#endif
}

uint32_t smt_options_input(SmtOptions *o, uintptr_t owner, bool native_ready,
                           uint32_t held, uint32_t repeat) {
    if (!o->opened) return 0;
    if (!owner || owner != o->owner || !native_ready) {
        smt_options_close(o);
        return 0;
    }
    uint32_t fresh = held & ~o->previous_buttons;
    fresh |= repeat & held & (SMT_LEFT | SMT_RIGHT);
    o->previous_buttons = held;
    /* The native adapter owns the page for this complete frame, including its
     * closing B press. It must not forward that same press to difficulty. */
    uint32_t consumed = held & (SMT_SELECT | SMT_BACK | SMT_LEFT | SMT_RIGHT);
    if (fresh & SMT_BACK) {
        smt_options_close(o);
        return consumed;
    }
    unsigned direction = fresh & (SMT_LEFT | SMT_RIGHT);
    if (direction == SMT_LEFT || direction == SMT_RIGHT) {
        do {
            if (direction == SMT_RIGHT)
                o->selected = o->selected == SMT_MODE_COUNT - 1 ? SMT_ORIGINAL : o->selected + 1;
            else
                o->selected = o->selected == SMT_ORIGINAL ? SMT_MODE_COUNT - 1 : o->selected - 1;
        } while (o->automatic && !(o->backend.available_modes & (1u << o->selected)));
        o->result = SMT_APPLIED;
        if (o->automatic) apply(o);
        /* Manual selectors do not confirm a newly selected value in the same
         * frame. Automatic selectors apply the directional change directly. */
    } else if (fresh & SMT_SELECT) {
        apply(o);
    }
    return consumed;
}
