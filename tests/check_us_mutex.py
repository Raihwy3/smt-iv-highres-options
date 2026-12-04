#!/usr/bin/env python3
"""Preserve the USA base mutex argument at the crash-84 call site."""
import argparse
from pathlib import Path
import sys

from arm_subset import Arm
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from build_patch import apply_ips


def verify(dump, build):
    stock = (dump / 'exefs/code.bin').read_bytes()
    patch = (build / 'luma/titles/00040000000E5C00/code.ips').read_bytes()
    code = apply_ips(stock, patch)
    # The update's logical-width patch lands on this base-game MOV. With Z
    # set it replaces the mutex pointer with 400, matching the console dump.
    for flags in range(16):
        cpu = Arm(code)
        cpu.r[0], cpu.r[4] = 400, 0x4E9BA8
        cpu.n, cpu.z, cpu.c, cpu.v = [bool(flags & (1 << i)) for i in range(4)]
        arguments = []
        cpu.stubs[0x2C3A24] = lambda m: arguments.append(m.r[0])
        cpu.run(0x2C15B8, stop=0x2C15C0)
        assert arguments == [0x4E9BA8], (flags, arguments)
    print('PASS: USA base mutex pointer preserved at crash-84 call site for all flags')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dump', type=Path, required=True)
    parser.add_argument('--build', type=Path, required=True)
    args = parser.parse_args()
    verify(args.dump, args.build)
