#!/usr/bin/env python3
"""Check native render dispatch/camera selection separately from LCD geometry.

OS dependencies and scene draw functions are stubbed. Camera matrices are
synthetic sentinels, not a reconstruction of the running game's scene.
"""
import argparse
import json
import struct
from pathlib import Path
from check_native import machine, profile, STATE, GPU
from check_startup import startup


def draw_dispatch(code):
    m = machine(code)
    m.write(STATE + 0x1C8, 1)
    m.write(0x464AF0, 1, 1)
    m.write(0x4DAD80, 1)
    m.write(0x464BB4, 0x850000)
    m.write(0x464BBC, 0x850100)
    calls = []
    for address in (0x1324E8, 0x131BBC, 0x2C3C6C, 0x2B7818):
        m.stubs[address] = lambda cpu: None
    for address in (0x132240, 0x1325D8):
        def draw(cpu, target=address):
            calls.append(hex(target))
        m.stubs[address] = draw
    m.run(0x117504)
    assert len(calls) == 1 and m.r[13] == 0x10000000
    return calls[0]


def camera_selection(code, eye, mode=0):
    m = machine(code)
    m.write(0x4eff00,mode)
    m.write(STATE + 0x1C8, 1)
    camera, matrices = 0x850000, 0x860000
    m.write(camera + 0x528, eye)
    for offset, sentinel in [(0x208, 0x1111), (0x248, 0x2222),
                             (0x2B8, 0x3333), (0x2F8, 0x4444)]:
        m.write(matrices + offset, sentinel)
    selected = []
    def apply_matrices(cpu):
        _, projection, view, _ = cpu.r[:4]
        selected.append(dict(view_offset=hex(view - matrices),
                             projection_offset=hex(projection - matrices),
                             view_sentinel=cpu.read(view),
                             projection_sentinel=cpu.read(projection)))
    m.stubs[0x2BBE0C] = apply_matrices
    m.stubs[0x2BBDB8] = lambda cpu: None
    m.run(0x2C51DC, [camera, matrices])
    assert len(selected) == 1
    return selected[0]


def verify(stock, previous, fixed, low_memory=False):
    initialized, m = startup(fixed, include_machine=True)
    assert initialized['current_stereo'] == 1
    assert initialized['display_mode_after_stereo_request'] == '0x701'
    assert initialized['lcd_width'] == 800
    height = 240 if low_memory else 480
    assert initialized['scene_dimensions'] == initialized['right_scene_dimensions'] == [height, 800]
    for scaling in (0x500, 0x501, 0x502):
        assert profile(fixed, scaling, stereo=0) == profile(fixed, scaling, stereo=1)
        if low_memory:
            assert profile(fixed, scaling)[1:3] == [240, 800]
            assert profile(fixed, scaling)[5] == profile(fixed, scaling)[11] == 0x500
    # Use actual native startup metadata, then execute both target selectors.
    target_bindings = []
    m.stubs[0x11A178] = lambda cpu: None
    m.stubs[0x2BC884] = lambda cpu: target_bindings.append(cpu.r[:4])
    for eye in (0, 1):
        m.run(0x2C3808, [eye])
        assert m.read(STATE + 0x170) == STATE + (0x88 if eye == 0 else 0xC4)
        assert target_bindings[-1] == [0, 0, height, 800], target_bindings
    # Exercise real framebuffer resolves from startup-created descriptors,
    # through the SDK bridge and native transfer-packet builder.
    queue, packet_area = 0x880000, 0x890000
    m.write(GPU + 0x9C, queue)
    m.write(queue + 24, packet_area)
    m.write(queue + 32, 0)
    m.stubs[0x2BC424] = lambda cpu: None  # platform GPU synchronization
    resolves = []
    for target in (0x400, 0x410, 0x401):
        m.run(0x2C5280, [target])
        index = m.read(queue + 32) - 1
        packet = bytes(m.read(packet_area + index * 28 + i, 1) for i in range(28))
        _, source, destination, _, _, flags, _ = struct.unpack('<7I', packet)
        dims = struct.unpack_from('<4H', packet, 12)
        bottom = target == 0x401
        expected_height, expected_width = (240, 320) if bottom else (height, 800)
        assert dims == (expected_height, expected_width) * 2
        scale = flags >> 7 & 3
        assert scale == (0 if bottom or low_memory else 1)
        required_source = expected_height * expected_width * 2
        required_destination = required_source // (2 if scale == 1 else 1)
        for address, required in ((source, required_source), (destination, required_destination)):
            allocations = [allocation for allocation in initialized['allocations']
                           if int(allocation['address'], 16) <= address <
                           int(allocation['address'], 16) + allocation['size']]
            assert len(allocations) == 1, (hex(address), required)
            allocation = allocations[0]
            assert address + required <= int(allocation['address'], 16) + allocation['size']
        resolves.append(dict(target=hex(target), source=hex(source), destination=hex(destination),
                             dimensions=dims, scaling_bits=scale, buffers_fit=True))
    assert m.read(queue + 32) == 3
    # Native request/commit changes game state, but LCD stays wide across
    # native mono/stereo transitions. This does not execute an actual movie.
    for requested in (0, 1, 0, 1):
        m.run(0x105DDC, [requested])
        m.run(0x105BAC, stop=0x105BF4)
        assert m.read(STATE + 0x1C8) == requested
        assert m.read(GPU + 0x164) == 0x701 and m.read(GPU + 8) == 800
    dispatch = {name: draw_dispatch(code) for name, code in
                [('stock', stock), ('previous', previous), ('fixed', fixed)]}
    assert dispatch['stock'] == dispatch['fixed'] == '0x1325d8'
    assert dispatch['previous'] == '0x132240'
    cameras = []
    for eye in (0, 1):
        native, old, new = [camera_selection(code, eye) for code in (stock, previous, fixed)]
        assert native == new
        assert old['view_sentinel'] == old['projection_sentinel'] == 0
        assert new['view_sentinel'] != 0 and new['projection_sentinel'] != 0
        cameras.append(dict(eye=eye, previous=old, fixed=new, matches_stock=True))
    # The native early-return path loads zero into s17 and copies it to s0.
    # Verify both eye types select that path regardless of logical stereo.
    for eye in (0, 1, 2):
        m = machine(fixed)
        m.write(STATE + 0x1C8, 1)
        m.write(0x850000 + 0x528, eye)
        m.r[4] = 0x850000
        m.run(0x2BA4DC, [0x850000], stop=0x2BA4F8)
        assert m.fp[17] == 0
    budgets = {}
    for name, code in [('stock', stock), ('fixed', fixed)]:
        report = startup(code)
        budgets[name] = {bank: report['modeled_bytes_by_bank'][bank] for bank in ('0x20000', '0x30000')}
    if low_memory:
        assert budgets['stock'] == budgets['fixed'] == {'0x20000': 384000, '0x30000': 768000}
    return dict(passed=True, native_startup=initialized, draw_dispatch=dispatch,
                scene_vram_bytes_by_bank=budgets, low_memory_scene=low_memory,
                native_framebuffer_resolves=resolves, native_mode_transitions_preserve_wide_lcd=True,
                camera_selection=cameras, native_viewport_arguments=target_bindings,
                scene_profile_independent_of_logical_stereo=True,
                zero_eye_displacement_path=True,
                scope='Native startup, branch and pointer selection, surface profiles and target binding; OS/draw calls stubbed',
                limitation='Synthetic camera sentinels demonstrate state selection, not the actual menu heap. No GPU execution or visual confirmation.')


if __name__ == '__main__':
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dump', type=Path, default=(Path(__file__).resolve().parents[1]/'local/game'))
    parser.add_argument('--build', type=Path, default=root / 'build/native-render-path')
    parser.add_argument('--low-memory', action='store_true')
    args = parser.parse_args()
    result = verify((args.dump / 'exefs/code.bin').read_bytes(),
                    (root / 'build/lighting-fix/code.patched.bin').read_bytes(),
                    (args.build / 'code.patched.bin').read_bytes(), low_memory=args.low_memory)
    (args.build / 'render-path-checks.json').write_text(json.dumps(result, indent=2) + '\n')
    print('PASS: native render dispatch and camera selection restored; LCD remains wide, per-eye scenes fit, eye displacement stays zero')
