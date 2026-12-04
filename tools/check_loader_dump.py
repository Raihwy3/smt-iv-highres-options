#!/usr/bin/env python3
"""Inspect loader memory for patch paths and cached SMT IV ExHeaders.

Recognizes cached headers by name and all three segment descriptors. A
missing header is inconclusive: other launches can replace the loader cache.
"""
import argparse
import json
from pathlib import Path
import struct
from analyze_dump import EXPECTED_ID


def inspect(memory, reference):
    if len(reference) < 0x208:
        raise ValueError('Reference ExHeader is truncated')
    matches, start = [], 0
    while (at := memory.find(reference[:8], start)) >= 0:
        start = at + 1
        if at + 0x208 > len(memory):
            continue
        if not all(memory[at + off:at + off + 12] == reference[off:off + 12]
                   for off in (0x10, 0x20, 0x30)):
            continue
        tid = struct.unpack_from('<Q', memory, at + 0x200)[0]
        matches.append(dict(dump_offset=hex(at), program_id=f'{tid:016X}',
                            expected_id_matches=tid == EXPECTED_ID,
                            patch_folder=f'/luma/titles/{tid:016X}/'))
    paths = {}
    for ext in ('ips', 'bin', 'bps', 'ups'):
        pattern = f'/luma/titles/0000000000000000/code.{ext}'.encode()
        offsets, start = [], 0
        while (at := memory.find(pattern, start)) >= 0:
            offsets.append(hex(at))
            start = at + 1
        paths[ext] = offsets
    return dict(scope='Cached identity and path strings; not file-open results',
                dump_bytes=len(memory), patch_path_string_offsets=paths,
                cached_smt4_headers=matches,
                warning='Absent matches can reflect another Luma build or replaced cache')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('loader_dump', type=Path)
    parser.add_argument('--exheader', type=Path, default=(Path(__file__).resolve().parents[1]/'local/game/exheader.bin'))
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    try:
        report = inspect(args.loader_dump.read_bytes(), args.exheader.read_bytes())
        result = json.dumps(report, indent=2) + '\n'
        if args.output:
            args.output.write_text(result)
        print(result, end='')
    except (OSError, ValueError) as error:
        parser.exit(1, f'error: {error}\n')


if __name__ == '__main__':
    main()
