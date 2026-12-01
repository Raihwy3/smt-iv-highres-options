#!/usr/bin/env python3
"""Execute stock/patched native builders; no GPU or full-game execution."""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import sys

from arm_subset import Arm

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
from analyze_dump import EXPECTED_SHA256
from build_patch import apply_ips

STATE = 0x4E39E0
GPU = 0x4C6290
OUT = 0x800000
QUEUE = 0x810000
PACKET = 0x820000


def startup_formats(code):
    """Execute the real startup config and its native graphics-state copy."""
    m = Arm(code)
    m.run(0x10135C, stop=0x1013B0)
    config = m.r[0]
    m.run(0x105460, [config], stop=0x105498)
    return m.read(STATE + 0x1F8), m.read(STATE + 0x1FC)


def machine(code):
    m = Arm(code)
    scene_format, output_format = startup_formats(code)
    m.write(STATE + 0x1F8, scene_format)
    m.write(STATE + 0x1FC, output_format)
    m.stubs[0x13AF78] = lambda cpu: None
    m.stubs[0x13AF88] = lambda cpu: None
    return m


def profile(code, scaling, stereo=0):
    m = machine(code)
    for i in range(4, 13):
        m.r[i] = 0xA000 + i
    saved = m.r[4:11]
    m.run(0x2BC7A0, [OUT, stereo, scaling])
    assert m.r[4:11] == saved and m.r[13] == 0x10000000
    return [m.read(OUT + 4 * i) for i in range(12)]


def allocate_surface(code, p):
    m = machine(code)
    for i, value in enumerate(p):
        m.write(OUT + 0x100 + 4 * i, value)
    allocations = []
    def allocate(cpu):
        allocations.append((cpu.r[0], cpu.r[3]))
        cpu.r[0] = 0x18000000 + len(allocations) * 0x200000
    m.stubs[0x2BF7EC] = allocate
    m.stubs[0x2C5544] = allocate
    m.stubs[0x2BC35C] = lambda cpu: None
    m.run(0x2BC5CC, [OUT, OUT + 0x100, 1])
    return allocations, m


def capture_allocation(code, screen):
    m = machine(code)
    # Feed actual native scene metadata into the constructor.
    p = profile(code, 0x501) if screen != 2 else [startup_formats(code)[0], 240, 320, 0x20000, 0x8CE0, 0x500,
                                                0x88F0, 240, 320, 0x30000, 0x821A, 0x500]
    _, initialized = allocate_surface(code, p)
    scene = STATE + (0x88 if screen != 2 else 0x100)
    for i in range(60):
        m.write(scene + i, initialized.read(OUT + i, 1), 1)
    calls = []
    m.stubs[0x2BD994] = lambda cpu: cpu.r.__setitem__(0, OUT)
    def allocate(cpu):
        calls.append(cpu.r[3])
        cpu.r[0] = 0x14000000
    m.stubs[0x2C5544] = allocate
    m.stubs[0x2BC35C] = lambda cpu: None
    m.run(0x2C33C0, [screen])
    return (m.read(OUT + 20), m.read(OUT + 24), calls[0])


def capture_copy(code, screen, active_aa, scaling=0x501):
    m = machine(code)
    p = profile(code, scaling) if screen != 2 else [startup_formats(code)[0], 240, 320, 0x20000, 0x8CE0, 0x500,
                                                0x88F0, 240, 320, 0x30000, 0x821A, 0x500]
    _, initialized = allocate_surface(code, p)
    scene = STATE + (0x88 if screen != 2 else 0x100)
    for i in range(60):
        m.write(scene + i, initialized.read(OUT + i, 1), 1)
    m.write(STATE + 0x200 + (screen == 2), int(active_aa), 1)
    m.write(0x4E3BE0 + (screen == 2), int(active_aa), 1)
    m.write(OUT + 20, 512)
    m.write(OUT + 24, 512)  # Reproduce the callbacks resetting the metadata.
    m.write(OUT + 36, 0x15000000)
    calls = []
    m.stubs[0x2BC424] = lambda cpu: None
    def copy(cpu):
        args = cpu.r[:4] + [cpu.read(cpu.r[13] + i * 4) for i in range(3)]
        calls.append(args)
    m.stubs[0x1371EC] = copy
    half_pitch = m.run(0x2BFD08, [screen, OUT])
    assert len(calls) == 1 and m.r[13] == 0x10000000
    return calls[0], half_pitch, m.read(OUT + 24)


def transfer(code, scaling, height, width):
    m = machine(code)
    m.write(QUEUE + 24, PACKET)
    m.write(QUEUE + 32, 0)
    m.run(0x137730, [QUEUE, 0x18000000, height * (2 if scaling != 0x500 else 1), width],
          [startup_formats(code)[0], 0x14000000, height, width, startup_formats(code)[1], scaling, 0, 8])
    assert m.read(QUEUE + 32) == 1
    return bytes(m.read(PACKET + i, 1) for i in range(28))


def check_native_publication(code, args):
    """Execute SDK bridge and final queue writer, including atomic retries."""
    for active_slot in (0, 1):
        for failed_reservations in (0, 2):
            m = machine(code)
            context, headers = 0x830000, (0x840000, 0x840100)
            m.write(0x471A8C, context)
            for screen, header in enumerate(headers):
                m.write(context + 0x5C + screen * 4, header)
                m.write(header, 0xA5BB0000 | active_slot)
                for offset in range(4, 60, 4):
                    m.write(header + offset, 0xCCCCCCCC)
            m.exclusive_failures = failed_reservations
            m.r[4:12] = list(range(0xA004, 0xA00C))
            saved = m.r[4:12]
            m.run(0x1376A4, args[:4], args[4:])
            assert m.r[4:12] == saved and m.r[13] == 0x10000000
            screen, buffer_id, left, right, stride, flags, active_frame = args
            selected = 1 - active_slot
            header = headers[screen]
            packet = header + 4 + 28 * selected
            expected = [buffer_id, left, right, stride, flags, active_frame, 0]
            assert [m.read(packet + i * 4) for i in range(7)] == expected
            assert m.read(header) == 0xA5BB0100 | selected
            old_packet = header + 4 + 28 * active_slot
            assert all(m.read(old_packet + i * 4) == 0xCCCCCCCC for i in range(7))
            assert m.read(headers[1 - screen]) == 0xA5BB0000 | active_slot
            assert m.barriers == 1 and m.exclusive_failures == 0


def check(stock, patched, low_memory=False):
    checks = []
    assert startup_formats(stock) == startup_formats(patched) == (0x8D62, 0x8D62)
    checks.append('Real startup instructions select RGB565 for scene and LCD output')
    for scaling, stock_height in [(0x500, 240), (0x501, 480)]:
        size = (240 if low_memory else stock_height, 800)
        before, after = profile(stock, scaling), profile(patched, scaling)
        assert (before[1], before[2]) == (stock_height, 400)
        assert (after[1], after[2]) == size
        assert (after[7], after[8]) == size
        allocations, _ = allocate_surface(patched, after)
        assert allocations == [(0x20000, size[0] * size[1] * 2),
                               (0x30000, size[0] * size[1] * 4)]
    checks.append('Actual native color/depth profiles and allocation sizes: ' +
                  ('800x240 without vertical supersampling' if low_memory else '800x240 and 800x480'))
    # Native bottom profile is built separately; verify its storage calculations.
    bottom = [0x8D62, 240, 320, 0x20000, 0x8CE0, 0x500,
              0x88F0, 240, 320, 0x30000, 0x821A, 0x500]
    assert allocate_surface(stock, bottom)[0] == allocate_surface(patched, bottom)[0]
    for code, width in [(stock, 400), (patched, 800)]:
        m = machine(code)
        m.write(0x4C6290 + 0x124, 0)
        m.write(0x4C6290 + 0x128, OUT)
        m.write(0x44E330, 0x50000000)
        calls = []
        def allocate(cpu):
            calls.append(cpu.r[3])
            cpu.r[0] = 0x14000000
        m.stubs[0x50000000] = allocate
        m.run(0x2C2754, [0x8D62, 240, width, 0x10000])
        assert calls == [240 * width * 2]
        assert (m.read(OUT + 12), m.read(OUT + 16)) == (240, width)
    checks.append('Native output allocator requests 384000 bytes per wide RGB565 buffer')
    for scaling, height, width in [(0x500, 240, 800), (0x501, 240, 800), (0x500, 240, 320)]:
        packet = transfer(patched, scaling, height, width)
        src, dst = struct.unpack_from('<II', packet, 4)
        dimensions = struct.unpack_from('<4H', packet, 12)
        flags = struct.unpack_from('<I', packet, 20)[0]
        assert (src, dst) == (0x18000000, 0x14000000)
        assert dimensions == (height * (2 if scaling == 0x501 else 1), width,
                              height * (2 if scaling == 0x501 else 1), width)
        assert (flags >> 7 & 3) == scaling - 0x500
    checks.append('Actual display-transfer packets: wide 2D, wide vertical resolve, stock bottom')
    for screen in (0, 1, 2):
        expected = (512, 1024, 512 * 1024 * 2) if screen < 2 else (512, 512, 512 * 512 * 2)
        assert capture_allocation(patched, screen) == expected
        assert capture_allocation(stock, screen) == (512, 512, 512 * 512 * 2)
        for aa in (False, True):
            args, half, texture_height = capture_copy(patched, screen, aa)
            _, line, gap, _, dst_line, dst_gap, total = args
            assert gap >= 0 and dst_gap >= 0 and line > 0 and dst_line > 0
            assert total % line == 0
            rows = total // line
            capacity = expected[2]
            destination_end = (rows - 1) * (dst_line + dst_gap) + dst_line
            assert destination_end <= capacity, (screen, aa, args, capacity)
            assert texture_height == expected[1]
            if screen == 2:
                assert (args, half, texture_height) == capture_copy(stock, screen, aa)
            else:
                old_args, _, _ = capture_copy(stock, screen, aa, scaling=0x500 if low_memory else 0x501)
                assert args[-1] == old_args[-1] * 2
    checks.append('Native capture allocation/copy: top 512x1024, bottom unchanged, both AA states fit')
    # Prove the reason for widening captures: the unmodified 512x512 capacity
    # cannot hold the new raw top image at either active native height.
    for aa in (False, True):
        args, _, _ = capture_copy(patched, 0, aa)
        _, line, _, _, dst_line, dst_gap, total = args
        end = (total // line - 1) * (dst_line + dst_gap) + dst_line
        assert end > 512 * 512 * 2
    checks.append('Regression reproduced: wide captures overflow the original 512x512 capacity')
    for requested in (0x700, 0x701, 0x702):
        m = machine(patched)
        m.write(GPU + 0x164, 0x700)
        m.run(0x1130BC, [requested])
        assert m.read(GPU + 0x164) == 0x701 and m.read(GPU + 8) == 800
    for screen, expected in [(0, 400), (1, 400), (2, 320)]:
        m = machine(patched)
        m.write(STATE + 0x1C, 800)
        m.write(STATE + 0x74, 320)
        assert m.run(0x2C17D8, [screen]) == expected
    for requested in (0, 1):
        m = machine(patched)
        current = 1 - requested
        m.write(STATE + 0x1C8, current)
        m.run(0x105DDC, [requested])
        assert m.read(STATE + 0x1CC) == requested
        assert m.run(0x2C5460) == current
    checks.append('All LCD mode requests select 0x701; logical widths stay 400/320; native game rendering requests and query are preserved')
    m = machine(patched)
    original = [0xA000 + i for i in range(13)]
    m.r[:13] = original
    # Enter the real injection site and stop at its native continuation.
    m.run(0x1054A4, stop=0x1054A8)
    assert m.read(GPU + 0x164) == 0x701
    assert m.r[:13] == original[:1] + [2] + original[2:]
    assert m.r[13] == 0x10000000
    checks.append('Initialization hook preserves registers and stack and replays its displaced instruction')
    for site in (0x117CE0, 0x117D40):
        m = machine(patched)
        m.run(site, [0, 512, OUT], stop=site + 4)
        assert m.read(OUT + 24) == 1024
    checks.append('Both FrameTex seed hooks restore the allocated texture height')
    for site, dst, numerator, denominator in [
        (0x113284, 19, 17, 2), (0x11348C, 19, 1, 3), (0x113A18, 19, 1, 0),
        (0x117A40, 16, 18, 0), (0x117E08, 16, 1, 0), (0x119314, 19, 18, 0),
        (0x1193F8, 18, 0, 1), (0x119540, 16, 2, 3),
    ]:
        for width, texture_size in [(400, 1024), (200, 512), (100, 256)]:
            m = machine(patched)
            m.fp = [struct.unpack('<I', struct.pack('<f', i + 0.5))[0] for i in range(32)]
            m.fp[numerator] = struct.unpack('<I', struct.pack('<f', width))[0]
            m.fp[denominator] = struct.unpack('<I', struct.pack('<f', texture_size))[0]
            before = m.fp[:]
            m.run(site, stop=site + 4)
            expected = struct.unpack('<I', struct.pack('<f', width * 2 / texture_size))[0]
            assert m.fp[dst] == expected
            assert all(m.fp[i] == before[i] for i in range(32) if i != dst)
    checks.append('Eight native effect UV hooks cover the wide capture and preserve logical geometry registers')
    for requested_stereo in (0, 1):
        m = machine(patched)
        m.write(GPU, 240)
        m.write(GPU + 4, 240)
        m.write(GPU + 8, 800)
        m.write(GPU + 12, 320)
        m.write(GPU + 0x164, 0x701)
        descriptors = {}
        for group_index, group_offset in enumerate((0, 0x2C, 0x58)):
            group = STATE + group_offset
            m.write(group, 0x400 + (0, 0x10, 1)[group_index])
            m.write(group + 4, 3)
            m.write(group + 20, 0)
            for i in range(3):
                handle = group_index * 3 + i + 1
                descriptor = OUT + handle * 0x40
                descriptors[handle] = descriptor
                m.write(group + 8 + i * 4, handle)
                for offset, value in [(0, handle), (4, 0x14000000 + handle * 0x100000),
                                      (8, 0x8D62), (12, 240),
                                      (16, 320 if group_index == 2 else 800), (20, 0x10000)]:
                    m.write(descriptor + offset, value)
        def bind(cpu):
            index = cpu.read(GPU + 0x124)
            cpu.write(GPU + 0x128 + 4 * index, descriptors[cpu.r[0]])
        m.stubs[0x2C2840] = bind
        calls = []
        def submit(cpu):
            calls.append(cpu.r[:4] + [cpu.read(cpu.r[13] + i * 4) for i in range(3)])
        m.stubs[0x1376A4] = submit
        # Execute native output selection and the actual presentation arithmetic.
        m.run(0x10EC6C, [0, requested_stereo])
        assert len(calls) == 2
        top, bottom_call = calls
        assert top[:4] == [0, 0, 0x14300000, 0]
        assert top[4:] == [480, 0x102, 0], top
        assert bottom_call[:4] == [1, 0, 0x14900000, 0]
        assert bottom_call[4:] == [480, 0x102, 0], bottom_call
        for args in calls:
            check_native_publication(patched, args)
        # Selected top-right descriptor must be the left descriptor, even if a
        # caller passed a stale stereo=1 value. Wide mode itself uses one view.
        assert m.read(GPU + 0x128) == m.read(GPU + 0x130)
        assert m.r[13] == 0x10000000
    checks.append('Native presentation emits valid top/bottom pointers and stride; stale stereo cannot select a second view')
    checks.append('Native SDK bridge and final GSP queue publish exact pointer/stride/format fields in both slots, including exclusive-store retries')
    return checks


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('dump', type=Path)
    parser.add_argument('--build', type=Path, default=ROOT / 'build/native-render-path')
    parser.add_argument('--low-memory', action='store_true')
    args = parser.parse_args()
    stock = (args.dump / 'exefs/code.bin').read_bytes()
    assert hashlib.sha256(stock).hexdigest() == EXPECTED_SHA256
    patched = (args.build / 'code.patched.bin').read_bytes()
    assert apply_ips(stock, (args.build / 'code.ips').read_bytes()) == patched
    checks = check(stock, patched, low_memory=args.low_memory)
    for item in checks:
        print('PASS:', item)
    (args.build / 'native-checks.json').write_text(json.dumps({
        'scope': 'Native A32 routine execution with explicit external-call stubs; no GPU emulation',
        'checks': checks, 'passed': True,
    }, indent=2) + '\n')


if __name__ == '__main__':
    main()
