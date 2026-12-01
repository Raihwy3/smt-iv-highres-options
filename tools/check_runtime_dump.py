#!/usr/bin/env python3
"""Compare a Rosalina CODE memory dump with the supplied EU executable.

This checks loaded bytes, not whether an instruction executed or a GPU rendered
at a particular resolution. Input must start at process VA 0x00100000.
"""
import argparse
import hashlib
import json
from pathlib import Path
import struct

from analyze_dump import BASE, EXPECTED_SHA256
from build_patch import ROOT, apply_ips

TEXT_SIZE = 0x2FE69C
SITE = 0x1235B0


def inspect(stock, memory):
    if hashlib.sha256(stock).hexdigest() != EXPECTED_SHA256:
        raise ValueError('Reference executable does not match the analyzed EU build')
    if len(memory) < TEXT_SIZE:
        raise ValueError('Dump is too short for the EU text segment; select CODE, not HEAP')
    # List differences only in initialized .text; runtime data and BSS are mutable.
    difference_count = 0
    first_differences = []
    for offset, (before, after) in enumerate(zip(stock[:TEXT_SIZE], memory[:TEXT_SIZE])):
        if before != after:
            difference_count += 1
            if len(first_differences) < 24:
                first_differences.append(dict(address=hex(BASE + offset),
                                              stock=f'{before:02x}', runtime=f'{after:02x}'))
    word = struct.unpack_from('<I', memory, SITE - BASE)[0]
    stride_state = {0xE0080198: 'stock multiply',
                    0xE1A08008: 'inline stride control present'}.get(word, 'other instruction')
    # Exact equality after normalizing just this instruction is stronger evidence
    # than recognizing an entrypoint or a few constants. Luma can modify other
    # text for its own features, so a mismatch is reported without assigning blame.
    normalized = bytearray(memory[:TEXT_SIZE])
    normalized[SITE - BASE:SITE - BASE + 4] = stock[SITE - BASE:SITE - BASE + 4]
    return dict(
        scope='Loaded CODE bytes only; does not establish execution or GPU behavior',
        required_dump_start=hex(BASE), dump_bytes=len(memory),
        stock_text_sha256=hashlib.sha256(stock[:TEXT_SIZE]).hexdigest(),
        runtime_text_sha256=hashlib.sha256(memory[:TEXT_SIZE]).hexdigest(),
        text_identical_to_stock=difference_count == 0,
        text_identical_except_stride=normalized == stock[:TEXT_SIZE],
        differing_text_bytes=difference_count,
        first_differences=first_differences,
        stride_address=hex(SITE), stride_word=f'{word:08x}', stride_state=stride_state)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('memory_dump', type=Path)
    parser.add_argument('--reference', type=Path, default=(Path(__file__).resolve().parents[1]/'local/game/exefs/code.bin'))
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    try:
        stock = args.reference.read_bytes()
        memory = args.memory_dump.read_bytes()
        report = inspect(stock, memory)
        # Compare the whole text against existing generated patch artifacts too.
        known = {}
        for name, directory in [('wide prototype', 'experimental'),
                                ('wide effect capture height fix', 'effect-height-fix'),
                                ('wide lower scene memory', 'low-memory'),
                                ('wide native rendering path', 'native-render-path'),
                                ('wide lighting list fix', 'lighting-fix'),
                                ('wide HDR allocation fix', 'hdr-fix'),
                                ('old format diagnostic', 'load-check'),
                                ('inline stride control', 'inline-stride-check')]:
            ips_path = ROOT / 'build' / directory / 'code.ips'
            if ips_path.exists():
                expected = apply_ips(stock, ips_path.read_bytes())
                known[name] = expected[:TEXT_SIZE] == memory[:TEXT_SIZE]
        report['exact_text_matches'] = known
        result = json.dumps(report, indent=2) + '\n'
        if args.output:
            args.output.write_text(result)
        print(result, end='')
    except (OSError, ValueError) as error:
        parser.exit(1, f'error: {error}\n')


if __name__ == '__main__':
    main()
