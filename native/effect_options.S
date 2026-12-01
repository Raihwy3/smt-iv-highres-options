/* Optional effect switches. Instruction values/targets independently checked
 * against the EU executable and gking53's published Ghosting/Bloom cheats.
 * Runtime chooses either original operations or their cheat equivalents;
 * no self-modifying instructions or instruction-cache flush is needed. */
.syntax unified
.arch armv6k
.arm
.fpu vfpv2
.section .text,"ax",%progbits
.global smt_ghosting_uv,smt_bloom_left,smt_bloom_right
smt_ghosting_uv:
    push {r0,r1}
    mrs r0,cpsr
    ldr r1,=0x4eff80
    ldr r1,[r1]
    tst r1,#1
    bne 1f
    vneg.f32 s2,s0
    vadd.f32 s0,s0,s3
    vneg.f32 s5,s1
    vadd.f32 s1,s1,s4
    b 2f
1:  vmov.f32 s2,s6
    vmov.f32 s0,s3
    vmov.f32 s5,s6
    vmov.f32 s1,s4
2:  msr cpsr_f,r0
    pop {r0,r1}
    add r12,r4,#0xc00
    b 0x1dd07c
.macro bloom_hook name,resume
\name:
    push {r0,r1}
    mrs r0,cpsr
    ldr r1,=0x4eff80
    ldr r1,[r1]
    tst r1,#2
    bne 1f
    msr cpsr_f,r0
    pop {r0,r1}
    push {r4-r10,lr}
    b \resume
1:  msr cpsr_f,r0
    pop {r0,r1}
    mov r0,#0
    bx lr
.endm
bloom_hook smt_bloom_left,0x108304
bloom_hook smt_bloom_right,0x1084f4
.ltorg
