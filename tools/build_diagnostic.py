#!/usr/bin/env python3
"""Build a minimal independent visible patch-loading check for the EU dump."""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import sys
import zipfile

from analyze_dump import BASE, EXPECTED_ID, EXPECTED_SHA256, u32
from build_patch import ROOT, apply_ips, make_ips


def build(dump, output):
    code = (dump / 'exefs/code.bin').read_bytes()
    header = (dump / 'exheader.bin').read_bytes()
    if hashlib.sha256(code).hexdigest() != EXPECTED_SHA256:
        raise ValueError('Wrong executable hash')
    if struct.unpack_from('<Q', header, 0x200)[0] != EXPECTED_ID:
        raise ValueError('Wrong program ID')
    # Skip the bytes-per-pixel multiplication: actual RGB565 stride halves.
    # No injected code; reduced stride also reduces the LCD read footprint.
    site = 0x1235B0
    if u32(code, site - BASE) != 0xE0080198:
        raise ValueError('Diagnostic instruction differs')
    output.mkdir(parents=True, exist_ok=True)
    ips = make_ips([(site - BASE, struct.pack('<I', 0xE1A08008))])
    patched = apply_ips(code, ips)
    sys.path.insert(0, str(ROOT / 'tests'))
    from arm_subset import Arm
    from check_native import startup_formats
    scene_format, output_format = startup_formats(code)
    assert (scene_format, output_format) == (0x8D62, 0x8D62)
    # Compare native presentation arithmetic in mono, wide and stereo modes.
    evidence = []
    for display_mode, width in [(0x700, 400), (0x701, 800), (0x702, 400)]:
        arguments = []
        for executable in (code, patched):
            m = Arm(executable)
            gpu, descriptor = 0x4C6290, 0x800000
            for offset, value in [(0, 240), (4, 240), (8, width), (12, 320),
                                  (0x164, display_mode), (0x128, descriptor),
                                  (0x12C, descriptor + 0x40), (0x130, descriptor)]:
                m.write(gpu + offset, value)
            for delta, w in [(0, width), (0x40, 320)]:
                for offset, value in [(4, 0x14000000 + delta), (8, output_format), (12, 240),
                                      (16, w), (20, 0x10000)]:
                    m.write(descriptor + delta + offset, value)
            calls = []
            def submit(cpu):
                calls.append(cpu.r[:4] + [cpu.read(cpu.r[13] + i * 4) for i in range(3)])
            m.stubs[0x1376A4] = submit
            m.run(0x1234DC, [0x402])
            assert m.r[13] == 0x10000000
            arguments.append(calls)
        stock_calls, diagnostic_calls = arguments
        assert len(stock_calls) == len(diagnostic_calls) == 2
        for before, after in zip(stock_calls, diagnostic_calls):
            expected = before[:]
            expected[4] = 240
            assert after == expected, 'Unexpected change outside LCD stride'
            assert before[4] == 480 and before[5] & 7 == 2
            columns = width if before[0] == 0 else 320
            assert (columns - 1) * after[4] + 480 <= columns * before[4]
        evidence.append(dict(mode=hex(display_mode), stock=stock_calls,
                             diagnostic=diagnostic_calls, read_footprint_reduced=True))
    (output / 'code.ips').write_bytes(ips)
    report = dict(purpose='Independent visible patch-loading check, not a high-resolution fix',
                  validation='Native ARM presentation routine; no hardware validation',
                  input_sha256=EXPECTED_SHA256, ips_sha256=hashlib.sha256(ips).hexdigest(),
                  records=1, site=hex(site), scene_format=hex(scene_format),
                  output_format=hex(output_format), evidence=evidence)
    (output / 'diagnostic-checks.json').write_text(json.dumps(report, indent=2) + '\n')
    instructions = (ROOT / 'docs/LOAD_CHECK.txt').read_text()
    archive = output / 'smt4-eu-inline-stride-check.zip'
    with zipfile.ZipFile(archive, 'w', compression=zipfile.ZIP_DEFLATED) as z:
        z.writestr('luma/titles/0004000000141C00/code.ips', ips)
        z.writestr('README.txt', instructions)
        z.writestr('diagnostic-checks.json', json.dumps(report, indent=2) + '\n')
    print('PASS: RGB565 LCD stride 480 -> 240 on both screens; pointers/formats unchanged')
    print(f'Diagnostic: {archive} ({len(ips)} IPS bytes)')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('dump', type=Path)
    parser.add_argument('--output', type=Path, default=ROOT / 'build/inline-stride-check')
    args = parser.parse_args()
    build(args.dump.resolve(), args.output.resolve())


if __name__ == '__main__':
    main()
