#!/usr/bin/env python3
"""Run the EU game's difficulty panel with explicit asset/input service stubs.

Executes the original constructor, update state machine, completion query and
destructor. This is a CPU integration fixture, not a rendered menu preview.
"""
import argparse
import json
from pathlib import Path
import sys

from arm_subset import Arm

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from analyze_config import INPUTS, analyze, tables

OBJECT, TABLE, SCRIPT, MESSAGE, LAYOUT = (0x800000, 0x810000, 0x820000, 0x830000, 0x840000)
GLOBAL = 0x43DC58


def fixture(code, dump, unlocked, object_bytes=188):
    m = Arm(code)
    data = (dump / 'romfs/camp/ConfigTable.tbb').read_bytes()
    chunks = tables(data)
    for i, value in enumerate(data):
        m.write(TABLE + i, value, 1)
    events, inputs = [], set()

    def returns(value):
        return lambda cpu: cpu.r.__setitem__(0, value)

    def allocation(cpu):
        assert cpu.r[3] == object_bytes, cpu.r[:4]
        assert not cpu.read(GLOBAL), 'Unexpected duplicate menu allocation'
        events.append(('allocate', cpu.r[3]))
        cpu.r[0] = OBJECT

    def clear(cpu):
        assert cpu.r[:2] == [OBJECT, object_bytes]
        for i in range(object_bytes):
            cpu.write(OBJECT + i, 0, 1)

    def asset(cpu):
        path = bytearray()
        for i in range(80):
            value = cpu.read(cpu.r[0] + i, 1)
            if not value:
                break
            path.append(value)
        events.append(('asset', path.decode()))
        cpu.write(cpu.r[1], SCRIPT if path.endswith(b'.bf') else MESSAGE)
        cpu.r[0] = 1

    def get_table(cpu):
        assert cpu.r[0] == 54
        cpu.r[0] = TABLE + chunks[cpu.r[1]][0]

    def menu_init(cpu):
        # Run caller's complete initialization; stub shared widget internals.
        assert cpu.r[:4] == [OBJECT, 3, 1, 1]
        events.append(('choices', cpu.r[1]))
        cpu.r[0] = 1

    def key(cpu):
        cpu.r[0] = int(tuple(cpu.r[:2]) in inputs)

    def release(cpu):
        events.append(('release', cpu.r[0]))
        cpu.r[0] = 0

    m.stubs.update({
        0x2C4BD8: allocation, 0x2C4B84: clear,
        0x2C4E7C: returns(1), 0x2A6278: returns(1),
        0x29776C: asset, 0x297714: returns(1),
        0x2C0F18: get_table, 0x29FB50: menu_init,
        0x2C0BFC: lambda cpu: cpu.r.__setitem__(0, int(cpu.r[0] in unlocked)),
        0x2976F0: returns(1), 0x2B8924: returns(LAYOUT),
        0x2BF724: returns(LAYOUT),
        0x297360: returns(SCRIPT), 0x297350: returns(0),
        0x29724C: returns(0), 0x29F174: returns(0),
        0x1D14F4: returns(0), 0x29F2C8: returns(0),
        0x29F2B0: returns(0), 0x19DFBC: returns(0),
        0x29D964: returns(0), 0x2C1884: key,
        0x29F2E0: returns(0), 0x2B9224: returns(0),
        0x2BC25C: returns(0), 0x297190: returns(0),
        0x2A49E0: returns(0), 0x2AEB8C: returns(0),
        0x2A75C0: release, 0x2C43B4: release,
        0x2B9068: returns(0),
    })
    return m, events, inputs


def verify(dump):
    analyze(dump)
    code = (dump / 'exefs/code.bin').read_bytes()
    # Execute the native physical-button mapping, rather than guessing R/L's
    # query indices from another game. Held frame counts distinguish a press.
    for index, name, mask in INPUTS:
        m = Arm(code)
        m.stubs[0x11C5EC] = lambda cpu: cpu.r.__setitem__(0, 1)
        m.write(0x4E3C28, mask)
        m.run(0x1078D8)
        assert m.read(0x4E3C58 + index * 4) == 1, name
        assert m.run(0x2C0010, [index]) == 1, name
        m.run(0x1078D8)
        assert m.read(0x4E3C58 + index * 4) == 2, name
        assert m.run(0x2C0010, [index]) == 0, name
        m.write(0x4E3C28, 0)
        m.run(0x1078D8)
        assert m.read(0x4E3C58 + index * 4) == 0, name
    results = []
    for unlocked, choices in [(set(), 2), ({0x555}, 2), ({0x557}, 2), ({0x555, 0x557}, 3)]:
        m, events, inputs = fixture(code, dump, unlocked)
        saved = [0xAB00 + i for i in range(4, 12)]
        m.r[4:12] = saved
        m.run(0x18B660)
        assert m.read(GLOBAL) == OBJECT
        assert m.r[4:12] == saved and m.r[13] == 0x10000000
        assert ('asset', 'camp/config.bf') in events
        assert ('asset', 'camp/config.mbm') in events
        # Initialization sets the flag used to distinguish 2 vs 3 values.
        assert bool(m.read(OBJECT + 0xA8, 1)) == (choices == 3)
        m.run(0x18B878)
        assert m.read(OBJECT + 0x64) == 1
        initial = m.read(OBJECT + 0x80)
        # Native query indices 3/4 are right/left; source 0 includes repeat.
        inputs.add((3, 0))
        m.run(0x18B878)
        right = m.read(OBJECT + 0x80)
        assert right == (initial + 1) % choices, (unlocked, initial, right)
        inputs.clear()
        inputs.add((4, 0))
        m.run(0x18B878)
        assert m.read(OBJECT + 0x80) == initial
        inputs.clear()
        before = m.read(OBJECT + 0x80)
        m.run(0x18B878)
        assert m.read(OBJECT + 0x80) == before
        # Cancel is source 1 (pressed), key index 1. It enters native close state.
        inputs.add((1, 1))
        m.run(0x18B878)
        assert m.read(OBJECT + 0x64) == 3
        assert m.run(0x19296C) == 1
        assert m.r[4:12] == saved and m.r[13] == 0x10000000
        m.run(0x1A0D7C)
        assert m.read(GLOBAL) == 0
        assert ('release', OBJECT) in events
        assert ('release', SCRIPT) in events and ('release', MESSAGE) in events
        # Native completion also returns true once the menu has been destroyed.
        assert m.run(0x19296C) == 1
        results.append(dict(unlock_flags=sorted(unlocked), choices=choices,
                            initial_value=initial, right_value=right,
                            left_restores_value=True, cancel_and_destroy=True))
    return dict(passed=True, cases=results, native_button_bindings_checked=len(INPUTS),
                scope='Original EU constructor, update, completion query and destructor on synthetic menu objects; external assets/widgets/input services stubbed',
                limitation='Does not render graphics or validate an injected display page on hardware')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dump', type=Path, default=(Path(__file__).resolve().parents[1]/'local/game'))
    parser.add_argument('--output', type=Path, default=Path('local/analysis/config-menu-checks.json'))
    args = parser.parse_args()
    result = verify(args.dump)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2) + '\n')
    print('PASS: native Settings initialization, left/right, no-input, cancel and cleanup across difficulty unlock states')
