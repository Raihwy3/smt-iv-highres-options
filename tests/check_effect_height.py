#!/usr/bin/env python3
"""Reproduce low-memory captures being sampled as 480 rather than 240 rows."""
import argparse
import json
from pathlib import Path
import struct
from check_native import profile, allocate_surface, STATE, capture_copy
from check_hdr_scratch import construct, MANAGER


def floating(bits):
    return struct.unpack('<f', struct.pack('<I', bits))[0]


def captured(code, site, offset):
    m, metadata = construct(code, False)
    _, scene = allocate_surface(code, profile(code, 0x501))
    for i in range(60):
        m.write(STATE + 0x88 + i, scene.read(0x800000 + i, 1), 1)
    m.write(STATE + 0x200, 0, 1)
    m.stubs[0x2BC424] = lambda cpu: None
    copies = []
    m.stubs[0x1371EC] = lambda cpu: copies.append(cpu.r[:4] + [cpu.read(cpu.r[13] + i * 4) for i in range(3)])
    texture = metadata[0]['object']
    m.write(texture + 20, 512)
    m.write(texture + 24, 512)
    m.r[4] = m.r[5] = MANAGER
    m.run(site, [0, texture], stop=site + 8)
    flag = m.read(MANAGER + offset, 1)
    assert len(copies) == 1
    copied_rows = copies[0][-1] // (800 * 2)
    assert copied_rows == 240
    return m, flag, copies[0], copied_rows


def selected(m, kind, eye):
    m.r[4] = MANAGER
    if kind == 'afterimage':
        m.run(0x113218, [eye, eye], stop=0x113244)
        return floating(m.fp[0])
    if kind == 'HDR':
        m.run(0x1191FC, [eye], stop=0x119220)
        return floating(m.fp[19])
    if kind == 'legacy HDR':
        m.run(0x117984, [eye], stop=0x1179A4)
        return floating(m.fp[16])
    # Execute the selector instructions, skipping unrelated geometry setup.
    if kind == 'transition':
        addresses, result = (0x113408, 0x113414, 0x113418, 0x113420, 0x113438), 18
    else:
        assert kind == 'overlay'
        addresses, result = (0x1139A0, 0x1139A8, 0x1139AC, 0x1139B4, 0x1139C4), 16
    for address in addresses:
        m.r[15] = address
        m.step()
    return floating(m.fp[result])


def verify(stock, fixed):
    old = bytearray(fixed)
    address = 0x2BFE40 - 0x100000
    old[address:address + 4] = stock[address:address + 4]
    cases = []
    for kind, site, flag_offset in (
        ('afterimage', 0x109F30, 0xF9B), ('transition', 0x109344, 0xF2A),
        ('overlay', 0x10A3A0, 0xF62), ('HDR', 0x10837C, 0xE94),
        ('legacy HDR', 0x108584, 0xE94)):
        for eye in (0, 1):
            before, old_flag, old_copy, rows = captured(bytes(old), site, flag_offset)
            after, new_flag, new_copy, _ = captured(fixed, site, flag_offset)
            old_height, new_height = selected(before, kind, eye), selected(after, kind, eye)
            assert old_copy == new_copy, 'Return flag correction changed the copy'
            assert old_flag == 0 and new_flag == 1
            assert new_height == rows == 240
            if kind in ('afterimage', 'transition', 'overlay') or eye == 1:
                assert old_height == 480, (kind, eye, old_height)
            cases.append(dict(effect=kind, eye=eye, copied_rows=rows,
                              previous_sample_rows=old_height, corrected_sample_rows=new_height,
                              copy_unchanged=True))
    for aa in (False, True):
        assert capture_copy(bytes(old), 2, aa) == capture_copy(fixed, 2, aa)
    return dict(passed=True, cases=cases, bottom_capture_unchanged=True,
                scope='Native capture call/flag store and native effect height selectors; synthetic scene heap; no GPU execution',
                limitation='Reproduces a sampling-height defect, not the full reported hardware image')


if __name__ == '__main__':
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dump', type=Path, default=(Path(__file__).resolve().parents[1]/'local/game'))
    parser.add_argument('--build', type=Path, default=root / 'build/effect-height-fix')
    args = parser.parse_args()
    result = verify((args.dump / 'exefs/code.bin').read_bytes(),
                    (args.build / 'code.patched.bin').read_bytes())
    (args.build / 'effect-height-checks.json').write_text(json.dumps(result, indent=2) + '\n')
    print('PASS: reproduced 240-row capture / 480-row sampling mismatch; five effect selectors now match capture, copy/bottom unchanged')
