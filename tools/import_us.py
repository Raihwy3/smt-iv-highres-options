#!/usr/bin/env python3
"""Extract private build inputs from a decrypted USA game and optional update."""
import argparse
from contextlib import ExitStack
import hashlib
from pathlib import Path
import struct
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'vendor/smt4-60fps-patch-master/tools'))
from blz import decompress

BASE_HASH = '1f98884fe997af22e032a14c51a46c872b05b0e079a0f29e307b0e059cfaa558'
UPDATE_HASH = '30c2fde6c31bdf2c2b08c74183523118a5eec048f0e0bf48f5b46fd136c495a1'
TITLE = 0x00040000000E5C00
ASSETS = (
    'camp/CampComTable.tbb', 'camp/ConfigTable.tbb', 'camp/config.bf',
    'title/TitleTable.tbb', 'font/rodin_12_12.bcfnt',
    'font/rodin_14_14.bcfnt', 'font/rodin_16_16.bcfnt',
    'tex/commandmenu.ttd', 'tex/config.ttd', 'tex/configGroupTable.tgd',
    'tex/stex/commandmenu/menu_icon001.stex',
    'tex/stex/config/config001.stex', 'tex/stex/quest/quest001.stex',
    'tex/dlc.ttd', 'tex/dlcGroupTable.tgd',
    'tex/stex/dlc/dlc001.stex', 'tex/stex/dlc/dlc002.stex',
    'tex/stex/dlc/dlc003.stex',
)


def align(value, boundary=64):
    return (value + boundary - 1) // boundary * boundary


class Image:
    def __init__(self, path):
        self.file = path.open('rb')
        self.path = path
        try:
            signature = self.read(0x100, 4)
            if signature == b'NCSD':
                self.base = struct.unpack('<I', self.read(0x120, 4))[0] * 512
            elif signature == b'NCCH':
                self.base = 0
            else:
                header, _, _, cert, ticket, tmd = struct.unpack('<IHHIII', self.read(0, 20))
                tmd_start = align(header) + align(cert) + align(ticket)
                signature_type = struct.unpack('>I', self.read(tmd_start, 4))[0]
                signature_size = {0x10003: 0x240, 0x10004: 0x140, 0x10005: 0x80}.get(signature_type)
                if signature_size is None:
                    raise ValueError(f'{path.name}: unsupported CIA signature')
                flags = struct.unpack('>H', self.read(tmd_start + signature_size + 0xC4 + 64 * 36 + 6, 2))[0]
                if flags & 1:
                    raise ValueError(f'{path.name}: CIA content must be decrypted')
                self.base = align(tmd_start + tmd)
            self.header = self.read(self.base, 512)
            if self.header[0x100:0x104] != b'NCCH':
                raise ValueError(f'{path.name}: no readable NCCH header')
            self.exheader = self.read(self.base + 512, 2048)
            if struct.unpack_from('<Q', self.exheader, 0x200)[0] != TITLE:
                raise ValueError(f'{path.name}: not SMT IV USA')
        except Exception:
            self.file.close()
            raise

    def read(self, offset, size):
        self.file.seek(offset)
        data = self.file.read(size)
        if len(data) != size:
            raise ValueError(f'{self.path.name}: truncated image')
        return data

    def code(self, expected):
        exefs = self.base + struct.unpack_from('<I', self.header, 0x1A0)[0] * 512
        for i in range(10):
            name, offset, size = struct.unpack('<8sII', self.read(exefs + i * 16, 16))
            if name.rstrip(b'\0') == b'.code':
                data = self.read(exefs + 512 + offset, size)
                if self.exheader[0xD] & 1:
                    data = decompress(data)
                # Some decrypted cartridges retain the original crypto flags.
                # Validate the actual executable instead of trusting the flag.
                if hashlib.sha256(data).hexdigest() != expected:
                    raise ValueError(f'{self.path.name}: executable does not match the supported decrypted USA build')
                return data
        raise ValueError(f'{self.path.name}: no executable in ExeFS')

    def assets(self):
        romfs = self.base + struct.unpack_from('<I', self.header, 0x1B0)[0] * 512
        ivfc = self.read(romfs, 0x60)
        if ivfc[:4] != b'IVFC':
            raise ValueError(f'{self.path.name}: no readable RomFS')
        exponent = struct.unpack_from('<I', ivfc, 0x4C)[0]
        if not 9 <= exponent <= 20:
            raise ValueError('Unsupported RomFS block size')
        level = romfs + align(0x60 + struct.unpack_from('<I', ivfc, 8)[0], 1 << exponent)
        header = struct.unpack('<10I', self.read(level, 40))
        if header[0] != 40:
            raise ValueError(f'{self.path.name}: RomFS is not decrypted')
        directories = self.read(level + header[3], header[4])
        files = self.read(level + header[7], header[8])
        result = {}

        def directory(offset, parent):
            _, _, child, entry, _, length = struct.unpack_from('<6I', directories, offset)
            name = directories[offset + 24:offset + 24 + length].decode('utf-16le')
            path = (parent + '/' + name).strip('/')
            while entry != 0xFFFFFFFF:
                _, following, position, size, _, length = struct.unpack_from('<IIQQII', files, entry)
                name = files[entry + 32:entry + 32 + length].decode('utf-16le')
                filename = (path + '/' + name).lstrip('/')
                if filename in ASSETS:
                    result[filename] = self.read(level + header[9] + position, size)
                entry = following
            while child != 0xFFFFFFFF:
                directory(child, path)
                child = struct.unpack_from('<I', directories, child + 4)[0]

        directory(0, '')
        return result

    def close(self):
        self.file.close()


def extract(game_path, update_path, output):
    with ExitStack() as cleanup:
        game = Image(game_path)
        cleanup.callback(game.close)
        code = game.code(BASE_HASH)
        exheader = game.exheader
        assets = game.assets()
        if update_path:
            update = Image(update_path)
            cleanup.callback(update.close)
            code = update.code(UPDATE_HASH)
            exheader = update.exheader
            assets.update(update.assets())
        missing = set(ASSETS) - assets.keys()
        if missing:
            raise ValueError('Missing game resources: ' + ', '.join(sorted(missing)))
        # Validate everything before writing. Original images stay untouched.
        (output / 'exefs').mkdir(parents=True, exist_ok=True)
        (output / 'exefs/code.bin').write_bytes(code)
        (output / 'exheader.bin').write_bytes(exheader)
        for name, data in assets.items():
            path = output / 'romfs' / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
    print(f'USA {"update" if update_path else "base"} executable and {len(assets)} build resources: {output}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--game', type=Path, required=True)
    parser.add_argument('--update', type=Path)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    try:
        output = args.output or ROOT / 'local' / ('us11' if args.update else 'us10')
        extract(args.game, args.update, output.resolve())
    except (ValueError, OSError, struct.error) as error:
        parser.exit(1, f'error: {error}\n')


if __name__ == '__main__':
    main()
