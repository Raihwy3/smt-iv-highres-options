#!/usr/bin/env python3
"""Execute graphics startup as one flow with explicit platform dependencies.

OS display initialization, command queues, and allocators are modeled.
The output descriptor registry, profiles and scene initialization run native
instructions. This is not game/GPU execution or a whole-game memory budget.
"""
import json
from pathlib import Path

from check_native import Arm, STATE, GPU


def startup(code, include_machine=False):
    m = Arm(code)
    banks = {0x10000: 0x14000000, 0x20000: 0x1F000000, 0x30000: 0x1F300000}
    starts = banks.copy()
    allocations = []
    def allocate(cpu):
        bank, size = cpu.r[0], cpu.r[3]
        assert bank in banks, (hex(bank), size, hex(cpu.r[14]))
        address = (banks[bank] + 0x7F) & ~0x7F
        banks[bank] = address + size
        allocations.append(dict(bank=hex(bank), size=size, address=hex(address)))
        cpu.r[0] = address
    m.stubs[0x50000000] = allocate
    m.stubs[0x50000004] = lambda cpu: None
    m.stubs[0x2BF7EC] = allocate
    m.stubs[0x2C5544] = allocate
    m.stubs[0x2BC35C] = lambda cpu: None
    m.write(0x44E330, 0x50000000)
    m.write(0x44E334, 0x50000004)
    m.write(0x44E33C, 1)
    def display_init(cpu):
        # Stock results from the native initialization at 0x112400..0x112438.
        for offset, value in [(0, 240), (4, 240), (8, 400), (12, 320), (0x164, 0x700)]:
            cpu.write(GPU + offset, value)
    m.stubs[0x1123B8] = display_init
    def command_queues(cpu):
        out, count, size, alignment = cpu.r[:4]
        for i in range(count):
            cpu.write(out + 4 * i, 0x100 + i)
        for off, value in [(8, count), (12, size), (16, alignment), (20, 0)]:
            cpu.write(out + off, value)
    m.stubs[0x2C2AB0] = command_queues
    m.stubs[0x2BF194] = lambda cpu: None
    m.stubs[0x13AF78] = lambda cpu: None
    m.stubs[0x13AF88] = lambda cpu: None
    m.stubs[0x10A4DC] = lambda cpu: None  # command cursor publication
    m.run(0x10135C, stop=0x1013B0)
    config = m.r[0]
    m.run(0x105460, [config])
    assert m.r[13] == 0x10000000
    initialized_mode = m.read(GPU + 0x164)
    m.run(0x105DDC, [1])  # The game's real startup requests stereo next.
    m.stubs[0x10AEC8] = lambda cpu: None  # platform frame accounting
    m.run(0x105BAC, stop=0x105BF4)
    report = dict(initial_display_mode=hex(initialized_mode),
                display_mode_after_stereo_request=hex(m.read(GPU + 0x164)),
                current_stereo=m.read(STATE + 0x1C8), lcd_width=m.read(GPU + 8),
                output_dimensions=[m.read(STATE + 24), m.read(STATE + 28)],
                scene_dimensions=[m.read(STATE + 0x88 + 48), m.read(STATE + 0x88 + 52)],
                right_scene_dimensions=[m.read(STATE + 0xC4 + 48), m.read(STATE + 0xC4 + 52)],
                allocations=allocations,
                modeled_bytes_by_bank={hex(bank): banks[bank] - starts[bank] for bank in banks})
    return (report, m) if include_machine else report


if __name__ == '__main__':
    root = Path(__file__).resolve().parents[1]
    report = {}
    for name, file in [('stock', (Path(__file__).resolve().parents[1]/'local/game/exefs/code.bin')),
                       ('wide', root / 'build/experimental/code.patched.bin')]:
        report[name] = startup(file.read_bytes())
    assert report['stock']['display_mode_after_stereo_request'] == '0x702'
    assert report['stock']['current_stereo'] == 1
    assert report['stock']['scene_dimensions'] == [480, 400]
    assert report['wide']['display_mode_after_stereo_request'] == '0x701'
    assert report['wide']['current_stereo'] == 0
    assert report['wide']['scene_dimensions'] == [480, 800]
    (root / 'local/analysis/startup-flow.json').write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(report, indent=2))
