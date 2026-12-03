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
    GAMEPLAY_ALL = 15u
};
enum { PARTNER_AUTO = 0, PARTNER_JONATHAN = 1, PARTNER_WALTER = 2, PARTNER_ISABEAU = 3, PARTNER_COUNT = 4 };
void smt_gameplay_apply(void);
void smt_battle_partner_hook(unsigned guest_id);
unsigned smt_charon_fee_hook(void);
void smt_estoma_body_hook(void *enemy, unsigned state);
unsigned smt_has_pierce_hook(void *unit, unsigned element);
unsigned smt_weak_strip_smirk(unsigned attacker_id, unsigned skill_type, unsigned hit_kind, void *ctx, unsigned defender_id);
void *smt_skill_exec(unsigned skill_id, void *ctx, unsigned attacker_id);
int smt_partner_available(unsigned choice);
const char *smt_partner_help(void);
#endif
