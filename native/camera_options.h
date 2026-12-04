#ifndef SMT_CAMERA_OPTIONS_H
#define SMT_CAMERA_OPTIONS_H
#include <stdint.h>
enum { CAM_VERTICAL,CAM_INVERT_X,CAM_INVERT_Y,CAM_VSPEED,CAM_UP_LIMIT,CAM_DOWN_LIMIT,CAM_LR_RESET,CAM_ZL,CAM_ZR,CAM_OPTIONS };
enum { CAM_L=CAM_OPTIONS,CAM_R,CAM_GYRO_INV,CAM_TOTAL };
enum { ACTION_OFF,ACTION_ATTACK,ACTION_MENU,ACTION_RESET,ACTION_GYRO,ACTION_CAM_LEFT,ACTION_CAM_RIGHT,ACTION_COUNT };
typedef struct {
    unsigned option[CAM_OPTIONS];
    int y;
    unsigned zl;
    float pitch;
    unsigned sample,used_sample;
    uint8_t opt_l,opt_r,lr,opt_gyro_inv;
    int16_t gyro_z,gyro_y;
} CameraOptions;
_Static_assert(0x4eff90+sizeof(CameraOptions)<=0x4effd0,"Camera state exceeds writable tail");
#define CAMERA_OPTIONS ((volatile CameraOptions *)0x4eff90)
typedef struct {
    int32_t status; uint32_t service, memory, enabled, mapped, last_idx;
    float yaw_off, pitch_off;
    int32_t bias_z, bias_p;
    int16_t prev_z, prev_p;
    uint16_t still_cnt;
    uint8_t cam_mirror, _gpad;
} GyroClient;
_Static_assert(0x5006c0+sizeof(GyroClient)<=0x500700,"Gyro state overlaps preferences");
#define GYRO ((volatile GyroClient *)0x5006c0)
unsigned smt_camera_option(unsigned);
void smt_camera_set_option(unsigned,unsigned);
unsigned smt_camera_choices(unsigned);
unsigned smt_action_held(unsigned);
unsigned smt_action_fresh(unsigned);
int smt_menu_input(void);
void smt_camera_step(unsigned);
void smt_camera_pitch(unsigned);
void smt_camera_view(volatile float*,const float*);
#endif
