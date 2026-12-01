#include "options.h"
#include <assert.h>
#include <string.h>
#include <stdio.h>

typedef struct {
    unsigned waits, prepares, commits, discards, saves;
    bool busy, fail_prepare, fail_commit, fail_save;
    SmtMode committed, saved;
} Fixture;

static bool wait_renderer(void *u) { Fixture *f=u; ++f->waits; return !f->busy; }
static bool prepare(void *u, SmtMode mode, void **out) {
    Fixture *f=u; ++f->prepares; *out=(void *)(uintptr_t)(mode+1);
    return !f->fail_prepare;
}
static bool commit(void *u, void *candidate) {
    Fixture *f=u; ++f->commits;
    if(f->fail_commit) return false;
    f->committed=(SmtMode)((uintptr_t)candidate-1); return true;
}
static void discard(void *u, void *candidate) { assert(candidate); ++((Fixture *)u)->discards; }
static bool save(void *u, SmtMode mode) {
    Fixture *f=u; ++f->saves; if(f->fail_save) return false;
    f->saved=mode; return true;
}
static void press(SmtOptions *o, unsigned button) {
    assert(smt_options_input(o, 0x800000, true, button, 0) == button);
    smt_options_input(o, 0x800000, true, 0, 0);
}

int main(void) {
    Fixture f={0};
    SmtOptionsBackend b={&f, (1u<<SMT_ORIGINAL)|(1u<<SMT_HIGH_RES_2D),
                         wait_renderer, prepare, commit, discard, save};
    SmtOptions o;
    smt_options_init(&o, &b, SMT_ORIGINAL);
    assert(!smt_options_open(&o, 0, true, 0));
    assert(!smt_options_open(&o, 0x800000, false, 0));
    assert(smt_options_input(&o, 0x800000, true, SMT_SELECT, 0)==0);
    assert(smt_options_open(&o, 0x800000, true, SMT_RIGHT));
    smt_options_input(&o, 0x800000, true, SMT_RIGHT, 0);
    assert(o.selected==SMT_ORIGINAL); /* opening key is suppressed */
    smt_options_input(&o, 0x800000, true, 0, 0);
    press(&o, SMT_RIGHT);
    assert(!strcmp(smt_options_status(&o), "Unavailable"));
    press(&o, SMT_SELECT);
    assert(o.active==SMT_ORIGINAL && !f.waits && !f.prepares);
    press(&o, SMT_RIGHT);
    f.busy=true; press(&o, SMT_SELECT);
    assert(o.result==SMT_BUSY && !f.prepares && !f.saves);
    f.busy=false; f.fail_prepare=true; press(&o, SMT_SELECT);
    assert(o.active==SMT_ORIGINAL && f.discards==1 && !f.commits);
    f.fail_prepare=false; f.fail_commit=true; press(&o, SMT_SELECT);
    assert(o.active==SMT_ORIGINAL && f.discards==2 && !f.saves);
    f.fail_commit=false; f.fail_save=true; press(&o, SMT_SELECT);
    assert(o.active==SMT_HIGH_RES_2D && f.committed==SMT_HIGH_RES_2D && o.unsaved);
    unsigned builds=f.prepares;
    f.fail_save=false; press(&o, SMT_SELECT);
    assert(!o.unsaved && f.saved==SMT_HIGH_RES_2D && f.prepares==builds);
    press(&o, SMT_RIGHT);
    press(&o, SMT_BACK);
    assert(!o.opened && o.selected==o.active && f.prepares==builds);
    assert(smt_options_open(&o, 0x800000, true, 0));
    assert(smt_options_input(&o, 0x800100, true, SMT_SELECT, 0)==0);
    assert(!o.opened && f.prepares==builds); /* stale/replaced native menu */
    assert(smt_options_open(&o, 0x800000, true, 0));
    smt_options_input(&o, 0x800000, false, SMT_SELECT, 0);
    assert(!o.opened && f.prepares==builds); /* native closing state */
    assert(smt_options_open(&o, 0x800000, true, 0));
    smt_options_input(&o, 0x800000, true, SMT_RIGHT|SMT_SELECT, 0);
    assert(f.prepares==builds); /* no apply on a simultaneous selection */
    smt_options_input(&o, 0x800000, true, SMT_RIGHT|SMT_SELECT, SMT_SELECT);
    assert(f.prepares==builds); /* A never repeats */
    smt_options_input(&o, 0x800000, true, SMT_RIGHT, SMT_RIGHT);
    assert(o.selected==SMT_SUPERSAMPLE_3D);
    press(&o, SMT_BACK);
    /* Automatic selectors commit on direction and skip unsupported modes. */
    memset(&f,0,sizeof(f));
    smt_options_init(&o,&b,SMT_ORIGINAL);
    o.automatic=true;
    assert(smt_options_open(&o,0x800000,true,0));
    press(&o,SMT_RIGHT|SMT_SELECT);
    assert(o.selected==SMT_HIGH_RES_2D && o.active==o.selected && f.commits==1);
    press(&o,SMT_LEFT);
    assert(o.selected==SMT_ORIGINAL && o.active==o.selected && f.commits==2);
    press(&o,SMT_BACK);
    puts("PASS: settings ownership, mode gating, input suppression, renderer failures, save retry and automatic apply");
    return 0;
}
