/* EU native Settings page adapter. Persistent state lives after the original
 * 188-byte heap object, never in the executable's read-only code cave.
 * Entry points replace callers of the original routines, avoiding recursion.
 */
#include "options.h"
#include <stddef.h>

#ifndef SMT_INITIAL_MODE
#define SMT_INITIAL_MODE SMT_ORIGINAL
#endif

typedef struct {
    unsigned char original[188];
    SmtOptions display;
    bool custom;
} Settings;

/* The development linker resolves these to checked original EU addresses. */
extern void smt_game_settings_initialize(void);
extern void smt_game_settings_update(void);
extern void smt_game_settings_draw(int x, int y);
extern void smt_game_sprite(unsigned screen, unsigned group, unsigned sprite,
                            int x, int y, unsigned layer);
extern int smt_game_key(unsigned key, unsigned source);
extern int smt_game_text_width(const char *text, unsigned font);
extern void smt_game_display_mode_raw(unsigned mode, void *display);
extern void smt_output_width(unsigned width);
extern void smt_game_group(unsigned screen, unsigned group, unsigned item,
                           int x, int y, unsigned layer);
extern void smt_game_text(unsigned font, uint32_t color, const char *text,
                          float x, float y, float a, float b, float scale);

#ifdef SMT_FULL_SETTINGS
extern void smt_full_begin(unsigned,unsigned);
extern void smt_full_category(unsigned);
extern bool smt_full_update(unsigned);
extern void smt_full_draw(int,int);
extern void smt_full_draw_difficulty(int,int);
#endif

/* Build metadata is extracted from the ELF, never installed as runtime code. */
__attribute__((section(".smt_layout")))
const unsigned smt_settings_object_bytes = sizeof(Settings);
__attribute__((section(".smt_layout")))
const unsigned smt_settings_layout[] = {
    offsetof(Settings, display), offsetof(Settings, custom),
    offsetof(Settings, display) + offsetof(SmtOptions, opened),
    offsetof(Settings, display) + offsetof(SmtOptions, selected)
};

static Settings *owner(void) {
    return *(Settings *volatile *)0x43dc58;
}

/* Reserved tail of the game's final writable BSS page; the builder verifies
 * this lies after the declared BSS and before its mapped page boundary.
 * [mode, latest native AA request, latest native LCD request]. */
#define RENDER ((volatile unsigned *)0x4eff00)
#define TOP_AA (*(volatile unsigned char *)0x4e3be0)
__attribute__((noinline, externally_visible))
bool smt_renderer_apply(SmtMode mode) {
    if ((unsigned)mode >= SMT_MODE_COUNT) return false;
    if (!RENDER[0]) {
        RENDER[1] = TOP_AA;
        RENDER[2] = *(volatile unsigned *)0x4c63f4;
    }
    RENDER[0] = mode;
    bool wide = mode == SMT_HIGH_RES_2D;
    RENDER[3] = wide;
    unsigned width = wide ? 800 : 400;
    unsigned *state = (unsigned *)0x4e39e0;
    /* Retain every allocation and physical pointer. 800x240 and 400x480
     * require the same color/depth capacity. Output storage is sized at boot. */
    for (unsigned offset=0x88/4; offset<=0xc4/4; offset+=60/4) {
        state[offset+12] = wide ? 240 : 480;
        state[offset+13] = width;
        state[offset+14] = wide ? 0x500 : 0x501;
    }
    state[0x1c/4] = state[0x48/4] = width;
    smt_output_width(width);
    TOP_AA = mode ? mode >= SMT_SUPERSAMPLE_2D : RENDER[1];
    unsigned lcd = wide ? 0x701 : mode == 1 || mode == 3 ? 0x700 : RENDER[2];
    smt_game_display_mode_raw(lcd, (void *)0x4c6290);
    return true;
}

#ifndef SMT_FULL_SETTINGS
static unsigned buttons(void) {
    /* Use the same input service as the game's options screen. It chooses
     * the active input buffer and folds Circle Pad directions into D-pad keys. */
    return (smt_game_key(0, 2) ? SMT_SELECT : 0) |
           ((smt_game_key(1, 2) || smt_game_key(8, 2)) ? SMT_BACK : 0) |
           (smt_game_key(4, 2) ? SMT_LEFT : 0) |
           (smt_game_key(3, 2) ? SMT_RIGHT : 0);
}

#endif
static bool ready(Settings *s) {
    return s && *(unsigned *)(s->original + 0x64) == 1;
}

void smt_settings_begin(void) {
    smt_game_settings_initialize();
    Settings *s = owner();
    if (!s) return;
    smt_options_init(&s->display, 0, (SmtMode)RENDER[0]);
    s->custom = true;
#ifdef SMT_FULL_SETTINGS
    smt_full_begin(1,(unsigned)s);
#endif
}

#ifdef SMT_FULL_SETTINGS
void smt_settings_category_begin(unsigned category) {
    smt_settings_begin();
    smt_full_category(category);
}
#endif

void smt_settings_update(void) {
    Settings *s = owner();
    if (!s) {
        smt_game_settings_update();
        return;
    }
#ifdef SMT_FULL_SETTINGS
    if (!s->custom) {
        if (!ready(s)) {
            smt_game_settings_update();
            if (ready(s)) {
                smt_full_begin(1, (unsigned)s);
                smt_full_category(6);
                (void)smt_full_update((unsigned)s);
            }
            return;
        }
        if (smt_full_update((unsigned)s)) *(unsigned *)(s->original + 0x64) = 3;
        return;
    }
#else
    if (!s->custom) {
        smt_game_settings_update();
        return;
    }
#endif
    if (!ready(s)) {
        smt_game_settings_update();
#ifdef SMT_FULL_SETTINGS
        if(ready(s)) (void)smt_full_update((unsigned)s);
#endif
        return;
    }
#ifdef SMT_FULL_SETTINGS
    if(smt_full_update((unsigned)s)) *(unsigned *)(s->original+0x64)=3;
    return;
#else
    if (!s->display.opened)
        (void)smt_options_open(&s->display, (uintptr_t)s, true, buttons());
    else {
        unsigned held = buttons(), repeat = 0;
        if ((held & SMT_LEFT) && (smt_game_key(4, 0)))
            repeat |= SMT_LEFT;
        if ((held & SMT_RIGHT) && (smt_game_key(3, 0)))
            repeat |= SMT_RIGHT;
        (void)smt_options_input(&s->display, (uintptr_t)s, true, held, repeat);
        if (!s->display.opened) *(unsigned *)(s->original + 0x64) = 3;
    }
#endif
}

#ifndef SMT_FULL_SETTINGS
static void text(int x, int y, const char *value, uint32_t color) {
    /* Match the native difficulty text call's font and float arguments. */
    smt_game_text(2, color, value, (float)x, (float)y, 0.0f, 0.0f, 1.0f);
}

static void blend(unsigned state) {
    /* Same state-6 cache/callback used around the native Sound option field.
     * Its backdrop and frame use different blend functions. */
    unsigned *cache = (unsigned *)(*(char **)0x44ea00 + 0x12ac);
    cache[2 + cache[0]] = state;
    ((void (*)(unsigned))cache[7])(state);
    ((unsigned char *)cache)[24] = 0;
}

#endif
void smt_settings_draw(int x, int y) {
    Settings *s = owner();
    if (!s) {
        smt_game_settings_draw(x, y);
        return;
    }
#ifdef SMT_FULL_SETTINGS
    if (!s->custom) {
        smt_full_draw_difficulty(x, y);
        return;
    }
    smt_full_draw(x,y);
#else
    if (!s->custom) {
        smt_game_settings_draw(x, y);
        return;
    }
    /* Match the stock Sound/Difficulty option: a 260x52 field at (30,20),
     * its label on the first line, and a value between the native arrows. */
    /* Native Settings title: opaque black bar, divider and orange raster title.
     * This is the same title treatment used by Save and Play Log. */
    smt_game_group(2, 47, 13, x, y, 11);
    blend(0x16160000);
    smt_game_sprite(2, 47, 13, x + 30, y + 20, 11);
    blend(0x76760000);
    smt_game_group(2, 47, 1, x + 30, y + 20, 16);
    text(x + 36, y + 22, "Display", 0x72e027ff);
    /* Groups 4/6 also overlay the volume slider's Min/Max captions. */
    smt_game_sprite(2, 47, 52, x + 30, y + 20, 31);
    smt_game_sprite(2, 47, 56, x + 30, y + 20, 31);
    const char *label = smt_mode_label(s->display.selected);
    text(x + 160 - smt_game_text_width(label, 2) / 2, y + 48,
         label, 0x000000ff);
#endif
}
