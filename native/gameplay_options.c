/* Apocalypse-inspired Gameplay options:
 * - Hama/Mudo Damage: switches SkillData.tbb rows 48..57 in RAM between
 *   vanilla instant-kill (type=2, pwr=0) and Apocalypse Light/Dark damage
 *   (type=1, scaled to SMT IV's Agi=80/Agilao=140/Agidain=210 curve).
 * - Battle Partner: hooks set_battle_partner (0x3c86b8) to pick the chosen
 *   Samurai partner whenever they are currently traveling in your story party. */
#include "gameplay_options.h"
extern void *smt_table_handle(unsigned,unsigned);
extern void *smt_table_data(void *);
extern unsigned smt_table_count(void *);
extern void *smt_guest_state(void);
extern void smt_set_battle_partner_raw(unsigned);
extern void smt_clear_battle_partner_raw(void);
extern unsigned smt_charon_fee_raw(void);
extern void *smt_field_mgr(void);
extern void *smt_player_state(void);
extern void smt_enemy_set_state_raw(void *,unsigned);
extern unsigned smt_has_pierce_raw(void *,unsigned);
extern unsigned smt_roll_smirk_raw(unsigned,unsigned,unsigned);
extern void smt_set_smirk_raw(void *,unsigned,unsigned);
extern void *smt_get_skill_row_raw(unsigned);
extern void *smt_battle_unit_extra(void *,unsigned);
extern float smt_heal_mult_raw(unsigned,unsigned);
extern void *smt_file_load_raw(const char *);
extern void *smt_battle_ctx_raw(void);
extern unsigned smt_get_difficulty_raw(void);
extern const float smt_diff_table_raw[];

#define APP_COST_FLAG  (*(volatile uint32_t *)0x4eff38)
#define APP_COST_CACHE ((volatile uint8_t *)0x500640)

static const uint16_t hama_mudo_power[10]={100,170,100,160,220,100,170,100,160,220};
static const uint8_t hama_mudo_chance[10]={30,55,30,55,80,30,55,30,55,80};

__attribute__((noinline)) void smt_gameplay_apply(void) {
    void *handle=smt_table_handle(4,0);
    if(handle) {
        unsigned char *base=(unsigned char *)smt_table_data(handle);
        unsigned count=smt_table_count(handle);
        if(base && count>=58) {
            unsigned apoc=(GAMEPLAY_FLAGS & GAMEPLAY_HAMA_MUDO)!=0;
            for(unsigned i=0;i<10;i++) {
                unsigned char *row=base+(48u+i)*104u;
                if(apoc) {
                    row[35]=1;
                    *(uint16_t *)(row+44)=hama_mudo_power[i];
                    row[47]=0;
                    row[48]=0;
                } else {
                    row[35]=2;
                    *(uint16_t *)(row+44)=0;
                    row[47]=1;
                    row[48]=hama_mudo_chance[i];
                }
            }
        }
    }
    void *ah=smt_table_handle(13,0);
    if(ah) {
        unsigned char *ab=(unsigned char *)smt_table_data(ah);
        unsigned ac=smt_table_count(ah);
        if(ab && ac>0) {
            if(ac>92u)ac=92u;
            if(APP_COST_FLAG!=0x41505031u) {
                for(unsigned i=0;i<ac;i++) {
                    unsigned c=*(uint16_t *)(ab+i*64u+38u);
                    APP_COST_CACHE[i]=(uint8_t)(c>255u?255u:c);
                }
                APP_COST_FLAG=0x41505031u;
            }
            unsigned half=(GAMEPLAY_FLAGS & GAMEPLAY_APP_COSTS)!=0;
            for(unsigned i=0;i<ac;i++) {
                unsigned orig=APP_COST_CACHE[i];
                unsigned v=half?((orig+1u)>>1):orig;
                *(uint16_t *)(ab+i*64u+38u)=(uint16_t)v;
            }
        }
    }
}

static int partner_in_party(unsigned guest_id) {
    const unsigned char *state=(const unsigned char *)smt_guest_state();
    if(!state)return 0;
    const uint16_t *slots=(const uint16_t *)(state+0x60a);
    for(unsigned i=0;i<3;i++)if(slots[i]==guest_id)return 1;
    return 0;
}

__attribute__((noinline)) void smt_battle_partner_hook(unsigned guest_id) {
    smt_gameplay_apply();
    unsigned choice=BATTLE_PARTNER;
    if(choice==PARTNER_NONE && guest_id<=5) {
        smt_clear_battle_partner_raw();
        return;
    }
    if(choice>=PARTNER_JONATHAN && choice<=PARTNER_ISABEAU && guest_id<=5) {
        unsigned wanted=choice+2; /* 1->3 Jonathan, 2->4 Walter, 3->5 Isabeau */
        if(partner_in_party(wanted))guest_id=wanted;
    }
    smt_set_battle_partner_raw(guest_id);
}

__attribute__((noinline)) unsigned smt_charon_fee_hook(void) {
    if(GAMEPLAY_FLAGS & GAMEPLAY_FREE_CHARON)return 0;
    return smt_charon_fee_raw();
}

__attribute__((noinline)) void smt_estoma_body_hook(void *enemy, unsigned state) {
    smt_enemy_set_state_raw(enemy, state);
    if(!(GAMEPLAY_FLAGS & GAMEPLAY_PASSIVE_ESTOMA) || !enemy)return;
    const unsigned char *e=(const unsigned char *)enemy;
    if(e[0x50]!=0)return;
    const unsigned char *fm=(const unsigned char *)smt_field_mgr();
    const unsigned char *ps=(const unsigned char *)smt_player_state();
    if(!fm || !ps || *(const uint32_t *)(fm+0xdc0)==0)return;
    int etype=*(const int32_t *)(e+0x174);
    int elvl=*(const int32_t *)(e+0x170);
    int plvl=(int)ps[0x76];
    if(etype>0 && etype<11 && elvl<plvl)*(volatile uint8_t *)(0x49f91c+0x199)=1;
}

__attribute__((noinline)) unsigned smt_has_pierce_hook(void *unit, unsigned element) {
    if((GAMEPLAY_FLAGS & GAMEPLAY_SMIRK) && unit) {
        if((*(const uint16_t *)((const unsigned char *)unit+0x1c6) & 0x10u)!=0)return 1;
    }
    return smt_has_pierce_raw(unit, element);
}

__attribute__((noinline)) unsigned smt_weak_strip_smirk(
    unsigned attacker_id, unsigned skill_type, unsigned hit_kind, void *ctx, unsigned defender_id) {
    if((GAMEPLAY_FLAGS & GAMEPLAY_SMIRK) && hit_kind==2 && ctx)
        smt_set_smirk_raw(ctx, defender_id, 0);
    return smt_roll_smirk_raw(attacker_id, skill_type, hit_kind);
}

__attribute__((noinline)) void *smt_skill_exec(unsigned skill_id, void *ctx, unsigned attacker_id) {
    unsigned char *row=(unsigned char *)smt_get_skill_row_raw(skill_id);
    if(row && (GAMEPLAY_FLAGS & GAMEPLAY_HAMA_MUDO) && skill_id>=48 && skill_id<58) {
        unsigned idx=skill_id-48;
        void *extra=ctx?smt_battle_unit_extra(ctx,attacker_id):0;
        unsigned smirking=extra && ((*(const uint16_t *)((const unsigned char *)extra+0xfa) & 0x10u)!=0);
        row[35]=1;
        *(uint16_t *)(row+44)=hama_mudo_power[idx];
        row[47]=smirking?1:0;
        row[48]=smirking?hama_mudo_chance[idx]:0;
    }
    if((GAMEPLAY_FLAGS & GAMEPLAY_SMIRK) && skill_id==104 && ctx) {
        unsigned caster_party=(attacker_id<4u)?1u:0u;
        for(unsigned uid=0;uid<12u;uid++) {
            if(((uid<4u)?1u:0u)==caster_party)continue;
            void *ex=smt_battle_unit_extra(ctx,uid);
            if(ex && ((*(const uint16_t *)((const unsigned char *)ex+0xfa) & 0x10u)!=0))
                smt_set_smirk_raw(ctx,uid,0);
        }
    }
    return row;
}

__attribute__((noinline)) unsigned smt_is_phys_skill(unsigned skill_id) {
    if(!(GAMEPLAY_FLAGS & GAMEPLAY_STR_PHYS) || !skill_id)return 0;
    const unsigned char *row=(const unsigned char *)smt_get_skill_row_raw(skill_id);
    return (row && (row[41]>>4)==0)?1u:0u;
}

__attribute__((noinline)) float smt_heal_smirk_hook(unsigned caster_id, unsigned param) {
    float mult=smt_heal_mult_raw(caster_id, param);
    if(GAMEPLAY_FLAGS & GAMEPLAY_SMIRK) {
        void *ctx=smt_battle_ctx_raw();
        void *ex=ctx?smt_battle_unit_extra(ctx,caster_id):0;
        if(ex && ((*(const uint16_t *)((const unsigned char *)ex+0xfa) & 0x10u)!=0))
            mult*=1.5f;
    }
    return mult;
}

__attribute__((noinline)) unsigned smt_ailment_smirk_boost(void *ctx, unsigned attacker_id, unsigned ailment_id) {
    if(!(GAMEPLAY_FLAGS & GAMEPLAY_SMIRK) || ailment_id==1u || !ctx)return 0u;
    void *ex=smt_battle_unit_extra(ctx,attacker_id);
    return (ex && ((*(const uint16_t *)((const unsigned char *)ex+0xfa) & 0x10u)!=0))?1u:0u;
}

static const float diff_war[9]={0.70f,1.00f,1.30f,1.50f,0.25f,1.00f,1.30f,0.50f,1.00f};
static const float diff_apoc[9]={0.60f,0.90f,1.40f,1.50f,0.10f,1.00f,1.30f,0.50f,1.00f};

__attribute__((noinline)) void *smt_diff_params_hook(void) {
    unsigned mode=(GAMEPLAY_FLAGS>>GAMEPLAY_DIFF_SHIFT)&3u;
    if(mode==DIFF_WAR)return (void *)diff_war;
    if(mode==DIFF_APOCALYPSE)return (void *)diff_apoc;
    return (void *)(smt_diff_table_raw+smt_get_difficulty_raw()*9u);
}

__attribute__((noinline)) void *smt_talk_load_hook(const char *path) {
    unsigned char *buf=(unsigned char *)smt_file_load_raw(path);
    if(buf && (GAMEPLAY_FLAGS & GAMEPLAY_FAIR_TALK)) {
        int16_t *rates=(int16_t *)(buf+0x480);
        for(unsigned i=0;i<228u;i++) {
            if(rates[i]==50)rates[i]=85;
            else if(rates[i]==80)rates[i]=95;
        }
        int16_t *flee=(int16_t *)(buf+0xa10);
        flee[0]=5;flee[1]=5;
        int16_t *ambush=(int16_t *)(buf+0xa40);
        ambush[0]=0;ambush[1]=5;
    }
    return buf;
}

int smt_partner_available(unsigned choice) {
    if(choice==PARTNER_AUTO || choice==PARTNER_NONE)return 1;
    if(choice>=PARTNER_COUNT)return 0;
    return partner_in_party(choice+2);
}
