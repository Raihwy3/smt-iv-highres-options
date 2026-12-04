#!/usr/bin/env python3
"""Exercise native scene light setup and command generation with unbound slots.

Synthetic heap fixtures reproduce the dump's null-resource relation. This is
not a reconstruction of the missing hardware heap or a full-game execution.
"""
import argparse
import json
from pathlib import Path
from arm_subset import Arm

RENDER, PARENT, SCENE, SOURCE = 0x800000, 0x801000, 0x802000, 0x803000
LIST, ACTIVE, COMMANDS, VIEWS = 0x804000, 0x805000, 0x806000, 0x807000
WRAPPERS, RESOURCES, MATERIAL = 0x810000, 0x820000, 0x830000
LIGHTS = PARENT + 0x40


class InvalidRead(Exception):
    pass


class CheckedArm(Arm):
    def read(self, address, size=4):
        if 0 <= address < 0x1000:
            raise InvalidRead(f'read 0x{address:x} from instruction 0x{self.r[15] - 4:x}')
        return super().read(address, size)


def fixture(code, bindings):
    m = CheckedArm(code)
    m.write(RENDER + 4, PARENT)
    m.write(SCENE + 4, SOURCE)
    m.write(PARENT + 0xAC, VIEWS)
    m.write(LIGHTS + 0x24, ACTIVE)
    m.write(SOURCE + 0x7C, LIST)
    m.write(SOURCE + 0x80, LIST + len(bindings) * 4)
    for i, bound in enumerate(bindings):
        wrapper, resource = WRAPPERS + i * 0x200, RESOURCES + i * 0x200
        m.write(LIST + i * 4, wrapper)
        m.write(wrapper + 8, resource if bound else 0)
        for j, value in enumerate((0x102030 + i, 0x405060 + i, 0x708090 + i, 0xA0B0C0 + i)):
            m.write(resource + 0xFC + j * 4, value)
    for offset, value in [(0xB0, 0x112233), (0xB4, 0xDDEEFF), (0xB8, 0x99AABB), (0xBC, 0x778899), (0xC0, 0x556677)]:
        m.write(MATERIAL + offset, value)
    return m


def setup(m):
    saved = [0xAA00 + i for i in range(4, 12)]
    m.r[4:12] = saved
    m.run(0x1324E8, [RENDER, SCENE, 0x840000, 0])
    assert m.r[4:12] == saved and m.r[13] == 0x10000000
    count = m.read(LIGHTS + 0xA4)
    return [m.read(ACTIVE + i * 4) for i in range(count)]


def emit(m):
    m.write(0x4652A0, COMMANDS)
    # Execute the entire native lighting emitter, including both copy helpers.
    m.run(0x37454C, [LIGHTS, 0, MATERIAL, 0])
    assert m.r[13] == 0x10000000
    end = m.read(0x4652A0)
    return bytes(m.read(a, 1) for a in range(COMMANDS, end))


def verify(old, fixed):
    # Reproduce the captured relation: eight wrappers, first resource null.
    m = fixture(old, [False] * 8)
    assert len(setup(m)) == 8
    try:
        emit(m)
    except InvalidRead as error:
        old_failure = str(error)
        assert old_failure == 'read 0x104 from instruction 0x374760', old_failure
    else:
        raise AssertionError('Previous patch did not reproduce the captured null read')

    cases = []
    for bindings in ([], [False] * 8, [True], [True] * 8,
                     [False, True, False, True, True, False, False, True],
                     [True] * 12, [False, False] + [True] * 10):
        m = fixture(fixed, bindings)
        source = [m.read(LIST + i * 4) for i in range(len(bindings))]
        expected = [wrapper for wrapper, bound in zip(source, bindings) if bound][:8]
        actual = setup(m)
        assert actual == expected, (bindings, actual, expected)
        assert source == [m.read(LIST + i * 4) for i in range(len(bindings))]
        packet = emit(m)
        # Stock emitter with only the same bound wrappers must produce byte-
        # identical commands: filtering does not change their color packets.
        reference = fixture(old, bindings)
        reference.write(LIGHTS + 0xA4, len(expected))
        for i, wrapper in enumerate(expected):
            reference.write(ACTIVE + i * 4, wrapper)
        assert packet == emit(reference)
        cases.append(dict(source_slots=len(bindings), active_lights=len(actual),
                          native_command_bytes=len(packet), packets_match_native=True))

    m = fixture(fixed, [False, True, False])
    assert setup(m) == [WRAPPERS + 0x200]
    emit(m)
    m.write(WRAPPERS + 8, RESOURCES)
    m.write(WRAPPERS + 0x200 + 8, 0)
    assert setup(m) == [WRAPPERS]
    emit(m)
    m.write(WRAPPERS + 8, 0)
    assert setup(m) == []
    emit(m)
    m.write(WRAPPERS + 0x400 + 8, RESOURCES + 0x400)
    assert setup(m) == [WRAPPERS + 0x400]
    emit(m)

    m = fixture(fixed, [True])
    m.write(LIST, 0)
    assert setup(m) == []
    emit(m)
    return dict(passed=True, previous_failure=old_failure, cases=cases,
                changing_bindings_rebuilt_each_frame=True, null_wrapper_excluded=True,
                scope='Native scene setup, insertion, lighting emitter and copy helpers on synthetic heap fixtures; no hardware/GPU emulation',
                limitation='Does not establish why resources were unbound on hardware or validate visual illumination')


if __name__ == '__main__':
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dump', type=Path, default=(Path(__file__).resolve().parents[1]/'local/game'))
    parser.add_argument('--build', type=Path, default=root / 'build/native-render-path')
    args = parser.parse_args()
    fixed = (args.build / 'code.patched.bin').read_bytes()
    old = bytearray(fixed)
    stock = (args.dump / 'exefs/code.bin').read_bytes()
    for address in (0x13253C, 0x36843C):
        offset = address - 0x100000
        old[offset:offset + 4] = stock[offset:offset + 4]
    result = verify(bytes(old), fixed)
    (args.build / 'lighting-checks.json').write_text(json.dumps(result, indent=2) + '\n')
    print('PASS: reproduced crash at 0x374760; unbound lights excluded, bound-light packets unchanged, rebinding supported')
