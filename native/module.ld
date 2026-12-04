SECTIONS {
    . = 0x3fe6a0;
    .text : { *(.text*) }
    /DISCARD/ : { *(.ARM.attributes) *(.comment) }
    ASSERT(. <= 0x3ff000, "Hooks exceed existing text-page padding")
}
