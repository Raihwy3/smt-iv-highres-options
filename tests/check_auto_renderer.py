#!/usr/bin/env python3
"""Exercise automatic modes through real native viewport/resolve builders.

Allocation and GPU/platform submission are modeled; no GPU pixels are emulated.
"""
import argparse
import json
from pathlib import Path
import struct
import sys

from check_startup import startup
from check_native import STATE, GPU, OUT, profile, allocate_surface, capture_allocation
from check_hdr_scratch import construct, MANAGER
from check_effect_height import selected
from arm_subset import Arm
from check_render_path import camera_selection
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from build_patch import apply_ips


def check_presentation(m, expected_width, stereo, requested_stereo=None):
    """Run the actual native descriptor-to-LCD pointer/stride calculation.

    Resolving to a valid buffer is insufficient: 0x1234dc can offset the LCD
    pointer into its unused half when a retained descriptor is still 800 wide.
    Exercise every triple-buffer slot, including right-eye reuse in mono.
    """
    packets = []
    m.stubs[0x1376a4] = lambda cpu: packets.append(
        cpu.r[:4]+[cpu.read(cpu.r[13]+i*4) for i in range(3)])
    for slot in range(3):
        request = stereo if requested_stereo is None else requested_stereo
        m.run(0x10ec6c,[0,int(request)])
        left, bottom = packets[-2:]
        desc = [m.read(GPU+0x128+4*group) for group in range(3)]
        for group, width in ((0,expected_width),(1,320),(2,expected_width)):
            assert m.read(desc[group]+16) == width, (slot,group,width,m.read(desc[group]+16))
        assert left[0] == 0 and bottom[0] == 1
        assert left[2] == m.read(desc[0]+4), 'LCD must read the start of the resolved left image'
        if m.read(GPU+0x164) == 0x702:
            assert left[3] == m.read(desc[2]+4), 'LCD must read the start of the resolved right image'
        else:
            assert left[3] == 0  # Native mono/wide LCD modes have no right pointer.
        assert bottom[2] == m.read(desc[1]+4)
        assert left[4] == bottom[4] == 480  # Rotated 240 pixels * RGB565.
        if not stereo:
            assert m.read(desc[0]+4) == m.read(desc[2]+4), 'Mono must register the same resolved image for both eyes'
    return packets


def check_menu_stereo(code,symbols):
    """Preserve distinct LCD buffers in every active/closed camp phase."""
    _,m = startup(code,True)
    assert m.run(symbols['smt_renderer_apply'],[4]) == 1
    parent = 0x8d0000
    cases = []
    for mode in (0,1,2,3,4):
        m.run(symbols['smt_renderer_apply'],[mode])
        for state in (None,54,1,3,4,43,48,None):
            m.write(0x43da90,0 if state is None else parent)
            if state is not None:
                m.write(parent+0x18,state)
            active = state is not None and state != 54
            assert m.run(0x2b8a34) == int(active)
            for requested in (False,True):
                stereo = requested and mode in (0,4)
                packets = check_presentation(m,800 if mode == 2 else 400,stereo,requested)
                assert m.read(STATE+0x1c8) == 1
                if mode == 4:
                    assert m.read(STATE+0x200,1) == 1
                    assert m.read(GPU+0x164) == 0x702
                cases.append(dict(mode=mode,camp_state=state,requested_stereo=requested,
                                  separate_eyes=stereo,top_pointers=packets[-2][2:4]))
    return cases


def check_secondary_effects(code,stock):
    """Reproduce skipped eye callbacks, then run native dispatch and capture.

    Draw bodies/platform submission are collected; capture geometry is native.
    Real AA queries used by viewport/resolve remain untouched.
    """
    gates = (0x1080e0,0x1081d0,0x108508,0x1087ac,0x108adc,
             0x10939c,0x1094ec,0x109f5c,0x10a0d4,0x10a3f8,0x10b270)
    results = []
    for variant, executable in (('stock',stock),('fixed',code)):
        for mode in range(5):
            for aa in (0,1):
                m = Arm(executable)
                m.write(0x4eff00,mode);m.write(STATE+0x200,aa,1)
                for gate in gates:
                    m.run(gate,[0],stop=gate+4)
                    assert m.r[0] == (0 if variant == 'fixed' and mode == 4 else aa)
                    assert m.run(0x2c013c,[0]) == aa
                # Run complete native wrappers with enabled/captured effects.
                m.stubs[0x2c0b1c] = lambda cpu: cpu.r.__setitem__(0,MANAGER)
                m.stubs[0x2c3bfc] = lambda cpu: None
                for offset in (0xe8c,0xe8d,0xe96,0xedc,0xedd,0xee6,
                               0xf28,0xf2b,0xf9a,0xf9c,0xf60,0xf63,0x1c,0x0c):
                    m.write(MANAGER+offset,1,1)
                m.write(MANAGER+0xfdc,0x860000)
                calls = []
                for target in (0x1191e8,0x117970,0x117ca4,0x113318,0x113208,0x113708):
                    def collect(cpu,target=target): calls.append((target,cpu.r[0]))
                    m.stubs[target] = collect
                allowed = aa == 0 or (variant == 'fixed' and mode == 4)
                for hdr in (0,1):
                    calls.clear();m.write(MANAGER+0xfe0,hdr,1)
                    for entry in (0x1080d0,0x1081c0,0x108ab0,0x1094c4,0x10a0a8):
                        saved = m.r[4:11]
                        m.run(entry)
                        assert m.r[4:11] == saved and m.r[13] == 0x10000000
                    expected = [(0x1191e8 if hdr else 0x117970,0),(0x117ca4,0),
                                (0x113318,0),(0x113208,0),(0x113708,0)]
                    assert calls == (expected if allowed else []), (variant,mode,aa,calls)
                results.append(dict(variant=variant,mode=mode,aa=aa,secondary_callbacks=allowed))
    # Execute secondary blur and afterimage capture wrappers through the real
    # capture routine: SS3D must collect a full 480-row image, with AA still 1.
    for variant,executable in (('previous',stock),('fixed',code)):
        for entry,flag,captured_flag,texture_offset in ((0x108798,0xee4,0xee6,0xf24),
                                                      (0x109f4c,0xf9b,0xf9d,8)):
            m = Arm(executable)
            _,scene = allocate_surface(code,profile(code,0x501))
            for i in range(60): m.write(STATE+0x88+i,scene.read(OUT+i,1),1)
            m.write(STATE+0x88+0x30,480);m.write(STATE+0x88+0x34,400)
            m.write(STATE+0x200,1,1);m.write(0x4eff00,4)
            texture = 0x860000
            m.write(MANAGER+texture_offset,texture);m.write(MANAGER+0xfdc,texture)
            for offset in (0xedc,0xedd,0xf9a): m.write(MANAGER+offset,1,1)
            m.stubs[0x2c0b1c] = lambda cpu: cpu.r.__setitem__(0,MANAGER)
            m.stubs[0x2c3bfc] = lambda cpu: None
            m.stubs[0x2bc424] = lambda cpu: None
            copies = []
            m.stubs[0x1371ec] = lambda cpu: copies.append(cpu.r[:4]+[cpu.read(cpu.r[13]+i*4) for i in range(3)])
            m.run(entry)
            assert len(copies) == int(variant == 'fixed')
            if copies:
                assert copies[0][-1]//(400*2) == 480
                assert m.read(MANAGER+flag,1) == 0
                assert m.read(MANAGER+captured_flag,1) == 1
                assert m.read(STATE+0x200,1) == 1
    # Blur uses its argument to select distinct eye textures. Change only the
    # height selector; never replace the secondary eye argument with primary.
    for half in (0,1):
        for primary in (0,1):
            m = Arm(code);m.r[4]=MANAGER;m.r[7]=primary
            m.write(MANAGER+0xee4,half,1)
            m.run(0x117d90,stop=0x117db0)
            assert struct.unpack('<f',struct.pack('<I',m.fp[16]))[0] == (240 if half else 480)
    return results


def check_ui_centering(code,stock):
    """Keep patched UI centered without changing native stereo matrices.

    Execute the complete native quad-offset helper, with only the camera's
    depth-to-parallax conversion modeled. The sample native displacement is
    four pixels in opposite directions; only 2D modes must return zero.
    """
    def bits(x): return struct.unpack('<I',struct.pack('<f',x))[0]
    results = []
    for mode in range(5):
        offsets = []
        for eye in (0,1,2):
            m = Arm(code)
            camera = 0x850000
            m.write(0x4eff00,mode);m.write(STATE+0x1c8,1)
            m.write(camera+0x528,eye)
            m.write(camera+0x50c,bits(-100.0));m.write(camera+0x510,bits(100.0))
            m.fp[0] = bits(1.0)
            m.stubs[0x14ce64] = lambda cpu: cpu.fp.__setitem__(0,bits(0.01))
            saved = m.r[4:11]
            m.run(0x2ba4cc,[camera])
            offset = struct.unpack('<f',struct.pack('<I',m.fp[0]))[0]
            expected = (-4.0,4.0,0.0)[eye] if mode in (0,4) else 0.0
            assert offset == expected, (mode,eye,offset,expected)
            assert m.r[4:11] == saved and m.r[13] == 0x10000000
            offsets.append(offset)
        results.append(dict(mode=mode,ui_offsets=offsets))
    for eye in (0,1):
        assert camera_selection(code,eye,4) == camera_selection(stock,eye)
    return results


def check_captures(code,symbols):
    checks = []
    for screen in (0,1,2):
        assert capture_allocation(code,screen) == (512,512,524288)
    for mode in range(5):
        for alternate_bank in (False,True):
            m, metadata = construct(code,alternate_bank)
            _, initialized = allocate_surface(code,profile(code,0x501))
            for offset in (0x88,0xc4):
                for i in range(60):
                    m.write(STATE+offset+i,initialized.read(OUT+i,1),1)
            m.write(STATE+0x200,1,1)
            m.write(GPU+0x164,0x702)
            m.run(symbols['smt_renderer_apply'],[mode])
            m.stubs[0x2bc424] = lambda cpu: None
            copied = []
            m.stubs[0x1371ec] = lambda cpu: copied.append(cpu.r[:4]+[cpu.read(cpu.r[13]+i*4) for i in range(3)])
            m.r[5],m.r[9] = MANAGER,MANAGER+0xfdc
            m.run(0x108360,stop=0x108380)
            flag = m.r[0]
            _,line,gap,_,dst_line,dst_gap,total = copied[0]
            required = (total//line-1)*(dst_line+dst_gap)+dst_line
            assert required <= metadata[0]['allocation'], (mode,required,metadata)
            assert metadata[0]['allocation'] == 524288
            shape = (m.read(metadata[0]['object']+20),m.read(metadata[0]['object']+24))
            assert shape == ((256,1024) if mode == 2 else (512,512))
            assert flag == int(mode in (1,2))
            # The five effect height selectors must agree with the captured
            # scene, including the former 240-row/480-row high-res mismatch.
            for kind,offset in (('afterimage',0xf9b),('transition',0xf2a),('overlay',0xf62),('HDR',0xe94),('legacy HDR',0xe94)):
                m.write(MANAGER+offset,flag,1)
                for eye in (0,1):
                    expected = 240 if mode in (1,2) else 480
                    assert selected(m,kind,eye) == expected, (mode,kind,eye)
            if not alternate_bank:
                queue,packets = 0x870000,0x880000
                m.write(GPU+0x9c,queue);m.write(queue+24,packets);m.write(queue+32,0)
                for source,destination in zip(metadata,metadata[1:]):
                    m.run(0x2bfcdc,[source['object'],destination['object']])
                    ix=m.read(queue+32)-1
                    packet=bytes(m.read(packets+ix*28+i,1) for i in range(28))
                    iw,ih,ow,oh=struct.unpack_from('<4H',packet,12)
                    assert iw*ih*2 <= source['allocation']
                    assert ow*oh//4*2 <= destination['allocation']
                    m.write(destination['object']+20,ow//2)
                    m.write(destination['object']+24,oh//2)
            checks.append(dict(mode=mode,alternate_bank=alternate_bank,texture_shape=shape,
                               capture_bytes=required,capacity=metadata[0]['allocation']))
    return checks


def check_uv_registers(code,symbols):
    hooks = ((0x113284,19,17,2,1),(0x11348c,19,1,3,1),(0x113a18,19,1,0,1),
             (0x117a40,16,18,0,6),(0x117e08,16,1,0,6),(0x119314,19,18,0,7),
             (0x1193f8,18,0,1,1),(0x119540,16,2,3,5))
    def bits(value): return struct.unpack('<I',struct.pack('<f',value))[0]
    def value(word): return struct.unpack('<f',struct.pack('<I',word))[0]
    for mode in range(5):
        # A paused menu can keep an earlier capture after Display changes.
        # Conversely a wide snapshot can survive switching back to Original.
        # Mode alone cannot identify the layout of the texture being sampled.
        for pitch,height in ((512,512),(256,256),(128,128),(512,400),
                             (256,1024),(128,512),(64,256)):
            for site,dst,numerator,denominator,texture_reg in hooks:
                m = Arm(code)
                m.write(0x4eff00,mode);m.write(0x4eff0c,int(mode==2))
                m.r[:13] = [0xa000+i for i in range(13)]
                texture = 0x8c0000
                m.r[texture_reg] = texture
                m.write(texture+20,pitch);m.write(texture+24,height)
                m.fp = [bits(float(i+2)) for i in range(32)]
                # The native effects begin with logical width 400 and divide
                # it by this texture's actual padded horizontal extent.
                m.fp[numerator],m.fp[denominator] = bits(400.0),bits(float(height))
                m.n,m.z,m.c,m.v = True,False,True,False
                regs,fp,flags = m.r[:13],m.fp[:],(m.n,m.z,m.c,m.v)
                expected = value(fp[numerator])/value(fp[denominator])
                expected = value(bits(expected))*(2 if height > pitch else 1)
                m.run(site,stop=site+4)
                assert m.fp[dst] == bits(expected), (hex(site),mode,pitch,height,value(m.fp[dst]),expected)
                m.fp[dst] = fp[dst]
                assert m.fp == fp and m.r[:13] == regs
                assert m.r[13] == 0x10000000 and m.r[14] == site+4
                assert (m.n,m.z,m.c,m.v) == flags
        m = Arm(code)
        m.write(0x4eff0c,int(mode==2))
        m.r[2],m.r[12] = 0x8c0000,0xabc123
        m.n,m.z,m.c,m.v = False,True,False,True
        m.run(symbols['smt_seed_shape'])
        assert m.r[12] == 0xabc123 and (m.n,m.z,m.c,m.v) == (False,True,False,True)
        assert (m.read(0x8c0014),m.read(0x8c0018)) == ((256,1024) if mode==2 else (512,512))


def verify(dump, output):
    stock = (dump/'exefs/code.bin').read_bytes()
    code = apply_ips(stock,(output/'luma/titles/0004000000141C00/code.ips').read_bytes())
    symbols = json.loads((output/'manifest.json').read_text())['symbols']
    baseline, _ = startup(stock, True)
    initialized, m = startup(code, True)
    for key in ('initial_display_mode','display_mode_after_stereo_request',
                'current_stereo','lcd_width','output_dimensions','scene_dimensions','right_scene_dimensions'):
        assert initialized[key] == baseline[key], (key,initialized[key],baseline[key])
    for bank in ('0x20000','0x30000'):
        assert initialized['modeled_bytes_by_bank'][bank] == baseline['modeled_bytes_by_bank'][bank]
    check_presentation(m,400,True)
    allocations = list(initialized['allocations'])
    views = []
    m.stubs[0x11a178] = lambda cpu: None  # GPU target command submission
    m.stubs[0x2bc884] = lambda cpu: views.append(cpu.r[:4])
    m.stubs[0x2bc424] = lambda cpu: None  # command queue publication
    queue, packets = 0x880000,0x890000
    m.write(GPU+0x9c,queue)
    m.write(queue+24,packets)
    m.write(queue+32,0)
    scene_bytes = bytes(m.read(STATE+0x88+i,1) for i in range(3*60))
    checks = []
    for mode in [step for source in range(5) for destination in range(5) for step in (source,destination)]:
        assert m.run(symbols['smt_renderer_apply'],[mode]) == 1
        forced = mode in (1,2,3)
        wide = mode == 2
        aa = int(mode not in (1,2))
        width = 800 if wide else 400
        assert m.read(STATE+0x200,1) == aa
        assert m.read(GPU+0x164) == (0x701 if wide else 0x700 if forced else 0x702)
        assert m.read(GPU+8) == width
        assert m.run(0x2c17d8,[0]) == 400
        assert m.run(0x2c17d8,[2]) == 320
        assert m.read(STATE+0x1c8) == 1, 'Keep native callback/camera state'
        for eye in (0,1,2):
            m.run(0x2c3808,[eye])
            expected = [0,0,(480 if aa else 240),width] if eye != 2 else [0,0,240,320]
            assert views[-1] == expected, (mode,eye,views[-1])
        m.run(0x2c5280,[0x400])
        index = m.read(queue+32)-1
        packet = bytes(m.read(packets+index*28+i,1) for i in range(28))
        dims = struct.unpack_from('<4H',packet,12)
        flags = struct.unpack_from('<I',packet,20)[0]
        assert dims == (240 if wide else 480,width,480 if aa else 240,width)
        assert (flags>>7)&3 == aa
        assert dims[2]//(2 if aa else 1) == 240
        # Eye displacement and presentation use mono while logical game state
        # stays intact. Execute the actual patched call/instruction sites.
        m.run(0x2ba4ec,stop=0x2ba4f0)
        assert m.r[0] == (1 if mode in (0,4) else 0)
        m.r[1] = 1
        m.run(0x10ec74,stop=0x10ec78)
        assert m.r[9] == (0 if forced else 1)
        current = bytearray(m.read(STATE+0x88+i,1) for i in range(3*60))
        for start in (0,60):
            current[start+48:start+60] = scene_bytes[start+48:start+60]
        assert bytes(current) == scene_bytes
        assert initialized['allocations'] == allocations
        check_presentation(m,width,not forced)
        checks.append(dict(mode=mode,top_render_height=480 if aa else 240,
                           top_render_width=width,resolve_dimensions=dims,
                           resolve_scaling=aa,lcd_mode=hex(m.read(GPU+0x164))))

    # Game AA/LCD requests during either forced mode are remembered, while
    # bottom AA remains native. Original restores the most recent requests.
    for forced in (1,2,3,4):
        m.run(symbols['smt_renderer_apply'],[forced])
        for requested in (0,1,0):
            m.run(0x105e3c,[0,requested])
            assert m.read(STATE+0x200,1) == int(forced in (3,4))
            assert m.read(0x4eff04) == requested
        m.write(STATE+0x201,0,1)
        m.run(0x105e3c,[1,1])  # bottom native 0x500 ignores AA request
        assert m.read(STATE+0x201,1) == 0
        assert m.read(0x4eff04) == 0
        m.run(0x1130bc,[0x702])
        assert m.read(GPU+0x164) == (0x701 if forced == 2 else 0x702 if forced == 4 else 0x700)
        assert m.read(0x4eff08) == 0x702
        m.run(symbols['smt_renderer_apply'],[0])
        assert m.read(STATE+0x200,1) == 0
        assert m.read(GPU+0x164) == 0x702
    # Unsupported modes may not mutate any renderer state.
    for mode in (5,255):
        before = dict(m.mem)
        assert m.run(symbols['smt_renderer_apply'],[mode]) == 0
        assert m.mem == before
    capture_checks = check_captures(code,symbols)
    check_uv_registers(code,symbols)
    ui_centering = check_ui_centering(code,stock)
    menu_eyes = check_menu_stereo(code,symbols)
    secondary_effects = check_secondary_effects(code,stock)
    return dict(passed=True,transitions=checks,captures=capture_checks,stock_initial_geometry_preserved=True,
                lcd_pointers_and_strides_all_triple_buffer_slots=True,
                retained_texture_sampling_independent_of_selected_mode=True,
                ui_centering=ui_centering,native_stereo_camera_matrices_preserved=True,
                menu_stereo=menu_eyes,secondary_effects=secondary_effects,
                all_25_mode_pairs=True,
                original_linear_output_bytes=baseline['modeled_bytes_by_bank']['0x10000'],
                retained_linear_output_bytes=initialized['modeled_bytes_by_bank']['0x10000'],
                main_scene_vram_bytes=initialized['modeled_bytes_by_bank'],
                no_surface_reallocation=True,native_logical_state_preserved=True,
                original_restores_latest_game_requests=True,
                scope='Native CPU instructions and queued transfer geometry; platform/GPU submission stubbed',
                limitation='Hardware appearance, movies and frame timing require console verification; no SD persistence')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dump',type=Path,default=(Path(__file__).resolve().parents[1]/'local/game'))
    parser.add_argument('--build',type=Path,required=True)
    args = parser.parse_args()
    report = verify(args.dump,args.build)
    (args.build/'auto-renderer-checks.json').write_text(json.dumps(report,indent=2)+'\n')
    print('PASS: all five automatic modes, native viewport/resolve/capture bounds, effect heights, UV register preservation and Original restoration')
