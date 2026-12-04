.syntax unified
.arch armv6k
.arm
.fpu vfpv2
.section .text,"ax",%progbits
.macro preserve_gain field=0
    push {r0-r3,r12,lr}
    mrs r12,cpsr
    push {r4,r12}
    vpush {d0-d7}
    .if \field
    ldr r0,[r9,#4]
    .endif
    bl smt_camera_step
    bl smt_look_gain
.endm
.macro restore_gain
    vpop {d0-d7}
    pop {r4,r12}
    msr cpsr_f,r12
    pop {r0-r3,r12,lr}
.endm
.global smt_world_look_speed,smt_field_look_speed
smt_world_look_speed:
    vldr s17,1f
    preserve_gain
    vmul.f32 s17,s17,s0
    restore_gain
    b 0x264400
1:  .float 3.0
smt_field_look_speed:
    preserve_gain 1
    vmul.f32 s16,s16,s0
    vmul.f32 s17,s17,s0
    vmul.f32 s18,s18,s0
    restore_gain
    ldr r0,[r9,#4]
    b 0x2d2078
