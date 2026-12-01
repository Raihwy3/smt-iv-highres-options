/* Native New 3DS C-stick client. Protocol follows libctru srv/irrst.
 * State lives in the checked writable tail below the extension's RX pages.
 * No global shoulder-button injection: only the camera's held-key sites call
 * smt_camera_key. Service acquisition is nonblocking on unsupported hardware.
 */
#include <stdint.h>
#ifdef SMT_FULL_SETTINGS
#include "camera_options.h"
#endif
typedef uint32_t u32;
typedef int32_t s32;
typedef uint64_t u64;
#define SHARED ((volatile u32 *)0x13fff000)
typedef struct { s32 status; u32 service, memory, event, initialized, mapped; s32 x; u32 zr; } Stick;
#define STICK ((volatile Stick *)0x4eff10)
extern volatile u32 *smt_ipc_buffer(void);
extern s32 smt_ipc_send(u32);
extern s32 smt_ipc_connect(u32 *,const char *);
extern void smt_ipc_close(u32);
extern s32 smt_ir_map(u32);
extern void smt_ir_unmap(u32);
extern s32 smt_ir_address_free(void);
extern u64 smt_system_tick(void);
extern int smt_native_held(unsigned);
extern int smt_native_attack(void);

static s32 send(u32 handle) {
    s32 result=smt_ipc_send(handle);
    return result<0 ? result : (s32)smt_ipc_buffer()[1];
}
void smt_cstick_shutdown(void) {
    volatile u32 *c=smt_ipc_buffer();
    STICK->x=0;STICK->zr=0;
#ifdef SMT_FULL_SETTINGS
    CAMERA_OPTIONS->y=0;CAMERA_OPTIONS->zl=0;
#endif
    if(STICK->mapped) { smt_ir_unmap(STICK->memory); STICK->mapped=0; }
    if(STICK->initialized) { c[0]=0x30000; (void)send(STICK->service); STICK->initialized=0; }
    if(STICK->event) { smt_ipc_close(STICK->event); STICK->event=0; }
    if(STICK->memory) { smt_ipc_close(STICK->memory); STICK->memory=0; }
    if(STICK->service) { smt_ipc_close(STICK->service); STICK->service=0; }
    STICK->status=-1;
}
static void initialize(void) {
    u32 srv=0;
    volatile u32 *c=smt_ipc_buffer();
    STICK->status=-1;
    if(smt_ipc_connect(&srv,"srv:")<0) return;
    c[0]=0x10002; c[1]=0x20; c[2]=0;
    if(send(srv)<0) goto done;
    c[0]=0x50100; c[1]=0x723a7269; c[2]=0x7473; c[3]=6; c[4]=1;
    if(send(srv)<0) goto done;
    STICK->service=c[3];
    c[0]=0x10000;
    if(send(STICK->service)<0) goto fail;
    STICK->memory=c[3]; STICK->event=c[4];
    c[0]=0x20080; c[1]=10; c[2]=0;
    if(send(STICK->service)<0) goto fail;
    STICK->initialized=1;
    if(!smt_ir_address_free() || smt_ir_map(STICK->memory)<0) goto fail;
    STICK->mapped=1; STICK->status=1;
    goto done;
fail:
    smt_cstick_shutdown();
done:
    smt_ipc_close(srv);
}
void smt_cstick_poll(void) {
    u32 previous=STICK->zr&1;
#ifdef SMT_FULL_SETTINGS
    unsigned previous_zl=CAMERA_OPTIONS->zl&1;
    CAMERA_OPTIONS->sample++;
#endif
    STICK->x=0;STICK->zr=0;
#ifdef SMT_FULL_SETTINGS
    CAMERA_OPTIONS->y=0;CAMERA_OPTIONS->zl=0;
#endif
    if(!STICK->status) initialize();
    if(STICK->status!=1) return;
    u32 index=SHARED[4],lo=SHARED[0],hi=SHARED[1];
    if(index>7 || hi>>31 || (!hi && !lo)) return;
    u32 keys=SHARED[6+index*4];
    u32 axes=SHARED[9+index*4];
    s32 x=(int16_t)(axes&0xffff);
#ifdef SMT_FULL_SETTINGS
    s32 y=(int16_t)(axes>>16);
    if(y< -156 || y>156)return;
#endif
    /* Do not keep turning with stale data or a torn ring-buffer snapshot. */
    if(index!=SHARED[4] || lo!=SHARED[0] || hi!=SHARED[1]) return;
    u64 sampled=((u64)hi<<32)|lo,now=smt_system_tick();
    if(now<sampled || now-sampled>67030870) return; /* 250 ms */
    if(!index && SHARED[0]==SHARED[2] && SHARED[1]==SHARED[3]) return;
    if(x>=-156 && x<=156) {
        STICK->x=x;
#ifdef SMT_FULL_SETTINGS
        CAMERA_OPTIONS->y=y;
        if(keys&0x4000)CAMERA_OPTIONS->zl=1|(previous_zl?0:2);
#endif
        if(keys&0x8000) STICK->zr=1|(previous?0:2);
    }
}
int smt_camera_key(unsigned key) {
    if(smt_native_held(key)) return 1;
    s32 x=STICK->x;
#ifdef SMT_FULL_SETTINGS
    if((key==7 || key==8) && !(*(volatile u32 *)0x4650a8&1) && smt_action_fresh(ACTION_RESET))return 1;
    if(smt_camera_option(CAM_INVERT_X))x=-x;
#endif
    return key==8 ? x < -40 : key==7 && x > 40;
}

/* Only the native sword attack/weapon follow-up sites call this wrapper.
 * Preserve X/touch attack and the normal input lock. ZR never enters the
 * global X mapper, so menu X/Reset and battle actions stay native. */
int smt_attack_input(void) {
    if(smt_native_attack()) return 1;
    return !(*(volatile u32 *)0x4650a8&1) &&
#ifdef SMT_FULL_SETTINGS
        smt_action_fresh(ACTION_ATTACK);
#else
        (STICK->zr&2)!=0;
#endif
}
