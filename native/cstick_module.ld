/* Native C-stick extension. Bootstrap protects one added data page RX.
 * Mutable input/preferences stay in the original unused writable page tail. */
smt_game_settings_initialize = 0x18b660;
smt_game_settings_update = 0x18b878;
smt_game_settings_draw = 0x18b39c;
smt_game_key = 0x2c1884;
smt_game_display_mode_raw = 0x1130c0;
smt_game_text_width = 0x2b7178;
smt_game_text = 0x2be7d0;
smt_game_sprite = 0x2bf4b4;
smt_game_group = 0x2bf5ac;
smt_native_held = 0x2c1828;
smt_native_attack = 0x2567c0;
__smt_extension_rx_size = 0x1000;
SECTIONS {
    .bootstrap 0x3fe800 : { KEEP(*(.bootstrap)) }
    ASSERT(SIZEOF(.bootstrap) <= 0x800, "Bootstrap exceeds reserved text padding")
    /* LayeredFS injects at the ExHeader text end, 0x3fe69c, even when IPS
     * has populated that padding. Reserve through 0x3fe800 for its loader. */
    . = 0x4f1000;
    .text : { *(.text*) *(.rodata*) }
    .data : { *(.data*) *(.bss*) *(COMMON) }
    /DISCARD/ : { *(.ARM.attributes) *(.comment) *(.ARM.exidx*) *(.ARM.extab*) }
    ASSERT(SIZEOF(.data) == 0, "Settings state must not live in executable padding")
    ASSERT(. <= 0x4f2000, "Native input/settings extension exceeds one RX page")
    /* Constructor size/offsets are build assertions, not runtime resources.
     * INFO keeps this section out of the flat executable module. */
    .smt_layout 0 (INFO) : { *(.smt_layout) }
}
