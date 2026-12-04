#!/usr/bin/env python3
"""Build the EU wide-2D experimental IPS; never modify the source dump."""
import argparse
import os
import hashlib
import json
import itertools
from pathlib import Path
import struct
import subprocess
import sys
import zipfile

from analyze_dump import EXPECTED_ID, EXPECTED_SHA256, BASE, u32

ROOT = Path(__file__).resolve().parents[1]
CAVE = 0x3FE6A0
CAVE_END = 0x3FF000
ARM = Path(os.environ.get('DEVKITARM','/opt/devkitpro/devkitARM'))/'bin'


def branch(site, target, link=False):
    delta = target - site - 8
    if delta % 4 or not -(1 << 25) <= delta < (1 << 25):
        raise ValueError('ARM branch is out of range or unaligned')
    return (0xEB000000 if link else 0xEA000000) | ((delta // 4) & 0xFFFFFF)


def make_ips(changes):
    result = bytearray(b'PATCH')
    for offset, payload in sorted(changes):
        if offset >= 1 << 24 or not 0 < len(payload) <= 65535:
            raise ValueError('IPS record out of range')
        result += offset.to_bytes(3, 'big') + len(payload).to_bytes(2, 'big') + payload
    return bytes(result + b'EOF')


def apply_ips(code, patch):
    if not patch.startswith(b'PATCH'):
        raise ValueError('Invalid IPS header')
    result = bytearray(code)
    at = 5
    while patch[at:at + 3] != b'EOF':
        offset = int.from_bytes(patch[at:at + 3], 'big')
        size = int.from_bytes(patch[at + 3:at + 5], 'big')
        at += 5
        if not size or at + size > len(patch) or offset + size > 1 << 24:
            raise ValueError('Invalid or unsupported IPS record')
        if offset + size > len(result):
            result.extend(bytes(offset + size - len(result)))
        result[offset:offset + size] = patch[at:at + size]
        at += size
    if at + 3 != len(patch):
        raise ValueError('Unexpected IPS trailer')
    return bytes(result)


def build(dump, output, low_memory=False):
    code = (dump / 'exefs/code.bin').read_bytes()
    header = (dump / 'exheader.bin').read_bytes()
    if len(header) < 0x208 or struct.unpack_from('<Q', header, 0x200)[0] != EXPECTED_ID:
        raise ValueError('Wrong title ID')
    if hashlib.sha256(code).hexdigest() != EXPECTED_SHA256:
        raise ValueError('Executable does not match the analyzed EU build')
    if any(code[CAVE - BASE:CAVE_END - BASE]):
        raise ValueError('Hook space is not empty')
    output.mkdir(parents=True, exist_ok=True)
    assembler_options = ['--defsym', 'SMT_LOW_MEMORY=1'] if low_memory else []
    subprocess.run([str(ARM / 'arm-none-eabi-as'), *assembler_options, '-o', str(output / 'wide.o'),
                    str(ROOT / 'native/wide.S')], check=True)
    subprocess.run([str(ARM / 'arm-none-eabi-ld'), '-T', str(ROOT / 'native/module.ld'),
                    '-o', str(output / 'wide.elf'), str(output / 'wide.o')], check=True)
    subprocess.run([str(ARM / 'arm-none-eabi-objcopy'), '-O', 'binary',
                    str(output / 'wide.elf'), str(output / 'wide.bin')], check=True)
    symbols = subprocess.check_output([str(ARM / 'arm-none-eabi-nm'), '-n',
                                        str(output / 'wide.elf')], text=True)
    syms = {parts[2]: int(parts[0], 16) for line in symbols.splitlines()
            if len(parts := line.split()) == 3}
    records, manifest = [], []

    def word(address, expected, replacement, purpose):
        actual = u32(code, address - BASE)
        if actual != expected:
            raise ValueError(f'{purpose}: expected {expected:08x}, got {actual:08x}')
        records.append((address - BASE, struct.pack('<I', replacement)))
        manifest.append(dict(address=f'0x{address:08x}', file_offset=f'0x{address-BASE:x}',
                             before=f'{expected:08x}', after=f'{replacement:08x}', purpose=purpose))

    word(0x105500, 0xE3A09E19, 0xE3A09E32, 'Allocate 800-wide top output groups')
    word(0x2BC7E0, 0xE3A04E19, 0xE3A04E32, '800-wide top color profile')
    word(0x2BC830, 0xE3A09E19, 0xE3A09E32, '800-wide top depth profile')
    word(0x2C17E4, 0x0591001C, 0x03A00E19, 'Preserve logical top width 400')
    word(0x2C5464, 0xE59001C8, 0xE59001C8, 'Restore native rendering-state query for game callbacks and cameras')
    word(0x105DDC, 0xE59F100C, 0xE59F100C, 'Restore native pending render-state requests')
    word(0x2BA4EC, 0xEB002BDB, 0xE3A00000, 'Keep camera eye displacement zero while native rendering callbacks remain active')
    word(0x10EC74, 0xE1A09001, 0xE3A09000, 'Reuse left output for mono presentation')
    word(0x280DD0, 0xE3A01E19, 0xE3A01B01, 'HDR scratch full height 400 -> 1024')
    word(0x280DD4, 0xE3A02919, 0xE3A02601, 'HDR scratch full allocation 409600 -> 1048576 bytes')
    word(0x280EA0, 0xE3A02802, 0xE3A02701, 'HDR scratch half allocation 131072 -> 262144 bytes')
    word(0x280F04, 0xE3A02902, 0xE3A02801, 'HDR scratch quarter allocation 32768 -> 65536 bytes')
    # A previously installed diagnostic must not survive a code.bin fallback.
    word(0x1235B0, 0xE0080198, 0xE0080198, 'Restore native LCD stride arithmetic after diagnostic tests')
    word(0x123638, 0xE1CD80F0, 0xE1CD80F0, 'Restore native LCD argument store after format diagnostic')
    word(0x2BFE40, 0xE1A00008,
         branch(0x2BFE40, syms['smt_capture_height_flag']) if low_memory else 0xE1A00008,
         'Report 240-row top captures to effect samplers after native copy' if low_memory else 'Keep native capture return flag')
    for site, expected, name, purpose in [
        (0x1054A4, 0xE3A01002, 'smt_init_wide', 'Select wide mode after display initialization'),
        (0x1130BC, 0xE59F103C, 'smt_set_wide', 'Retain wide mode across native mode requests'),
        (0x2BC7A4, 0xE3510001, 'smt_profile_single_view', 'Size each scene as a single wide view independently of logical rendering state'),
        (0x2C3400, 0xE5840018, 'smt_capture_allocate', 'Allocate top capture textures as 512x1024'),
        (0x2BFD08, 0xE92D47F0, 'smt_capture_shape', 'Restore capture texture height after native resets'),
        (0x280EB8, 0xE1A04000, 'smt_hdr_half_height', 'HDR half scratch height 256 -> 512'),
        (0x280F1C, 0xE1A04000, 'smt_hdr_quarter_height', 'HDR quarter scratch height 128 -> 256'),
        (0x13253C, 0xE8940090, 'smt_light_list_reset', 'Rebuild active lights from the source wrapper list each frame'),
        (0x36843C, 0xE59020A4, 'smt_light_append_bound', 'Exclude unbound light resources before counting GPU lights'),
    ]:
        word(site, expected, branch(site, syms[name]), purpose)
    for site in (0x117CE0, 0x117D40):
        word(site, 0xE5821018, branch(site, syms['smt_seed_shape'], True),
             'Restore 1024-high FrameTex seed source metadata')
    for site, expected, name in [
        (0x113284, 0xEEC89A81, 'smt_uv_afterimage'),
        (0x11348C, 0xEEC09AA1, 'smt_uv_transition'),
        (0x113A18, 0xEEC09A80, 'smt_uv_overlay'),
        (0x117A40, 0xEE898A00, 'smt_uv_hdr_legacy'),
        (0x117E08, 0xEE808A80, 'smt_uv_blur_legacy'),
        (0x119314, 0xEEC99A00, 'smt_uv_hdr'),
        (0x1193F8, 0xEE809A20, 'smt_uv_hdr_overlay'),
        (0x119540, 0xEE818A21, 'smt_uv_hdr_blur'),
    ]:
        word(site, expected, branch(site, syms[name]),
             'Double horizontal capture sampling while retaining logical quad coordinates')
    payload = (output / 'wide.bin').read_bytes()
    # Clear the rest of the final instruction block so a shorter replacement
    # cannot retain a literal or instruction from an earlier cave payload.
    payload += bytes((-len(payload)) % 32)
    if CAVE + len(payload) > CAVE_END:
        raise ValueError('Payload exceeds mapped text page')
    records.append((CAVE - BASE, payload))
    records.sort()
    for (offset, data), (next_offset, _) in zip(records, records[1:]):
        if offset + len(data) > next_offset:
            raise ValueError('Overlapping patch records')
    patched = bytearray(code)
    for offset, data in records:
        patched[offset:offset + len(data)] = data
    ips = make_ips(records)
    if apply_ips(code, ips) != patched:
        raise ValueError('IPS round-trip verification failed')
    # The earlier complete code.bin and diagnostics can be layered. Require
    # this IPS to produce exactly the same corrected executable from all
    # combinations of the previously supplied files that are available here.
    previous = []
    for directory in ('experimental', 'load-check', 'inline-stride-check', 'hdr-fix', 'lighting-fix', 'native-render-path', 'low-memory'):
        path = ROOT / 'build' / directory / 'code.ips'
        if path.exists() and path.resolve() != (output / 'code.ips').resolve():
            previous.append(path.read_bytes())
    combination_checks = 1
    for length in range(1, 4):
        for sequence in itertools.product(previous, repeat=length):
            prior = code
            for patch in sequence:
                prior = apply_ips(prior, patch)
            if apply_ips(prior, ips) != patched:
                raise ValueError('Previous test changes survive the corrected IPS')
            combination_checks += 1
    (output / 'code.patched.bin').write_bytes(patched)
    (output / 'code.ips').write_bytes(ips)
    report = dict(status='experimental; no visual or hardware validation',
                  original_sha256=EXPECTED_SHA256,
                  patched_sha256=hashlib.sha256(patched).hexdigest(),
                  payload_address=f'0x{CAVE:x}', payload_bytes=len(payload),
                  patched_sites=manifest, symbols={k: hex(v) for k, v in syms.items()},
                  ips_bytes=len(ips), previous_test_combinations_checked=combination_checks,
                  low_memory_scene=low_memory,
                  correction=('Correct effect sampling-height flags for 240-row captures; retain low-memory 800x240 scene, native render path and buffer/light corrections'
                              if low_memory else 'Restore native game rendering state while retaining single-view wide surfaces, zero eye displacement, and earlier buffer/light checks'))
    (output / 'patch-manifest.json').write_text(json.dumps(report, indent=2) + '\n')
    # An archive is a hardware handoff: require the native routine checks first.
    test_options = ['--low-memory'] if low_memory else []
    subprocess.run([sys.executable, str(ROOT / 'tests/check_native.py'), str(dump),
                    '--build', str(output), *test_options], check=True)
    subprocess.run([sys.executable, str(ROOT / 'tests/check_hdr_scratch.py'),
                    '--verify', '--build', str(output), '--dump', str(dump)], check=True)
    subprocess.run([sys.executable, str(ROOT / 'tests/check_lighting.py'),
                    '--build', str(output), '--dump', str(dump)], check=True)
    subprocess.run([sys.executable, str(ROOT / 'tests/check_render_path.py'),
                    '--build', str(output), '--dump', str(dump), *test_options], check=True)
    if low_memory:
        subprocess.run([sys.executable, str(ROOT / 'tests/check_effect_height.py'),
                        '--build', str(output), '--dump', str(dump)], check=True)
    # Package only the generated patch and instructions, never game binaries.
    archive_name = 'smt4-eu-wide2d-effect-height-fix.zip' if low_memory else 'smt4-eu-wide2d-native-render-path.zip'
    archive_path = output / archive_name
    with zipfile.ZipFile(archive_path, 'w',
                         compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr('luma/titles/0004000000141C00/code.ips', ips)
        instructions = 'EFFECT_HEIGHT_TEST.txt' if low_memory else 'RENDER_PATH_TEST.txt'
        archive.writestr('README.txt', (ROOT / 'docs' / instructions).read_text())
        archive.writestr('patch-manifest.json', (output / 'patch-manifest.json').read_text())
        archive.writestr('native-checks.json', (output / 'native-checks.json').read_text())
        archive.writestr('hdr-scratch-checks.json', (output / 'hdr-scratch-checks.json').read_text())
        archive.writestr('lighting-checks.json', (output / 'lighting-checks.json').read_text())
        archive.writestr('render-path-checks.json', (output / 'render-path-checks.json').read_text())
        if low_memory:
            archive.writestr('effect-height-checks.json', (output / 'effect-height-checks.json').read_text())
    print(f'Built {len(manifest)} patched sites, {len(payload)} hook bytes, {len(ips)} IPS bytes')
    print(f'Experimental archive: {archive_path}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('dump', type=Path)
    parser.add_argument('--output', type=Path)
    parser.add_argument('--low-memory', action='store_true', help='Use an 800x240 scene without vertical supersampling')
    args = parser.parse_args()
    try:
        output = args.output or ROOT / 'build' / ('effect-height-fix' if args.low_memory else 'native-render-path')
        build(args.dump.resolve(), output.resolve(), low_memory=args.low_memory)
    except (ValueError, OSError, subprocess.CalledProcessError) as error:
        parser.exit(1, f'error: {error}\n')


if __name__ == '__main__':
    main()
