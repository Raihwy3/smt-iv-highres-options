.syntax unified
.arch armv6k
.arm
.section .bootstrap,"ax",%progbits
.global smt_cstick_bootstrap
smt_cstick_bootstrap:
.ifdef SMT_SD_LOADER
    push {r0-r12,lr}
    bl smt_sd_load
    cmp r0,#0
    bmi 1f
    pop {r0-r12,lr}
    bl 0x100024
    b 0x100004
1:  svc 0x03
    b 1b
.else
    push {r0-r12,lr}
    ldr r1, =0xffff8001
    svc 0x35
    cmp r0, #0
    bmi 1f
    svc 0x33
    cmp r0, #0
    bmi 1f
    mov r7,r1
    mov r0,r1
    ldr r1, =0x4f1000
    mov r2,#0
    ldr r3,=__smt_extension_rx_size
    mov r4,#6
    mov r5,#5
    svc 0x70
    mov r6,r0
    mov r0,r7
    svc 0x23
    cmp r6,#0
    bmi 1f
    pop {r0-r12,lr}
    bl 0x100024
    b 0x100004
1:  svc 0x03
    b 1b
.endif
.ltorg
.section .text,"ax",%progbits
.global smt_input_frame, smt_input_exit
smt_input_frame:
    push {r4,lr}
    bl 0x11c5ec
    mov r4,r0
.ifdef SMT_FULL_SETTINGS
    bl smt_preferences_poll
.endif
    bl smt_cstick_poll
    mov r0,r4
    pop {r4,pc}
smt_input_exit:
    push {r0-r3,r12,lr}
.ifdef SMT_FULL_SETTINGS
    bl smt_preferences_flush
.endif
    bl smt_cstick_shutdown
    pop {r0-r3,r12,lr}
    b 0x101300
.global smt_ipc_buffer,smt_ipc_send,smt_ipc_connect,smt_ipc_close
smt_ipc_buffer:
    mrc p15,0,r0,c13,c0,3
    add r0,r0,#0x80
    bx lr
smt_ipc_send:
    svc 0x32
    bx lr
smt_ipc_connect:
    push {r0,lr}
    svc 0x2d
    pop {r2,lr}
    cmp r0,#0
    strge r1,[r2]
    bx lr
smt_ipc_close:
    svc 0x23
    bx lr
.global smt_ir_map,smt_ir_unmap,smt_ir_address_free,smt_system_tick
smt_ir_map:
    ldr r1,=0x13fff000
    mov r2,#1
    mov r3,#0x10000000
    svc 0x1f
    bx lr
smt_ir_unmap:
    ldr r1,=0x13fff000
    svc 0x20
    bx lr
smt_ir_address_free:
    push {r4-r6,lr}
    ldr r2,=0x13fff000
    svc 0x02
    cmp r0,#0
    cmpeq r4,#0               /* Kernel returns MemoryInfo.state in r4. */
    moveq r0,#1
    movne r0,#0
    pop {r4-r6,pc}
smt_system_tick:
    svc 0x28
    bx lr
.ltorg
