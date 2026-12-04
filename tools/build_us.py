#!/usr/bin/env python3
"""Build the USA base game or update from the shared Settings sources."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
from zipfile import ZipFile, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parents[1]
EU_ID = '0004000000141C00'
ADDRESS = re.compile(r'0[xX]([0-9a-fA-F]{6,8})(?![0-9a-fA-F])')


def build(dump, output, version='update', sd_loader=False):
    region = 'us10' if version == 'base' else 'us11'
    port = json.loads((ROOT / f'ports/{region}.json').read_text())
    code = (dump / 'exefs/code.bin').read_bytes()
    header = (dump / 'exheader.bin').read_bytes()
    if hashlib.sha256(code).hexdigest() != port['sha256']:
        raise ValueError(f'This build requires the USA {version} executable; use the matching --version and dump')
    if len(header) != 0x800 or struct.unpack_from('<Q', header, 0x200)[0] != int(port['title_id'], 16):
        raise ValueError('The ExHeader is not for SMT IV USA')
    if struct.unpack_from('<II', header, 0x10)[0] + struct.unpack_from('<I', header, 0x18)[0] != int(port['text_end'], 16):
        raise ValueError('The executable and ExHeader do not belong to the same version')
    mapping = {int(k, 16): int(v, 16) for k, v in port['addresses'].items()}
    output.mkdir(parents=True, exist_ok=True)
    stage = output / 'source'
    # Keep one implementation of the patch. Generate a regional source tree,
    # including the CPU fixtures, without modifying the EU sources or dump.
    for folder in ('native', 'tools', 'tests', 'docs', 'vendor'):
        destination = stage / folder
        shutil.copytree(ROOT / folder, destination, dirs_exist_ok=True,
                        ignore=shutil.ignore_patterns('__pycache__', 'build_us.py', 'import_us.py'))
        if folder == 'vendor':
            continue  # These addresses are USA 1.0; integrate_fps handles them.
        for path in destination.rglob('*'):
            if path.suffix not in ('.py', '.c', '.h', '.S', '.ld', '.txt'):
                continue
            text = path.read_text()
            if path.name != 'integrate_fps.py':
                text = ADDRESS.sub(lambda m: hex(mapping[int(m[1], 16)])
                                   if int(m[1], 16) in mapping else m[0], text)
            text = text.replace(EU_ID, port['title_id'])
            text = text.replace(port['reference_sha256'], port['sha256'])
            text = text.replace('smt4-eu-', 'smt4-us-')
            if path.name == 'build_burroughs.py':
                text = text.replace('prepare_fps(output,code,ARM)',
                                    f"prepare_fps(output,code,ARM,region='{region}')")
            path.write_text(text)
    if sd_loader:
        if version != 'update':
            raise ValueError('The SD loader currently targets the USA update')
        from sd_bootstrap import prepare
        prepare(stage, code, port)
        # The shared suites first validate the complete linked image. Its
        # temporary install directory must not retain a previous SD package.
        old_payload = output / 'luma/titles' / port['title_id'] / 'options.dat'
        if old_payload.exists():
            old_payload.unlink()
    subprocess.run([sys.executable, str(stage / 'tools/build_burroughs.py'),
                    '--dump', str(dump), '--output', str(output),
                    '--full-settings', '--runtime-assets'], check=True)
    if version == 'base':
        subprocess.run([sys.executable, str(ROOT / 'tests/check_us_mutex.py'),
                        '--dump', str(dump), '--build', str(output)], check=True)
    manifest_path = output / 'manifest.json'
    manifest = json.loads(manifest_path.read_text())
    manifest.update(region=region, original_sha256=port['sha256'],
                    reference_sha256=port['reference_sha256'])
    manifest_path.write_text(json.dumps(manifest, indent=2) + '\n')
    title = port['title_id']
    install = output / 'luma/titles' / title
    expected_files = {'code.ips', 'exheader.bin'}
    actual_files = {p.name for p in install.iterdir()}
    assert expected_files <= actual_files <= expected_files | ({'options.dat'} if sd_loader else set())
    assert struct.unpack_from('<Q', (install / 'exheader.bin').read_bytes(), 0x200)[0] == int(title, 16)
    if sd_loader:
        from sd_bootstrap import package
        archive_path = package(ROOT, dump, output, port)
        subprocess.run([sys.executable, str(ROOT / 'tests/check_sd_loader.py'),
                        '--dump', str(dump), '--build', str(output)], check=True)
        print(f'ExHeader-free USA patch: {archive_path}')
        return archive_path
    suffix = '-base' if version == 'base' else ''
    archive_path = output / f'smt-iv-unofficial-definitive-edition-usa{suffix}.zip'
    requirement = 'For the USA base game without its update.' if version == 'base' else 'Requires the USA game with its update installed.'
    readme = f'''SMT IV: Unofficial Definitive Edition — USA
{requirement}
Title ID: {title}

Copy the luma folder to your SD root. Enable game patching in Luma3DS,
then restart the game. Both code.ips and exheader.bin are required.

Open Settings from Burroughs or the title screen for Graphics, Controls,
Audio and Gameplay. Settings save automatically. Keep settings.dat when updating.
No game artwork or fonts are bundled.

https://github.com/Raihwy3/smt-iv-unofficial-definitive-edition
'''
    with ZipFile(archive_path, 'w', ZIP_DEFLATED) as archive:
        for name in ('code.ips', 'exheader.bin'):
            archive.write(install / name, f'luma/titles/{title}/{name}')
        archive.writestr('README.txt', readme)
        archive.write(ROOT / 'LICENSE', 'LICENSE.txt')
        archive.write(ROOT / 'docs/EFFECT_OPTIONS_CREDITS.txt', 'CREDITS.txt')
        archive.write(ROOT / 'vendor/smt4-60fps-patch-master/LICENSE', 'LICENSE-smt4-60fps.txt')
    with ZipFile(archive_path) as archive:
        assert archive.testzip() is None
        for name in ('code.ips', 'exheader.bin'):
            assert archive.read(f'luma/titles/{title}/{name}') == (install / name).read_bytes()
    print(f'USA patch: {archive_path}')
    return archive_path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--version', choices=('base', 'update'), default='update')
    parser.add_argument('--dump', type=Path)
    parser.add_argument('--output', type=Path)
    parser.add_argument('--sd-loader', action='store_true', help='Load our code from SD without replacing the game ExHeader')
    args = parser.parse_args()
    try:
        region = 'us10' if args.version == 'base' else 'us11'
        dump = args.dump or ROOT / 'local' / region
        output = args.output or ROOT / 'build' / region
        build(dump.resolve(), output.resolve(), args.version, args.sd_loader)
    except (ValueError, OSError, subprocess.CalledProcessError) as error:
        parser.exit(1, f'error: {error}\n')


if __name__ == '__main__':
    main()
