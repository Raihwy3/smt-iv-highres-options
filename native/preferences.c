/* Private SD preferences, separate from the game's save files. IPC layouts
 * match the installed libctru FS service implementation. Code uses spare RX
 * bootstrap padding; state occupies the checked writable resource gap. */
#include <stdint.h>
#include "options.h"
#include "camera_options.h"
#include "gameplay_options.h"
typedef uint32_t U;
typedef struct { U magic,version; uint8_t data[16]; U checksum; } Record;
typedef struct { U initialized,wait,pending; uint8_t last[16]; } PrefState;
#define P ((volatile PrefState *)0x500700)
#define WORD(a) (*(volatile U *)(a))
#ifdef SMT_SD_LOADER
#define CODE __attribute__((noinline))
#else
#define CODE __attribute__((section(".bootstrap"),noinline))
#endif
_Static_assert(0x500700+sizeof(PrefState)<=0x501000,"Preferences overlap FPS tables");
extern volatile U *smt_ipc_buffer(void);
extern int smt_ipc_send(U),smt_ipc_connect(U*,const char*);
extern void smt_ipc_close(U);
extern bool smt_renderer_apply(SmtMode);
extern void smt_ensure_luma_dir(U fs);
static const char path[]="/luma/titles/0004000000141C00/settings.dat";
static const U percentages[]={50,75,100,125,150,175,200};
static CODE int send(U h) {
    int r=smt_ipc_send(h);return r<0?r:(int)smt_ipc_buffer()[1];
}
/* -1: FS unavailable; 0: missing/failed file; 1: complete transfer. */
static CODE int transfer(Record *record,unsigned writing) {
    U srv=0,fs=0,file=0;int result=-1;
    volatile U *c=smt_ipc_buffer();
    if(smt_ipc_connect(&srv,"srv:")<0)return -1;
    c[0]=0x10002;c[1]=0x20;c[2]=0;
    if(send(srv)<0)goto done;
    c[0]=0x50100;c[1]=0x553a7366;c[2]=0x524553;c[3]=7;c[4]=1;
    if(send(srv)<0)goto done;
    fs=c[3];c[0]=0x8010002;c[1]=0x20;c[2]=0;
    if(send(fs)<0)goto done;
    result=0;
    for(unsigned attempt=0;attempt<2;attempt++) {
        c[0]=0x8030204;c[1]=0;c[2]=9;c[3]=1;c[4]=1;c[5]=3;
        c[6]=sizeof(path);c[7]=writing?6:1;c[8]=0;
        c[9]=(1<<14)|0x802;c[10]=(U)"";
        c[11]=(sizeof(path)<<14)|2;c[12]=(U)path;
        if(send(fs)>=0){file=c[3];break;}
        if(!writing || attempt)goto done;
        smt_ensure_luma_dir(fs);
    }
    c[0]=writing?0x8030102:0x80200c2;
    c[1]=c[2]=0;c[3]=sizeof(Record);
    if(writing){c[4]=1;c[5]=(sizeof(Record)<<4)|10;c[6]=(U)record;}
    else {c[4]=(sizeof(Record)<<4)|12;c[5]=(U)record;}
    if(send(file)>=0 && c[2]==sizeof(Record))result=1;
    c[0]=0x8080000;if(send(file)<0)result=0;
done:
    if(file)smt_ipc_close(file);
    if(fs)smt_ipc_close(fs);
    if(srv)smt_ipc_close(srv);
    return result;
}
static CODE U checksum(const Record *r) {
    U value=2166136261u;const uint8_t *b=(const uint8_t*)r;
    for(unsigned i=0;i<24;i++)value=(value^b[i])*16777619u;
    return value;
}
static CODE void capture(Record *r) {
    r->magic=0x34544d53;r->version=1;
    for(unsigned i=0;i<16;i++)r->data[i]=0;
    r->data[0]=(uint8_t)WORD(0x4eff00);r->data[1]=2;
    for(unsigned i=0;i<7;i++)if(WORD(0x4eff30)==percentages[i])r->data[1]=i;
    r->data[2]=(uint8_t)WORD(0x4eff84);r->data[3]=(uint8_t)WORD(0x4eff80);
    for(unsigned i=0;i<CAM_OPTIONS;i++)r->data[4+i]=(uint8_t)CAMERA_OPTIONS->option[i];
    r->data[13]=(uint8_t)(GAMEPLAY_FLAGS&GAMEPLAY_ALL);
    unsigned diff=(GAMEPLAY_FLAGS>>GAMEPLAY_DIFF_SHIFT)&3u;
    if(diff>=DIFF_COUNT)diff=0;
    r->data[14]=(uint8_t)((BATTLE_PARTNER<PARTNER_COUNT?BATTLE_PARTNER:0)|(diff<<4));
    r->data[15]=(uint8_t)((CAMERA_OPTIONS->opt_l&7u)|((CAMERA_OPTIONS->opt_r&7u)<<4)|
        ((CAMERA_OPTIONS->opt_gyro_inv&1u)<<3)|((CAMERA_OPTIONS->opt_gyro_inv&2u)<<6));
    r->checksum=checksum(r);
}
static CODE int valid(const Record *r) {
    if(r->magic!=0x34544d53 || r->version!=1 || r->checksum!=checksum(r) ||
       r->data[0]>=5 || r->data[1]>=7 || r->data[2]>1 || r->data[3]>3 ||
       (r->data[14]&7u)>=PARTNER_COUNT || ((r->data[14]>>4)&3u)>=DIFF_COUNT ||
       (r->data[15]&7u)>=ACTION_COUNT || ((r->data[15]>>4)&7u)>=ACTION_COUNT)return 0;
    for(unsigned i=0;i<CAM_OPTIONS;i++)if(r->data[4+i]>=smt_camera_choices(i))return 0;
    return 1;
}
CODE void smt_preferences_flush(void) {
    if(!P->initialized)return;
    Record r;capture(&r);unsigned changed=0;
    for(unsigned i=0;i<16;i++)changed|=r.data[i]^P->last[i];
    if(!changed){P->pending=0;return;}
    if(transfer(&r,1)==1) {
        for(unsigned i=0;i<16;i++)P->last[i]=r.data[i];
        P->pending=0;
        P->wait=0;
        return;
    }
    P->wait=300; /* Failed writes retry slowly, never on every frame. */
}
CODE void smt_preferences_poll(void) {
    Record r;
    if(!P->initialized) {
        if(P->wait){P->wait--;return;}
        int result=transfer(&r,0);
        if(result<0){P->wait=300;return;}
        if(result==1 && valid(&r)) {
            for(unsigned i=0;i<CAM_OPTIONS;i++)CAMERA_OPTIONS->option[i]=r.data[4+i];
            WORD(0x4eff30)=percentages[r.data[1]];
            WORD(0x4eff80)=r.data[3];WORD(0x4eff84)=r.data[2];
            GAMEPLAY_FLAGS=(U)r.data[13]|(((U)(r.data[14]>>4)&3u)<<GAMEPLAY_DIFF_SHIFT);
            BATTLE_PARTNER=(U)(r.data[14]&7u);
            CAMERA_OPTIONS->opt_l=(uint8_t)(r.data[15]&7u);
            CAMERA_OPTIONS->opt_r=(uint8_t)((r.data[15]>>4)&7u);
            CAMERA_OPTIONS->opt_gyro_inv=(uint8_t)(((r.data[15]>>3)&1u)|((r.data[15]>>6)&2u));
            if(r.data[0])smt_renderer_apply((SmtMode)r.data[0]);
            if(r.data[13])smt_gameplay_apply();
        }
        capture(&r);for(unsigned i=0;i<16;i++)P->last[i]=r.data[i];
        P->initialized=1;return;
    }
    if(P->wait){P->wait--;return;}
    capture(&r);unsigned changed=0;
    for(unsigned i=0;i<16;i++)changed|=r.data[i]^P->last[i];
    if(!changed){P->pending=0;return;}
    if(P->pending++>=30)smt_preferences_flush();
}
