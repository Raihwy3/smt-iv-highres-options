#ifndef SMT_OPTIONS_H
#define SMT_OPTIONS_H

#include <stdbool.h>
#include <stdint.h>

typedef enum {
    SMT_ORIGINAL,
    SMT_NATIVE_2D,
    SMT_HIGH_RES_2D,
    SMT_SUPERSAMPLE_2D,
    SMT_SUPERSAMPLE_3D,
    SMT_MODE_COUNT
} SmtMode;

typedef enum {
    SMT_APPLIED,
    SMT_UNAVAILABLE,
    SMT_BUSY,
    SMT_FAILED,
    SMT_UNSAVED
} SmtOptionResult;

/* Normalized input from the native Settings adapter, not raw HID bit numbers. */
enum {
    SMT_SELECT = 1u << 0,
    SMT_BACK = 1u << 1,
    SMT_LEFT = 1u << 2,
    SMT_RIGHT = 1u << 3
};

typedef struct {
    void *user;
    uint32_t available_modes;
    /* Called only at a paused Settings frame. wait drains outstanding GPU work.
     * prepare must leave active surfaces alone and return a complete candidate.
     * commit owns the candidate on success; on failure active state stays intact.
     * discard owns failed candidates. save writes patch settings separately from
     * native difficulty/game saves, and must be safe to retry after failure. */
    bool (*wait)(void *user);
    bool (*prepare)(void *user, SmtMode mode, void **candidate);
    bool (*commit)(void *user, void *candidate);
    void (*discard)(void *user, void *candidate);
    bool (*save)(void *user, SmtMode mode);
} SmtOptionsBackend;

typedef struct {
    SmtOptionsBackend backend;
    SmtMode active, selected;
    SmtOptionResult result;
    uint32_t previous_buttons;
    uintptr_t owner;
    bool opened, unsaved, automatic;
} SmtOptions;

void smt_options_init(SmtOptions *options, const SmtOptionsBackend *backend, SmtMode active);
bool smt_options_open(SmtOptions *options, uintptr_t owner, bool native_ready,
                      uint32_t opening_buttons);
/* native_ready is true only in the verified native Settings interactive state.
 * A disappearing/closing/replaced owner closes the custom page without touching
 * native difficulty values or keeping the game artificially paused. */
uint32_t smt_options_input(SmtOptions *options, uintptr_t owner, bool native_ready,
                           uint32_t held, uint32_t repeat);
void smt_options_close(SmtOptions *options);
const char *smt_mode_label(SmtMode mode);
const char *smt_options_status(const SmtOptions *options);

#endif
