/* Native C-stick extension. Bootstrap protects eight added code pages RX.
 * Input/preferences use the original writable tail; interpolation tables and
 * timing state use separate writable pages at 0x4fb000..0x501000. */
smt_game_settings_initialize = 0x18b660;
smt_game_settings_update = 0x18b878;
smt_game_settings_draw = 0x18b39c;
smt_game_key = 0x2c1884;
smt_game_display_mode_raw = 0x1130c0;
smt_game_text_width = 0x2b7178;
smt_game_text = 0x2be7d0;
smt_sprite_resource = 0x2b01e8;
smt_native_sprite_descriptor = 0x2af930;
smt_game_sprite = 0x2bf4b4;
smt_game_group = 0x2bf5ac;
smt_native_held = 0x2c1828;
smt_native_attack = 0x2567c0;
__smt_extension_rx_size = 0x8000;
SECTIONS {
    .bootstrap 0x3fe800 : { KEEP(*(.bootstrap)) }
    ASSERT(SIZEOF(.bootstrap) <= 0x800, "Bootstrap exceeds reserved text padding")
    /* LayeredFS injects at the ExHeader text end, 0x3fe69c, even when IPS
     * has populated that padding. Reserve through 0x3fe800 for its loader. */
    . = 0x4f1000;
    .text : { *(.text*) *(.rodata*) *(.ext*.text*) *(.ext*.rodata*) }
    .data : { *(.data*) *(.bss*) *(COMMON) }
    /DISCARD/ : { *(.ARM.attributes) *(.comment) *(.ARM.exidx*) *(.ARM.extab*) }
    ASSERT(SIZEOF(.data) == 0, "Settings state must not live in executable padding")
    ASSERT(. <= 0x4f9000, "Native input/settings extension exceeds eight RX pages")
    /* Constructor size/offsets are build assertions, not runtime resources.
     * INFO keeps this section out of the flat executable module. */
    .smt_layout 0 (INFO) : { *(.smt_layout) }
}

smt_game_help = 0x29f174;
smt_bgm_level = 0x2cabc4;
smt_se_level = 0x21f3b8;
smt_voice_level = 0x2e0b48;
smt_bgm_percent = 0x1fe3d4;
smt_se_percent = 0x1ea80c;
smt_voice_percent = 0x21f414;
smt_se_secondary = 0x20fde4;
smt_audio_apply = 0x2c5ac0;
smt_audio_initialize_raw = 0x2f4cf0;
smt_audio_update_raw = 0x1ea944;
smt_game_animation = 0x2bdb14;
smt_animation_x = 0x2befd0;
smt_animation_y = 0x2befc4;

smt_bgm_current = 0x25a114;
smt_bgm_refresh = 0x25a074;
smt_menu_sound = 0x2b9224;
smt_voice_stop = 0x2bc26c;
smt_audio_time = 0x2bfff0;
smt_voice_play = 0x2bfe50;
smt_touch_create = 0x29e35c;
smt_touch_state = 0x29d964;
smt_touch_x = 0x1c3588;
smt_touch_y = 0x1c35a0;
smt_touch_pop = 0x2b9068;
smt_audio_save = 0x2e0ca8;

smt_native_menu = 0x24c504;

