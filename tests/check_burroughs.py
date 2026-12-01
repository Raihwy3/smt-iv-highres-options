#!/usr/bin/env python3
"""Execute the patched Burroughs command and Settings page using native code.

External assets, widget services and GPU text submission are explicit stubs.
The original table lookup, command routing and submenu transition execute.
"""
import argparse
import json
from pathlib import Path
import struct
import sys

from check_config_menu import fixture, OBJECT, GLOBAL
from arm_subset import Arm

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from build_patch import apply_ips
from build_burroughs import command_table, LAYEREDFS_START, MENU_CAVE
from menu_assets import groups as asset_groups, decode_la8, settings_label

PARENT, COMMANDS = 0x850000, 0x860000


def put_bytes(m, address, data):
    for index, value in enumerate(data):
        m.write(address + index, value, 1)


def table_services(m, table, flags):
    put_bytes(m, COMMANDS, table)
    previous = m.stubs.get(0x2C0F18)

    def get_table(cpu):
        if cpu.r[:2] == [21, 0]:
            cpu.r[0] = COMMANDS + 16
        elif previous:
            previous(cpu)
        else:
            raise AssertionError(cpu.r[:2])

    m.stubs[0x2C0F18] = get_table
    m.stubs[0x2C0BFC] = lambda cpu: cpu.r.__setitem__(0, int(cpu.r[0] in flags))
    m.stubs[0x293234] = lambda cpu: cpu.r.__setitem__(0, 0)


def read_string(m, address):
    result = bytearray()
    for offset in range(128):
        value = m.read(address + offset, 1)
        if not value:
            return result.decode('ascii')
        result.append(value)
    raise AssertionError('Unterminated menu string')


def native_group(m, group):
    result = []
    for i in range(12):
        command = m.run(0x29951C, [group, i])
        if not command:
            return result
        result.append(command)
    raise AssertionError('Menu enumeration did not terminate')


def verify(dump, output):
    manifest = json.loads((output / 'manifest.json').read_text())
    stock = (dump / 'exefs/code.bin').read_bytes()
    ips = (output / 'luma/titles/0004000000141C00/code.ips').read_bytes()
    code = apply_ips(stock, ips)
    # Crash 82: LayeredFS replaced our old smt_options_init at 0x3fe780
    # with its path comparison loop, causing a read from NULL. Model the
    # loader writing AFTER IPS, as Luma does. Poison its entire reservation
    # so executing any instruction or reading any literal there fails tests.
    assert LAYEREDFS_START <= 0x3FE784 < MENU_CAVE
    module_address = int(manifest['module_address'],16)
    assert module_address == (0x4f1000 if manifest.get('native_cstick') else MENU_CAVE)
    module = (output / 'options.module').read_bytes()
    runtime = bytearray(code)
    runtime[LAYEREDFS_START - 0x100000:MENU_CAVE - 0x100000] = bytes([0xff]) * (MENU_CAVE - LAYEREDFS_START)
    assert runtime[module_address - 0x100000:module_address - 0x100000 + len(module)] == module
    code = bytes(runtime)
    # The first native-style revision never reached the content hook: the
    # outer draw dispatcher recognized command 39 but discarded command 40.
    # Reproduce that omission and verify the complete native draw entry now.
    missing_route = bytearray(code)
    struct.pack_into('<I',missing_route,0x197120-0x100000,0xe3540027)
    for executable,settings_visible in ((bytes(missing_route),False),(code,True)):
        route = Arm(executable)
        route.write(0x43DA90,PARENT)
        route.stubs[0x2BEFD0] = lambda cpu: cpu.r.__setitem__(0,0)
        route.stubs[0x2BEFC4] = lambda cpu: cpu.r.__setitem__(0,0)
        route.fp = [0x3f000000+i for i in range(32)]
        saved_fp = route.fp[:]
        called = []
        route.stubs[manifest['symbols']['smt_settings_draw']] = lambda cpu: called.append('panel')
        route.stubs[0x194A08] = lambda cpu: called.append('playlog')
        for command,expected in ((39,['panel']),(40,['panel'] if settings_visible else []),
                                  (41,['playlog']),(38,[]),(42,[])):
            called.clear()
            route.run(0x197054,[command,0])
            assert called == expected, (settings_visible,command,called)
            assert route.r[13] == 0x10000000 and route.fp == saved_fp

    table = (output / 'luma/titles/0004000000141C00/romfs/camp/CampComTable.tbb').read_bytes()
    original_table = (dump / 'romfs/camp/CampComTable.tbb').read_bytes()
    assert table == command_table(original_table)
    flags = {0x405, 0x408, 0x464, 0x556, 0x555, 0x557}
    # Compare all native groups under several unlock combinations. Existing
    # commands retain their original order; only Burroughs gains command 0x28.
    groups = []
    for enabled in (set(), flags, {0x405}, {0x556}):
        before, after = Arm(stock), Arm(code)
        table_services(before, original_table, enabled)
        table_services(after, table, enabled)
        for group in range(1, 13):
            old, new = native_group(before, group), native_group(after, group)
            assert new == old + ([0x28] if group == 9 else []), (group, old, new)
        groups.append(dict(enabled=sorted(enabled), burroughs=native_group(after, 9)))

    size = manifest['native_object_bytes']
    private, custom, opened, selected = manifest['private_layout']
    syms = manifest['symbols']
    m, events, inputs = fixture(code, dump, flags, object_bytes=size)
    if manifest.get('native_cstick'):
        # The independent native input checks execute its IPC/kernel path.
        m.stubs[syms['smt_cstick_poll']] = lambda cpu: None
    table_services(m, table, flags)
    m.write(0x43DA90, PARENT)
    m.write(PARENT + 0x98, 9, 1)
    m.write(PARENT + 0x18, 3)
    m.stubs[0x29EC10] = lambda cpu: cpu.r.__setitem__(0, 6)
    for address in (0x26A868, 0x2BDB14, 0x26D878, 0x26A82C, 0x29CF4C):
        m.stubs[address] = lambda cpu: cpu.r.__setitem__(0, 0)
    saved = [0xB400 + i for i in range(4, 12)]
    m.r[4:12] = saved
    # Actual camp dispatch resolves group 9 row 6 to command 0x28, enters our
    # assembly handler, runs the native constructor and native pause transition.
    m.run(0x1D0648)
    assert m.read(GLOBAL) == OBJECT
    assert m.read(PARENT + 0x20) == 43
    assert m.read(PARENT + 0x18) == 4
    assert m.read(OBJECT + custom, 1) == 1
    assert m.r[4:12] == saved and m.r[13] == 0x10000000

    # Execute phase 4's native readiness gates and promotion to phase 43.
    # Animation rendering is external to this fixture; advance completion
    # explicitly, rather than forcing the parent into the destination state.
    animations_done = False
    def animation_update(cpu):
        cpu.write(cpu.r[0]+0x8a, int(animations_done), 1)
        cpu.r[0] = 0
    m.stubs[0x2BFA44] = animation_update
    m.stubs[0x2B8BD8] = lambda cpu: cpu.r.__setitem__(0,0)
    for completed in (False, True):
        animations_done = completed
        m.r[4] = PARENT
        m.run(0x32CCBC, stop=0x32FC80)
        assert m.read(PARENT+0x18) == (43 if completed else 4)
        assert m.read(OBJECT+0x64) == 0
    m.r[4:12] = saved

    # Feed real HID masks through the game's physical input mapper. After
    # native asset setup, run its complete key query including Circle Pad and
    # active-buffer selection; only virtual/touch button services are stubbed.
    m.stubs[0x11C5EC] = lambda cpu: cpu.r.__setitem__(0,1)
    m.stubs[0x124F0C] = lambda cpu: cpu.r.__setitem__(0,0)
    m.stubs[0x125C10] = lambda cpu: cpu.r.__setitem__(0,0)
    m.write(0x4650A0+12,12)
    m.write(0x4650A0+16,4)
    def division(cpu):
        cpu.r[0],cpu.r[1] = divmod(cpu.r[0],cpu.r[1])
    m.stubs[0x2C6C64] = division
    def update():
        m.run(0x1078D8)
        # Enter through the native camp state dispatcher, not its direct BL.
        assert m.read(PARENT+0x18) == 43
        m.r[4] = PARENT
        m.run(0x32CCBC, stop=0x32F430)
        # r4 is the native parent at this entry; other preserved regs survive.
        m.r[4] = saved[0]
        assert m.r[4:12] == saved and m.r[13] == 0x10000000

    def key(index, count):
        mask = struct.unpack_from('<I',stock,0x4099c0-0x100000+index*8+4)[0]
        held = m.read(0x4E3C28)
        m.write(0x4E3C28,(held | mask) if count else held & ~mask)

    update()  # Native asset/script setup moves panel state 0 -> 1.
    assert m.read(OBJECT + 0x64) == 1
    del m.stubs[0x2C1884]
    update()  # Opening frame records any currently held input.
    assert m.read(OBJECT + opened, 1) == 1
    difficulty = m.read(OBJECT + 0x80)
    native_prefix = bytes(m.read(OBJECT + i, 1) for i in range(188))
    m.write(0x4c63f4,0x702)
    m.write(0x4e3be0,1,1)
    drawn = []

    def draw_text(cpu):
        coords = [struct.unpack('<f', struct.pack('<I', word))[0] for word in cpu.fp[:5]]
        drawn.append(dict(font=cpu.r[0], color=cpu.r[1], text=read_string(cpu, cpu.r[2]), floats=coords))
        cpu.r[0] = 0

    m.stubs[0x2BEFD0] = lambda cpu: cpu.r.__setitem__(0,0)
    m.stubs[0x2BEFC4] = lambda cpu: cpu.r.__setitem__(0,0)
    blend_states = []
    driver, blend_callback = 0x8b0000,0x8b8000
    m.write(0x44EA00,driver)
    m.write(driver+0x12ac+28,blend_callback)
    m.write(driver+0x12ac+24,1,1)
    m.stubs[blend_callback] = lambda cpu: blend_states.append(cpu.r[0])
    sprites, panels = [], []
    def sprite(cpu):
        sprites.append(cpu.r[:4] + [cpu.read(cpu.r[13]), cpu.read(cpu.r[13]+4)])
    def panel(cpu):
        panels.append(cpu.r[:4] + [cpu.read(cpu.r[13]), cpu.read(cpu.r[13]+4)])
    m.stubs[0x2BF4B4] = sprite
    m.stubs[0x2BF5AC] = panel
    font = (dump/'romfs/font/rodin_12_12.bcfnt').read_bytes()
    widths = font.index(b'CWDH')+16
    def text_width(value):
        assert all(32 <= ord(c) <= 126 for c in value)
        return sum(font[widths+(ord(c)-32)*3+2] for c in value)
    def measure(cpu):
        assert cpu.r[1] == 2
        cpu.r[0] = text_width(read_string(cpu,cpu.r[0]))
    m.stubs[0x2B7178] = measure
    m.stubs[0x2BE7D0] = draw_text
    m.stubs[0x18B39C] = lambda cpu: (_ for _ in ()).throw(AssertionError('Custom page drew native difficulty contents'))
    m.run(0x197054, [40, 0])
    assert [item['text'] for item in drawn] == ['Display','Original']
    assert drawn[0]['floats'] == [36.0,22.0,0.0,0.0,1.0]
    assert drawn[0]['color'] == 0x72e027ff
    # Native selected choices use opaque black, against the white field.
    assert drawn[1]['color'] == 0x000000ff
    assert drawn[1]['floats'] == [float(160-text_width('Original')//2),48.0,0.0,0.0,1.0]
    assert sprites == [[2,47,13,30,20,11],
                       [2,47,52,30,20,31],[2,47,56,30,20,31]]
    assert blend_states == [0x16160000,0x76760000]
    assert m.read(driver+0x12ac+8) == 0x76760000
    assert m.read(driver+0x12ac+24,1) == 0
    assert panels == [[2,47,13,0,0,11],[2,47,1,30,20,16]]
    key(3, 1); update(); key(3, 0); update()
    assert m.read(OBJECT + selected, 1) == 1
    # No A press: the direction automatically changes real AA/LCD state.
    assert m.read(0x4eff00) == 1 and m.read(0x4e3be0,1) == 0, (m.read(0x4eff00), m.read(0x4e3be0,1))
    assert m.read(0x4c63f4) == 0x700
    # These mode changes preserve difficulty and native resource ownership.
    key(0, 1); update(); key(0, 0); update()
    assert m.read(OBJECT + 0x80) == difficulty
    assert native_prefix == bytes(m.read(OBJECT + i, 1) for i in range(188))
    drawn.clear(); m.run(0x197054, [40, 0])
    assert [item['text'] for item in drawn] == ['Display','Native 2D']
    # Cycle through every displayed value and wrap in both directions, using
    # physical D-pad and Circle Pad masks rather than synthetic frame counts.
    for index,expected in ((3,2),(12,3),(3,4),(12,0),(4,4),(13,3),(4,2),(13,1)):
        key(index,1); update(); key(index,0); update()
        assert m.read(OBJECT+selected,1) == expected
        assert m.read(0x4eff00) == expected
        assert m.read(0x4e3be0,1) == (0 if expected in (1,2) else 1)
        assert m.read(0x4c63f4) == (0x701 if expected == 2 else 0x702 if expected in (0,4) else 0x700)
        drawn.clear(); m.run(0x197054,[40,0])
        assert drawn[0]['text'] == 'Display'
        assert drawn[1]['text'] == ['Original','Native 2D','High-res 2D','Supersample 2D','Supersample 3D'][expected]
    # Up/Down do not change a horizontal value selector.
    for index in (5,6,14,15):
        key(index,1); update(); key(index,0); update()
        assert m.read(OBJECT+selected,1) == 1
    # In the engine's alternate input mode, held keys come from +0x48. Raw
    # frame-counter polling misses this case; native key queries still respond.
    m.write(0x4650A0+8,1)
    m.write(0x4E3C48,0x10)
    update()
    assert m.read(OBJECT+selected,1) == 2
    m.write(0x4E3C48,0)
    update()
    m.write(0x4650A0+8,0)
    # Native hold-repeat: first press, then the configured 12-frame delay and
    # 4-frame cadence. Simultaneous opposing directions leave the value alone.
    key(3,1); update()
    assert m.read(OBJECT+selected,1) == 3
    for frame in range(2,17):
        update()
        assert m.read(OBJECT+selected,1) == (4 if frame == 16 else 3)
    key(3,0); update()
    key(3,1); key(4,1); update()
    assert m.read(OBJECT+selected,1) == 4
    key(3,0); key(4,0); update()

    # Both B and L close directly back to Burroughs through native completion.
    key(1, 1); update()
    assert m.read(OBJECT + opened, 1) == 0 and m.read(OBJECT + 0x64) == 3
    assert m.run(0x19296C) == 1
    m.run(0x1A0D7C)
    assert m.read(GLOBAL) == 0 and ('release', OBJECT) in events
    assert ('release', 0x820000) in events and ('release', 0x830000) in events
    # Reopen through the same parent dispatch and exercise L independently.
    key(1, 0)
    m.run(0x1D0648)
    m.r[4] = PARENT
    m.run(0x32CCBC, stop=0x32FC80)
    assert m.read(PARENT+0x18) == 43
    m.r[4:12] = saved
    update(); update()
    assert m.read(OBJECT + opened, 1) == 1
    assert m.read(OBJECT + selected, 1) == 4  # Active mode survives closing.
    key(8, 1); update()
    assert m.read(OBJECT + 0x64) == 3 and m.read(OBJECT + opened, 1) == 0
    assert m.run(0x19296C) == 1
    m.run(0x1A0D7C)
    assert m.read(GLOBAL) == 0

    # Native normal/selected icon mapping already exists for the unused Config
    # command. Label hooks substitute Settings only for those two sprite IDs.
    icon_pairs = []
    for big, expected in ((0, (76, 162)), (1, (119, 205))):
        m.run(0x2CCBCC, [0x28, 0x870000, 0x870004, big])
        assert (m.read(0x870000), m.read(0x870004)) == expected
        icon_pairs.append(expected)
    # Labels use the original sprite renderer with all six arguments. Their
    # UVs now point at newly composed native-size artwork in unused atlas space.
    for entry, sprite_id in ((0x197A54,162),(0x197D1C,205)):
        drawn.clear(); sprites.clear()
        m.run(entry,[2,29,sprite_id,20],stack=[40,211],stop=entry+4)
        assert sprites == [[2,29,sprite_id,20,40,211]] and drawn == []
    assets = output/'luma/titles/0004000000141C00/romfs'
    source_atlas = decode_la8((dump/'romfs/tex/stex/commandmenu/menu_icon001.stex').read_bytes())
    target_atlas = decode_la8((assets/'tex/stex/commandmenu/menu_icon001.stex').read_bytes())
    target_ttd = (assets/'tex/commandmenu.ttd').read_bytes()
    original_ttd = (dump/'romfs/tex/commandmenu.ttd').read_bytes()
    expected_ttd = bytearray(original_ttd)
    restored = target_atlas.copy()
    for sprite_id,selected_label,(x,y) in ((162,False,(160,16)),(205,True,(160,32))):
        label = settings_label(source_atlas,selected_label)
        if not selected_label:
            assert min(pixel[0] for pixel in label.get_flattened_data() if pixel[3]) == 39
        box = (x,y,x+label.width,y+label.height)
        assert target_atlas.crop(box).tobytes() == label.tobytes()
        restored.paste(source_atlas.crop(box),(x,y))
        struct.pack_into('<2H',expected_ttd,0x22e0+sprite_id*20,x,y)
        if not selected_label:
            struct.pack_into('<H',expected_ttd,0x22e0+sprite_id*20+4,40)
            struct.pack_into('<h',expected_ttd,0x22e0+sprite_id*20+8,2)
    assert restored.tobytes() == source_atlas.tobytes()
    assert target_ttd == expected_ttd
    original_groups = asset_groups((dump/'romfs/tex/configGroupTable.tgd').read_bytes())
    custom_groups = asset_groups((assets/'tex/configGroupTable.tgd').read_bytes())
    assert custom_groups[:13] == original_groups and len(custom_groups) == 14
    skin = (assets/'tex/config.ttd').read_bytes()
    p_off,p_count,l_off,l_count,t_off = struct.unpack_from('<5I',skin,20)
    assert l_off == p_off+p_count*80 and t_off == l_off+l_count*20
    for _,index,_,_,_ in sum(custom_groups[13:],[]):
        assert index < l_count
        primitive = struct.unpack_from('<I',skin,l_off+index*20+12)[0]
        assert primitive < p_count
    # Every original layout and primitive still has identical geometry/colors.
    native_skin = (dump/'romfs/tex/config.ttd').read_bytes()
    assert skin[p_off:p_off+51*80] == native_skin[48:4128]
    assert skin[l_off:l_off+102*20] == native_skin[4128:6168]
    assert struct.unpack_from('<6h2I',skin,l_off+102*20) == (0,96,120,10,0,2,2,1)
    source_title = decode_la8((dump/'romfs/tex/stex/config/config001.stex').read_bytes())
    target_title = decode_la8((assets/'tex/stex/config/config001.stex').read_bytes())
    title_box = (0,96,120,106)
    assert not source_title.crop(title_box).getchannel('A').getbbox()
    assert target_title.crop(title_box).getchannel('A').getbbox()
    assert target_title.crop(title_box).tobytes() != source_title.crop((0,65,120,75)).tobytes()
    target_title.paste(source_title.crop(title_box),(0,96))
    assert target_title.tobytes() == source_title.tobytes(), 'Changed stock Sound or Difficulty artwork'
    # Execute the actual TTD relocation loops over every appended layout and
    # the moved texture/name records, rather than trusting only our parser.
    loader = Arm(stock)
    asset_address = 0x880000
    put_bytes(loader,asset_address,skin)
    loader.r[4],loader.r[9] = asset_address,0
    loader.run(0x2C5C1C,stop=0x2C5CC4)
    for index in range(l_count):
        primitive = struct.unpack_from('<I',skin,l_off+index*20+12)[0]
        expected = 0 if primitive == 0xffffffff else asset_address+p_off+primitive*80
        assert loader.read(asset_address+l_off+index*20+12) == expected
    assert loader.read(asset_address+t_off) == asset_address+l_off
    name_offset = struct.unpack_from('<I',skin,44)[0]
    assert loader.read(asset_address+t_off+8) == asset_address+name_offset
    assert read_string(loader,asset_address+name_offset) == 'config001'

    # Build the native group loader's linked nodes, then execute the real
    # composite renderer against the relocated TTD. Only final GPU submission
    # is stubbed: lookup, layer/position arguments and all primitive references
    # are resolved by the game's instructions.
    manager,texture_root,bucket,holder = 0x890000,0x891000,0x892000,0x893000
    loader.write(0x44EA28,manager)
    loader.write(manager+47*24,texture_root)
    loader.write(manager+47*24+4,holder)
    loader.write(texture_root,bucket)
    loader.write(bucket+4,asset_address+t_off)
    nodes = []
    for i,rows in enumerate(custom_groups):
        node = 0x894000+i*32
        data = 0x896000+i*256
        nodes.append(node)
        loader.write(node,i); loader.write(node+4,len(rows))
        loader.write(node+12,data)
        put_bytes(loader,data,b''.join(struct.pack('<5i',*row) for row in rows))
    loader.write(holder+4,nodes[0])
    for a,b in zip(nodes,nodes[1:]): loader.write(a+16,b)
    submitted = []
    def gpu(cpu):
        submitted.append((cpu.r[0],cpu.r[1],
                          [cpu.read(cpu.r[2]+i*4) for i in range(4)]))
    loader.stubs[0x2AF930] = gpu
    # Keep Sound's group 12. Group 13 shares its black bar/color primitive but
    # points at independently composed Settings lettering, never Sound.
    assert [row[1] for row in custom_groups[12]] == [0,1,10]
    assert [row[1] for row in custom_groups[13]] == [0,1,102]
    assert struct.unpack_from('<H',skin,48)[0] == 320
    assert struct.unpack_from('<f',skin,48+8)[0] == 1.0
    for group_id in (1,4,6,12,13):
        submitted.clear()
        loader.run(0x2BF5AC,[2,47,group_id,38],stack=[32,31])
        expected = [asset_address+l_off+row[1]*20 for row in custom_groups[group_id]]
        assert [call[1] for call in submitted] == expected
        assert all(call[0] == bucket for call in submitted)
        assert all(call[2][0] in (2,0x8002) and call[2][1:] == [38,32,31]
                   for call in submitted)
    # Draw only the arrow layouts: the other entries in groups 4/6 are the
    # Min/Max texture overlays and must never be submitted by this page.
    for sprite_id in (52,56):
        submitted.clear()
        loader.run(0x2BF4B4,[2,47,sprite_id,30],stack=[20,31])
        assert [call[1] for call in submitted] == [asset_address+l_off+sprite_id*20]

    # Ordinary Difficulty uses the enlarged native allocation but no custom
    # state. Its existing controls and contents must remain reachable unchanged.
    normal, _, input_set = fixture(code, dump, flags, object_bytes=size)
    normal.run(0x18B660)
    assert normal.read(OBJECT + custom, 1) == 0
    normal.run(syms['smt_settings_update'])
    initial = normal.read(OBJECT + 0x80)
    input_set.add((3, 0))
    normal.run(syms['smt_settings_update'])
    assert normal.read(OBJECT + 0x80) == (initial + 1) % 3
    routed = []
    normal.stubs[0x18B39C] = lambda cpu: routed.append(cpu.r[:2])
    normal.stubs[0x2BEFD0] = lambda cpu: cpu.r.__setitem__(0,12)
    normal.stubs[0x2BEFC4] = lambda cpu: cpu.r.__setitem__(0,34)
    normal.run(0x197054, [39, 0])
    assert routed == [[12, 34]]

    return dict(passed=True, groups=groups, icon_pairs=icon_pairs,
                layeredfs_post_ips_overwrite_reserved_area=True,
                native_command_dispatch=True, native_pause_transition=True,
                new_page_draws_with_native_font=True, stock_single_display_row=True, native_input_service=True,
                native_settings_header=True, automatic_renderer_apply=True,
                physical_hid_and_circle_pad=True, alternate_input_buffer=True, native_hold_repeat=True,
                original_atlas_artwork_preserved=True, native_sprite_labels=True, native_difficulty_preserved=True,
                native_ttd_loader_relocation=True, native_composite_draws=True,
                previous_empty_dispatch_reproduced=True, full_native_draw_dispatch=True,
                original_difficulty_controls_preserved=True,
                normal_label_arguments_preserved=True, closes_and_releases_native_resources=True,
                scope='Native command lookup/dispatch, constructor, submenu state transition, compiled Settings controller and label hooks; explicit asset/widget/GPU submission stubs',
                limitation='GPU pixels and hardware navigation unvalidated; preferences are session-only')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dump', type=Path, default=(Path(__file__).resolve().parents[1]/'local/game'))
    parser.add_argument('--build', type=Path, default=Path('build/burroughs-dev'))
    args = parser.parse_args()
    report = verify(args.dump, args.build)
    (args.build / 'native-ui-checks.json').write_text(json.dumps(report, indent=2) + '\n')
    print('PASS: new Burroughs Settings entry, native dispatch/pause, compiled page input/drawing, cleanup and original Difficulty passthrough')
