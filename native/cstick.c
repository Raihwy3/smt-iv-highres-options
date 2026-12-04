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
#define SHARED_ADDR 0x13ff0000u
#define HID_SHARED_ADDR 0x13fe0000u
#define SHARED ((volatile u32 *)SHARED_ADDR)
#define HID_SHARED ((volatile u32 *)HID_SHARED_ADDR)
typedef struct { s32 status; u32 service, memory, event, initialized, mapped; s32 x; u32 zr; } Stick;
#define STICK ((volatile Stick *)0x4eff10)
extern volatile u32 *smt_ipc_buffer(void);
extern s32 smt_ipc_send(u32);
extern s32 smt_ipc_connect(u32 *,const char *);
extern void smt_ipc_close(u32);
extern s32 smt_mem_map(u32,u32);
extern void smt_mem_unmap(u32,u32);
extern s32 smt_mem_free(u32);
extern u64 smt_system_tick(void);
extern int smt_native_held(unsigned);
extern int smt_native_attack(void);

static s32 send(u32 handle) {
    s32 result=smt_ipc_send(handle);
    return result<0 ? result : (s32)smt_ipc_buffer()[1];
}
__attribute__((noinline)) u32 smt_srv_open(u32 lo,u32 hi,u32 len) {
    u32 srv=0,svc=0;
    volatile u32 *c=smt_ipc_buffer();
    if(smt_ipc_connect(&srv,"srv:")<0) return 0;
    c[0]=0x10002; c[1]=0x20; c[2]=0;
    if(send(srv)>=0) {
        c[0]=0x50100; c[1]=lo; c[2]=hi; c[3]=len; c[4]=1;
        if(send(srv)>=0) svc=c[3];
    }
    smt_ipc_close(srv);
    return svc;
}
#ifdef SMT_FULL_SETTINGS
static void gyro_shutdown(void) {
    volatile u32 *c=smt_ipc_buffer();
    CAMERA_OPTIONS->gyro_z=0;CAMERA_OPTIONS->gyro_y=0;
    if(GYRO->mapped) { smt_mem_unmap(GYRO->memory,HID_SHARED_ADDR); GYRO->mapped=0; }
    if(GYRO->enabled) { c[0]=0x140000; (void)send(GYRO->service); GYRO->enabled=0; }
    if(GYRO->memory) { smt_ipc_close(GYRO->memory); GYRO->memory=0; }
    if(GYRO->service) { smt_ipc_close(GYRO->service); GYRO->service=0; }
    GYRO->status=-1;
}
static void gyro_init(void) {
    volatile u32 *c=smt_ipc_buffer();
    GYRO->status=-1;
    GYRO->service=smt_srv_open(0x3a646968,0x52455355,8); /* "hid:USER" */
    if(!GYRO->service) return;
    c[0]=0xa0000; /* HIDUSER_GetHandles */
    if(send(GYRO->service)<0) goto fail;
    GYRO->memory=c[3];
    for(unsigned i=4;i<=8;i++) if(c[i]) smt_ipc_close(c[i]);
    c[0]=0x130000; /* HIDUSER_EnableGyroscope */
    if(send(GYRO->service)<0) goto fail;
    GYRO->enabled=1;
    if(!smt_mem_free(HID_SHARED_ADDR) || smt_mem_map(GYRO->memory,HID_SHARED_ADDR)<0) goto fail;
    GYRO->mapped=1; GYRO->status=1;
    return;
fail:
    gyro_shutdown();
}
#endif
void smt_cstick_shutdown(void) {
    volatile u32 *c=smt_ipc_buffer();
    STICK->x=0;STICK->zr=0;
#ifdef SMT_FULL_SETTINGS
    CAMERA_OPTIONS->y=0;CAMERA_OPTIONS->zl=0;CAMERA_OPTIONS->lr=0;
    gyro_shutdown();
#endif
    if(STICK->mapped) { smt_mem_unmap(STICK->memory,SHARED_ADDR); STICK->mapped=0; }
    if(STICK->initialized) { c[0]=0x30000; (void)send(STICK->service); STICK->initialized=0; }
    if(STICK->event) { smt_ipc_close(STICK->event); STICK->event=0; }
    if(STICK->memory) { smt_ipc_close(STICK->memory); STICK->memory=0; }
    if(STICK->service) { smt_ipc_close(STICK->service); STICK->service=0; }
    STICK->status=-1;
}
static void initialize(void) {
    volatile u32 *c=smt_ipc_buffer();
    STICK->status=-1;
    STICK->service=smt_srv_open(0x723a7269,0x7473,6); /* "ir:rst" */
    if(!STICK->service) return;
    c[0]=0x10000;
    if(send(STICK->service)<0) goto fail;
    STICK->memory=c[3]; STICK->event=c[4];
    c[0]=0x20080; c[1]=10; c[2]=0;
    if(send(STICK->service)<0) goto fail;
    STICK->initialized=1;
    if(!smt_mem_free(SHARED_ADDR) || smt_mem_map(STICK->memory,SHARED_ADDR)<0) goto fail;
    STICK->mapped=1; STICK->status=1;
    return;
fail:
    smt_cstick_shutdown();
}
void smt_cstick_poll(void) {
    u32 previous=STICK->zr&1;
#ifdef SMT_FULL_SETTINGS
    unsigned previous_zl=CAMERA_OPTIONS->zl&1;
    unsigned prev_lr=CAMERA_OPTIONS->lr;
    CAMERA_OPTIONS->sample++;
#endif
    STICK->x=0;STICK->zr=0;
#ifdef SMT_FULL_SETTINGS
    CAMERA_OPTIONS->y=0;CAMERA_OPTIONS->zl=0;
    CAMERA_OPTIONS->gyro_z=0;CAMERA_OPTIONS->gyro_y=0;
    unsigned lr=0;
    if(smt_native_held(8))lr|=1|((prev_lr&1)?0:2); /* L = key 8 */
    if(smt_native_held(7))lr|=4|((prev_lr&4)?0:8); /* R = key 7 */
    CAMERA_OPTIONS->lr=(uint8_t)lr;
#endif
    if(!STICK->status) initialize();
    if(STICK->status==1) {
        u32 index=SHARED[4],lo=SHARED[0],hi=SHARED[1];
        if(index<=7 && !(hi>>31) && (hi || lo)) {
            u32 keys=SHARED[6+index*4];
            u32 axes=SHARED[9+index*4];
            s32 x=(int16_t)(axes&0xffff);
#ifdef SMT_FULL_SETTINGS
            s32 y=(int16_t)(axes>>16);
            int y_ok=(y>=-156 && y<=156);
#else
            int y_ok=1;
#endif
            if(y_ok && index==SHARED[4] && lo==SHARED[0] && hi==SHARED[1]) {
                u64 sampled=((u64)hi<<32)|lo,now=smt_system_tick();
                if(now>=sampled && now-sampled<=67030870 &&
                   (index || SHARED[0]!=SHARED[2] || SHARED[1]!=SHARED[3]) &&
                   x>=-156 && x<=156) {
                    STICK->x=x;
#ifdef SMT_FULL_SETTINGS
                    CAMERA_OPTIONS->y=y;
                    if(keys&0x4000)CAMERA_OPTIONS->zl=1|(previous_zl?0:2);
#endif
                    if(keys&0x8000) STICK->zr=1|(previous?0:2);
                }
            }
        }
    }
#ifdef SMT_FULL_SETTINGS
    if(smt_action_held(ACTION_GYRO)) {
        if(!GYRO->status) { gyro_init(); GYRO->last_idx=0xff; }
        if(GYRO->status==1) {
            u32 gidx=HID_SHARED[0x168/4];
            if(gidx<=31) {
                s32 sz=0,sp=0,bz=GYRO->bias_z>>4,bp=GYRO->bias_p>>4;
                u32 prev=GYRO->last_idx;
                if(prev>31 || prev==gidx) {
                    const volatile int16_t *e=(const volatile int16_t *)(HID_SHARED_ADDR+0x178+gidx*6);
                    sp=(s32)e[0]-bp; sz=(s32)e[1]-bz;
                } else {
                    for(u32 n=0;n<16 && prev!=gidx;n++) {
                        prev=(prev+1)&31;
                        const volatile int16_t *e=(const volatile int16_t *)(HID_SHARED_ADDR+0x178+prev*6);
                        sp+=(s32)e[0]-bp; sz+=(s32)e[1]-bz;
                    }
                }
                GYRO->last_idx=gidx;
                if(sz>32767)sz=32767; else if(sz<-32767)sz=-32767;
                if(sp>32767)sp=32767; else if(sp<-32767)sp=-32767;
                CAMERA_OPTIONS->gyro_z=(int16_t)sz;
                CAMERA_OPTIONS->gyro_y=(int16_t)sp;
            }
        }
    } else {
        GYRO->last_idx=0xff;
        if(GYRO->status==1) {
            u32 gidx=HID_SHARED[0x168/4];
            if(gidx<=31) {
                const volatile int16_t *e=(const volatile int16_t *)(HID_SHARED_ADDR+0x178+gidx*6);
                s32 p=e[0], z=e[1];
                s32 dp=p-GYRO->prev_p, dz=z-GYRO->prev_z;
                if(dp<0)dp=-dp;
                if(dz<0)dz=-dz;
                if(dp<=24 && dz<=24) {
                    if(GYRO->still_cnt<16u) GYRO->still_cnt++;
                    if(GYRO->still_cnt>=8u) {
                        if(!GYRO->bias_z && !GYRO->bias_p && GYRO->still_cnt==8u) {
                            GYRO->bias_z=z<<4; GYRO->bias_p=p<<4;
                        } else {
                            GYRO->bias_z+=((z<<4)-GYRO->bias_z)>>4;
                            GYRO->bias_p+=((p<<4)-GYRO->bias_p)>>4;
                        }
                    }
                } else {
                    GYRO->still_cnt=0;
                }
                GYRO->prev_p=(int16_t)p; GYRO->prev_z=(int16_t)z;
            }
        }
    }
#endif
}
int smt_camera_key(unsigned key) {
#ifdef SMT_FULL_SETTINGS
    if(key==7 || key==8) {
        if(!(*(volatile u32 *)0x4650a8&1) && smt_action_fresh(ACTION_RESET))return 1;
        unsigned act=(key==8)?ACTION_CAM_LEFT:ACTION_CAM_RIGHT;
        if((smt_native_held(8) && smt_camera_option(CAM_L)==act) ||
           (smt_native_held(7) && smt_camera_option(CAM_R)==act) ||
           ((CAMERA_OPTIONS->zl&1) && smt_camera_option(CAM_ZL)==act) ||
           ((STICK->zr&1) && smt_camera_option(CAM_ZR)==act))return 1;
        s32 x=STICK->x;
        if(smt_camera_option(CAM_INVERT_X))x=-x;
        return key==8 ? x < -40 : x > 40;
    }
    return smt_native_held(key);
#else
    if(smt_native_held(key)) return 1;
    s32 x=STICK->x;
    return key==8 ? x < -40 : key==7 && x > 40;
#endif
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
