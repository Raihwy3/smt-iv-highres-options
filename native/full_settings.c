/* Shared Burroughs/title Settings page using native fonts, config sprites,
 * audio conversions/state and the normal audio refresh/save-dirty path. */
#include "options.h"
#include <stdint.h>
#include "camera_options.h"
#define RENDER (*(volatile unsigned *)0x4eff00)
#define LOOK (*(volatile unsigned *)0x4eff30)
#define AUDIO ((volatile unsigned char *)0x44e0f8)
#define FPS (*(volatile unsigned *)0x4eff84)
#define EFFECTS (*(volatile unsigned *)0x4eff80)
enum { ROW_DISPLAY,ROW_LOOK,ROW_BGM,ROW_SE,ROW_VOICE,ROW_GHOST,ROW_BLOOM,ROW_FPS,ROW_CAMERA,ROW_COUNT=ROW_CAMERA+CAM_OPTIONS };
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
/* Root Settings is a command submenu. Only its three category entries
 * open option pages; option IDs remain independent of page row indices. */
static const char *const sections[]={"Settings","Graphics","Controls","Audio"};
static const char *const section_help[]={"Graphics options.","Camera and buttons.","Audio options."};
static unsigned row_count(void) {
    return PAGE->section==1?4:PAGE->section==2?9:3;
}
static unsigned option_row(unsigned index) {
    static const unsigned graphics[]={ROW_DISPLAY,ROW_FPS,ROW_GHOST,ROW_BLOOM};
    if(PAGE->section==1)return graphics[index];
    static const unsigned controls[]={ROW_LOOK,ROW_CAMERA+CAM_VERTICAL,ROW_CAMERA+CAM_INVERT_X,
        ROW_CAMERA+CAM_VSPEED,ROW_CAMERA+CAM_UP_LIMIT,ROW_CAMERA+CAM_DOWN_LIMIT,
        ROW_CAMERA+CAM_LR_RESET,ROW_CAMERA+CAM_ZL,ROW_CAMERA+CAM_ZR};
    if(PAGE->section==2)return controls[index];
    return ROW_BGM+index;
}
static const unsigned percentages[]={50,75,100,125,150,175,200};
static const char *const speeds[]={"50%","75%","100%","125%","150%","175%","200%"};
static const char *const camera_labels[]={"Vertical Camera","Invert Camera","Invert Camera","Vertical Sensitivity",
    "Look Up Limit","Look Down Limit","Reset Tilt with L+R","ZL Function","ZR Function"};
static const char *const camera_help[]={"Enable vertical camera.","Reverse camera axes.",
    "Reverse camera axes.","Adjust vertical speed.","Set the upward limit.","Set the downward limit.",
    "Reset tilt with L+R.","Choose a ZL action.","Choose a ZR action."};
static const unsigned camera_defaults[]={0,0,0,2,1,3,0,0,1};
static const char *camera_value(unsigned option) {
    unsigned value=smt_camera_option(option);
    static const char *const inversion[]={"Off","X","Y","X+Y"};
    if(option==CAM_INVERT_X)return inversion[value | (smt_camera_option(CAM_INVERT_Y)<<1)];
    static const char *const up[]={"10 deg","20 deg","30 deg","40 deg"};
    static const char *const down[]={"10 deg","20 deg","30 deg","35 deg","40 deg"};
    static const char *const actions[]={"Off","Attack","Menu","Camera Reset"};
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
    const unsigned keys[]={0,1,8,4,3,5,6,9};
    const unsigned bits[]={1,2,2,4,8,16,32,64};
    for(unsigned i=0;i<8;i++) if(smt_game_key(keys[i],2)) result|=bits[i];
    return result;
}
static const char *audio_text(unsigned channel,bool help) {
    static const char *const labels[]={"BGM Volume","SE Volume","Voice Volume"};
    static const char *const descriptions[]={"Adjust music volume.",
        "Adjust effects volume.","Adjust voice volume."};
    return help?descriptions[channel]:labels[channel];
}
static void description(void) {
    static const char *const help[]={"Select a display mode.",
        "Adjust horizontal speed."};
    unsigned row=PAGE->section?option_row(PAGE->row):0;
    const char *value=!PAGE->section?section_help[PAGE->row]:row>=ROW_CAMERA?camera_help[row-ROW_CAMERA]:row<ROW_BGM?help[row]:row<=ROW_VOICE?
        audio_text(row-ROW_BGM,true):row==ROW_GHOST?
        "Toggle ghosting.":row==ROW_BLOOM?"Toggle bloom.":"Select 30 or 60 FPS.";
    smt_game_help(value,0x323232ff);
}
void smt_full_category(unsigned category) {
    PAGE->section=category;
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
    if(row<PAGE->first) PAGE->first=row;
    if(row>=PAGE->first+3) PAGE->first=row-2;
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
            bool activate=PAGE->touch_count && y>=0 && y<81;
            PAGE->touch_count=0;
            if(!activate)return 0;
            select_row(y<27?0:y<54?1:2);return 256;
        }
        if(state==1 || state==2) {
            PAGE->touch_count++;
            if(y>=0 && y<81)select_row(y<27?0:y<54?1:2);
        } else PAGE->touch_count=0;
        return 0;
    }
    if(!PAGE->section && state==6) {
        bool activate=PAGE->touch_count && !PAGE->swiping;
        int y=smt_touch_y()-PAGE->origin_y-20;
        PAGE->touch_count=PAGE->swiping=0;
        if(!activate || y<0 || y>=168)return 0;
        unsigned slot=y<56?0:y<112?1:2;
        select_row(slot);return 256;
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
    if(!PAGE->section || PAGE->row!=PAGE->first+slot || within<24) return 0;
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
        int x=PAGE->origin_x,y=PAGE->origin_y;
        PAGE->touch[0]=PAGE->context==2 && !PAGE->section?
            smt_touch_create(x,y+51,320,81):smt_touch_create(x+30,y+20,260,168);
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
        touch_end();smt_audio_save();smt_menu_sound(0x100016e);return true;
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
static void text(int x,int y,const char *label,unsigned color) {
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
    for(unsigned i=0;i<3;i++) {
        int row_y=y+51+27*(int)i;
        if(i==PAGE->row)smt_game_group(2,17,2,x,row_y,2);
        const char *label=sections[i+1];
        /* Native title drawing truncates the centered position to a whole
         * pixel. Graphics is 57px wide: a half-pixel origin blurred it. */
        int tx=x+76+(168-smt_game_text_width(label,4))/2;
        smt_game_text(4,i==PAGE->row?0x72e027ff:0x000000ff,label,(float)tx,(float)(row_y+5),0,0,1);
    }
}
void smt_full_draw(int x,int y) {
    PAGE->origin_x=x;PAGE->origin_y=y;
    if(PAGE->context==2 && !PAGE->section){title_categories(x,y);return;}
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
        const char *label=row>=ROW_CAMERA?camera_labels[row-ROW_CAMERA]:row==ROW_DISPLAY?"Display Mode":row==ROW_LOOK?"Horizontal Sensitivity":row==ROW_GHOST?"Ghosting":row==ROW_BLOOM?"Bloom":row==ROW_FPS?"Frame Rate":audio_text(row-ROW_BGM,false);
        text(left+6,top+2,label,selected?0x72e027ff:0xe09800ff);
        const char *value=row>=ROW_CAMERA?camera_value(row-ROW_CAMERA):row==ROW_DISPLAY?smt_mode_label((SmtMode)RENDER):row==ROW_LOOK?speeds[sensitivity()]:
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
void smt_title_settings_begin(void) {
    smt_audio_initialize_raw();
    smt_full_begin(2,*(unsigned *)0x44e2d0);
}
int smt_title_settings_update(void) {
    unsigned *owner=*(unsigned **)0x44e2d0;
    if(!owner) return -1;
    if(owner[2]!=1) {
        int result=smt_audio_update_raw();
        if(owner[2]==1) (void)smt_full_update((unsigned)owner);
        return result;
    }
    if(smt_full_update((unsigned)owner)) {
        smt_game_animation((char*)owner+92,1,0);
        owner[2]=3;
    }
    return 0;
}
int smt_title_settings_draw(void) {
    char *owner=*(char **)0x44e2d0;
    if(owner) smt_full_draw(smt_animation_x(owner+92),smt_animation_y(owner+92));
    return 0;
}
