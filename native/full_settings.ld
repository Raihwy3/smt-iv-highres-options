/* Native options and offline DLC browser. Bootstrap protects ten code pages RX.
 * Input/preferences use the original writable tail; interpolation tables and
 * timing state use separate writable pages at 0x4ff000..0x505000. */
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
__smt_extension_rx_size = 0xe000;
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
    ASSERT(. <= 0x4ff000, "Native input/settings extension exceeds fourteen RX pages")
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


/* Native DLC cache setup, as used by AOCMain. */
smt_addon_layout_load = 0x2c4e7c;
smt_addon_texture_load = 0x2c5b0c;

/* Gameplay options: SkillData table access and Apocalypse mechanics hooks. */
smt_table_handle = 0x2c0f18;
smt_table_data = 0x2c0ef0;
smt_table_count = 0x2c0ea0;
smt_guest_state = 0x2b6ec0;
smt_set_battle_partner_raw = 0x3c86b8;
smt_clear_battle_partner_raw = 0x2b6ed8;
smt_charon_fee_raw = 0x3bf6e4;
smt_field_mgr = 0x2c2b70;
smt_player_state = 0x2b674c;
smt_enemy_set_state_raw = 0x253b10;
smt_has_pierce_raw = 0x22abe4;
smt_roll_smirk_raw = 0x2289b4;
smt_set_smirk_raw = 0x22aa74;
smt_get_skill_row_raw = 0x2ae454;
smt_battle_unit_extra = 0x27dd08;
smt_heal_mult_raw = 0x3bdc80;
smt_file_load_raw = 0x2c5e80;
smt_battle_ctx_raw = 0x293d00;
smt_fcram_texture_load = 0x2e14fc;
smt_free_buf = 0x2c43b4;
smt_free_tex = 0x2c0ac0;
smt_camp_top_flush_raw = 0x2c1bb8;
/* Extra save slots (Pages 2-5 on SDMC, Page 1 vanilla savedata). */
smt_save_exists_raw = 0x2d5e28;
smt_save_read_raw = 0x210438;
smt_save_write_raw = 0x210504;
smt_save_check_raw = 0x214870;
smt_saveload_update_raw = 0x1c8d28;
smt_saveload_draw_raw = 0x214980;
smt_bottom_bar_set = 0x2b87f4;
smt_get_difficulty_raw = 0x2976f0;
smt_set_difficulty_raw = 0x195408;
smt_diff_table_raw = 0x439ae8;
