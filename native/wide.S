/* EU executable only. All continuations are checked by build_patch.py.
 * Fits in the existing zero padding of the final executable text page.
 */
.syntax unified
.arch armv6k
.fpu vfpv2
.arm
.section .text,"ax",%progbits
.global smt_init_wide, smt_set_wide, smt_profile_single_view
.global smt_capture_allocate, smt_capture_shape, smt_seed_shape
.global smt_hdr_half_height, smt_hdr_quarter_height
.global smt_light_list_reset, smt_light_append_bound
.global smt_capture_height_flag

smt_init_wide:
    push {r0-r3, r12, lr}
    mov r0, #0x700
    orr r0, r0, #1
    bl 0x1130bc
    pop {r0-r3, r12, lr}
    mov r1, #2                  /* displaced instruction */
    b 0x1054a8

smt_set_wide:
    mov r0, #0x700
    orr r0, r0, #1
    ldr r1, =0x4c6290           /* displaced PC-relative load */
    b 0x1130c0

/* Logical stereo controls game callbacks and camera data as well as display.
 * Keep that native state, but size each physical scene as a single wide view.
 */
smt_profile_single_view:
    mov r1, #0
.ifdef SMT_LOW_MEMORY
    mov r2, #0x500             /* one sample per physical wide pixel */
.endif
    cmp r1, #1                 /* displaced instruction */
    b 0x2bc7a8

/* The constructor reaches this site only for top-screen texture types 0/1.
 * Keep rotated pitch 512, extend the other axis to 1024 before allocation.
 */
smt_capture_allocate:
    mov r0, #1024
    str r0, [r4, #0x18]
    b 0x2c3404

/* FrameTex callbacks reset texture metadata to 512x512 before capture.
 * Restore the allocated top-screen shape before native copy arithmetic.
 */
smt_capture_shape:
    push {r4-r10, lr}           /* displaced prologue */
    cmp r0, #2
    movlo r12, #1024
    strlo r12, [r1, #0x18]
    b 0x2bfd0c

/* Low-memory captures contain 240 rows. The game's effect callbacks interpret
 * zero as a full 480-row capture. Correct only the returned flag, after the
 * native copy has completed; changing its internal flag would halve the copy.
 */
smt_capture_height_flag:
    mov r0, r8                 /* displaced instruction */
    ldr r12, =0x4e3a68         /* top scene at STATE + 0x88 */
    cmp r5, r12
    moveq r0, #1
    b 0x2bfe44

/* Two FrameTex seed-copy sites share the same live destination register.
 * r1 is reloaded by their next native instruction.
 */
smt_seed_shape:
    mov r1, #1024
    str r1, [r2, #0x18]
    bx lr

/* HDR scratch buffers are constructed separately from the four captures.
 * Preserve their 256/128 rotated pitches and double the other dimension.
 * These sites occur after the pitch store and before the height STM.
 */
smt_hdr_half_height:
    mov r4, r0                 /* displaced instruction */
    mov r1, #512
    b 0x280ebc

smt_hdr_quarter_height:
    mov r4, r0                 /* displaced instruction */
    mov r1, #256
    b 0x280f20

/* Rebuild the scene's active-light list each frame from bound resources.
 * The captured failure has eight entries and a null first resource;
 * the command builder dereferences wrapper+8 without checking it.
 * Keep the source wrapper list intact so later bindings are picked up.
 */
smt_light_list_reset:
    mov r0, #0
    str r0, [r9, #0xa4]
    ldm r4, {r4, r7}            /* displaced instruction */
    b 0x132540

smt_light_append_bound:
    cmp r1, #0
    bxeq lr
    ldr r2, [r1, #8]
    cmp r2, #0
    bxeq lr
    ldr r2, [r0, #0xa4]         /* displaced instruction */
    b 0x368440

/* FrameTex uses logical 400-wide quads and physical capture coordinates.
 * Double only the resulting horizontal texture coordinate. Keep the native
 * 400-wide geometry and every other FP register intact.
 */
.macro wide_uv name, continuation, dst, numerator, denominator
.global \name
\name:
    vdiv.f32 \dst, \numerator, \denominator
    vadd.f32 \dst, \dst, \dst
    b \continuation
.endm
wide_uv smt_uv_afterimage, 0x113288, s19, s17, s2
wide_uv smt_uv_transition, 0x113490, s19, s1, s3
wide_uv smt_uv_overlay, 0x113a1c, s19, s1, s0
wide_uv smt_uv_hdr_legacy, 0x117a44, s16, s18, s0
wide_uv smt_uv_blur_legacy, 0x117e0c, s16, s1, s0
wide_uv smt_uv_hdr, 0x119318, s19, s18, s0
wide_uv smt_uv_hdr_overlay, 0x1193fc, s18, s0, s1
wide_uv smt_uv_hdr_blur, 0x119544, s16, s2, s3
.ltorg
