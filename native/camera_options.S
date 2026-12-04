.syntax unified
.arch armv6k
.fpu vfpv2
.arm
.section .text,"ax",%progbits
.macro camera_save
    push {r0-r3,r12,lr}
    mrs r12,cpsr
    push {r4,r12}
    vpush {d0-d7}
.endm
.macro camera_restore
    vpop {d0-d7}
    pop {r4,r12}
    msr cpsr_f,r12
    pop {r0-r3,r12,lr}
.endm
.global smt_camera_pitch_hook,smt_camera_view_hook
smt_camera_pitch_hook:
    vstr s0,[r4,#100]
    camera_save
    mov r0,r4
    bl smt_camera_pitch
    camera_restore
    bx lr
smt_camera_view_hook:
    vstmia r1,{s0-s2}
    camera_save
    mov r0,r1
    mov r1,sp
    bl smt_camera_view
    camera_restore
    bx lr
