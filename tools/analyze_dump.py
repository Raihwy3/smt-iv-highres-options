#!/usr/bin/env python3
"""Validate the supplied EU dump and reproduce the initial renderer map.

Only analysis outputs are written. The source dump is opened read-only.
Function names are inferred from disassembly, not recovered symbols.
"""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import struct
import subprocess

EXPECTED_ID = 0x0004000000141C00
EXPECTED_SHA256 = "834938d18d2b7c688311c46c27bed813d0d7a9f8e3cbb61da8a6a3f23d360ebd"
BASE = 0x100000
# Each anchor is an instruction or literal checked against the actual input.
ANCHORS = {
    "startup_scaling": (0x10138C, 0xE28B1C05),
    "graphics_initialize": (0x105460, 0xE92D4FF0),
    "top_output_width": (0x105500, 0xE3A09E19),
    "scene_initialize": (0x10E9EC, 0xE92D4FF0),
    "present_outputs": (0x10EC6C, 0xE92D47F0),
    "display_initialize": (0x1123B8, 0xE92D4FF0),
    "set_display_mode": (0x1130BC, 0xE59F103C),
    "wide_mode_width": (0x1130E0, 0x03A02E32),
    "present_selected_screens": (0x1234DC, 0xE92D4FF0),
    "queue_display_transfer": (0x137730, 0xE92D5FFF),
    "submit_lcd_shared_memory": (0x13AAF0, 0xE92D5FF0),
    "initialize_surface_storage": (0x2BC5CC, 0xE92D4FF0),
    "make_top_surface_profile": (0x2BC7A0, 0xE92D07F0),
    "top_surface_width_a": (0x2BC7E0, 0xE3A04E19),
    "top_surface_width_b": (0x2BC830, 0xE3A09E19),
    "emit_viewport": (0x2BC884, 0xEE002A10),
    "get_logical_width": (0x2C17D8, 0xE59F101C),
    "get_logical_height": (0x2C1800, 0xE59F101C),
    "allocate_output_storage": (0x2C2754, 0xE92D47F0),
    "bind_scene_target": (0x2C3808, 0xE92D4070),
    "get_stereo_state": (0x2C5460, 0xE59F0004),
}


def u32(data, offset):
    return struct.unpack_from("<I", data, offset)[0]


def branch_refs(code, text_size, targets):
    refs = {address: [] for address in targets}
    # A32 B/BL only: linear decoding can include data words in literal pools.
    # These are candidate cross-references, not proof of reachability.
    for offset in range(0, text_size - 3, 4):
        word = u32(code, offset)
        if word >> 28 == 15 or word & 0x0E000000 != 0x0A000000:
            continue
        immediate = word & 0xFFFFFF
        if immediate & 0x800000:
            immediate -= 0x1000000
        target = BASE + offset + 8 + immediate * 4
        if target in refs:
            refs[target].append({
                "address": f"0x{BASE + offset:08x}",
                "kind": "BL" if word & 0x01000000 else "B",
                "condition": word >> 28,
            })
    return refs


def analyze(dump, output, objdump=None):
    code_path = dump / "exefs/code.bin"
    code = code_path.read_bytes()
    header = (dump / "exheader.bin").read_bytes()
    if len(header) < 0x208:
        raise ValueError("ExHeader is too short")
    program_id = struct.unpack_from("<Q", header, 0x200)[0]
    digest = hashlib.sha256(code).hexdigest()
    if program_id != EXPECTED_ID or digest != EXPECTED_SHA256:
        raise ValueError("Dump does not match the analyzed EU executable; refusing to reuse addresses")
    segments = []
    file_offset = 0
    for name, offset in (("text", 0x10), ("rodata", 0x20), ("data", 0x30)):
        address, pages, size = struct.unpack_from("<III", header, offset)
        if address != BASE + file_offset or size > pages * 0x1000:
            raise ValueError(f"Unexpected {name} segment mapping")
        segments.append(dict(name=name, address=f"0x{address:08x}",
                             file_offset=f"0x{file_offset:x}", size=size, pages=pages))
        file_offset += pages * 0x1000
    if len(code) != file_offset:
        raise ValueError("Executable size differs from the page-rounded segment sizes")
    for name, (address, expected) in ANCHORS.items():
        if u32(code, address - BASE) != expected:
            raise ValueError(f"Instruction check failed: {name} at 0x{address:x}")
    refs = branch_refs(code, segments[0]["size"], [a for a, _ in ANCHORS.values()])
    files = [p for p in (dump / "romfs").rglob("*") if p.is_file()]
    report = {
        "program_id": f"{program_id:016X}", "code_sha256": digest,
        "code_bytes": len(code), "segments": segments,
        "exheader_compressed_flag": bool(header[0xD] & 1),
        "code_state": "decompressed; verified known hash and ARM instruction anchors",
        "romfs_file_count": len(files), "romfs_bytes": sum(p.stat().st_size for p in files),
        "anchor_count": len(ANCHORS),
        "anchors": {name: {
            "address": f"0x{address:08x}", "file_offset": f"0x{address-BASE:x}",
            "expected_word": f"0x{word:08x}", "candidate_branch_refs": refs[address],
        } for name, (address, word) in ANCHORS.items()},
        "validation": "static only; no game execution or hardware validation",
    }
    output.mkdir(parents=True, exist_ok=True)
    (output / "dump-report.json").write_text(json.dumps(report, indent=2) + "\n")
    if objdump:
        with (output / "code.disasm").open("w") as stream:
            subprocess.run([objdump, "-D", "-b", "binary", "-m", "arm",
                            f"--adjust-vma={BASE:#x}", f"--start-address={BASE:#x}",
                            f"--stop-address={BASE + segments[0]['size']:#x}",
                            str(code_path)], stdout=stream, check=True)
    print(f"Validated {program_id:016X}: {len(code):,} code bytes, {len(ANCHORS)} anchors")
    print(f"RomFS: {len(files):,} files; {report['romfs_bytes']:,} bytes")
    print(f"Report: {output / 'dump-report.json'}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dump", type=Path)
    parser.add_argument("--output", type=Path, default=Path("local/analysis"))
    parser.add_argument("--disassemble", action="store_true")
    args = parser.parse_args()
    objdump = None
    if args.disassemble:
        objdump = shutil.which("arm-none-eabi-objdump")
        if not objdump:
            candidate = Path("/opt/devkitpro/devkitARM/bin/arm-none-eabi-objdump")
            if candidate.is_file():
                objdump = str(candidate)
        if not objdump:
            parser.error("ARM GNU objdump is required for --disassemble")
    try:
        analyze(args.dump.resolve(), args.output.resolve(), objdump)
    except (ValueError, OSError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"error: {error}\n")


if __name__ == "__main__":
    main()
