#!/usr/bin/env python3
"""Map the supplied EU settings assets and checked native entry points.

Read-only investigation: does not build or install a game patch.
"""
import argparse
import hashlib
import json
from pathlib import Path
import struct

from analyze_dump import EXPECTED_SHA256, branch_refs

BASE = 0x100000
ENTRY_POINTS = {
    'button_frame_update': (0x1078D8, 0xE92D41F0),
    'difficulty_initialize': (0x18B660, 0xE92D47F0),
    'difficulty_update': (0x18B878, 0xE92D4FF0),
    'difficulty_draw_contents': (0x18B39C, 0xE92D4FF0),
    'difficulty_destroy': (0x1A0D7C, 0xE92D4070),
    'difficulty_finished': (0x19296C, 0xE59F0018),
    'difficulty_touch_rebuild': (0x1D14F4, 0xE59F021C),
    'audio_initialize': (0x2F4CF0, 0xE92D4070),
    'audio_update': (0x1EA944, 0xE92D5FF0),
    'audio_draw': (0x2CB024, 0xE92D4FF0),
    'audio_destroy': (0x2CAF44, 0xE92D4070),
    'menu_input_query': (0x2C1884, 0xE92D4070),
    'draw_text': (0x2BE7D0, 0xE92D4070),
    'table_entries': (0x2C0EA0, 0xE3500000),
    'table_data': (0x2C0EF0, 0xE3500000),
}

# Index -> (name, physical HID mask), checked against the executable's mapping.
INPUTS = [(0, 'A', 1), (1, 'B', 2), (2, 'START', 8),
          (3, 'Right', 0x10), (4, 'Left', 0x20), (5, 'Up', 0x40),
          (6, 'Down', 0x80), (7, 'R', 0x100), (8, 'L', 0x200),
          (9, 'X', 0x400), (10, 'Y', 0x800)]


def tables(data):
    """TBCR stores payload lengths, not absolute offsets to its TBL1 chunks."""
    if data[:4] != b'TBCR':
        raise ValueError('Missing TBCR signature')
    header, count = struct.unpack_from('<II', data, 4)
    position = header
    result = []
    for index in range(count):
        if data[position:position + 4] != b'TBL1':
            raise ValueError(f'Missing TBL1 at {position:#x}')
        size, stride, chunk_header = struct.unpack_from('<III', data, position + 4)
        if chunk_header != 16 or position + 16 + size > len(data):
            raise ValueError('Invalid table bounds')
        # TitleTable encodes stride zero; callers supply the known row width.
        payload = data[position + 16:position + 16 + size]
        result.append((position, stride, payload))
        position = (position + 16 + size + 15) & ~15
    return result


def flow(data):
    if data[8:12] != b'FLW0':
        raise ValueError('Missing FLW0 signature')
    count = struct.unpack_from('<I', data, 16)[0]
    sections = {}
    for index in range(count):
        kind, stride, entries, offset = struct.unpack_from('<IIII', data, 32 + index * 16)
        if offset + stride * entries > len(data):
            raise ValueError('Invalid flow section bounds')
        sections[kind] = (stride, entries, offset)
    stride, count, offset = sections[0]
    if stride != 32:
        raise ValueError('Unexpected flow label width')
    labels = []
    for index in range(count):
        record = offset + index * stride
        labels.append(dict(name=data[record:record + 24].split(b'\0', 1)[0].decode('ascii'),
                           instruction_index=struct.unpack_from('<I', data, record + 24)[0]))
    stride, count, offset = sections[2]
    if stride != 4:
        raise ValueError('Unexpected flow instruction width')
    instructions = [dict(index=i, opcode=op, operand=arg)
                    for i in range(count)
                    for op, arg in [struct.unpack_from('<HH', data, offset + i * 4)]]
    return dict(labels=labels, instructions=instructions,
                note='Opcode numbers retained as encoded; native command meanings are not assumed')


def rows(payload, stride, fields):
    if len(payload) % stride:
        raise ValueError('Table payload does not contain complete rows')
    return [{name: payload[start + offset:start + offset + length].split(b'\0', 1)[0].decode('ascii')
             for name, offset, length in fields}
            for start in range(0, len(payload), stride)]


def analyze(dump):
    code = (dump / 'exefs/code.bin').read_bytes()
    if hashlib.sha256(code).hexdigest() != EXPECTED_SHA256:
        raise ValueError('Executable differs from the mapped EU release')
    for name, (address, word) in ENTRY_POINTS.items():
        if struct.unpack_from('<I', code, address - BASE)[0] != word:
            raise ValueError(f'Native anchor mismatch: {name}')
    for index, name, mask in INPUTS:
        if struct.unpack_from('<II', code, 0x4099C0 - BASE + index * 8) != (0, mask):
            raise ValueError(f'Native input map mismatch: {name}')
    references = branch_refs(code, 0x2FE69C, [item[0] for item in ENTRY_POINTS.values()])
    config = tables((dump / 'romfs/camp/ConfigTable.tbb').read_bytes())
    title = tables((dump / 'romfs/title/TitleTable.tbb').read_bytes())
    return dict(
        code_sha256=EXPECTED_SHA256,
        scope='Static assets and checked native instructions; no hardware execution',
        entry_points={name: dict(address=f'0x{address:08x}', expected_word=f'0x{word:08x}',
                                 candidate_branch_refs=references[address])
                      for name, (address, word) in ENTRY_POINTS.items()},
        difficulty=dict(global_pointer='0x0043dc58', object_bytes=188,
                        table_id=54, state_offset=100, values_offset=128,
                        flags_offset=168,
                        labels=rows(config[0][2], 128, [('heading', 0, 30)]),
                        descriptions=rows(config[1][2], 80, [('text', 0, 80)])),
        audio=dict(global_pointer='0x0044e2d0', object_bytes=344,
                   table_id=58, state_offset=8, values_offset=40,
                   labels=rows(title[1][2], 150, [('label', 0, 22), ('help', 22, 128)])),
        config_flow=flow((dump / 'romfs/camp/config.bf').read_bytes()),
        input_bindings=[dict(index=i, name=name, physical_mask=f'0x{mask:x}')
                        for i, name, mask in INPUTS],
        limitation='Live mode switching, GPU synchronization, additional menu assets and persistent display settings are not implemented by this analyzer')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dump', type=Path, default=(Path(__file__).resolve().parents[1]/'local/game'))
    parser.add_argument('--output', type=Path, default=Path('local/analysis/config-menu.json'))
    args = parser.parse_args()
    report = analyze(args.dump)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + '\n')
    print(f'Checked {len(ENTRY_POINTS)} native anchors; difficulty and audio assets mapped: {args.output}')
