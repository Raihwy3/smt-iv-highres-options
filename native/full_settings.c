/* Shared Burroughs/title Settings page using native fonts, config sprites,
 * audio conversions/state and the normal audio refresh/save-dirty path. */
#include "options.h"
#include <stdint.h>
#include "camera_options.h"
#include "gameplay_options.h"
#include "offline_addons.h"
#define RENDER (*(volatile unsigned *)0x4eff00)
#define LOOK (*(volatile unsigned *)0x4eff30)
#define AUDIO ((volatile unsigned char *)0x44e0f8)
#define FPS (*(volatile unsigned *)0x4eff84)
#define EFFECTS (*(volatile unsigned *)0x4eff80)
enum { ROW_DISPLAY,ROW_LOOK,ROW_BGM,ROW_SE,ROW_VOICE,ROW_GHOST,ROW_BLOOM,ROW_FPS,ROW_CAMERA,ROW_HAMA_MUDO=ROW_CAMERA+CAM_TOTAL,ROW_SMIRK,ROW_STR_PHYS,ROW_FAIR_TALK,ROW_APP_COSTS,ROW_ESTOMA,ROW_CHARON,ROW_DIFFICULTY,ROW_COUNT };
typedef struct {
    unsigned context,owner,row,first,previous,ready;
    int touch[3], origin_x,origin_y, touch_y;
    unsigned touch_count,swiping,section,parent_row;
} Page;
#define PAGE ((volatile Page *)0x4eff40)
_Static_assert(0x4eff40+sizeof(Page)<=0x4eff80,"Page overlaps effect flags");
extern bool smt_renderer_apply(SmtMode);
extern int smt_game_key(unsigned,unsigned);
extern int smt_native_held(unsigned);
extern void smt_game_sprite(unsigned,unsigned,unsigned,int,int,unsigned);
extern void smt_game_group(unsigned,unsigned,unsigned,int,int,unsigned);
extern void smt_game_text(unsigned,uint32_t,const char*,float,float,float,float,float);
extern int smt_game_text_width(const char*,unsigned);
extern void smt_game_help(const char*,unsigned);
extern unsigned smt_bgm_level(unsigned),smt_se_level(unsigned),smt_voice_level(unsigned);
extern unsigned smt_bgm_percent(unsigned),smt_se_percent(unsigned),smt_voice_percent(unsigned);
extern unsigned smt_se_secondary(unsigned);
extern void smt_audio_apply(void);
extern unsigned smt_bgm_current(void);
extern void smt_bgm_refresh(unsigned,unsigned,unsigned);
extern void smt_menu_sound(unsigned);
extern void smt_voice_stop(void);
extern unsigned smt_audio_time(void);
extern void smt_voice_play(unsigned,unsigned,unsigned,unsigned,float,float);
extern int smt_touch_create(int,int,int,int),smt_touch_state(int);
extern int smt_touch_x(void),smt_touch_y(void);
extern void smt_touch_pop(void);
extern void smt_audio_save(void);
extern void smt_preferences_flush(void);
extern void smt_audio_initialize_raw(void);
extern int smt_audio_update_raw(void);
extern void smt_game_animation(void*,unsigned,unsigned);
extern int smt_animation_x(void*),smt_animation_y(void*);
extern void smt_addon_layout_load(unsigned);
extern void *smt_addon_texture_load(unsigned,unsigned);
extern void *smt_native_layout(unsigned,unsigned);
extern void *smt_sprite_resource(unsigned,unsigned);
extern void smt_native_sprite_descriptor(void*,void*,void*);
extern void *smt_fcram_texture_load(unsigned,unsigned);
extern void smt_free_buf(void*);
extern void smt_free_tex(void*);
extern void smt_camp_top_flush_raw(void*);
extern void smt_bottom_bar_set(unsigned,unsigned,unsigned,unsigned);
extern unsigned smt_get_difficulty_raw(void);
extern void smt_set_difficulty_raw(unsigned);
#define LOADED_PORTRAIT (*(volatile unsigned *)0x4eff34)
/* Root Settings is a command submenu. Only its four category entries
 * open option pages; option IDs remain independent of page row indices. */
static const char *const sections[]={"Settings","Graphics","Controls","Audio","Gameplay","Partner","Difficulty"};
static const char *const section_help[]={"Graphics options.","Camera and buttons.","Audio options.","Apocalypse combat and QoL options."};
static unsigned partner_choice_for_row(unsigned r) {
    return r<3?r+1:1;
}
static unsigned row_count(void) {
    return PAGE->section==0?4:PAGE->section==1?4:PAGE->section==2?12:PAGE->section==3?3:PAGE->section==4?7:PAGE->section==5?3:1;
}
static unsigned option_row(unsigned index) {
    if(PAGE->section==6)return ROW_DIFFICULTY;
    static const unsigned graphics[]={ROW_DISPLAY,ROW_FPS,ROW_GHOST,ROW_BLOOM};
    if(PAGE->section==1)return graphics[index];
    static const unsigned controls[]={ROW_LOOK,ROW_CAMERA+CAM_VERTICAL,ROW_CAMERA+CAM_INVERT_X,
        ROW_CAMERA+CAM_VSPEED,ROW_CAMERA+CAM_UP_LIMIT,ROW_CAMERA+CAM_DOWN_LIMIT,
        ROW_CAMERA+CAM_LR_RESET,ROW_CAMERA+CAM_ZL,ROW_CAMERA+CAM_ZR,ROW_CAMERA+CAM_L,ROW_CAMERA+CAM_R,
        ROW_CAMERA+CAM_GYRO_INV};
    if(PAGE->section==2)return controls[index];
    static const unsigned gameplay[]={ROW_HAMA_MUDO,ROW_SMIRK,ROW_STR_PHYS,ROW_FAIR_TALK,ROW_APP_COSTS,ROW_ESTOMA,ROW_CHARON};
    if(PAGE->section==4)return gameplay[index];
    return ROW_BGM+index;
}
static const unsigned percentages[]={50,75,100,125,150,175,200};
static const char *const speeds[]={"50%","75%","100%","125%","150%","175%","200%"};
static const char *const camera_labels[]={"Vertical Camera","Invert Camera","Invert Camera","Vertical Sensitivity",
    "Look Up Limit","Look Down Limit","Reset Tilt with L+R","ZL Function","ZR Function","L Function","R Function","Invert Gyro"};
static const char *const camera_help[]={"Enable vertical camera.","Reverse camera axes.",
    "Reverse camera axes.","Adjust vertical speed.","Set the upward limit.","Set the downward limit.",
    "Reset tilt with L+R.","Choose a ZL action.","Choose a ZR action.","Choose an L action.","Choose an R action.","Reverse gyro look axes."};
static const unsigned camera_defaults[]={0,0,0,2,1,3,0,ACTION_GYRO,ACTION_ATTACK,ACTION_CAM_LEFT,ACTION_CAM_RIGHT,0};
static const char *camera_value(unsigned option) {
    unsigned value=smt_camera_option(option);
    static const char *const inversion[]={"Off","X","Y","X+Y"};
    if(option==CAM_INVERT_X)return inversion[value | (smt_camera_option(CAM_INVERT_Y)<<1)];
    if(option==CAM_GYRO_INV)return inversion[value&3];
    static const char *const up[]={"10 deg","20 deg","30 deg","40 deg"};
    static const char *const down[]={"10 deg","20 deg","30 deg","35 deg","40 deg"};
    static const char *const actions[]={"Off","Attack","Menu","Camera Reset","Gyro Look","Camera Left","Camera Right"};
    if(option==CAM_VSPEED)return speeds[value];
    if(option==CAM_UP_LIMIT)return up[value];
    if(option==CAM_DOWN_LIMIT)return down[value];
    if(option>=CAM_ZL)return actions[value];
    return (option==CAM_VERTICAL || option==CAM_LR_RESET)?(value?"Off":"On"):(value?"On":"Off");
}
static unsigned sensitivity(void) {
    for(unsigned i=0;i<7;i++) if(LOOK==percentages[i]) return i;
    return 2;
}
float smt_look_gain(void) {
    static const float gains[]={.5f,.75f,1.f,1.25f,1.5f,1.75f,2.f};
    int x=*(volatile int *)0x4eff28;
    if((x>=-40 && x<=40) || smt_native_held(7) || smt_native_held(8)) return 1.f;
    return gains[sensitivity()];
}
static unsigned buttons(void) {
    unsigned result=0;
    /* Query the same native mapper/repeat service as the existing page. */
    const unsigned keys[]={0,1,8,4,3,5,6,9,7,10};
    const unsigned bits[]={1,2,2,4,8,16,32,64,256,1024};
    for(unsigned i=0;i<10;i++) if(smt_game_key(keys[i],2)) {
        if(PAGE->section==5 && i==2) result|=512;
        else if(PAGE->section==5 || i<8) result|=bits[i];
    }
    return result;
}
static const char *audio_text(unsigned channel,bool help) {
    static const char *const labels[]={"BGM Volume","SE Volume","Voice Volume"};
    static const char *const descriptions[]={"Adjust music volume.",
        "Adjust effects volume.","Adjust voice volume."};
    return help?descriptions[channel]:labels[channel];
}
static const uint8_t gameplay_bits[7]={
    GAMEPLAY_HAMA_MUDO,GAMEPLAY_SMIRK,GAMEPLAY_STR_PHYS,
    GAMEPLAY_FAIR_TALK,GAMEPLAY_APP_COSTS,GAMEPLAY_PASSIVE_ESTOMA,GAMEPLAY_FREE_CHARON
};
static const char *const gameplay_labels[8]={
    "Hama / Mudo","Smirk","Strength Phys",
    "Negotiation","App Costs","Passive Estoma","Free Charon Revive","Difficulty"
};
static const char *const gameplay_on[7]={
    "Apocalypse","Apocalypse","Apocalypse","Apocalypse","Apocalypse","On","On"
};
static const char *const gameplay_off[7]={
    "Original","Original","Original","Original","Original","Off","Off"
};
static const char *const diff_labels[5]={"Fellow","Prentice","Master","War","Apocalypse"};
static const char *const diff_help[5]={
    "Easier battles and lower costs.",
    "Standard SMT IV difficulty.",
    "Harder battles; 3x Compendium cost.",
    "IV:A War: 0.7x dmg, 1.3x taken, 1x cost.",
    "IV:A Apoc: 0.6x dmg, 0.9x hit, 1.4x taken."
};
static unsigned diff_index(void) {
    unsigned ov=(GAMEPLAY_FLAGS>>GAMEPLAY_DIFF_SHIFT)&3u;
    if(ov==DIFF_WAR)return 3u;
    if(ov==DIFF_APOCALYPSE)return 4u;
    unsigned n=smt_get_difficulty_raw();
    return n==1u?0u:n==2u?2u:1u;
}
static void set_diff_index(unsigned idx) {
    if(idx>=5u)idx=1u;
    if(idx<3u) {
        static const uint8_t native_id[3]={1u,0u,2u};
        smt_set_difficulty_raw(native_id[idx]);
        GAMEPLAY_FLAGS&=~GAMEPLAY_DIFF_MASK;
    } else {
        unsigned ov=(idx==3u)?DIFF_WAR:DIFF_APOCALYPSE;
        GAMEPLAY_FLAGS=(GAMEPLAY_FLAGS&~GAMEPLAY_DIFF_MASK)|(ov<<GAMEPLAY_DIFF_SHIFT);
    }
}
static const char *const gameplay_help[7]={
    "Deals Light/Dark damage; Smirk adds IK.",
    "Pierce, +50% heal/ailment; Weak/Dekaja strip.",
    "Physical skills scale with Strength.",
    "Higher recruit odds; fewer ambushes.",
    "Halves Gauntlet App Point costs.",
    "Estoma repels weaker foes on touch.",
    "Revive at River Styx for 0 Macca."
};
static void description(void) {
    static const char *const help[]={"Select a display mode.",
        "Adjust horizontal speed."};
    if(PAGE->section==6) {
        smt_game_help(diff_help[diff_index()],0x323232ff);
        return;
    }
    if(PAGE->section==5) {
        static const char *const phelp[3]={
            "Lawful Samurai. Ice, Force, Support.",
            "Chaotic Samurai. Fire, Phys, Debuff.",
            "Neutral Samurai. Ice, Elec, Healing."
        };
        unsigned r=PAGE->row<3?PAGE->row:0;
        const char *msg=smt_partner_available(partner_choice_for_row(r))?phelp[r]:"No partner in this slot.";
        smt_game_help(msg,0x323232ff);
        return;
    }
    unsigned row=PAGE->section?option_row(PAGE->row):0;
    const char *value=!PAGE->section?section_help[PAGE->row]:
        row>=ROW_HAMA_MUDO?gameplay_help[row-ROW_HAMA_MUDO]:
        row>=ROW_CAMERA?camera_help[row-ROW_CAMERA]:row<ROW_BGM?help[row]:row<=ROW_VOICE?
        audio_text(row-ROW_BGM,true):row==ROW_GHOST?
        "Toggle ghosting.":row==ROW_BLOOM?"Toggle bloom.":"Select 30 or 60 FPS.";
    smt_game_help(value,0x323232ff);
}
static void unload_portrait(void) {
    unsigned prev=LOADED_PORTRAIT;
    if(prev>=1 && prev<=PARTNER_ISABEAU) {
        void **res=(void **)smt_sprite_resource(3,1000*(prev-1));
        if(res) {
            if(res[3]){smt_free_buf(res[3]);res[3]=0;}
            if(res[2]){smt_free_tex(res[2]);res[2]=0;}
            res[4]=0;
        }
    }
    LOADED_PORTRAIT=0;
}
static void sync_portrait(void) {
    unsigned want=(PAGE->section==5)?partner_choice_for_row(PAGE->row):0;
    if(want>PARTNER_ISABEAU || !smt_partner_available(want))want=0;
    if(want==LOADED_PORTRAIT)return;
    unload_portrait();
    if(want>=1 && want<=PARTNER_ISABEAU) {
        void *res=smt_sprite_resource(3,1000*(want-1));
        if(res && !((void **)res)[2])(void)smt_fcram_texture_load(3,want-1);
        LOADED_PORTRAIT=want;
    }
}
void smt_full_category(unsigned category) {
    PAGE->section=category;
    if(category==5) {
        unsigned cur=BATTLE_PARTNER<PARTNER_COUNT?BATTLE_PARTNER:0;
        PAGE->row=(cur>=1 && cur<=3)?cur-1:0;
        PAGE->first=0;
    }
}
void smt_full_begin(unsigned context,unsigned owner) {
    PAGE->context=context; PAGE->owner=owner;
    PAGE->row=PAGE->first=PAGE->previous=PAGE->ready=0;
    PAGE->touch_count=PAGE->swiping=PAGE->section=PAGE->parent_row=0;
    PAGE->origin_x=PAGE->origin_y=0;
    for(unsigned i=0;i<3;i++) PAGE->touch[i]=-1;
}
static unsigned level(unsigned channel) {
    unsigned percent=AUDIO[channel];
    return channel==0?smt_bgm_level(percent):channel==1?smt_se_level(percent):smt_voice_level(percent);
}
/* Share the native audio bar/knob and touch drag with camera ranges.
 * Slider values are discrete indices; the renderer keeps the actual units. */
static unsigned slider_count(unsigned row) {
    if(row>=ROW_BGM && row<=ROW_VOICE)return 11;
    if(row==ROW_LOOK)return 7;
    if(row==ROW_CAMERA+CAM_VSPEED || row==ROW_CAMERA+CAM_UP_LIMIT || row==ROW_CAMERA+CAM_DOWN_LIMIT)
        return smt_camera_choices(row-ROW_CAMERA);
    return 0;
}
static unsigned slider_value(unsigned row) {
    return row==ROW_LOOK?sensitivity():row>=ROW_CAMERA?smt_camera_option(row-ROW_CAMERA):level(row-ROW_BGM);
}
static unsigned slider_offset(unsigned row) {
    unsigned steps=slider_count(row)-1,value=slider_value(row)*110+steps/2,offset=0;
    while(value>=steps){value-=steps;offset++;}
    return offset;
}
static void volume(unsigned channel,unsigned value) {
    unsigned percent=channel==0?smt_bgm_percent(value):channel==1?smt_se_percent(value):smt_voice_percent(value);
    AUDIO[channel]=(unsigned char)percent;
    if(channel==1) AUDIO[3]=(unsigned char)smt_se_secondary(value);
    AUDIO[4]=1; /* Same native configuration-save dirty flag as Sound. */
    unsigned *audio=*(unsigned **)0x44e2d0;
    if(audio) audio[10+channel]=value;
    smt_audio_apply();
    /* Native Sound refreshes both already-playing BGM handles after changing
     * the cached channel volumes. The setters alone affect future playback. */
    for(unsigned i=0;i<2;i++) smt_bgm_refresh(i,smt_bgm_current(),1);
}
static void changed(unsigned row) {
    if(row==ROW_VOICE) {
        smt_voice_stop();
        smt_voice_play(0,0x2712,smt_audio_time(),2,.707f,.707f);
    } else smt_menu_sound(0x100016d);
}
static void select_row(unsigned row) {
    if(row==PAGE->row) return;
    PAGE->row=row;
    if(PAGE->section!=5) {
        if(row<PAGE->first) PAGE->first=row;
        if(row>=PAGE->first+3) PAGE->first=row-2;
    }
    description();smt_menu_sound(0x100016c);
}
static void touch_end(void) {
    for(int i=2;i>=0;i--) if(PAGE->touch[i]>=0) {
        smt_touch_pop();PAGE->touch[i]=-1;
    }
}
/* Native registry owns hit testing/press state; one content target permits
 * dragging a volume bar and vertical swipes without overlapping row targets. */
static unsigned touch_input(int *direct) {
    unsigned state=PAGE->touch[0]<0?0:(unsigned)smt_touch_state(PAGE->touch[0]);
    /* The title's category chooser is a compact native title list, not three
     * option cards. Its touch rows follow the same 27px title spacing. */
    if(PAGE->context==2 && !PAGE->section) {
        int y=smt_touch_y()-PAGE->origin_y-51;
        if(state==6) {
            bool activate=PAGE->touch_count && y>=0 && y<108;
            PAGE->touch_count=0;
            if(!activate)return 0;
            select_row(y<27?0:y<54?1:y<81?2:3);return 256;
        }
        if(state==1 || state==2) {
            PAGE->touch_count++;
            if(y>=0 && y<108)select_row(y<27?0:y<54?1:y<81?2:3);
        } else PAGE->touch_count=0;
        return 0;
    }
    if(PAGE->section==5 && state==6) {
        bool activate=PAGE->touch_count && !PAGE->swiping;
        int tx=smt_touch_x()-PAGE->origin_x-3;
        int ty=smt_touch_y()-PAGE->origin_y-14;
        PAGE->touch_count=PAGE->swiping=0;
        if(!activate || tx<0 || ty<0 || ty>=44)return 0;
        unsigned slot=0;
        while(tx>=79){tx-=79;slot++;}
        if(slot>=3)return 0;
        select_row(slot);return 1;
    }
    if(!PAGE->section && state==6) {
        bool activate=PAGE->touch_count && !PAGE->swiping;
        int y=smt_touch_y()-PAGE->origin_y-20;
        PAGE->touch_count=PAGE->swiping=0;
        if(!activate || y<0 || y>=168)return 0;
        unsigned slot=y<56?0:y<112?1:2;
        if(PAGE->first+slot>=row_count())return 0;
        select_row(PAGE->first+slot);return 256;
    }
    if(state!=1 && state!=2) { PAGE->touch_count=PAGE->swiping=0;return 0; }
    int x=smt_touch_x()-PAGE->origin_x,y=smt_touch_y()-PAGE->origin_y;
    bool first=PAGE->touch_count==0;
    if(first) { PAGE->swiping=0;PAGE->touch_y=y; }
    PAGE->touch_count++;
    int dy=y-PAGE->touch_y;
    if(dy>=28 || dy<=-28) {
        unsigned first=PAGE->first;
        if(dy<0 && first<row_count()-3) first++;
        if(dy>0 && first>0) first--;
        unsigned row=PAGE->row+first-PAGE->first;
        PAGE->first=first;select_row(row);
        PAGE->touch_y=y;PAGE->swiping=1;
    }
    if(PAGE->swiping || y<20 || y>=188) return 0;
    unsigned slot=0;
    int within=y-20;
    while(within>=56) { within-=56;slot++; }
    if(slot>2) return 0;
    if(first) select_row(PAGE->first+slot);
    if(!PAGE->section || PAGE->section==5 || PAGE->row!=PAGE->first+slot || within<24) return 0;
    unsigned row=option_row(PAGE->row);
    unsigned count=slider_count(row);
    if(x>=103 && x<=219 && count) {
        int value=0,offset=(x-103)*(int)(count-1)+55;
        while(offset>=110) { offset-=110;value++; }
        if(value>(int)count-1) value=(int)count-1;
        *direct=value;return 128;
    }
    if(PAGE->touch_count!=1 && (PAGE->touch_count<12 || (PAGE->touch_count&3))) return 0;
    return x>=67 && x<103?4:x>=219 && x<253?8:0;
}
/* Returns true when native menu ownership should enter its closing state. */
bool smt_full_update(unsigned owner) {
    unsigned held=buttons();
    if(PAGE->owner!=owner) return true;
    if(!PAGE->ready) {
        PAGE->ready=1;PAGE->previous=held;description();
        if(PAGE->section==5)sync_portrait();
        int x=PAGE->origin_x,y=PAGE->origin_y;
        PAGE->touch[0]=PAGE->context==2 && !PAGE->section?
            smt_touch_create(x,y+51,320,108):PAGE->section==5?
            smt_touch_create(x,y+12,320,44):smt_touch_create(x+30,y+20,260,168);
        return false;
    }
    unsigned fresh=held & ~PAGE->previous;
    PAGE->previous=held;
    const unsigned keys[]={4,3,5,6};
    const unsigned bits[]={4,8,16,32};
    for(unsigned i=0;i<4;i++) if((held&bits[i]) && smt_game_key(keys[i],0)) fresh|=bits[i];
    int direct=-1;
    fresh|=touch_input(&direct);
    if(fresh&2) {
        smt_preferences_flush();
        if(PAGE->section && PAGE->context==2) {
            if(PAGE->section==3)smt_audio_save();
            PAGE->section=0;PAGE->row=PAGE->parent_row;PAGE->first=0;
            touch_end();PAGE->ready=0;
            PAGE->touch_count=PAGE->swiping=0;
            description();smt_menu_sound(0x100016e);return false;
        }
        if(PAGE->section==5 && *(char **)0x43da2c) {
            smt_bottom_bar_set(2,0,0,1);
            smt_bottom_bar_set(3,0,0,1);
        }
        touch_end();unload_portrait();smt_audio_save();smt_menu_sound(0x100016e);PAGE->ready=0;return true;
    }
    unsigned vertical=fresh&48;
    if(vertical==16) select_row(PAGE->row?PAGE->row-1:row_count()-1);
    if(vertical==32) select_row(PAGE->row==row_count()-1?0:PAGE->row+1);
    if(vertical) return false;
    if(!PAGE->section) {
        if(fresh&(1|256)) {
            PAGE->parent_row=PAGE->row;PAGE->section=PAGE->row+1;
            if(PAGE->context==2){touch_end();PAGE->ready=0;}
            PAGE->row=PAGE->first=0;PAGE->touch_count=PAGE->swiping=0;
            description();smt_menu_sound(0x100016d);
        }
        return false;
    }
    if(PAGE->section==5) {
        unsigned horiz=fresh&12;
        if(horiz==4) select_row(PAGE->row?PAGE->row-1:2);
        if(horiz==8) select_row(PAGE->row==2?0:PAGE->row+1);
        sync_portrait();
        if(fresh&(256|512)) {
            PAGE->first^=1;
            smt_menu_sound(0x100016c);
            return false;
        }
        if(fresh&1024) {
            BATTLE_PARTNER=PARTNER_NONE;
            description();smt_menu_sound(0x100016d);
        } else if(fresh&64) {
            BATTLE_PARTNER=PARTNER_AUTO;
            description();smt_menu_sound(0x100016d);
        } else if(fresh&1) {
            unsigned next=partner_choice_for_row(PAGE->row);
            if(!smt_partner_available(next)) { smt_menu_sound(0x100016f); return false; }
            BATTLE_PARTNER=next;
            description();smt_menu_sound(0x100016d);
        }
        return false;
    }
    unsigned dir=fresh&12;
    bool reset=(fresh&64)!=0;
    if(dir!=4 && dir!=8 && !reset && direct<0) return false;
    unsigned row=option_row(PAGE->row);
    if(row==0) {
        unsigned mode=RENDER;
        mode=reset?0:dir==8?(mode==4?0:mode+1):(mode?mode-1:4);
        if(mode!=RENDER) { (void)smt_renderer_apply((SmtMode)mode);changed(row); }
    } else if(row==ROW_LOOK) {
        unsigned index=sensitivity();
        unsigned next=direct>=0?(unsigned)direct:reset?2:dir==8?(index<6?index+1:6):(index?index-1:0);
        if(next!=index) { LOOK=percentages[next];changed(row); }
    } else if(row==ROW_FPS) {
        unsigned next=reset?0:FPS^1;
        if(next!=FPS) { FPS=next;changed(row); }
    } else if(row==ROW_DIFFICULTY) {
        unsigned cur=diff_index();
        unsigned next=reset?1u:dir==8?(cur+1u>=5u?0u:cur+1u):(cur?cur-1u:4u);
        if(next!=cur) {
            set_diff_index(next);
            description();
            changed(row);
        }
    } else if(row>=ROW_HAMA_MUDO && row<=ROW_CHARON) {
        unsigned mask=gameplay_bits[row-ROW_HAMA_MUDO];
        unsigned next=reset?(GAMEPLAY_FLAGS&~mask):(GAMEPLAY_FLAGS^mask);
        if(next!=GAMEPLAY_FLAGS) {
            GAMEPLAY_FLAGS=next;
            if(row==ROW_HAMA_MUDO || row==ROW_APP_COSTS)smt_gameplay_apply();
            changed(row);
        }
    } else if(row>=ROW_CAMERA) {
        unsigned option=row-ROW_CAMERA,count=smt_camera_choices(option),value=smt_camera_option(option);
        if(option==CAM_INVERT_X) {
            value|=smt_camera_option(CAM_INVERT_Y)<<1;
            unsigned next=reset?0:dir==8?((value+1)&3):((value+3)&3);
            if(next!=value) {
                smt_camera_set_option(CAM_INVERT_X,next&1);
                smt_camera_set_option(CAM_INVERT_Y,next>>1);changed(row);
            }
            return false;
        }
        bool bounded=option==CAM_VSPEED || option==CAM_UP_LIMIT || option==CAM_DOWN_LIMIT;
        unsigned next=direct>=0?(unsigned)direct:reset?camera_defaults[option]:dir==8?(value+1<count?value+1:bounded?value:0):(value?value-1:bounded?0:count-1);
        if(next!=value) { smt_camera_set_option(option,next);changed(row); }
    } else if(row>=ROW_GHOST) {
        unsigned mask=row==ROW_GHOST?1:2;
        unsigned next=reset?EFFECTS&~mask:EFFECTS^mask;
        if(next!=EFFECTS) { EFFECTS=next;changed(row); }
    } else {
        unsigned channel=row-ROW_BGM,value=level(channel);
        unsigned next=direct>=0?(unsigned)direct:reset?8:dir==8?(value<10?value+1:10):(value?value-1:0);
        if(next!=value) { volume(channel,next);changed(row); }
    }
    return false;
}
__attribute__((noinline)) static void text(int x,int y,const char *label,unsigned color) {
    smt_game_text(2,color,label,(float)x,(float)y,0,0,1);
}
static void blend(unsigned state) {
    unsigned *cache=(unsigned *)(*(char **)0x44ea00+0x12ac);
    cache[2+cache[0]]=state;
    ((void(*)(unsigned))cache[7])(state);((unsigned char*)cache)[24]=0;
}
/* Match the title's own New Game/Load Game drawing at 0x2ca7fc: commonbg
 * group 1, group 2 selection, Rodin font 4, centered in its 168px text area.
 * No config cards, volume bars, icons or min/max arrows belong to this list. */
static void title_categories(int x,int y) {
    smt_game_group(2,17,1,x,y,0);
    for(unsigned i=0;i<4;i++) {
        int row_y=y+51+27*(int)i;
        if(i==PAGE->row)smt_game_group(2,17,2,x,row_y,2);
        const char *label=sections[i+1];
        /* Native title drawing truncates the centered position to a whole
         * pixel. Graphics is 57px wide: a half-pixel origin blurred it. */
        int tx=x+76+(168-smt_game_text_width(label,4))/2;
        smt_game_text(4,i==PAGE->row?0x72e027ff:0x000000ff,label,(float)tx,(float)(row_y+5),0,0,1);
    }
}
__attribute__((noinline)) static void draw_quad(unsigned bank,unsigned id,unsigned uv,unsigned wh,int x,int y,unsigned dw,unsigned dh,unsigned layer,unsigned mode) {
    const unsigned char *base=smt_native_layout(bank==3?29:bank,bank==3?73:id);
    void *res=smt_sprite_resource(bank,id);
    if(!base || !res || (bank==3 && !((void **)res)[2]))return;
    const unsigned char *src=*(const unsigned char **)(base+12);
    if(!src)return;
    unsigned char d[20],p[80];unsigned o[16];
    for(unsigned i=0;i<20;i++)d[i]=base[i];
    for(unsigned i=0;i<80;i++)p[i]=src[i];
    for(unsigned i=0;i<16;i++)o[i]=0;
    if(wh) { *(uint16_t *)(d+0)=(uint16_t)(uv&0xffff);*(uint16_t *)(d+2)=(uint16_t)(uv>>16);*(uint16_t *)(d+4)=(uint16_t)(wh&0xffff);*(uint16_t *)(d+6)=(uint16_t)(wh>>16); }
    *(short *)(d+8)=0;*(short *)(d+10)=0;
    *(void **)(d+12)=p;
    *(uint16_t *)(p+0)=(uint16_t)dw;*(uint16_t *)(p+2)=(uint16_t)dh;
    if(mode!=2) {
        uint32_t c=mode?0x3f800000u:0u;
        uint32_t a=(mode==3)?0x3f0ccccdu:0x3f800000u;
        for(unsigned i=0;i<4;i++) {
            ((uint32_t *)p)[4+i*4+0]=c;((uint32_t *)p)[4+i*4+1]=c;
            ((uint32_t *)p)[4+i*4+2]=c;((uint32_t *)p)[4+i*4+3]=a;
        }
    }
    o[0]=2|0x8000;o[1]=(unsigned)x;o[2]=(unsigned)y;o[3]=layer;o[5]=dw;o[6]=dh;o[11]=0x10001;
    smt_native_sprite_descriptor(res,d,o);
}
static void draw_partner_portrait(unsigned choice,int x,int y,unsigned w,unsigned h,unsigned layer) {
    if(!choice || choice>=PARTNER_COUNT || choice!=LOADED_PORTRAIT)return;
    draw_quad(3,1000*(choice-1),0,256|(256u<<16),x,y,w,h,layer,1);
}
static const char *const partner_names[3]={"Jonathan","Walter","Isabeau"};
static const char *const partner_titles[3]={"Lawful Samurai","Chaotic Samurai","Neutral Samurai"};
static const char *const partner_roles[3]={"Ice / Force / Support","Fire / Phys / Debuffs","Balanced / Healing"};
extern void *smt_player_state(void);
static unsigned fmt_u(char *out,unsigned v) {
    char rev[8];unsigned n=0,at=0;
    do { unsigned q=0; while(v>=10u){v-=10u;q++;} rev[n++]=(char)('0'+v); v=q; } while(v && n<8);
    while(n) out[at++]=rev[--n];
    out[at]=0;return at;
}
static void partner_draw_bottom(int x,int y) {
    unsigned cur=BATTLE_PARTNER<PARTNER_COUNT?BATTLE_PARTNER:0;
    unsigned char *ps=(unsigned char *)smt_player_state();
    unsigned lv=(ps && ps[0x76])?(unsigned)ps[0x76]:1u;
    if(lv>84u)lv=84u;
    unsigned hp=112u+(lv*612u)/100u,mp=82u+(lv*315u)/100u;
    char num[12];
    unsigned in_party=0;
    /* Real SMT IV Party white top header bar (partypanel group 0, y=1..12) */
    blend(0x76760000);
    smt_game_group(2,25,0,x,y,11);
    text(x+160-smt_game_text_width("Partner",2)/2,y,"Partner",0x181818ff);
    /* 4-column Party row (slots 0..2 = Jonathan/Walter/Isabeau, slot 3 = EMPTY) */
    for(unsigned i=0;i<4;i++) {
        int cx=x+3+(int)i*79,cy=y+14;
        if(i==3) {
            blend(0x16160000);
            smt_game_sprite(2,25,0,cx,cy,12);
            blend(0x76760000);
            smt_game_sprite(2,25,14,cx,cy,15);
            continue;
        }
        unsigned ch=partner_choice_for_row(i);
        int avail=smt_partner_available(ch);
        if(avail)in_party++;
        bool sel=(i==PAGE->row);
        if(avail) {
            smt_game_sprite(2,25,2,cx,cy,12);
            smt_game_sprite(2,25,3,cx,cy,13);
            smt_game_sprite(2,25,4,cx,cy,13);
            smt_game_sprite(2,25,5,cx,cy,14);
            smt_game_sprite(2,25,9,cx,cy,14);
            fmt_u(num,lv);
            text(cx+29-smt_game_text_width(num,2),cy+13,num,0xffffffff);
            fmt_u(num,hp);
            text(cx+75-smt_game_text_width(num,2),cy+13,num,0xffffffff);
            fmt_u(num,mp);
            text(cx+75-smt_game_text_width(num,2),cy+23,num,0xffffffff);
        } else {
            blend(0x16160000);
            smt_game_sprite(2,25,0,cx,cy,12);
            blend(0x76760000);
            smt_game_sprite(2,25,14,cx,cy,15);
        }
        if(sel) {
            blend(0x16160000);
            if(!avail)smt_game_sprite(2,25,1,cx,cy,14);
            smt_game_sprite(2,25,15,cx,cy,16);
            smt_game_sprite(2,25,16,cx,cy,16);
            blend(0x76760000);
        }
        if(avail) {
            const char *nm=partner_names[i];
            text(cx+4,cy+1,nm,(ch==cur)?0x72e027ff:0xffffffff);
        }
    }
    /* Native Party black divider bar (partypanel group 1, y=55) */
    smt_game_group(2,25,1,x,y,11);
    static const char *const mode_lbl[5]={"Active: Auto","Active: Jonathan","Active: Walter","Active: Isabeau","Active: None"};
    const char *ml=mode_lbl[cur<5?cur:0];
    text(x+160-smt_game_text_width(ml,2)/2,y+53,ml,0xffffffff);
    num[0]=(char)('0'+in_party);num[1]='/';num[2]='3';num[3]=0;
    text(x+222,y+53,num,0xf49800ff);
    /* Native Party 2x4 frosted Stock grid below divider bar (y=67, y=108) */
    for(unsigned r=0;r<2;r++)
        for(unsigned c=0;c<4;c++)
            smt_game_sprite(2,25,0,x+3+(int)c*79,y+67+(int)r*41,12);
    /* Native bottom bar [Y] Cancel (=None) and [X] Auto sprites from button_help.stex */
    if(*(char **)0x43da2c) {
        smt_bottom_bar_set(2,4,44,1);
        smt_bottom_bar_set(3,3,5,1);
    }
}
void smt_full_draw(int x,int y) {
    PAGE->origin_x=x;PAGE->origin_y=y;
    if(PAGE->context==2 && !PAGE->section){title_categories(x,y);return;}
    if(PAGE->section==5){partner_draw_bottom(x,y);return;}
#ifdef SMT_RUNTIME_ASSETS
    smt_game_sprite(2,47,0,x,y,11);
    smt_game_sprite(2,47,1,x,y,11);
    text(x+10,y+2,sections[PAGE->section],0xe09800ff);
#else
    smt_game_group(2,47,13+PAGE->section,x,y,11);
#endif
    for(unsigned i=0;i<3 && PAGE->first+i<row_count();i++) {
        unsigned index=PAGE->first+i;
        unsigned row=PAGE->section?option_row(index):0;
        bool selected=index==PAGE->row;
        int left=x+30,top=y+20+(int)i*56;
        blend(0x16160000);
        smt_game_sprite(2,47,selected?13:12,left,top,11);
        blend(0x76760000);
        smt_game_group(2,47,1,left,top,16);
        if(!PAGE->section) {
            const char *label=sections[index+1];
            text(x+160-smt_game_text_width(label,2)/2,top+20,label,selected?0x72e027ff:0xe09800ff);
            continue;
        }
        const char *label=row>=ROW_HAMA_MUDO?gameplay_labels[row-ROW_HAMA_MUDO]:
            row>=ROW_CAMERA?camera_labels[row-ROW_CAMERA]:row==ROW_DISPLAY?"Display Mode":row==ROW_LOOK?"Horizontal Sensitivity":row==ROW_GHOST?"Ghosting":row==ROW_BLOOM?"Bloom":row==ROW_FPS?"Frame Rate":audio_text(row-ROW_BGM,false);
        text(left+6,top+2,label,selected?0x72e027ff:0xe09800ff);
        const char *value=row==ROW_DIFFICULTY?diff_labels[diff_index()]:
            row>=ROW_HAMA_MUDO?((GAMEPLAY_FLAGS&gameplay_bits[row-ROW_HAMA_MUDO])?gameplay_on[row-ROW_HAMA_MUDO]:gameplay_off[row-ROW_HAMA_MUDO]):
            row>=ROW_CAMERA?camera_value(row-ROW_CAMERA):row==ROW_DISPLAY?smt_mode_label((SmtMode)RENDER):row==ROW_LOOK?speeds[sensitivity()]:
            row==ROW_FPS?(FPS?"60 FPS":"30 FPS"):(EFFECTS&(row==ROW_GHOST?1:2))?"Off":"On";
        if(slider_count(row)) {
            smt_game_group(2,47,3,left,top,31);
            smt_game_group(2,47,4,left,top,31);
            smt_game_group(2,47,6,left,top,31);
            smt_game_sprite(2,47,49,left+73+(int)slider_offset(row),top+25,41);
            if(row==ROW_LOOK || row>=ROW_CAMERA)
                text(x+280-smt_game_text_width(value,2),top+2,value,0x000000ff);
        } else {
            smt_game_sprite(2,47,52,left,top,31);
            smt_game_sprite(2,47,56,left,top,31);
            text(x+160-smt_game_text_width(value,2)/2,top+28,value,0x000000ff);
        }
    }
}
void smt_full_draw_difficulty(int x,int y) {
    unsigned prev_sec=PAGE->section,prev_row=PAGE->row,prev_first=PAGE->first;
    PAGE->section=6;PAGE->row=0;PAGE->first=0;
    smt_full_draw(x,y);
    PAGE->section=prev_sec;PAGE->row=prev_row;PAGE->first=prev_first;
}
void smt_title_settings_begin(void) {
    smt_audio_initialize_raw();
    unsigned *title=*(unsigned **)0x44e300;
    unsigned context=title && title[2]==3?3:2;
    smt_full_begin(context,*(unsigned *)0x44e2d0);
    if(context==3)smt_addons_begin();
}
int smt_title_settings_update(void) {
    unsigned *owner=*(unsigned **)0x44e2d0;
    if(!owner) return -1;
    if(owner[2]!=1) {
        int result=smt_audio_update_raw();
        if(owner[2]==1) {
            if(PAGE->context==3)(void)smt_addons_update();
            else (void)smt_full_update((unsigned)owner);
        }
        return result;
    }
    if(PAGE->context==3?smt_addons_update():smt_full_update((unsigned)owner)) {
        smt_game_animation((char*)owner+92,1,0);
        owner[2]=3;
    }
    return 0;
}
int smt_title_settings_draw(void) {
    char *owner=*(char **)0x44e2d0;
    if(owner) {
        int x=smt_animation_x(owner+92),y=smt_animation_y(owner+92);
        if(PAGE->context==3)smt_addons_draw(x,y);
        else smt_full_draw(x,y);
    }
    return 0;
}

int smt_title_addons_top(void) {
    unsigned char *title=*(unsigned char **)0x44e300;
    if(title)title[4]=1; /* Original upper-screen callbacks set this flag. */
    if(PAGE->context==3 && *(void **)0x44e2d0)smt_addons_draw_top();
    return 0;
}

__attribute__((noinline)) static void draw_status_uv(unsigned u,unsigned v,unsigned w,unsigned h,int x,int y,unsigned layer) {
    draw_quad(26,31,u|(v<<16),w|(h<<16),x,y,w,h,layer,1);
}
void smt_camp_top_hook(void *gfx) {
    if(PAGE->section==5 && PAGE->ready && PAGE->context!=2) {
        static const char *const header_labels[3]={"Samurai   Jonathan","Samurai   Walter","Samurai   Isabeau"};
        static const char *const skills[3][4]={
            {"Bufu / Bufula","Zan / Zanma","Rakukaja","Media"},
            {"Agi / Agilao","Critical Wave","Tarunda","Heat Wave"},
            {"Zio / Zionga","Bufu / Bufula","Diarama","Megido"}
        };
        unsigned prow=PAGE->row<3?PAGE->row:0;
        unsigned ch=partner_choice_for_row(prow);
        unsigned cur=BATTLE_PARTNER<PARTNER_COUNT?BATTLE_PARTNER:0;
        int avail=smt_partner_available(ch);
        if(!avail){smt_camp_top_flush_raw(gfx);return;}
        blend(0x76760000);
        /* Real frosted white Status backdrop (pure white patch in status_up001) + native Status bars */
        draw_quad(26,31,196|(4u<<16),8|(8u<<16),0,35,400,184,12,3);
        smt_game_sprite(2,26,1,0,0,13);
        smt_game_sprite(2,26,2,0,0,13);
        smt_game_text(4,0xffffffff,header_labels[prow],16.f,14.f,0,0,1);
        const char *st=(cur==PARTNER_NONE)?"PARTNER: NONE":(ch==cur)?"ACTIVE PARTNER":(cur==PARTNER_AUTO && avail)?"AUTO (IN PARTY)":avail?"IN PARTY":"NOT IN PARTY";
        text(384-smt_game_text_width(st,2),15,st,(ch==cur)?0x72e027ff:(cur==PARTNER_NONE)?0x909090ff:avail?0xf49800ff:0x909090ff);
        if(!PAGE->first && ch>=PARTNER_JONATHAN && ch<=PARTNER_ISABEAU) {
            /* Page 1: Exact built-in SMT IV Status layout + real GuestParamData.tbb stats */
            unsigned char *ps=(unsigned char *)smt_player_state();
            unsigned lv=(ps && ps[0x76])?(unsigned)ps[0x76]:1u;
            if(lv>84u)lv=84u;
            unsigned hp=112u+(lv*612u)/100u,mp=82u+(lv*315u)/100u,pwr=50u+(lv*425u)/100u;
            unsigned stat=lv+3u;
            char num[20];
            /* Lv box + Alignment badge */
            smt_game_sprite(2,26,31,0,0,14);
            fmt_u(num,lv);
            text(50-smt_game_text_width(num,2),39,num,0x181818ff);
            smt_game_group(2,26,2,60,40,14);
            text(66,40,partner_titles[prow],0x505050ff);
            /* HP & MP boxes + native yellow/green fill bars (numbers cleanly inside black boxes) */
            smt_game_sprite(2,26,45,0,0,14);
            smt_game_sprite(2,26,46,0,0,15);
            smt_game_sprite(2,26,67,0,0,15);
            unsigned at=fmt_u(num,hp);num[at++]='/';fmt_u(num+at,hp);
            text(92-smt_game_text_width(num,2),63,num,0xffffffff);
            smt_game_sprite(2,26,56,0,0,14);
            smt_game_sprite(2,26,57,0,0,15);
            smt_game_sprite(2,26,71,0,0,15);
            at=fmt_u(num,mp);num[at++]='/';fmt_u(num+at,mp);
            text(186-smt_game_text_width(num,2),63,num,0xffffffff);
            /* 8 Elemental Affinity orange cards (Phys..Dark) + thin black native glyphs (spr 78=Rs, 79=Wk, 80=—) */
            static const unsigned char aff_tbl[3][8]={
                {80,80,79,78,80,78,78,80},
                {80,80,78,79,80,80,80,78},
                {80,80,80,80,80,80,78,78}
            };
            draw_status_uv(102,70,152,29,8,84,14);
            for(unsigned i=0;i<8;i++) {
                smt_game_sprite(2,26,aff_tbl[prow][i],8+(int)i*19+2,98,15);
            }
            /* 5 Stat bars (St, Dx, Ma, Ag, Lu) with native baked tick-meters and green fill */
            for(unsigned i=0;i<5;i++) {
                int sy=116+(int)i*16;
                smt_game_sprite(2,26,104,0,sy,14);
                smt_game_sprite(2,26,105+i,0,sy+2,15);
                unsigned bw=stat>98u?98u:stat;
                draw_quad(26,71,224|(39u<<16),2|(4u<<16),68,sy+5,bw,5,16,2);
                fmt_u(num,stat);
                text(62-smt_game_text_width(num,2),sy+1,num,0x181818ff);
            }
            /* Power box */
            draw_status_uv(138,0,76,17,8,198,14);
            fmt_u(num,pwr);
            text(80-smt_game_text_width(num,2),199,num,0x181818ff);
        } else {
            /* Page 2: Profile + Skills in native Status pills */
            draw_quad(26,154,0,0,14,42,170,16,14,0);
            text(20,42,"Profile",0xf49800ff);
            smt_game_group(2,26,2,14,61,14);
            text(20,61,partner_titles[prow],0x505050ff);
            smt_game_group(2,26,2,14,80,14);
            text(20,80,partner_roles[prow],0x505050ff);
            draw_quad(26,154,0,0,14,106,170,16,14,0);
            text(20,106,"Skills",0xf49800ff);
            for(unsigned i=0;i<4;i++) {
                int sy=125+(int)i*20;
                smt_game_group(2,26,2,14,sy,14);
                text(20,sy,skills[prow][i],0x181818ff);
            }
        }
        /* Real SMT IV Status bottom prompts ([L] Prev, ■ □ tab markers, Next [R]) */
        smt_game_sprite(2,26,3,0,0,14);
        smt_game_sprite(2,26,5,0,0,14);
        smt_game_sprite(2,26,4,0,0,14);
        smt_game_sprite(2,26,6,0,0,14);
        smt_game_sprite(2,26,PAGE->first?7:14,PAGE->first?14:8,0,14);
        smt_game_sprite(2,26,PAGE->first?14:7,PAGE->first?18:24,0,14);
        /* Full-size character bust-up standing on the right side */
        if(ch>=PARTNER_JONATHAN && ch<=PARTNER_ISABEAU)draw_partner_portrait(ch,178,12,230,230,16);
    }
    smt_camp_top_flush_raw(gfx);
}
