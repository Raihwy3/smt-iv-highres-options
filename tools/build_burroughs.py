#!/usr/bin/env python3
"""Build Burroughs Settings with five automatic display modes and native artwork."""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import subprocess
import sys
import zipfile

from integrate_fps import prepare as prepare_fps, encode_branch as fps_branch, RX_END, IMAGE_END
from analyze_config import analyze, tables
from menu_assets import build_assets
from build_patch import BASE, CAVE, CAVE_END, ROOT, ARM, apply_ips, branch, make_ips

# Luma installs romfsredir at the original text end, ignoring IPS occupancy.
# The observed/current payload fits below 0x3fe800; keep our module above it.
MENU_CAVE = 0x3FE800
LAYEREDFS_START = 0x3FE69C


def command_table(original, categories=False):
    chunks = tables(original)
    if len(chunks) != 1 or chunks[0][0] != 16 or chunks[0][1] != 100:
        raise ValueError('Unexpected CampComTable layout')
    payload = chunks[0][2]
    rows = [payload[i:i + 100] for i in range(0, len(payload), 100)]
    if any(row[0] == 0x28 for row in rows):
        raise ValueError('Command 0x28 is already used')
    source = next(row for row in rows if row[0] == 0x29)
    if source[1] != 9:
        raise ValueError('Play Log is not in the expected Burroughs group')
    row = bytearray(source)
    row[0:4] = bytes((0x28, 9, 13 if categories else 0, 0))
    row[4:86] = b'Change game settings.\0'.ljust(82, b'\0')
    # Preserve the same disabled-context flags as Play Log, including gates that
    # prevent navigation while other game actions own the camp menu.
    extra=bytes(row)
    if categories:
        for command,parent,description in ((29,13,b'Graphics options.'),(30,13,b'Camera and buttons.'),(31,13,b'Audio options.'),(32,13,b'Apocalypse combat and partner options.'),(35,4,b'Choose your active battle partner.')):
            if any(r[0]==command for r in rows):raise ValueError('Category command already occupied')
            child=bytearray(source)
            child[:4]=bytes((command,parent,0,0))
            child[4:86]=(description+b'\0').ljust(82,b'\0')
            extra+=child
    out = bytearray(original[:32] + payload + extra)
    struct.pack_into('<I', out, 20, len(payload) + len(extra))
    out += bytes((-len(out)) % 16)
    assert tables(out)[0][2] == payload + extra
    return bytes(out)


def read_ips_records(data):
    if data[:5] != b'PATCH':
        raise ValueError('Invalid previous IPS')
    at = 5
    while data[at:at + 3] != b'EOF':
        offset, size = int.from_bytes(data[at:at + 3], 'big'), int.from_bytes(data[at + 3:at + 5], 'big')
        if not size or at + 5 + size > len(data):
            raise ValueError('Unsupported previous IPS record')
        yield offset, size
        at += 5 + size
    if at + 3 != len(data):
        raise ValueError('Unexpected IPS trailer')


def build(dump, output, cstick=False, full=False, runtime=False):
    if runtime and not full:raise ValueError("Runtime resources require full Settings")
    if full and not cstick: raise ValueError("Full Settings requires the native C-stick extension")
    analyze(dump)
    code = (dump / 'exefs/code.bin').read_bytes()
    exheader = (dump / 'exheader.bin').read_bytes()
    data_base, _, data_bytes, bss_bytes = struct.unpack_from('<4I', exheader, 0x30)
    bss_end = data_base + data_bytes + bss_bytes
    if not bss_end <= 0x4eff00 < 0x4eff10 <= ((bss_end+4095)&~4095):
        raise ValueError('Renderer preferences do not fit unused writable page tail')
    if any(code[CAVE - BASE:CAVE_END - BASE]):
        raise ValueError('Settings hook padding is not empty')
    output.mkdir(parents=True, exist_ok=True)
    objects = []
    for source in ('menu_controller.c', 'config_adapter.c') + (('cstick.c',) if cstick else ()) + (('full_settings.c','fps_control.c','offline_addons.c','gameplay_options.c','save_slots.c','camera_options.c','preferences.c') if full else ()) + (('runtime_ui.c',) if runtime else ()):
        obj = output / (Path(source).stem + '.o')
        subprocess.run([str(ARM / 'arm-none-eabi-gcc'), '-DSMT_NATIVE_MENU', *(['-DSMT_FULL_SETTINGS'] if full else []), *(['-DSMT_RUNTIME_ASSETS'] if runtime else []), '-std=c11', '-Wall', '-Wextra', '-Werror',
                        '-Os', '-flto', '-mcpu=mpcore', '-marm', '-mfloat-abi=hard', '-mfpu=vfp',
                        '-ffreestanding', '-fno-builtin', '-fno-unwind-tables',
                        '-ffunction-sections', '-fdata-sections',
                        '-fno-asynchronous-unwind-tables', '-c', str(ROOT / 'native' / source),
                        '-o', str(obj)], check=True)
        objects.append(obj)
    obj = output / 'burroughs.o'
    subprocess.run([str(ARM / 'arm-none-eabi-as'), *(['--defsym','SMT_FULL_SETTINGS=1'] if full else []), *(['--defsym','SMT_RUNTIME_ASSETS=1'] if runtime else []), '-o', str(obj),
                    str(ROOT / 'native/burroughs.S')], check=True)
    objects.append(obj)
    if cstick:
        obj = output / 'cstick_asm.o'
        subprocess.run([str(ARM / 'arm-none-eabi-as'), *(['--defsym','SMT_FULL_SETTINGS=1'] if full else []), '-o', str(obj), str(ROOT / 'native/cstick.S')],check=True)
        objects.append(obj)
    if full:
        for assembly in ('look_speed','effect_options','camera_options') + (('runtime_ui',) if runtime else ()):
            obj=output/(assembly+'_asm.o')
            subprocess.run([str(ARM/'arm-none-eabi-as'),'-o',str(obj),str(ROOT/'native'/(assembly+'.S'))],check=True)
            objects.append(obj)
    fps_sites=[];fps_link=[]
    if full:
        fps_objects,fps_sites,fps_ld=prepare_fps(output,code,ARM)
        objects.extend(fps_objects);fps_link=['-T',str(fps_ld)]
    elf, blob = output / 'options.elf', output / 'options.module'
    roots = ['smt_burroughs_open', 'smt_settings_update', 'smt_settings_draw', 'smt_renderer_apply',
             'smt_settings_object_bytes', 'smt_settings_layout'] + (['smt_input_frame','smt_input_exit','smt_camera_key','smt_attack_input'] if cstick else []) + (['smt_open_graphics','smt_open_controls','smt_open_audio','smt_open_gameplay','smt_open_partner','smt_icon_graphics','smt_icon_controls','smt_icon_audio','smt_icon_gameplay','smt_icon_partner','smt_title_settings_begin','smt_title_settings_update','smt_title_settings_draw','smt_world_look_speed','smt_field_look_speed','smt_ghosting_uv','smt_bloom_left','smt_bloom_right','smt_camera_option','smt_camera_set_option','smt_camera_pitch_hook','smt_camera_view_hook','smt_menu_input']+[s['wrapper'] for s in fps_sites] if full else [])
    if runtime:roots+=['smt_runtime_table','smt_runtime_layout','smt_runtime_label']
    if full:roots+=['smt_addons_begin','smt_addons_update','smt_addons_draw','smt_title_addons_top','smt_camp_top_hook','smt_gameplay_apply','smt_battle_partner_hook','smt_charon_fee_hook','smt_estoma_body_hook','smt_has_pierce_hook','smt_smirk_def_hook','smt_smirk_hit_r0_hook','smt_smirk_hit_r1_hook','smt_weak_strip_smirk_hook','smt_skill_exec_hook','smt_phys_stat_hook','smt_heal_smirk_hook','smt_ailment_smirk_hook','smt_diff_params_hook','smt_scissor_wide_hook','smt_talk_load_hook','smt_save_exists_hook','smt_save_read_hook','smt_save_write_hook','smt_save_check_hook','smt_saveload_update_hook','smt_saveload_draw_hook']
    subprocess.run([str(ARM / 'arm-none-eabi-gcc'), '-Os', '-flto', '-nostdlib',
                    '-mcpu=mpcore', '-marm', '-mfloat-abi=hard', '-mfpu=vfp',
                    '-Wl,--gc-sections',
                    *['-Wl,--undefined='+name for name in roots], '-T', str(ROOT / ('native/full_settings.ld' if full else 'native/cstick_module.ld' if cstick else 'native/options_module.ld')),
                    *fps_link, '-o', str(elf), *map(str, objects)], check=True)
    subprocess.run([str(ARM / 'arm-none-eabi-objcopy'), '-O', 'binary', *(['--only-section=.text'] if cstick else []), str(elf), str(blob)], check=True)
    if cstick:
        subprocess.run([str(ARM / 'arm-none-eabi-objcopy'), '-O', 'binary', '--only-section=.bootstrap', str(elf), str(output/'bootstrap.module')],check=True)
    layout_path = output / 'settings.layout'
    subprocess.run([str(ARM / 'arm-none-eabi-objcopy'), '--dump-section',
                    '.smt_layout='+str(layout_path), str(elf)], check=True)
    symbols = subprocess.check_output([str(ARM / 'arm-none-eabi-nm'), '-n', str(elf)], text=True)
    syms = {parts[2]: int(parts[0], 16) for line in symbols.splitlines()
            if len(parts := line.split()) == 3}
    payload = blob.read_bytes()
    module_address = 0x4f1000 if cstick else MENU_CAVE
    module_limit = RX_END if full else 0x4f2000 if cstick else CAVE_END
    if min(value for name,value in syms.items() if module_address <= value < module_limit) != module_address:
        raise ValueError('Settings linker does not preserve the LayeredFS reservation')
    if len(payload) > module_limit - module_address:
        raise ValueError('Settings module exceeds checked text padding')
    build_layout = layout_path.read_bytes()
    size = struct.unpack_from('<I', build_layout, syms['smt_settings_object_bytes'])[0]
    layout = struct.unpack_from('<4I', build_layout, syms['smt_settings_layout'])
    if not 188 < size <= 255:
        raise ValueError('Native allocation immediate cannot encode Settings object size')
    patched = bytearray(code)
    if cstick:
        patched.extend(bytes((IMAGE_END if full else module_limit)-BASE-len(patched)))
    edits = []

    def word(address, expected, replacement, reason):
        offset = address - BASE
        if struct.unpack_from('<I', code, offset)[0] != expected:
            raise ValueError(f'Instruction mismatch at {address:#x}')
        struct.pack_into('<I', patched, offset, replacement)
        edits.append(dict(address=f'0x{address:x}', reason=reason))

    if runtime:
        word(0x2c0f18,0xe3500043,branch(0x2c0f18,syms['smt_runtime_table']),'Extend native command/title tables in memory')
        word(0x2bf724,0xe92d4010,branch(0x2bf724,syms['smt_runtime_layout']),'Align native Settings icon drawing and touch positions')
    for site in fps_sites:
        address=site['eu']
        word(address,site['original'],fps_branch(address,syms[site['wrapper']],site['kind']=='bl',site.get('cond',14)),
             'Select native 30 Hz or upstream 60 Hz interpolation at frame boundaries')
    word(0x18B68C, 0xE3A030BC, 0xE3A03000 | size, 'Allocate native panel plus private Settings state')
    word(0x18B6A8, 0xE3A010BC, 0xE3A01000 | size, 'Clear the complete enlarged panel')
    if full:
        word(0x1ea208,0x0a000039,fps_branch(0x1ea208,0x1ea1f8,cond=0),
             'Open installed add-on content locally using the native title panel')
        for command,name in ((29,'graphics'),(30,'controls'),(31,'audio'),(32,'gameplay'),(35,'partner')):
            word(0x1d0680+4*command,0x1d067c,syms['smt_open_'+name], 'Open native Settings category '+name)
            address=0x2ccbd8+4*command
            original=struct.unpack_from('<I',code,address-BASE)[0]
            word(address,original,syms['smt_icon_'+name], 'Map category icon and native raster labels')
    else:
        word(0x1D0720, 0x001D067C, syms['smt_burroughs_open'], 'Route new command 0x28 to its own Settings page')
    word(0x32F42C, branch(0x32F42C, 0x18B878, True), branch(0x32F42C, syms['smt_settings_update'], True), 'Update custom page or pass through to original difficulty')
    word(0x197798, branch(0x197798, 0x18B39C), branch(0x197798, syms['smt_settings_draw']), 'Draw custom Settings contents or original difficulty')
    word(0x197120, 0xE3540027, branch(0x197120, syms['smt_settings_draw_route']), 'Route category content through native option panel; preserve Difficulty and Play Log')
    word(0x105500,0xe3a09e19,0xe3a09e32,'Retain 800-wide output storage for live width changes')
    word(0x1057e0,0xe28dd064,branch(0x1057e0,syms['smt_output_ready']),'Restore Original output metadata after allocation')
    word(0x2c17e4,0x0591001c,0x03a00e19,'Keep logical top width 400 in every physical mode')
    word(0x280dd4,0xe3a02919,0xe3a02702,'HDR raw-copy capacity matches its 512x512 sampler descriptor')
    word(0x2bfd08,0xe92d47f0,branch(0x2bfd08,syms['smt_capture_shape']),'Restore equal-capacity capture geometry for current mode')
    word(0x2bfe40,0xe1a00008,branch(0x2bfe40,syms['smt_capture_flag']),'Correct high-res 240-row effect sampling flag')
    # These are secondary-eye dispatch gates, not sampling/resolve queries.
    for site in (0x1080e0,0x1081d0,0x108508,0x1087ac,0x108adc,
                 0x10939c,0x1094ec,0x109f5c,0x10a0d4,0x10a3f8,0x10b270):
        word(site,branch(site,0x2c013c,True),branch(site,syms['smt_effect_eye_query'],True),
             'Run secondary-eye effects with the Supersample 3D AA layout')
    # A full-height capture requires 480 rows for either eye. The preceding
    # capture-flag branch still selects 240 for actual half-height captures.
    for site,expected in ((0x11921c,0x1ddf9aeb),(0x1179a0,0x1d9f8abb),
                          (0x117dac,0x1d9f8aaa)):
        word(site,expected,(expected & 0x0fffffff) | 0xe0000000,
             'Sample all rows of a full-height secondary-eye effect capture')
    for site in (0x117ce0,0x117d40):
        word(site,0xe5821018,branch(site,syms['smt_seed_shape'],True),'Restore mode-specific capture seed geometry')
    for site,expected,name in (
        (0x113284,0xeec89a81,'afterimage'),(0x11348c,0xeec09aa1,'transition'),
        (0x113a18,0xeec09a80,'overlay'),(0x117a40,0xee898a00,'hdr_legacy'),
        (0x117e08,0xee808a80,'blur_legacy'),(0x119314,0xeec99a00,'hdr'),
        (0x1193f8,0xee809a20,'hdr_overlay'),(0x119540,0xee818a21,'hdr_blur'),
    ):
        word(site,expected,branch(site,syms['smt_uv_'+name]),'Mode-dependent effect capture horizontal sampling')
    for site, expected, hook, linked in (
        (0x105e3c, 0xe59f2054, 'smt_aa_request', False),
        (0x1130bc, 0xe59f103c, 'smt_lcd_request', False),
        (0x2ba4ec, branch(0x2ba4ec,0x2c5460,True), 'smt_eye_query', True),
        (0x10ec74, 0xe1a09001, 'smt_present_eye', False),
    ):
        word(site, expected, branch(site,syms[hook],linked), 'Automatic native-resolution 2D/supersampling mode control')
    for site in (0x197A54, 0x197D1C):
        word(site, branch(site, 0x2BF4B4, True), branch(site,syms['smt_runtime_label'] if runtime else 0x2BF4B4,True), 'Draw complete native text labels' if runtime else 'Restore native sprite labels; Settings artwork supplied through RomFS')
    if cstick:
        boot = (output/'bootstrap.module').read_bytes()
        if full:
            for site in (0x2c9c94,0x39784c,0x3a7258,0x3a76e4,0x3b8c74):
                word(site,branch(site,0x24c504,True),branch(site,syms['smt_menu_input'],True),
                     'Accept selected ZL/ZR Menu action alongside native Y/touch')
            for site,expected,name in ((0x2662ec,0xed840a19,'smt_camera_pitch_hook'),
                                       (0x25c4f4,0xec810a03,'smt_camera_view_hook')):
                word(site,expected,branch(site,syms[name],True),'Native vertical camera and selected button recenter action')
            for site in (0x1fc8ac,0x336d40):
                word(site,branch(site,0x3c86b8,True),branch(site,syms['smt_battle_partner_hook'],True),
                     'Select preferred battle partner and apply Gameplay skill rules')
            word(0x318a68,branch(0x318a68,0x3bf6e4,True),branch(0x318a68,syms['smt_charon_fee_hook'],True),
                 'Optional Free Charon Revive at River Styx')
            word(0x2d2d6c,branch(0x2d2d6c,0x253b10,True),branch(0x2d2d6c,syms['smt_estoma_body_hook'],True),
                 'Optional Passive Estoma on 3D dungeon enemy contact')
            for site in (0x2285fc,0x228d5c,0x2296a4,0x229838,0x3bd518):
                word(site,branch(site,0x22abe4,True),branch(site,syms['smt_has_pierce_hook'],True),
                     'Optional Apocalypse Smirk resistance/null/drain pierce')
            for site in (0x228cc0,0x228e34,0x229148):
                word(site,0xe1d80fba,branch(site,syms['smt_smirk_def_hook'],True),
                     'Optional Apocalypse Smirk removal of defender unfair dodge and weakness immunity')
            word(0x228928,0xe1d50cb6,branch(0x228928,syms['smt_smirk_hit_r0_hook'],True),
                 'Optional Apocalypse Smirk removal of defender hit-rate penalty (attacker Smirk path)')
            word(0x228968,0xe1d51cb6,branch(0x228968,syms['smt_smirk_hit_r1_hook'],True),
                 'Optional Apocalypse Smirk removal of defender 15% hit-rate penalty')
            word(0x3ce70c,branch(0x3ce70c,0x2289b4,True),branch(0x3ce70c,syms['smt_weak_strip_smirk_hook'],True),
                 'Optional Apocalypse Smirk removal on defender when hit by a weakness')
            word(0x3ccd6c,branch(0x3ccd6c,0x2ae454,True),branch(0x3ccd6c,syms['smt_skill_exec_hook'],True),
                 'Optional Apocalypse Hama/Mudo Smirk instant-kill bonus and Dekaja Smirk strip')
            word(0x3bf00c,0xee0baa21,branch(0x3bf00c,syms['smt_phys_stat_hook'],True),
                 'Optional Apocalypse Strength scaling for Physical skills')
            word(0x3be3f8,branch(0x3be3f8,0x3bdc80,True),branch(0x3be3f8,syms['smt_heal_smirk_hook'],True),
                 'Optional Apocalypse +50% Smirk healing bonus')
            word(0x3bdb4c,0xee60aa28,branch(0x3bdb4c,syms['smt_ailment_smirk_hook'],True),
                 'Optional Apocalypse +50% Smirk ailment infliction bonus')
            word(0x23ec68,0xe92d4010,branch(0x23ec68,syms['smt_diff_params_hook']),
                 'Optional Apocalypse War/Apocalypse difficulty parameter override')
            word(0x2b6990,0xe088000a,branch(0x2b6990,syms['smt_scissor_wide_hook'],True),
                 'Scale top-screen PICA200 scissor X/width 2x for High-Res 2D (800x240) UI clipping')
            word(0x1f4bcc,branch(0x1f4bcc,0x2c5e80,True),branch(0x1f4bcc,syms['smt_talk_load_hook'],True),
                 'Optional Fairer Demon Negotiation TalkBaseData adjustments')
            word(0x2d8eb0,branch(0x2d8eb0,0x2d5e28,True),branch(0x2d8eb0,syms['smt_save_exists_hook'],True),
                 '10 Save Slots: check SDMC save existence on Pages 2-5')
            word(0x2d8ed8,branch(0x2d8ed8,0x210438,True),branch(0x2d8ed8,syms['smt_save_read_hook'],True),
                 '10 Save Slots: read SDMC save file on Pages 2-5')
            word(0x2d8eec,branch(0x2d8eec,0x214870,True),branch(0x2d8eec,syms['smt_save_check_hook'],True),
                 '10 Save Slots: bypass savedata error check for SDMC loads')
            word(0x2d8fa0,branch(0x2d8fa0,0x210504,True),branch(0x2d8fa0,syms['smt_save_write_hook'],True),
                 '10 Save Slots: write SDMC save file on Pages 2-5')
            word(0x2d8fbc,branch(0x2d8fbc,0x214870,True),branch(0x2d8fbc,syms['smt_save_check_hook'],True),
                 '10 Save Slots: bypass savedata error check for SDMC saves')
            word(0x202db4,0x214980,syms['smt_saveload_draw_hook'],
                 '10 Save Slots: draw L/R page indicator on Save/Load bottom screen')
            for site in (0x191f70,0x202d7c):
                word(site,0x1c8d28,syms['smt_saveload_update_hook'],
                     '10 Save Slots: L/R page switching on Save/Load screen (Title + Menu)')
            for site,expected in ((0x1eb21c,0x20fd78),(0x1eb230,0x21f388)):
                word(site,expected,syms['smt_title_addons_top'], 'Draw offline add-on details in both upper-screen eyes')
            word(0x18b250,branch(0x18b250,0x2c1bb8,True),branch(0x18b250,syms['smt_camp_top_hook'],True),
                 'Draw highlighted partner bust-up portrait on Camp upper screen')
            for site,expected,name in ((0x1ea3d0,branch(0x1ea3d0,0x2f4cf0,True),'smt_title_settings_begin'),
                                       (0x2f4ed0,0x1ea944,'smt_title_settings_update'),
                                       (0x2f4ee8,0x2cb024,'smt_title_settings_draw')):
                word(site,expected,branch(site,syms[name],True) if site==0x1ea3d0 else syms[name],
                     'Open the shared Settings page from the title menu')
            for site,expected,name in ((0x1dd068,0xeeb11a40,'smt_ghosting_uv'),(0x108300,0xe92d47f0,'smt_bloom_left'),(0x1084f0,0xe92d47f0,'smt_bloom_right')):
                word(site,expected,branch(site,syms[name]),'Select native Ghosting/Bloom operations from Settings flags')
            word(0x2643fc,0xeddf8aaa,branch(0x2643fc,syms['smt_world_look_speed']),'Apply look sensitivity to C-stick world-camera speed')
            word(0x2d2074,0xe5990004,branch(0x2d2074,syms['smt_field_look_speed']),'Scale C-stick field-camera velocity and response')
        patched[MENU_CAVE-BASE:CAVE_END-BASE] = bytes(CAVE_END-MENU_CAVE)
        patched[MENU_CAVE-BASE:MENU_CAVE-BASE+len(boot)] = boot
        word(0x100000,branch(0x100000,0x100024,True),branch(0x100000,syms['smt_cstick_bootstrap']),
             'Protect extension RX before any patched function can execute')
        word(0x1078e8,branch(0x1078e8,0x11c5ec,True),branch(0x1078e8,syms['smt_input_frame'],True),
             'Poll native C-stick after physical input, retaining native frame-reader result')
        word(0x100020,branch(0x100020,0x101300),branch(0x100020,syms['smt_input_exit']),
             'Release native C-stick service at normal process exit')
        for site in (0x264484,0x264498,0x2644bc,0x2644cc,0x2644fc,0x264510,
                     0x2d1ea4,0x2d1eb4,0x2d1ee8,0x2d1efc,0x2d1f20,0x2d1f30,
                     0x2d1f98,0x2d1fac):
            word(site,branch(site,0x2c1828,True),branch(site,syms['smt_camera_key'],True),
                 'Accept C-stick left/right only at native camera shoulder-held queries')
        for site in (0x1fa998,0x2c9948,0x2c9978,0x2c999c,0x2c99c0):
            word(site,branch(site,0x2567c0,True),branch(site,syms['smt_attack_input'],True),
                 'Accept selected ZL/ZR Attack alongside X/touch at native sword and weapon follow-up checks')
        header = bytearray(exheader)
        if full:
            for offset in (0x20c,0x60c):header[offset]|=3 # New 3DS 804 MHz + L2, as upstream
            for offset in (0x248,0x648):header[offset]|=0x80 # SDMC preferences
            for offset in (0x3f1,0x7f1):header[offset]|=2 # ARM9 SDMC mount
        # Original BSS stays at its original addresses, represented by zeros
        # in the enlarged initialized image. Runtime clears the same old BSS.
        old_pages=struct.unpack_from('<I',exheader,0x34)[0]
        reserved_end=data_base+old_pages*4096+((bss_bytes+4095)&~4095)
        if module_address < reserved_end:
            raise ValueError('Native extension overlaps original mapped data/BSS')
        data_size=(IMAGE_END if full else module_limit)-data_base
        struct.pack_into('<3I',header,0x34,data_size//4096,data_size,0)
        for slot in range(0x250,0x350,8):
            if header[slot:slot+8] == bytes(8):
                header[slot:slot+8]=b'ir:rst\0\0'
                break
        else: raise ValueError('No empty original service slot for C-stick')
        for svc in (0x02,0x03,0x1f,0x20,0x23,0x28,0x2d,0x32,0x33,0x35,0x70):
            for off in range(0x370,0x3e0,4):
                value=struct.unpack_from('<I',header,off)[0]
                if value>>27 == 0b11110 and (value>>24)&7 == svc//24:
                    struct.pack_into('<I',header,off,value | (1 << (svc%24)))
                    break
            else:
                empty=next(off for off in range(0x370,0x3e0,4) if struct.unpack_from('<I',header,off)[0]==0xffffffff)
                struct.pack_into('<I',header,empty,0xf0000000 | (svc//24)<<24 | (1 << (svc%24)))
        if not bss_end <= 0x4eff10 < 0x4eff30 <= 0x4f0000:
            raise ValueError('Native input state overlaps original BSS or extension')
        if full and not bss_end <= 0x4eff30 < 0x4effd0 <= 0x4f0000:
            raise ValueError('Shared Settings state overlaps original BSS or extension')
        (output/'exheader.bin').write_bytes(header)
    patched[module_address-BASE:module_address-BASE+len(payload)] = payload
    ranges = [(CAVE - BASE, CAVE_END - BASE)]
    if cstick: ranges.append((len(code),len(patched)))
    ranges += [(int(edit['address'], 16) - BASE, int(edit['address'], 16) - BASE + 4) for edit in edits]
    previous = []
    # Explicitly overwrite old patch ranges, including the withdrawn all-mode
    # build, so applying this over a previously patched executable is defined.
    for directory in ('experimental', 'load-check', 'inline-stride-check', 'hdr-fix',
                      'lighting-fix', 'native-render-path', 'low-memory', 'effect-height-fix',
                      'burroughs-auto-display', 'settings-all-modes', 'settings-output-descriptors',
                      'settings-retained-capture-fix', 'settings-stereo-ui-fix', 'settings-menu-eyes-fix', 'settings-stereo-effects', 'settings-native-cstick', 'settings-complete', 'settings-audio-touch', 'settings-no-extra-buttons','settings-zr-attack','settings-effect-switches','settings-fps-toggle','settings-fps-timing-fix','settings-camera-controls','settings-submenus','settings-native-submenus','settings-controls-sliders','settings-label-repair'):
        path = ROOT / 'build' / directory / 'code.ips'
        if not path.exists():path=path.parent/'luma/titles/0004000000141C00/code.ips'
        if path.exists():
            old = path.read_bytes()
            previous.append(old)
            ranges += [(offset,min(offset+length,len(patched))) for offset,length in read_ips_records(old) if offset < len(patched)]
    merged = []
    for start, end in sorted(ranges):
        if start < 0 or end > len(patched):
            raise ValueError('Previous patch record exceeds executable')
        if merged and start <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])
    records=[(at,bytes(patched[at:min(at+65535,end)])) for start,end in merged for at in range(start,end,65535)]
    ips = make_ips(records)
    assert apply_ips(code, ips) == patched
    for old in previous:
        assert apply_ips(apply_ips(code, old)[:len(patched)], ips) == patched
    destination = output / 'luma/titles/0004000000141C00'
    destination.mkdir(parents=True,exist_ok=True)
    (destination / 'code.ips').write_bytes(ips)
    if cstick: (destination/'exheader.bin').write_bytes(header)
    asset_destination=output/'validation/titles/0004000000141C00' if runtime else destination
    (asset_destination/'romfs/camp').mkdir(parents=True,exist_ok=True)
    source_table = (dump / 'romfs/camp/CampComTable.tbb').read_bytes()
    table = command_table(source_table,categories=full)
    (asset_destination / 'romfs/camp/CampComTable.tbb').write_bytes(table)
    assets = build_assets(dump, asset_destination,categories=full)
    if full:
        title=bytearray((dump/'romfs/title/TitleTable.tbb').read_bytes())
        chunk=tables(title)[0]
        start=chunk[0]+16+2*86
        if title[start:start+22].split(b'\0',1)[0] != b'Audio Settings':
            raise ValueError('Title menu label differs from checked EU assets')
        title[start:start+22]=b'Settings\0'.ljust(22,b'\0')
        title[start+22:start+86]=b'Change game settings.\0'.ljust(64,b'\0')
        start=chunk[0]+16+3*86
        title[start+22:start+86]=b'View installed add-on content.\0'.ljust(64,b'\0')
        (asset_destination/'romfs/title').mkdir(exist_ok=True)
        (asset_destination/'romfs/title/TitleTable.tbb').write_bytes(title)
    report = dict(runtime_assets=runtime,native_style_assets=[] if runtime else list(assets), title_id='0004000000141C00', label='Settings', parent='Burroughs',
                  offline_addons=full,
                  command_id=40, parent_group=9,
                  renderer='Original / Native 2D / High-res 2D / Supersample 2D / Supersample 3D',
                  changing_display_modes_available=True, automatic_apply=True,
                  unavailable_modes=[],
                  profiles={'Original':'Native AA/stereo behavior',
                            'Native 2D':'400x240 mono', 'High-res 2D':'800x240 mono',
                            'Supersample 2D':'400x480 -> 400x240 mono',
                            'Supersample 3D':'400x480 per eye -> 400x240 per eye; native stereo'},
                  preferences=('Graphics/controls: private SD settings.dat; audio: native config state/save path' if full else 'Session only; not saved to SD'), module_bytes=len(payload),
                  renderer_fix='Restore separate stereo menu eyes and native UI depth; run secondary-eye effects in Supersample 3D and sample full-height captures for both eyes',
                  module_address=hex(module_address),
                  native_cstick=cstick,native_zr_attack=cstick,camera_options=full,button_actions=full,settings_categories=['Graphics','Controls','Audio','Gameplay'] if full else [],native_settings_group=13 if full else None,category_commands=[29,30,31,32] if full else [],full_settings=full,effect_switches=full,fps_switch=full,fps_default=30,fps_target_options=[30,60],fps_upstream_commit='ca73f1af68e20e56e55c9837723c882db2cd472f',new3ds_clock_804mhz=full,extension_image_end=hex(IMAGE_END if full else module_limit),extension_rx_bytes=module_limit-module_address,
                  bootstrap_address=hex(MENU_CAVE) if cstick else None,
                  layeredfs_reserved=[hex(LAYEREDFS_START), hex(MENU_CAVE)],
                  native_object_bytes=size, private_layout=list(layout),
                  ips_bytes=len(ips), normalized_previous_variants=len(previous), edits=edits,
                  table_sha256=hashlib.sha256(source_table).hexdigest(),
                  symbols={k: v for k, v in syms.items() if k.startswith('smt_')},
                  status='Development UI candidate; native integration checks required; not hardware validated')
    (output / 'manifest.json').write_text(json.dumps(report, indent=2) + '\n')
    print(f'Built Settings: {len(payload)}-byte module; {size}-byte object; five automatic display modes')
    return bytes(patched), table, report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dump', type=Path, default=(Path(__file__).resolve().parents[1]/'local/game'))
    parser.add_argument('--output', type=Path, default=ROOT / 'build/settings-all-modes')
    parser.add_argument('--runtime-assets',action='store_true',help='Use native resources in memory; install no RomFS files')
    parser.add_argument('--cstick',action='store_true',help='Add native New 3DS C-stick camera input and extension ExHeader')
    parser.add_argument('--full-settings',action='store_true',help='Shared display/look/audio Settings at camp and title')
    args = parser.parse_args()
    if args.full_settings: args.cstick=True
    build(args.dump, args.output, args.cstick,args.full_settings,args.runtime_assets)
    if args.runtime_assets:
        subprocess.run([sys.executable,str(ROOT/'tests/check_runtime_ui.py'),'--dump',str(args.dump),'--build',str(args.output)],check=True)
    subprocess.run([sys.executable, str(ROOT / ('tests/check_full_settings.py' if args.full_settings else 'tests/check_burroughs.py')),
                    '--dump', str(args.dump), '--build', str(args.output)], check=True)
    subprocess.run([sys.executable, str(ROOT / 'tests/check_auto_renderer.py'),
                    '--dump', str(args.dump), '--build', str(args.output)], check=True)
    if args.full_settings:
        subprocess.run([sys.executable,str(ROOT/'tests/check_preferences.py'),'--dump',str(args.dump),'--build',str(args.output)],check=True)
        subprocess.run([sys.executable,str(ROOT/'tests/check_camera_options.py'),'--dump',str(args.dump),'--build',str(args.output)],check=True)
        subprocess.run([sys.executable,str(ROOT/'tests/check_fps.py'),'--dump',str(args.dump),'--build',str(args.output)],check=True)
        subprocess.run([sys.executable,str(ROOT/'tests/check_effect_options.py'),'--dump',str(args.dump),'--build',str(args.output)],check=True)
    if args.cstick:
        subprocess.run([sys.executable,str(ROOT/'tests/check_cstick.py'),'--dump',str(args.dump),'--build',str(args.output)],check=True)
    if args.full_settings:
        subprocess.run([sys.executable,str(ROOT/'tests/check_offline_addons.py'),'--dump',str(args.dump),'--build',str(args.output)],check=True)
    archive_path = args.output / ('smt4-eu-settings-runtime.zip' if args.runtime_assets else 'smt4-eu-settings-complete.zip' if args.full_settings else 'smt4-eu-settings-native-cstick.zip' if args.cstick else 'smt4-eu-settings-stereo-effects.zip')
    with zipfile.ZipFile(archive_path, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
        for path in sorted((args.output / 'luma').rglob('*')):
            if path.is_file():
                if path.suffix not in ('.ips', '.tbb', '.ttd', '.tgd', '.stex') and not (args.cstick and path.name == 'exheader.bin'):
                    raise ValueError('Unexpected file in menu patch payload')
                archive.write(path, path.relative_to(args.output))
        archive.write(ROOT / ('docs/RUNTIME_SETTINGS_TEST.txt' if args.runtime_assets else 'docs/FULL_SETTINGS_TEST.txt' if args.full_settings else 'docs/NATIVE_CSTICK_TEST.txt' if args.cstick else 'docs/BURROUGHS_UI_TEST.txt'), 'README.txt')
        for name in ('manifest.json', 'native-ui-checks.json', 'auto-renderer-checks.json') + (('native-cstick-checks.json',) if args.cstick else ()) + (('effect-options-checks.json','fps-checks.json','camera-options-checks.json','preferences-checks.json','offline-addons-checks.json') if args.full_settings else ()):
            archive.write(args.output / name, name)
        if args.runtime_assets:archive.write(args.output/'runtime-ui-checks.json','runtime-ui-checks.json')
        if args.full_settings:
            archive.write(ROOT/'docs/EFFECT_OPTIONS_CREDITS.txt','CREDITS.txt')
            archive.write(ROOT/'vendor/smt4-60fps-patch-master/LICENSE','LICENSE-smt4-60fps.txt')
            archive.write(args.output/'fps-hooks.json','fps-hooks.json')
    with zipfile.ZipFile(archive_path) as archive:
        assert archive.testzip() is None
        assert not any(name.endswith(('.bin', '.elf', '.o', '.module')) and not (args.cstick and name.endswith('/exheader.bin')) for name in archive.namelist())
    print(f'Menu test archive: {archive_path}')
