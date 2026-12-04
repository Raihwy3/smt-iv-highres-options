.syntax unified
.arch armv6k
.arm
.section .text,"ax",%progbits
.global smt_burroughs_open
/* Entered through command dispatch's jump table. r4 and the original caller's
 * stack belong to 0x1d0648. Reuse its native paused submenu transition only
 * after initializing our separate Settings state. */
smt_burroughs_open:
    bl smt_settings_begin
    b 0x1d0eb8

.ifdef SMT_FULL_SETTINGS
/* The parent command is a genuine table-driven group. Only the leaf
 * categories allocate an option owner and pause the camp menu. */
.macro category name, number
.global smt_open_\name
smt_open_\name:
    mov r0, #\number
    bl smt_settings_category_begin
    b 0x1d0eb8
.endm
category graphics, 1
category controls, 2
category audio, 3
category gameplay, 4
category partner, 5

.macro category_icon name, number, icon
.global smt_icon_\name
smt_icon_\name:
    cmp r3, #0
.ifdef SMT_RUNTIME_ASSETS
    ldrne r3, =(43+\icon)
    ldreq r3, =\icon
.else
    ldrne r3, =(777+2*\number)
    ldreq r3, =(776+2*\number)
.endif
    ldrne r0, =(771+2*\number)
    ldreq r0, =(770+2*\number)
    str r3, [r1]
    str r0, [r2]
    bx lr
.endm
category_icon graphics, 0, 66
category_icon controls, 1, 75
category_icon audio, 2, 61
category_icon gameplay, 3, 58
category_icon partner, 4, 52
.endif

.global smt_settings_draw_route
/* Leaf option pages share the native Difficulty panel route. The parent
 * Settings group has no option owner and stays in the native icon drawer. */
smt_settings_draw_route:
 .ifdef SMT_FULL_SETTINGS
    cmp r4, #29
    cmpne r4, #30
    cmpne r4, #31
    cmpne r4, #32
    cmpne r4, #35
 .else
    cmp r4, #40
 .endif
    cmpne r4, #39
    b 0x197124

/* Keep the game's logical stereo/callback state intact. UI quad displacement
 * and scene stereo are separate: 2D modes keep UI on the screen plane;
 * Supersample 3D retains native per-eye UI, cameras and presentation. */
.global smt_aa_request, smt_lcd_request, smt_eye_query, smt_present_eye
smt_aa_request:
    ldr r12, =0x4eff00
    cmp r0, #1                 /* bottom-screen request stays native */
    beq 1f
    str r1, [r12, #4]
    ldr r12, [r12]
    cmp r12, #1
    cmpne r12, #2
    moveq r1, #0
    cmp r12, #3
    movhs r1, #1
1:  ldr r2, =0x4e39e0          /* displaced literal */
    b 0x105e40

smt_lcd_request:
    ldr r12, =0x4eff00
    str r0, [r12, #8]
    ldr r12, [r12]
    cmp r12, #1
    cmpne r12, #3
    moveq r0, #0x700
    cmp r12, #2
    ldreq r0, =0x701
    ldr r1, =0x4c6290          /* displaced literal */
    b 0x1130c0

smt_eye_query:
    ldr r12, =0x4eff00
    ldr r12, [r12]
    sub r12, r12, #1
    cmp r12, #2
    movls r0, #0
    bxls lr
    b 0x2c5460

smt_present_eye:
    ldr r12, =0x4eff00
    ldr r12, [r12]
    sub r12, r12, #1
    cmp r12, #2
    movhi r9, r1
    movls r9, #0
    b 0x10ec78

/* AA=1 normally suppresses secondary-eye effects. Supersample 3D needs
 * those callbacks despite its AA layout. Only dispatch gates use this query;
 * native viewport, capture, downsample and resolve keep the actual AA value. */
.global smt_effect_eye_query
smt_effect_eye_query:
    ldr r12, =0x4eff00
    ldr r12, [r12]
    cmp r12, #4
    moveq r0, #0
    bxeq lr
    b 0x2c013c

.global smt_output_ready, smt_capture_shape, smt_capture_flag, smt_seed_shape
smt_output_ready:
    mov r0, #400
    str r0, [r4, #0x1c]
    str r0, [r4, #0x48]
    bl smt_output_width
    mov r0, #1
    add sp, sp, #100
    b 0x1057e4

/* Presentation uses the registered output descriptors, not STATE widths.
 * Retain the larger allocations but expose only the current image width in
 * every top descriptor (including inactive triple-buffer slots). Bottom
 * descriptors are 320 wide and must remain unchanged. Registry buckets hold
 * descriptor links at +24; +16 is rotated width. Only output buffers live here.
 * This helper uses caller-saved registers only. */
.global smt_output_width
smt_output_width:
    ldr r1, =0x4c6334
    mov r2, #32
3:  ldr r3, [r1], #4
4:  cmp r3, #0
    beq 5f
    ldr r12, [r3, #16]
    cmp r12, #320
    strne r0, [r3, #16]
    ldr r3, [r3, #24]
    b 4b
5:  subs r2, r2, #1
    bne 3b
    bx lr

/* Equal-capacity capture shapes: 512x512 and 256x1024. The native callbacks
 * reset dimensions, so restore the current layout at every capture entry. */
smt_capture_shape:
    push {r4-r10, lr}
    cmp r0, #2
    beq 2f
    ldr r12, =0x4eff00
    ldr r12, [r12]
    cmp r12, #2
    moveq r2, #256
    moveq r3, #1024
    movne r2, #512
    movne r3, #512
    str r2, [r1, #0x14]
    str r3, [r1, #0x18]
2:  b 0x2bfd0c

smt_capture_flag:
    mov r0, r8
    ldr r12, =0x4e3a68
    cmp r5, r12
    ldreq r12, =0x4eff00
    ldreq r12, [r12]
    cmpeq r12, #2
    moveq r0, #1
    b 0x2bfe44

smt_seed_shape:
    push {r12}
    ldr r12, =0x4eff0c
    ldr r12, [r12]
    mov r1, #512
    lsr r1, r1, r12
    str r1, [r2, #0x14]
    mov r1, #512
    lsl r1, r1, r12
    str r1, [r2, #0x18]
    pop {r12}
    bx lr

.fpu vfpv2
/* A frozen menu background may retain the previous mode's capture. Derive
 * sampling from the actual texture rather than the newly selected mode.
 * Native layouts are square (or initially 512x400); wide layouts are 1:4,
 * including the HDR downsample chain. CLZ obtains a 0/1 table index without
 * changing CPSR flags. All temporaries are saved by the instruction hook. */
smt_uv_factor:
    vpush {d0}
    ldr r0, [r12, #20]
    ldr r12, [r12, #24]
    clz r0, r0
    clz r12, r12
    sub r12, r0, r12
    add r12, r12, #1
    lsr r12, r12, #1
    and r12, r12, #1
    add r12, pc, r12, lsl #2
    vldr s0, [r12, #4]
    bx lr
    .word 0x3f800000, 0x40000000
.macro wide_uv name, continuation, dst, numerator, denominator, texture
.global \name
\name:
    vdiv.f32 \dst, \numerator, \denominator
    push {r0, r1, r12, lr}
    mov r12, \texture
    bl smt_uv_factor
    vmul.f32 \dst, \dst, s0
    vpop {d0}
    pop {r0, r1, r12, lr}
    b \continuation
.endm
wide_uv smt_uv_afterimage, 0x113288, s19, s17, s2, r1
wide_uv smt_uv_transition, 0x113490, s19, s1, s3, r1
wide_uv smt_uv_overlay, 0x113a1c, s19, s1, s0, r1
wide_uv smt_uv_hdr_legacy, 0x117a44, s16, s18, s0, r6
wide_uv smt_uv_blur_legacy, 0x117e0c, s16, s1, s0, r6
wide_uv smt_uv_hdr, 0x119318, s19, s18, s0, r7
wide_uv smt_uv_hdr_overlay, 0x1193fc, s18, s0, s1, r1
wide_uv smt_uv_hdr_blur, 0x119544, s16, s2, s3, r5
.global smt_smirk_def_hook
smt_smirk_def_hook:
    mrs r12, cpsr
    ldr r0, =0x4eff88
    ldr r0, [r0]
    tst r0, #2
    movne r0, #0
    ldrheq r0, [r8, #0xfa]
    msr cpsr_f, r12
    bx lr
.global smt_smirk_hit_r0_hook
smt_smirk_hit_r0_hook:
    mrs r12, cpsr
    ldr r0, =0x4eff88
    ldr r0, [r0]
    tst r0, #2
    movne r0, #0
    ldrheq r0, [r5, #0xc6]
    msr cpsr_f, r12
    bx lr
.global smt_smirk_hit_r1_hook
smt_smirk_hit_r1_hook:
    mrs r12, cpsr
    ldr r1, =0x4eff88
    ldr r1, [r1]
    tst r1, #2
    movne r1, #0
    ldrheq r1, [r5, #0xc6]
    msr cpsr_f, r12
    bx lr
.global smt_weak_strip_smirk_hook
smt_weak_strip_smirk_hook:
    push {r3, lr}
    sub sp, sp, #8
    str r9, [sp]
    ldr r3, [r4]
    bl smt_weak_strip_smirk
    add sp, sp, #8
    pop {r3, pc}
.global smt_skill_exec_hook
smt_skill_exec_hook:
    ldr r1, [r4]
    ldr r2, [sp, #0x188]
    b smt_skill_exec
.global smt_phys_stat_hook
smt_phys_stat_hook:
    push {r0, r1, r2, r3, r12, lr}
    vpush {d0-d1}
    mov r0, r7
    bl smt_is_phys_skill
    cmp r0, #0
    vpop {d0-d1}
    vmulne.f32 s20, s20, s3
    vaddne.f32 s20, s20, s22
    vmlaeq.f32 s20, s22, s3
    pop {r0, r1, r2, r3, r12, pc}
.global smt_ailment_smirk_hook
smt_ailment_smirk_hook:
    vmul.f32 s21, s0, s17
    push {r0-r5, r12, lr}
    vpush {d0-d1}
    mrs r4, cpsr
    ldr r0, [sp, #0x138]
    ldr r1, [sp, #0x1a8]
    add r2, sp, #0x78
    ldr r2, [r2, r5, lsl #2]
    bl smt_ailment_smirk_boost
    cmp r0, #0
    vldrne s0, 1f
    vmulne.f32 s21, s21, s0
    msr cpsr_f, r4
    vpop {d0-d1}
    pop {r0-r5, r12, pc}
1:  .word 0x3fc00000
.global smt_scissor_wide_hook
smt_scissor_wide_hook:
    cmp r6, #700
    lslgt r8, r8, #1
    lslgt sl, sl, #1
    add r0, r8, sl
    bx lr
.ltorg
