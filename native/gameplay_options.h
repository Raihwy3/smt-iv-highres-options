#ifndef SMT_GAMEPLAY_OPTIONS_H
#define SMT_GAMEPLAY_OPTIONS_H
#include <stdint.h>
#define GAMEPLAY_FLAGS (*(volatile uint32_t *)0x4eff88)
#define BATTLE_PARTNER (*(volatile uint32_t *)0x4eff8c)
enum {
    GAMEPLAY_HAMA_MUDO = 1u,
    GAMEPLAY_SMIRK = 2u,
    GAMEPLAY_FREE_CHARON = 4u,
    GAMEPLAY_PASSIVE_ESTOMA = 8u,
    GAMEPLAY_STR_PHYS = 16u,
    GAMEPLAY_FAIR_TALK = 32u,
    GAMEPLAY_APP_COSTS = 64u,
    GAMEPLAY_ALL = 127u,
    GAMEPLAY_DIFF_SHIFT = 8u,
    GAMEPLAY_DIFF_MASK = 3u << 8u
};
enum { DIFF_ORIGINAL = 0, DIFF_WAR = 1, DIFF_APOCALYPSE = 2, DIFF_COUNT = 3 };
enum { PARTNER_AUTO = 0, PARTNER_JONATHAN = 1, PARTNER_WALTER = 2, PARTNER_ISABEAU = 3, PARTNER_NONE = 4, PARTNER_COUNT = 5 };
void smt_gameplay_apply(void);
void smt_battle_partner_hook(unsigned guest_id);
unsigned smt_charon_fee_hook(void);
void smt_estoma_body_hook(void *enemy, unsigned state);
unsigned smt_has_pierce_hook(void *unit, unsigned element);
unsigned smt_weak_strip_smirk(unsigned attacker_id, unsigned skill_type, unsigned hit_kind, void *ctx, unsigned defender_id);
void *smt_skill_exec(unsigned skill_id, void *ctx, unsigned attacker_id);
unsigned smt_is_phys_skill(unsigned skill_id);
float smt_heal_smirk_hook(unsigned caster_id, unsigned param);
unsigned smt_ailment_smirk_boost(void *ctx, unsigned attacker_id, unsigned ailment_id);
void *smt_diff_params_hook(void);
void *smt_talk_load_hook(const char *path);
int smt_partner_available(unsigned choice);
#endif
