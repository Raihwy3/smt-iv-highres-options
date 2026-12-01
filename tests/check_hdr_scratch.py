#!/usr/bin/env python3
"""Execute the real HDR scratch constructor and capture/downsample setup."""
from pathlib import Path
import argparse
import json
import struct

from check_native import machine, profile, allocate_surface, STATE, OUT, GPU

MANAGER = 0x850000
FIRST_OBJECT = 0x860000


def construct(code, alternate_bank):
    m = machine(code)
    m.write(0x43E278, MANAGER)
    objects, allocations = [], []
    def descriptor(cpu):
        cpu.r[0] = FIRST_OBJECT + len(objects) * 0x100
        objects.append(cpu.r[0])
    def allocate(cpu):
        allocations.append(dict(bank=cpu.r[0], size=cpu.r[3]))
        cpu.r[0] = 0x15000000 + len(allocations) * 0x200000
    m.stubs[0x2BD994] = descriptor
    m.stubs[0x2C5544] = allocate
    m.stubs[0x2BC35C] = lambda cpu: None
    m.run(0x280D98, [int(alternate_bank)])
    metadata = [dict(object=address, pitch=m.read(address + 20),
                     height=m.read(address + 24), allocation=m.read(address + 40))
                for address in objects]
    assert [row['allocation'] for row in metadata] == [row['size'] for row in allocations]
    return m, metadata


def transfers(code, alternate_bank, aa):
    m, metadata = construct(code, alternate_bank)
    p = profile(code, 0x501)
    _, initialized = allocate_surface(code, p)
    for i in range(60):
        m.write(STATE + 0x88 + i, initialized.read(OUT + i, 1), 1)
    m.write(STATE + 0x200, int(aa), 1)
    m.stubs[0x2BC424] = lambda cpu: None
    captured = []
    m.stubs[0x1371EC] = lambda cpu: captured.append(cpu.r[:4] + [cpu.read(cpu.r[13] + i * 4) for i in range(3)])
    m.r[5], m.r[9] = MANAGER, MANAGER + 0xFDC
    m.run(0x108360, stop=0x108380)
    assert len(captured) == 1
    _, line, gap, _, dst_line, dst_gap, total = captured[0]
    assert total % line == 0
    end = (total // line - 1) * (dst_line + dst_gap) + dst_line
    result = dict(metadata=metadata, raw_capture_end=end,
                  raw_capture_fits=end <= metadata[0]['allocation'], downsample=[])
    # Execute the wrapper and the actual native packet builder. Decode the
    # emitted dimensions and scale bits, rather than assume halving at a stub.
    queue, packets = 0x870000, 0x880000
    m.write(GPU + 0x9C, queue)
    m.write(queue + 24, packets)
    m.write(queue + 32, 0)
    if not alternate_bank:
        for source, destination in zip(metadata, metadata[1:]):
            src, dst = source['object'], destination['object']
            m.run(0x2BFCDC, [src, dst])
            index = m.read(queue + 32) - 1
            packet = bytes(m.read(packets + index * 28 + i, 1) for i in range(28))
            in_pitch, in_height, pitch, height = struct.unpack_from('<4H', packet, 12)
            flags = struct.unpack_from('<I', packet, 20)[0]
            assert (in_pitch, in_height) == (pitch, height)
            assert (flags >> 7 & 3) == 2, hex(flags)  # native XY halving
            assert pitch % 2 == height % 2 == 0
            required = (pitch // 2) * (height // 2) * 2
            result['downsample'].append(dict(required=required,
                                             allocation=destination['allocation'],
                                             packet_dimensions=[in_pitch, in_height, pitch, height],
                                             packet_flags=hex(flags),
                                             fits=required <= destination['allocation']))
            # Native callbacks update the destination metadata after transfer.
            m.write(dst + 20, pitch // 2)
            m.write(dst + 24, height // 2)
    return result


def verify(stock, fixed):
    # Reproduce the old bug while retaining all other wide rendering changes.
    broken = bytearray(fixed)
    for address in (0x280DD0, 0x280DD4, 0x280EA0, 0x280EB8, 0x280F04, 0x280F1C):
        offset = address - 0x100000
        broken[offset:offset + 4] = stock[offset:offset + 4]
    evidence = []
    for alternate_bank in (False, True):
        for aa in (False, True):
            rows = {name: transfers(code, alternate_bank, aa)
                    for name, code in [('stock', stock), ('old_scratch', bytes(broken)), ('fixed', fixed)]}
            assert rows['stock']['raw_capture_fits']
            assert all(x['fits'] for x in rows['stock']['downsample'])
            assert not rows['old_scratch']['raw_capture_fits']
            assert all(not x['fits'] for x in rows['old_scratch']['downsample'])
            assert rows['fixed']['raw_capture_fits']
            assert all(x['fits'] for x in rows['fixed']['downsample'])
            assert rows['fixed']['metadata'][0]['allocation'] == 1048576
            if not alternate_bank:
                assert [x['allocation'] for x in rows['fixed']['metadata']] == [1048576, 262144, 65536]
                assert [(x['pitch'], x['height']) for x in rows['fixed']['metadata']] == [(512, 1024), (256, 512), (128, 256)]
            evidence.append(dict(alternate_bank=alternate_bank, aa=aa, results=rows))
    return dict(passed=True,
                scope='Native HDR constructor, capture setup, downsample wrapper and packet emission; raw GPU copy call collected',
                regression='Wide capture and both HDR downsample destinations exceed old allocation sizes',
                evidence=evidence)


if __name__ == '__main__':
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--verify', action='store_true')
    parser.add_argument('--dump', type=Path, default=(Path(__file__).resolve().parents[1]/'local/game'))
    parser.add_argument('--build', type=Path, default=root / 'build/native-render-path')
    args = parser.parse_args()
    stock = (args.dump / 'exefs/code.bin').read_bytes()
    patched = (args.build / 'code.patched.bin').read_bytes()
    if args.verify:
        report = verify(stock, patched)
        (args.build / 'hdr-scratch-checks.json').write_text(json.dumps(report, indent=2) + '\n')
        print('PASS: reproduced old HDR buffer overruns; full/half/quarter allocations now fit in both banks and AA states')
    else:
        for name, code in [('stock', stock), ('wide', patched)]:
            for bank in (False, True):
                for aa in (False, True):
                    print(name, bank, aa, json.dumps(transfers(code, bank, aa)))
