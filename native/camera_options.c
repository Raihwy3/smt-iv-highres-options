/* Native camera controls, adapted from navewave's MIT cam_stick.c.
 * Input ownership stays with our existing validated native IRRST client. */
#include "camera_options.h"
#define C CAMERA_OPTIONS
#define STICK_X (*(volatile int *)0x4eff28)
#define STICK_ZR (*(volatile unsigned *)0x4eff2c)
extern int smt_native_held(unsigned),smt_native_menu(void);
static const float upper[]={.174532925f,.34906585f,.523598776f,.698131701f};
static const float lower[]={.174532925f,.34906585f,.523598776f,.610865238f,.698131701f};
__attribute__((noinline)) unsigned smt_camera_choices(unsigned option) {
    return option==CAM_VSPEED?7:option==CAM_UP_LIMIT?4:option==CAM_DOWN_LIMIT?5:
           option==CAM_GYRO_INV?4:option>=CAM_ZL?ACTION_COUNT:2;
}
static unsigned cam_default(unsigned option) {
    return option==CAM_VSPEED?2:option==CAM_UP_LIMIT?1:option==CAM_DOWN_LIMIT?3:
           option==CAM_ZL?ACTION_GYRO:option==CAM_ZR?ACTION_ATTACK:
           option==CAM_L?ACTION_CAM_LEFT:option==CAM_R?ACTION_CAM_RIGHT:0;
}
__attribute__((noinline)) unsigned smt_camera_option(unsigned option) {
    if(option>=CAM_TOTAL)return 0;
    unsigned count=smt_camera_choices(option);
    unsigned value=option<CAM_OPTIONS?C->option[option]:
        option==CAM_L?C->opt_l:option==CAM_R?C->opt_r:C->opt_gyro_inv;
    if(value>=count)value=0;
    unsigned def=cam_default(option);
    value+=def;
    return value>=count?value-count:value;
}
__attribute__((noinline)) void smt_camera_set_option(unsigned option,unsigned value) {
    if(option>=CAM_TOTAL)return;
    unsigned count=smt_camera_choices(option);
    if(value>=count)return;
    unsigned def=cam_default(option);
    unsigned stored=value>=def?value-def:value+count-def;
    if(option<CAM_OPTIONS)C->option[option]=stored;
    else if(option==CAM_L)C->opt_l=(uint8_t)stored;
    else if(option==CAM_R)C->opt_r=(uint8_t)stored;
    else C->opt_gyro_inv=(uint8_t)stored;
    if(option==CAM_VERTICAL && value)C->pitch=0;
    if(option==CAM_UP_LIMIT && C->pitch < -upper[value])C->pitch=-upper[value];
    if(option==CAM_DOWN_LIMIT && C->pitch > lower[value])C->pitch=lower[value];
}
__attribute__((noinline)) static unsigned action_mask(unsigned action,unsigned mask) {
    return ((C->zl&mask) && smt_camera_option(CAM_ZL)==action) ||
           ((STICK_ZR&mask) && smt_camera_option(CAM_ZR)==action) ||
           ((C->lr&mask) && smt_camera_option(CAM_L)==action) ||
           (((C->lr>>2)&mask) && smt_camera_option(CAM_R)==action);
}
unsigned smt_action_held(unsigned action) { return action_mask(action,1); }
unsigned smt_action_fresh(unsigned action) { return action_mask(action,2); }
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
        GYRO->yaw_off=0;GYRO->pitch_off=0;
        return;
    }
    if(cam==*(volatile unsigned *)0x4474f4) {
        if(smt_native_held(4)) GYRO->cam_mirror=0;
        else if(smt_native_held(3)) GYRO->cam_mirror=1;
        volatile float *lat=(volatile float *)(cam+0x148);
        for(unsigned i=0;i<11;i++) {
            float v=lat[i];
            if(v<0.f)v=-v;
            lat[i]=GYRO->cam_mirror?-v:v;
        }
    }
    if(smt_action_held(ACTION_GYRO) && *(volatile short *)(cam+0xb2)<=6) {
        int gz=C->gyro_z, gy=C->gyro_y;
        unsigned ginv=smt_camera_option(CAM_GYRO_INV);
        if(gz>10 || gz<-10) {
            if(ginv&1)gz=-gz;
            unsigned look=*(volatile unsigned *)0x4eff30;
            if(look<50u || look>200u)look=100u;
            float yw=GYRO->yaw_off+(float)gz*(4.f*.0174532925f/(14.375f*100.f*100.f))*(float)look;
            if(yw<-1.2f)yw=-1.2f;
            if(yw>1.2f)yw=1.2f;
            GYRO->yaw_off=yw;
        }
        if(gy>10 || gy<-10) {
            if(ginv&2)gy=-gy;
            float gp=GYRO->pitch_off-(float)gy*(4.f*.0174532925f/(14.375f*100.f))*vertical_gain();
            if(gp<-.65f)gp=-.65f;
            if(gp>.65f)gp=.65f;
            GYRO->pitch_off=gp;
        }
    } else {
        float yw=GYRO->yaw_off*.72f, gp=GYRO->pitch_off*.72f;
        GYRO->yaw_off=(yw<.002f && yw>-.002f)?0.f:yw;
        GYRO->pitch_off=(gp<.002f && gp>-.002f)?0.f:gp;
    }
    if(smt_camera_option(CAM_VERTICAL) || *(volatile short *)(cam+0xb2)>6)return;
    float lo=-upper[smt_camera_option(CAM_UP_LIMIT)],hi=lower[smt_camera_option(CAM_DOWN_LIMIT)];
    int y=C->y;
    if(smt_camera_option(CAM_INVERT_Y))y=-y;
    int magnitude=y<0?-y:y;
    if(magnitude<=40)return;
    float axis=(float)(magnitude-40)*(1.f/116.f);
    axis*=axis;
    if(y<0)axis=-axis;
    float p=C->pitch-axis*.0525f*vertical_gain();
    if(p<lo)p=lo;
    if(p>hi)p=hi;
    C->pitch=p;
}
static void tilt(volatile float *pos,float tx,float ty,float tz,float p,float yw) {
    if(p==0.f && yw==0.f)return;
    float vx=pos[0]-tx,vy=pos[1]-ty,vz=pos[2]-tz;
    if(yw!=0.f) {
        float y2=yw*yw;
        float sy=yw*(1.f-y2*(1.f/6.f)*(1.f-y2*(1.f/20.f)));
        float cy=1.f-y2*.5f*(1.f-y2*(1.f/12.f)*(1.f-y2*(1.f/30.f)));
        float nx=vx*cy-vz*sy, nz=vx*sy+vz*cy;
        vx=nx; vz=nz;
    }
    if(p==0.f) { pos[0]=tx+vx;pos[2]=tz+vz;return; }
    if(p<-1.1f)p=-1.1f;
    if(p>1.1f)p=1.1f;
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
    float p=(smt_camera_option(CAM_VERTICAL)?0.f:C->pitch)+GYRO->pitch_off;
    float yw=GYRO->yaw_off;
    if(p==0.f && yw==0.f)return;
    volatile float *f=(volatile float *)map;
    tilt(f+24,f[27],f[28],f[29],p,yw);
}
void smt_camera_view(volatile float *pos,const float *in) {
    unsigned cam=*(volatile unsigned *)0x4474f4;
    if(cam<0x100000 || *(volatile unsigned *)cam!=0)return;
    float p=(smt_camera_option(CAM_VERTICAL)?0.f:C->pitch)+GYRO->pitch_off;
    float yw=GYRO->yaw_off;
    if(p==0.f && yw==0.f)return;
    tilt(pos,in[3],in[4],in[5],p,yw);
}
