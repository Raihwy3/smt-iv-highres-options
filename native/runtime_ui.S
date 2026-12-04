.syntax unified
.arch armv6k
.arm
.section .text.runtime_ui,"ax",%progbits
/* Displaced native entry instructions; wrappers always call these instead
 * of recursing through the patched service entry. */
.global smt_native_table
smt_native_table:
    cmp r0, #67
    b 0x2c0f1c
.global smt_native_layout
smt_native_layout:
    push {r4,lr}
    b 0x2bf728
