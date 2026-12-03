/* Native frame-boundary selector + navewave's adaptive hardware logic gate.
 * The gate arithmetic is adapted from src/plugin_gate.c (MIT). */
#include <stdint.h>
#define W(a) (*(volatile uint32_t *)(a))
#define B(a) (*(volatile unsigned char *)(a))
#define S 0x504000u
#define ACTIVE W(S+0x1d8)
#define REQUEST W(0x4eff84)
#define HALF 0x3f000000u
#define ONE 0x3f800000u
#define T_LOGIC 8962315u
#define T_DUE 7797214u
#define LAST W(S+0x200)
#define ACC W(S+0x204)
extern uint64_t smt_system_tick(void);
extern void frame_c(void),spr_restore(void);
void smt_fps_begin(void) {
    unsigned wanted=REQUEST==1;
    if(wanted!=ACTIVE) {
        if(wanted) {
            W(S+0x1e0)=W(0x4e39e0+0x1c0);
            W(S+0x1e4)=W(0x4e39e0+0x1c4);
            /* Fresh epoch prevents any old interpolation record matching a
             * new tick, while keeping allocated tables for repeated toggles. */
            W(S)=(W(S)+0x10000u)|1u;
            B(S+5)=0;B(S+0x80)=0;
            B(S+0x82)=B(S+0x83)=1;
            B(0x4fffc4)=1;
        } else {
            /* Undo the camera midpoint before returning to native logic.
             * Sprite/extension values normally restore at scheduler run-end. */
            frame_c();spr_restore();
            unsigned sw=W(0x501fdc);
            for(unsigned i=0;i<2;i++) if(sw&(1u<<i)) W(0x4d9758+i*20)=W(0x501fd4+i*4);
            W(0x501fdc)=0;
            W(0x4e39e0+0x1c0)=W(S+0x1e0);
            W(0x4e39e0+0x1c4)=W(S+0x1e4);
            B(S+4)=1;W(S+8)=ONE;
        }
        ACTIVE=wanted;LAST=ACC=0;
    }
    if(!ACTIVE)return;
    uint32_t now=(uint32_t)smt_system_tick();
    uint32_t c=W(S);
    unsigned logic=1;
    float dt=.5f;
    if(LAST) {
        uint32_t elapsed=now-LAST;
        if(elapsed>4*T_LOGIC)elapsed=T_LOGIC;
        int32_t budget=(int32_t)ACC+(int32_t)elapsed;
        /* Parity alone is unsafe when presentation exceeds 60 Hz. Keep a
         * real-time 30 Hz budget, including any fractional tick borrowed by
         * the early deadline, instead of forcing every other frame to run. */
        logic=budget>=(int32_t)T_DUE;
        if(logic)budget-=(int32_t)T_LOGIC;
        if(budget>(int32_t)T_LOGIC)budget=T_LOGIC;
        ACC=(uint32_t)budget;
        if(elapsed>T_LOGIC)elapsed=T_LOGIC;
        dt=(float)elapsed/(float)T_LOGIC;
    }
    /* The upstream core increments before choosing parity. Allow repeated
     * draw-only frames without advancing its logical tick/record numbers. */
    if((c&1u)!=logic)W(S)=logic?c+1:c-1;
    LAST=now;
    union { float f; uint32_t bits; } every={dt};
    W(S+0x1c0)=every.bits;
}
