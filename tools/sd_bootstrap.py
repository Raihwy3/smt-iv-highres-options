"""Generate and package the ExHeader-free SD loading variant."""
import hashlib
import json
from pathlib import Path
import re
import struct
from zipfile import ZipFile, ZIP_DEFLATED

from build_patch import apply_ips, make_ips

MODULE = 0x4F1000
RX_SIZE = 0xF000
END = 0x508000
MAGIC = 0x31544D53
ADDRESS = re.compile(r'0[xX]([0-9a-fA-F]{6,8})(?![0-9a-fA-F])')
# One additional code page holds the preference routines previously in the
# boot cave. Runtime resources and interpolation data follow that page.
MEMORY = {
    0x4ff000: 0x500000,
    0x500400: 0x501400,
    0x500600: 0x501600,
    0x500640: 0x501640,
    0x5006c0: 0x5016c0,
    0x500700: 0x501700,
    0x500720: 0x501720,
    0x501000: 0x502000,
    0x501fc4: 0x502fc4,
    0x503fd4: 0x504fd4,
    0x503fdc: 0x504fdc,
    0x506000: 0x507000,
    0x507000: 0x508000,
}


def prepare(stage, stock, port):
    for folder in ('native', 'tools', 'tests'):
        for path in (stage / folder).iterdir():
            if path.suffix not in ('.py', '.S', '.c', '.h', '.ld'):
                continue
            text = ADDRESS.sub(lambda m: hex(MEMORY[int(m[1], 16)])
                               if int(m[1], 16) in MEMORY else m[0], path.read_text())
            if path.name == 'integrate_fps.py':
                text = text.replace('return a+0x11000', 'return a+0x12000')
            if path.name == 'full_settings.ld':
                text = text.replace('__smt_extension_rx_size = 0xe000;',
                                    '__smt_extension_rx_size = 0xf000;')
                text = text.replace('KEEP(*(.bootstrap))', 'KEEP(*(.bootstrap*))')
            if path.name == 'build_burroughs.py':
                text = text.replace("'-DSMT_NATIVE_MENU',", "'-DSMT_NATIVE_MENU', '-DSMT_SD_LOADER',")
                text = text.replace("'camera_options.c','preferences.c')", "'camera_options.c','preferences.c','sd_loader.c')")
                text = text.replace("'-o', str(obj), str(ROOT / 'native/cstick.S')",
                                    "'--defsym','SMT_SD_LOADER=1','-o', str(obj), str(ROOT / 'native/cstick.S')")
                text = text.replace('report = dict(runtime_assets=runtime,',
                                    'report = dict(sd_loader=True,runtime_assets=runtime,')
            path.write_text(text)
    token = int(port['sha256'][:8], 16)
    boot8, boot12 = struct.unpack_from('<II', stock, 8)
    config = f'''/* Generated build constants; no game code is included here. */
#define SMT_PAYLOAD_PATH "/luma/titles/{port['title_id']}/options.dat"
#define SMT_MODULE_BASE 0x{MODULE:x}u
#define SMT_CODE_BYTES 0x{RX_SIZE:x}u
#define SMT_ALLOCATION_BYTES 0x{END-MODULE:x}u
#define SMT_REGION_TOKEN 0x{token:x}u
#define SMT_BOOT_WORD8 0x{boot8:x}u
#define SMT_BOOT_WORD12 0x{boot12:x}u
'''
    (stage / 'native/sd_loader_config.h').write_text(config)


def package(root, dump, output, port):
    stock = (dump / 'exefs/code.bin').read_bytes()
    install = output / 'luma/titles' / port['title_id']
    full_patch = (install / 'code.ips').read_bytes()
    # Keep the existing complete image for CPU execution checks; only the
    # original mapped executable goes into the installable IPS.
    image = apply_ips(stock, full_patch)
    (output / 'validation-full.ips').write_bytes(full_patch)
    module = (output / 'options.module').read_bytes()
    if not 0 < len(module) <= RX_SIZE:
        raise ValueError('SD code module exceeds its reserved RX pages')
    records = []
    position = 0
    while position < len(stock):
        if image[position] == stock[position]:
            position += 1
            continue
        start = position
        while position < len(stock) and image[position] != stock[position] and position-start < 65535:
            position += 1
        records.append((start, image[start:position]))
    patch = make_ips(records)
    assert apply_ips(stock, patch) == image[:len(stock)]
    (install / 'code.ips').write_bytes(patch)
    (install / 'exheader.bin').unlink()
    digest = 2166136261
    for value in module:
        digest = ((digest ^ value) * 16777619) & 0xFFFFFFFF
    header = struct.pack('<8I', MAGIC, 1, int(port['sha256'][:8], 16), len(module), RX_SIZE, END-MODULE, digest, 0)
    (install / 'options.dat').write_bytes(header + module)
    report_path = output / 'manifest.json'
    report = json.loads(report_path.read_text())
    report.update(exheader_override=False, sd_payload=True,
                  install_ips_bytes=len(patch), payload_bytes=len(header)+len(module),
                  install_ips_sha256=hashlib.sha256(patch).hexdigest())
    report_path.write_text(json.dumps(report, indent=2) + '\n')
    zip_path = output / 'smt-iv-unofficial-definitive-edition-usa-update-sd.zip'
    text = f'''SMT IV: Unofficial Definitive Edition — USA update
Title ID: {port['title_id']}

Remove the old exheader.bin from luma/titles/{port['title_id']}/.
Copy the included luma folder to your SD root, replacing code.ips and
adding options.dat. Keep settings.dat. Enable Luma game patching and
fully restart the game with its USA update installed.

Add-On Content now lists installed content offline.

options.dat contains only this project's compiled patch code.
The game's original ExHeader is used so the installed update can load.

https://github.com/Raihwy3/smt-iv-unofficial-definitive-edition
'''
    with ZipFile(zip_path, 'w', ZIP_DEFLATED) as archive:
        for name in ('code.ips', 'options.dat'):
            archive.write(install / name, f"luma/titles/{port['title_id']}/{name}")
        archive.writestr('README.txt', text)
        archive.write(root / 'LICENSE', 'LICENSE.txt')
        archive.write(root / 'docs/EFFECT_OPTIONS_CREDITS.txt', 'CREDITS.txt')
        archive.write(root / 'vendor/smt4-60fps-patch-master/LICENSE', 'LICENSE-smt4-60fps.txt')
    with ZipFile(zip_path) as archive:
        assert archive.testzip() is None
        assert not any(n.endswith('exheader.bin') for n in archive.namelist())
    return zip_path
