#!/usr/bin/env python3
"""Keep the Settings artwork/page, restoring every renderer edit to stock."""
import hashlib
import json
from pathlib import Path
import struct
import zipfile

from analyze_dump import EXPECTED_SHA256
from build_burroughs import read_ips_records
from build_patch import ROOT, BASE, apply_ips, make_ips


def build():
    stock = (Path(__file__).resolve().parents[1]/'local/game/exefs/code.bin').read_bytes()
    assert hashlib.sha256(stock).hexdigest() == EXPECTED_SHA256
    source = ROOT / 'build/settings-all-modes'
    manifest = json.loads((source / 'manifest.json').read_text())
    candidate = (source / 'luma/titles/0004000000141C00/code.ips').read_bytes()
    candidate_code = apply_ips(stock, candidate)
    target = bytearray(stock)
    # Only the six native menu entry/allocation sites survive. No renderer
    # branch, allocation, capture or display instruction remains installed.
    menu_sites = (0x18b68c, 0x18b6a8, 0x1d0720, 0x32f42c, 0x197798, 0x197120)
    for address in menu_sites:
        at = address - BASE
        target[at:at+4] = candidate_code[at:at+4]
    start, end = 0x3fe800-BASE, 0x3ff000-BASE
    target[start:end] = candidate_code[start:end]
    # Reject mode changes; the native zeroed preferences keep Original selected.
    at = manifest['symbols']['smt_renderer_apply'] - BASE
    struct.pack_into('<2I', target, at, 0xe3a00000, 0xe12fff1e)
    prior = list((ROOT / 'build').rglob('code.ips'))
    patches = [path.read_bytes() for path in prior]
    ranges = [(offset, offset+length) for patch in patches
              for offset,length in read_ips_records(patch)]
    ranges += [(start,end)] + [(a-BASE,a-BASE+4) for a in menu_sites]
    merged = []
    for left,right in sorted(ranges):
        assert 0 <= left < right <= len(stock)
        if merged and left <= merged[-1][1]:
            merged[-1][1] = max(right,merged[-1][1])
        else:
            merged.append([left,right])
    ips = make_ips([(left,bytes(target[left:right])) for left,right in merged])
    assert apply_ips(stock,ips) == target
    for patch in patches:
        assert apply_ips(apply_ips(stock,patch),ips) == target
    allowed = set(range(start,end))
    allowed.update(i for a in menu_sites for i in range(a-BASE,a-BASE+4))
    assert all(a == b or i in allowed for i,(a,b) in enumerate(zip(stock,target)))
    import sys
    sys.path.insert(0,str(ROOT / 'tests'))
    from check_startup import startup
    from arm_subset import Arm
    baseline = startup(stock)
    assert startup(bytes(target)) == baseline  # Includes all modeled allocations.
    m = Arm(bytes(target))
    for mode in range(5):
        before = dict(m.mem)
        assert m.run(manifest['symbols']['smt_renderer_apply'],[mode]) == 0
        assert m.mem == before
    out = ROOT / 'build/settings-renderer-recovery'
    out.mkdir(parents=True,exist_ok=True)
    report = dict(purpose='Stock renderer recovery; Settings retained, Display locked to Original',
                  renderer_instructions_identical_to_stock=True,
                  native_startup_and_allocations_identical_to_stock=True,
                  previous_patches_normalized=len(patches), hardware_verified=False)
    (out / 'recovery-checks.json').write_text(json.dumps(report,indent=2)+'\n')
    (out / 'code.ips').write_bytes(ips)
    readme = ('SMT IV EU renderer recovery\n\n'
              'Replace luma/titles/0004000000141C00/code.ips with this file.\n'
              'Keep the seven-file Settings assets already installed. Fully close\n'
              'and relaunch the game. Settings remains; Display is locked to Original.\n'
              'This is a renderer rollback, not a finished display-options patch.\n'
              'It explicitly restores all prior renderer edits to stock bytes.\n')
    archive = out / 'smt4-eu-settings-renderer-recovery.zip'
    with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED) as z:
        z.writestr('luma/titles/0004000000141C00/code.ips',ips)
        z.writestr('README.txt',readme)
        z.writestr('recovery-checks.json',json.dumps(report,indent=2)+'\n')
    print(archive)
    print(json.dumps(report))


if __name__ == '__main__':
    build()
