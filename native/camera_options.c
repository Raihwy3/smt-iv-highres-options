/* Native camera controls, adapted from navewave's MIT cam_stick.c.
 * Input ownership stays with our existing validated native IRRST client. */
#include "camera_options.h"
#define C CAMERA_OPTIONS
#define STICK_X (*(volatile int *)0x4eff28)
#define STICK_ZR (*(volatile unsigned *)0x4eff2c)
extern int smt_native_held(unsigned),smt_native_menu(void);
static const float upper[]={.174532925f,.34906585f,.523598776f,.698131701f};
static const float lower[]={.174532925f,.34906585f,.523598776f,.610865238f,.698131701f};
unsigned smt_camera_choices(unsigned option) {
    return option==CAM_VSPEED?7:option==CAM_UP_LIMIT?4:option==CAM_DOWN_LIMIT?5:option>=CAM_ZL?4:2;
}
unsigned smt_camera_option(unsigned option) {
    if(option>=CAM_OPTIONS)return 0;
    unsigned count=smt_camera_choices(option),value=C->option[option];
    if(value>=count)value=0;
    unsigned def=option==CAM_VSPEED?2:option==CAM_UP_LIMIT?1:option==CAM_DOWN_LIMIT?3:option==CAM_ZR?1:0;
    value+=def;
    return value>=count?value-count:value;
}
void smt_camera_set_option(unsigned option,unsigned value) {
    if(option>=CAM_OPTIONS)return;
    unsigned count=smt_camera_choices(option);
    if(value>=count)return;
    unsigned def=option==CAM_VSPEED?2:option==CAM_UP_LIMIT?1:option==CAM_DOWN_LIMIT?3:option==CAM_ZR?1:0;
    C->option[option]=value>=def?value-def:value+count-def;
    if(option==CAM_VERTICAL && value)C->pitch=0;
    if(option==CAM_UP_LIMIT && C->pitch < -upper[value])C->pitch=-upper[value];
    if(option==CAM_DOWN_LIMIT && C->pitch > lower[value])C->pitch=lower[value];
}
unsigned smt_action_fresh(unsigned action) {
    return ((C->zl&2) && smt_camera_option(CAM_ZL)==action) ||
           ((STICK_ZR&2) && smt_camera_option(CAM_ZR)==action);
}
int smt_menu_input(void) {
    if(smt_native_menu())return 1;
    return !(*(volatile unsigned *)0x4650a8&1) && smt_action_fresh(ACTION_MENU);
}
static float vertical_gain(void) {
    static const float gain[]={.5f,.75f,1.f,1.25f,1.5f,1.75f,2.f};
    return gain[smt_camera_option(CAM_VSPEED)];
}
void smt_camera_step(unsigned cam) {
    if(C->used_sample==C->sample)return;
    C->used_sample=C->sample;
    if(cam<0x100000 || (*(volatile unsigned *)0x4650a8&1) ||
       *(volatile unsigned char *)(0x49f91c+0x18) || *(volatile unsigned *)(0x49f91c+0x1c))return;
    if(smt_action_fresh(ACTION_RESET)) { C->pitch=0;return; }
    if(*(volatile unsigned char *)(cam+0xb0)) {
        if(!smt_camera_option(CAM_LR_RESET)) {
            float p=C->pitch*.7f;
            C->pitch=p<.002f && p>-.002f?0:p;
        }
        return;
    }
    if(smt_camera_option(CAM_VERTICAL) || *(volatile short *)(cam+0xb2)>6)return;
    int y=C->y;
    if(smt_camera_option(CAM_INVERT_Y))y=-y;
    int magnitude=y<0?-y:y;
    if(magnitude<=40)return;
    float axis=(float)(magnitude-40)*(1.f/116.f);
    axis*=axis;
    if(y<0)axis=-axis;
    float p=C->pitch-axis*.0525f*vertical_gain();
    float lo=-upper[smt_camera_option(CAM_UP_LIMIT)],hi=lower[smt_camera_option(CAM_DOWN_LIMIT)];
    if(p<lo)p=lo;
    if(p>hi)p=hi;
    C->pitch=p;
}
static void tilt(volatile float *pos,float tx,float ty,float tz,float p) {
    if(p==0)return;
    float vx=pos[0]-tx,vy=pos[1]-ty,vz=pos[2]-tz;
    float square=vx*vx+vz*vz,hl;
    __asm__("vsqrt.f32 %0,%1":"=t"(hl):"t"(square));
    if(!(hl>1.f))return;
    float p2=p*p;
    float s=p*(1.f-p2*(1.f/6.f)*(1.f-p2*(1.f/20.f)));
    float c=1.f-p2*.5f*(1.f-p2*(1.f/12.f)*(1.f-p2*(1.f/30.f)));
    float nh=hl*c-vy*s,nv=hl*s+vy*c;
    if(nh<hl*.2f)nh=hl*.2f;
    float k=nh/hl;
    pos[0]=tx+vx*k;pos[1]=ty+nv;pos[2]=tz+vz*k;
}
void smt_camera_pitch(unsigned map) {
    if(smt_camera_option(CAM_VERTICAL))return;
    volatile float *f=(volatile float *)map;
    tilt(f+24,f[27],f[28],f[29],C->pitch);
}
void smt_camera_view(volatile float *pos,const float *in) {
    unsigned cam=*(volatile unsigned *)0x4474f4;
    if(cam<0x100000 || *(volatile unsigned *)cam!=0 || smt_camera_option(CAM_VERTICAL))return;
    tilt(pos,in[3],in[4],in[5],C->pitch);
}
