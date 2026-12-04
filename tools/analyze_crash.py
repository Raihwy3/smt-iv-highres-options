#!/usr/bin/env python3
"""Decode ARM11 Luma dumps and compare captured instructions to the EU code.

Format reference: LumaTeam/luma3ds_exception_dump_parser, __main__.py.
Stack words resembling return addresses are candidates, not a backtrace.
"""
import argparse
import hashlib
import json
from pathlib import Path
import struct
from analyze_dump import BASE, EXPECTED_SHA256


def analyze(data, code):
    if len(data) < 40 or struct.unpack_from('<2I', data) != (0xDEADC0DE, 0xDEADCAFE):
        raise ValueError('Not a Luma exception dump')
    version, processor, exception, total, regs_size, code_size, stack_size, extra_size = struct.unpack_from('<8I', data, 8)
    if total != len(data) or 40 + regs_size + code_size + stack_size + extra_size != total:
        raise ValueError('Section sizes do not match the dump')
    if processor & 0xFFFF != 11 or regs_size != 92:
        raise ValueError('This analyzer requires an ARM11 dump with 23 registers')
    if hashlib.sha256(code).hexdigest() != EXPECTED_SHA256:
        raise ValueError('Unexpected reference executable')
    names = [*(f'r{i}' for i in range(13)), 'sp', 'lr', 'pc', 'cpsr',
             'dfsr', 'ifsr', 'far', 'fpexc', 'fpinst', 'fpinst2']
    regs = dict(zip(names, struct.unpack_from('<23I', data, 40)))
    at = 40 + regs_size
    captured = data[at:at + code_size]
    at += code_size
    stack = data[at:at + stack_size]
    extra = data[at + stack_size:]
    thumb = bool(regs['cpsr'] & 0x20)
    start = regs['pc'] + (2 if thumb else 4) - code_size
    candidates = []
    for offset in range(0, len(stack) - 3, 4):
        value = struct.unpack_from('<I', stack, offset)[0]
        if BASE + 4 <= value < BASE + 0x2FE69C and value % 4 == 0:
            insn = struct.unpack_from('<I', code, value - BASE - 4)[0]
            item = dict(stack_address=hex(regs['sp'] + offset), value=hex(value),
                        preceding_instruction=f'{insn:08x}')
            if insn & 0x0F000000 == 0x0B000000:
                imm = insn & 0xFFFFFF
                imm -= (1 << 24) if imm & 0x800000 else 0
                item['preceding_bl_target'] = hex(value + 4 + imm * 4)
            candidates.append(item)
    result = dict(format_version=hex(version), processor='ARM11', core=processor >> 16,
                  exception={0:'FIQ', 1:'undefined instruction', 2:'prefetch abort', 3:'data abort'}.get(exception, str(exception)),
                  registers={k: f'0x{v:08x}' for k, v in regs.items()}, thumb=thumb,
                  access='write' if regs['dfsr'] & 0x800 else 'read',
                  captured_code_start=hex(start), captured_code_bytes=code_size,
                  captured_code_matches_stock=captured == code[start - BASE:start - BASE + code_size],
                  stack_return_address_candidates=candidates,
                  limitation='The short code window does not identify which patch was installed')
    if len(extra) >= 16:
        result['process'] = extra[:8].rstrip(b'\0').decode('ascii', errors='replace')
        result['program_id'] = f'{struct.unpack_from("<Q", extra, 8)[0]:016X}'
    if not thumb and len(captured) >= 4:
        result['fault_instruction'] = f'{struct.unpack_from("<I", captured, len(captured) - 4)[0]:08x}'
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('dump', type=Path)
    parser.add_argument('--reference', type=Path, default=(Path(__file__).resolve().parents[1]/'local/game/exefs/code.bin'))
    parser.add_argument('--output', type=Path)
    parser.add_argument('--compare', type=Path, help='Compare with an earlier Luma crash dump')
    args = parser.parse_args()
    try:
        data = args.dump.read_bytes()
        code = args.reference.read_bytes()
        report = analyze(data, code)
        report['dump_sha256'] = hashlib.sha256(data).hexdigest()
        if args.compare:
            previous_data = args.compare.read_bytes()
            previous = analyze(previous_data, code)
            report['comparison'] = dict(
                previous_file=str(args.compare),
                identical_dump=data == previous_data,
                same_length=len(data) == len(previous_data),
                differing_bytes=sum(a != b for a, b in zip(data, previous_data)) + abs(len(data) - len(previous_data)),
                same_process=(report.get('program_id'), report.get('process')) ==
                             (previous.get('program_id'), previous.get('process')),
                same_registers=report['registers'] == previous['registers'],
                same_fault_instruction=report.get('fault_instruction') == previous.get('fault_instruction'),
                same_stack_return_candidates=report['stack_return_address_candidates'] == previous['stack_return_address_candidates'])
        result = json.dumps(report, indent=2) + '\n'
        if args.output:
            args.output.write_text(result)
        print(result, end='')
    except (OSError, ValueError) as error:
        parser.exit(1, f'error: {error}\n')


if __name__ == '__main__':
    main()
