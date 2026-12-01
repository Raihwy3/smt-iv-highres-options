#ifndef SMT_CAMERA_OPTIONS_H
#define SMT_CAMERA_OPTIONS_H
#include <stdint.h>
enum { CAM_VERTICAL,CAM_INVERT_X,CAM_INVERT_Y,CAM_VSPEED,CAM_UP_LIMIT,CAM_DOWN_LIMIT,CAM_LR_RESET,CAM_ZL,CAM_ZR,CAM_OPTIONS };
enum { ACTION_OFF,ACTION_ATTACK,ACTION_MENU,ACTION_RESET };
typedef struct {
    unsigned option[CAM_OPTIONS];
    int y;
    unsigned zl;
    float pitch;
    unsigned sample,used_sample;
} CameraOptions;
_Static_assert(0x4eff90+sizeof(CameraOptions)<=0x4effd0,"Camera state exceeds writable tail");
#define CAMERA_OPTIONS ((volatile CameraOptions *)0x4eff90)
unsigned smt_camera_option(unsigned);
void smt_camera_set_option(unsigned,unsigned);
unsigned smt_camera_choices(unsigned);
unsigned smt_action_fresh(unsigned);
int smt_menu_input(void);
void smt_camera_step(unsigned);
void smt_camera_pitch(unsigned);
void smt_camera_view(volatile float*,const float*);
#endif
