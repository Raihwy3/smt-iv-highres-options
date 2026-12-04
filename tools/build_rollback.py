#!/usr/bin/env python3
"""Build an IPS restoring every byte changed by this project's three tests."""
import argparse
import hashlib
import itertools
import json
from pathlib import Path
import zipfile

from analyze_dump import EXPECTED_SHA256
from build_patch import ROOT, apply_ips, make_ips


def build(dump, output):
    stock = (dump / 'exefs/code.bin').read_bytes()
    if hashlib.sha256(stock).hexdigest() != EXPECTED_SHA256:
        raise ValueError('Unexpected source executable')
    patches = {name: (ROOT / 'build' / directory / 'code.ips').read_bytes()
               for name, directory in [('wide', 'experimental'),
                                       ('format', 'load-check'),
                                       ('stride', 'inline-stride-check')]}
    changed_words = set()
    for patch in patches.values():
        modified = apply_ips(stock, patch)
        changed_words.update(i & ~3 for i, (a, b) in enumerate(zip(stock, modified)) if a != b)
    records = []
    for offset in sorted(changed_words):
        if records and records[-1][0] + len(records[-1][1]) == offset:
            at, payload = records[-1]
            records[-1] = (at, payload + stock[offset:offset + 4])
        else:
            records.append((offset, stock[offset:offset + 4]))
    rollback = make_ips(records)
    assert apply_ips(stock, rollback) == stock
    scenarios = ['stock']
    # Includes a wide code.bin plus a diagnostic IPS, because that code.bin is
    # byte-identical to applying the wide IPS to the stock executable.
    for length in range(1, 4):
        for sequence in itertools.product(patches, repeat=length):
            modified = stock
            for name in sequence:
                modified = apply_ips(modified, patches[name])
            assert apply_ips(modified, rollback) == stock, sequence
            scenarios.append('+'.join(sequence))
    direct = ROOT / 'build/experimental/code.patched.bin'
    assert direct.read_bytes() == apply_ips(stock, patches['wide'])
    report = dict(purpose='Stock baseline rollback; no high-resolution or visible diagnostic changes',
                  reference_sha256=EXPECTED_SHA256,
                  ips_sha256=hashlib.sha256(rollback).hexdigest(), ips_bytes=len(rollback),
                  records=len(records), validated_scenarios=scenarios,
                  restoration='Exact whole-executable equality to stock in every listed scenario',
                  limitation='Requires this same EU executable and successful IPS loading; hardware untested')
    instructions = '''SMT IV EU - stock baseline rollback IPS

This removes the changes made by all three SMT IV tests supplied in this
project. It does not enable high resolution and should not distort the image.

Replace the currently installed code.ips with this file at:
  /luma/titles/0004000000141C00/code.ips
Fully close and relaunch SMT IV. This rollback also restores stock bytes if
the project's patched code.bin replacement is still present, provided Luma
applies this IPS. No new code.bin is included or required.

Byte-level verification restores the complete original EU executable for
stock input, each individual test and all ordered combinations of up to three
tests. This does not prove that Luma will load it or that it fixes the crash.

For a permanent return to the original executable, remove our code.ips and
any code.bin supplied by this project from this SMT IV title folder.
Do not alter other titles. This patch changes no save data or game assets.
'''
    output.mkdir(parents=True, exist_ok=True)
    (output / 'code.ips').write_bytes(rollback)
    (output / 'rollback-checks.json').write_text(json.dumps(report, indent=2) + '\n')
    (output / 'README.txt').write_text(instructions)
    archive = output / 'smt4-eu-stock-rollback-ips.zip'
    with zipfile.ZipFile(archive, 'w', compression=zipfile.ZIP_DEFLATED) as z:
        z.writestr('luma/titles/0004000000141C00/code.ips', rollback)
        z.writestr('README.txt', instructions)
        z.writestr('rollback-checks.json', json.dumps(report, indent=2) + '\n')
    with zipfile.ZipFile(archive) as z:
        assert z.testzip() is None
        assert z.read('luma/titles/0004000000141C00/code.ips') == rollback
    print(f'PASS: exact stock restoration for {len(scenarios)} test combinations')
    print(f'Rollback: {archive} ({len(rollback)} IPS bytes)')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('dump', type=Path)
    parser.add_argument('--output', type=Path, default=ROOT / 'build/stock-rollback')
    args = parser.parse_args()
    build(args.dump, args.output)


if __name__ == '__main__':
    main()
