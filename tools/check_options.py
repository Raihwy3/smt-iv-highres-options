#!/usr/bin/env python3
"""Check the developing Settings controller and the mapped native menu.

Produces development objects/reports only. Does not replace the hardware IPS.
"""
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'build/options-dev'
ARM = Path('/opt/devkitpro/devkitARM/bin/arm-none-eabi-')


def run(args, **kwargs):
    return subprocess.run([str(x) for x in args], cwd=ROOT, check=True,
                          text=True, **kwargs)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    run([sys.executable, 'tools/analyze_config.py'])
    run([sys.executable, 'tests/check_config_menu.py'])
    run(['cc', '-std=c11', '-Wall', '-Wextra', '-Werror',
         '-fsanitize=address,undefined', '-g', '-I', 'native',
         'native/options.c', 'tests/test_options.c', '-o', OUT / 'test-options'])
    # This executor uses ptrace, which LSan cannot inspect. These tests allocate
    # no heap memory; address/undefined-behavior instrumentation remains enabled.
    env = dict(os.environ)
    env['ASAN_OPTIONS'] = 'detect_leaks=0'
    run([OUT / 'test-options'], env=env)
    run([str(ARM) + 'gcc', '-std=c11', '-Wall', '-Wextra', '-Werror', '-Os',
         '-mcpu=mpcore', '-marm', '-mfloat-abi=hard', '-mfpu=vfp',
         '-ffreestanding', '-fno-builtin', '-c', 'native/options.c',
         '-o', OUT / 'options.o'])
    undefined = run([str(ARM) + 'nm', '-u', OUT / 'options.o'], capture_output=True).stdout
    if undefined.strip():
        raise RuntimeError(f'Freestanding controller has unresolved symbols: {undefined}')
    size = run([str(ARM) + 'size', OUT / 'options.o'], capture_output=True).stdout
    print(size.strip())
    (OUT / 'checks.json').write_text(json.dumps(dict(
        passed=True, native_menu_checks='local/analysis/config-menu-checks.json',
        host_checks='ASan and UBSan; heap leak scan disabled under ptrace',
        arm_compile='ARM11 MPCore A32 hard-float freestanding',
        undefined_symbols=[], size_output=size,
        scope='Menu mapping and controller development; not an installed display-options patch',
        remaining=['Native drawing/input hook integration', 'Validated renderer mode switching',
                   'SD settings backend and startup loading', 'Hardware validation']
    ), indent=2) + '\n')


if __name__ == '__main__':
    main()
