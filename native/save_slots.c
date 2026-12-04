/* 10 Save Slots (5 Pages x 2 Slots):
 * Page 1 (Slots 1-2) uses the vanilla 3DS savedata:/ archive untouched.
 * Pages 2-5 (Slots 3-10) store identical flat 128+body .sav files on SDMC
 * under /luma/titles/<TITLE_ID>/sdds4game03.sav .. sdds4game10.sav. */
#include <stdint.h>
typedef uint32_t U;
#define SAVE_PAGE (*(volatile U *)0x4eff3c)
#define SAVE_PAGES 5u
typedef struct {
    U cached;
    uint8_t valid[2];
    uint8_t prev_lr, _pad;
    uint8_t hdr[2][128];
} SaveCache;
/* Reuses the offline DLC browser scratch buffer (mutually exclusive screens). */
#define SAVE_CACHE ((volatile SaveCache *)0x500720)

extern volatile U *smt_ipc_buffer(void);
extern int smt_ipc_send(U);
extern void smt_ipc_close(U);
extern U smt_srv_open(U, U, U);
extern int smt_game_key(unsigned, unsigned);
extern void smt_menu_sound(unsigned);
extern void smt_game_text(unsigned, uint32_t, const char *, float, float, float, float, float);
extern int smt_game_text_width(const char *, unsigned);

extern int smt_save_exists_raw(unsigned, const char *);
extern int smt_save_read_raw(unsigned, const char *, void *, void *, unsigned);
extern int smt_save_write_raw(unsigned, const char *, const void *, const void *, unsigned);
extern int smt_save_check_raw(void *, const char *);
extern int smt_saveload_update_raw(void);
extern int smt_saveload_draw_raw(void);
extern void smt_bottom_bar_set(unsigned, unsigned, unsigned, unsigned);

static int send(U h) {
    int r = smt_ipc_send(h);
    return r < 0 ? r : (int)smt_ipc_buffer()[1];
}

__attribute__((noinline)) static void mem_copy(volatile uint8_t *dst, const volatile uint8_t *src, unsigned n) {
    for (unsigned i = 0; i < n; i++) dst[i] = src[i];
}

static unsigned parse_slot(const char *name) {
    if (name && name[9] >= '1' && name[9] <= '2') return (unsigned)(name[9] - '0');
    return 1u;
}

__attribute__((noinline)) static int sd_xfer(U file, U off, void *buf, U len, unsigned writing) {
    volatile U *c = smt_ipc_buffer();
    uint8_t *p = (uint8_t *)buf;
    while (len) {
        U chunk = len > 0x4000u ? 0x4000u : len;
        c[0] = writing ? 0x8030102u : 0x80200c2u;
        c[1] = off; c[2] = 0; c[3] = chunk;
        if (writing) { c[4] = 1; c[5] = (chunk << 4) | 10u; c[6] = (U)p; }
        else { c[4] = (chunk << 4) | 12u; c[5] = (U)p; }
        if (send(file) < 0 || c[2] != chunk) return 0;
        off += chunk; p += chunk; len -= chunk;
    }
    return 1;
}

/* Ensures /luma/titles/<TITLE_ID> exists on SDMC (needed on emulators where
 * mods live under load/mods/ rather than sdmc/luma/titles/). */
__attribute__((noinline)) void smt_ensure_luma_dir(U fs) {
    volatile U *c = smt_ipc_buffer();
    c[0] = 0x80c00c2; c[1] = 9; c[2] = 1; c[3] = 1;
    c[4] = (1u << 14) | 2u; c[5] = (U)"";
    if (send(fs) < 0) return;
    U alo = c[2], ahi = c[3];
    static const char base[] = "/luma/titles/0004000000141C00";
    static const uint8_t lens[3] = {5, 12, 29};
    char buf[30];
    for (unsigned i = 0; i < 3; i++) {
        unsigned n = lens[i];
        for (unsigned j = 0; j < n; j++) buf[j] = base[j];
        buf[n] = 0;
        c[0] = 0x8090182; c[1] = 0; c[2] = alo; c[3] = ahi;
        c[4] = 3; c[5] = n + 1; c[6] = 0;
        c[7] = ((n + 1) << 14) | 2u; c[8] = (U)buf;
        (void)send(fs);
    }
    c[0] = 0x80e0080; c[1] = alo; c[2] = ahi;
    (void)send(fs);
}

/* Transfers 128-byte header (offset 0) and optional body (offset 128) on SDMC.
 * If hdr == 0 && body == 0, performs an existence check only. Returns 1 on success. */
__attribute__((noinline)) static int sd_save_io(
    unsigned slot, void *hdr, void *body, U body_len, unsigned writing) {
    char path[46] = "/luma/titles/0004000000141C00/sdds4game00.sav";
    path[39] = (char)('0' + (slot / 10u));
    path[40] = (char)('0' + (slot % 10u));
    U fs = smt_srv_open(0x553a7366u, 0x524553u, 7u), file = 0;
    int ok = 0;
    volatile U *c = smt_ipc_buffer();
    if (!fs) return 0;
    c[0] = 0x8010002; c[1] = 0x20; c[2] = 0;
    if (send(fs) < 0) goto done;
    for (unsigned attempt = 0; attempt < 2; attempt++) {
        c[0] = 0x8030204; c[1] = 0; c[2] = 9; c[3] = 1; c[4] = 1; c[5] = 3;
        c[6] = sizeof(path); c[7] = writing ? 6u : 1u; c[8] = 0;
        c[9] = (1u << 14) | 0x802u; c[10] = (U)"";
        c[11] = (sizeof(path) << 14) | 2u; c[12] = (U)path;
        if (send(fs) >= 0) { file = c[3]; break; }
        if (!writing || attempt) goto done;
        smt_ensure_luma_dir(fs);
    }
    ok = 1;
    if (hdr && !sd_xfer(file, 0u, hdr, 128u, writing)) ok = 0;
    if (ok && body && body_len && !sd_xfer(file, 128u, body, body_len, writing)) ok = 0;
    c[0] = 0x8080000;
    if (send(file) < 0) ok = 0;
done:
    if (file) smt_ipc_close(file);
    smt_ipc_close(fs);
    return ok;
}

__attribute__((noinline)) int smt_save_exists_hook(unsigned archive, const char *name) {
    if (!SAVE_PAGE) return smt_save_exists_raw(archive, name);
    return sd_save_io(SAVE_PAGE * 2u + parse_slot(name), 0, 0, 0, 0);
}

__attribute__((noinline)) int smt_save_read_hook(
    unsigned archive, const char *name, void *hdr, void *body, unsigned body_len) {
    if (!SAVE_PAGE) return smt_save_read_raw(archive, name, hdr, body, body_len);
    return sd_save_io(SAVE_PAGE * 2u + parse_slot(name), hdr, body, body_len, 0) ? 1 : 0;
}

__attribute__((noinline)) int smt_save_write_hook(
    unsigned archive, const char *name, const void *hdr, const void *body, unsigned body_len) {
    if (!SAVE_PAGE) return smt_save_write_raw(archive, name, hdr, body, body_len);
    return sd_save_io(SAVE_PAGE * 2u + parse_slot(name), (void *)hdr, (void *)body, body_len, 1) ? 1 : 0;
}

__attribute__((noinline)) int smt_save_check_hook(void *ctx, const char *name) {
    if (!SAVE_PAGE) return smt_save_check_raw(ctx, name);
    return 0; /* 0 = success; 1 triggers error 6 */
}

__attribute__((noinline)) static void set_lr_buttons(unsigned on) {
    smt_bottom_bar_set(0, on ? 5u : 0u, on ? 9u : 0u, 1);
    smt_bottom_bar_set(1, on ? 6u : 0u, on ? 10u : 0u, 1);
}

__attribute__((noinline)) int smt_saveload_update_hook(void) {
    int res = smt_saveload_update_raw();
    unsigned char *ui = *(unsigned char **)(0x44de28 + 4);
    unsigned char *bar = *(unsigned char **)0x43da2c;
    if (!ui) {
        if (bar && bar[0x494] == 5) set_lr_buttons(0);
        return res;
    }
    U state = *(volatile U *)(ui + 8);
    if (state == 0u) {
        SAVE_PAGE = 0; SAVE_CACHE->cached = 0;
        return res;
    }
    if (state != 2u || ui[0x355]) {
        if (state > 2u && bar && bar[0x494] == 5) set_lr_buttons(0);
        return res;
    }
    if (bar && bar[0x494] != 5) set_lr_buttons(1);
    if (!SAVE_PAGE) {
        mem_copy(SAVE_CACHE->hdr[0], ui + 0x24c, 128u);
        mem_copy(SAVE_CACHE->hdr[1], ui + 0x2cc, 128u);
        SAVE_CACHE->valid[0] = ui[0x34c];
        SAVE_CACHE->valid[1] = ui[0x34d];
        SAVE_CACHE->cached = 1;
    }
    unsigned cur_lr = (smt_game_key(7, 2) ? 1u : 0u) | (smt_game_key(8, 2) ? 2u : 0u);
    unsigned fresh = cur_lr & ~SAVE_CACHE->prev_lr;
    SAVE_CACHE->prev_lr = (uint8_t)cur_lr;
    if (bar && bar[0x4be]) fresh |= 2u;     /* slot 0 [L] tapped */
    if (bar && bar[0x4be + 1]) fresh |= 1u; /* slot 1 [R] tapped */
    int delta = (fresh & 1u) ? 1 : (fresh & 2u) ? -1 : 0;
    if (!delta) return res;
    U page = SAVE_PAGE;
    if (delta < 0) page = page ? page - 1u : SAVE_PAGES - 1u;
    else page = (page + 1u < SAVE_PAGES) ? page + 1u : 0u;
    SAVE_PAGE = page;
    smt_menu_sound(0x100016c);
    if (!page && SAVE_CACHE->cached) {
        mem_copy(ui + 0x24c, SAVE_CACHE->hdr[0], 128u);
        mem_copy(ui + 0x2cc, SAVE_CACHE->hdr[1], 128u);
        ui[0x34c] = SAVE_CACHE->valid[0];
        ui[0x34d] = SAVE_CACHE->valid[1];
    } else {
        for (unsigned s = 0; s < 2u; s++) {
            uint8_t *dst = ui + 0x24c + s * 128u;
            if (sd_save_io(page * 2u + s + 1u, 0, dst, 128u, 0)) {
                ui[0x34c + s] = 1;
            } else {
                for (unsigned i = 0; i < 128u; i++) dst[i] = 0;
                ui[0x34c + s] = 0;
            }
        }
    }
    *(volatile U *)(ui + 24) = 0xffffffffu;
    return res;
}

__attribute__((noinline)) int smt_saveload_draw_hook(void) {
    int res = smt_saveload_draw_raw();
    unsigned char *ui = *(unsigned char **)(0x44de28 + 4);
    if (!ui || *(volatile U *)(ui + 8) < 2u) return res;
    U p = SAVE_PAGE < SAVE_PAGES ? SAVE_PAGE : 0u;
    char label[10] = "Page 1/5";
    label[5] = (char)('1' + p);
    int x = 312 - smt_game_text_width(label, 2);
    smt_game_text(2, 0xffffffffu, label, (float)x, 2.f, 0.f, 0.f, 1.f);
    return res;
}
