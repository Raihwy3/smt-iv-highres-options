#!/usr/bin/env python3
"""Execute the SD bootstrap with the original ExHeader and modeled Luma IPC."""
import argparse
import json
from pathlib import Path
import struct
import sys

from arm_subset import Arm
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from build_patch import apply_ips
from sd_bootstrap import MODULE, RX_SIZE, END

TLS = 0x1FF82000
TITLE = '00040000000E5C00'


class Loader(Arm):
    def __init__(self, code, payload, failure=None):
        super().__init__(code)
        self.payload = payload
        self.failure = failure
        self.handles = set()
        self.mapped = self.protected = self.exited = False
        self.file_open = self.loaded = False
        self.operations = []
        self.cpu_speed = None

    def step(self):
        word = self.read(self.r[15])
        if word == 0xEE1D0F70:
            self.r[0] = TLS
            self.r[15] += 4
        elif word & 0xFF000000 == 0xEF000000:
            self.r[15] += 4
            self.svc(word & 0xFF)
        else:
            super().step()

    def string(self, address):
        out = bytearray()
        for i in range(256):
            c = self.read(address+i, 1)
            if not c:
                return out.decode()
            out.append(c)
        raise AssertionError('Unterminated path')

    def svc(self, number):
        r = self.r
        # A leaf SVC wrapper may push a single register, as libctru does;
        # the kernel switches stacks and only word alignment is relevant here.
        assert r[13] % 4 == 0, ('Unaligned SVC stack', hex(r[15]))
        self.operations.append(number)
        if number == 0x2D:
            assert self.string(r[1]) == 'srv:'
            if self.failure == 'connect':
                r[0] = 0xFFFFFFFF
            else:
                self.handles.add(0x810)
                r[0], r[1] = 0, 0x810
        elif number == 0x32:
            self.ipc(r[0])
        elif number == 0x23:
            assert r[0] in self.handles
            self.handles.remove(r[0])
            r[0] = 0
        elif number == 0x02:
            assert r[2] == MODULE
            r[0], r[1], r[2], r[3] = 0, MODULE, 0x08000000-MODULE, 0
            r[4] = int(self.failure == 'occupied')
        elif number == 0xA3:
            out, address, size, operation, permission = r[:5]
            assert size == END-MODULE
            if operation == 0x103:
                assert address == MODULE and permission == 3 and not self.mapped
                if self.failure == 'allocate':
                    r[0] = 0xFFFFFFFF
                else:
                    self.write(out, address)
                    self.mapped = True
                    r[0] = 0
            else:
                assert operation == 1 and self.mapped
                self.mapped = self.protected = False
                r[0] = 0
        elif number in (0x91, 0x93):
            assert r[:2] == [MODULE, RX_SIZE]
            assert self.mapped and self.loaded and not self.protected
            r[0] = 0
        elif number == 0x35:
            assert r[1] == 0xFFFF8001
            r[0],r[1] = (0xFFFFFFFF,0) if self.failure == 'pid' else (0,0x123)
        elif number == 0x33:
            assert r[1] == 0x123
            if self.failure == 'process':
                r[0] = 0xFFFFFFFF
            else:
                self.handles.add(0x444)
                r[0], r[1] = 0, 0x444
        elif number == 0x70:
            assert r[:6] == [0x444, MODULE, 0, RX_SIZE, 6, 5]
            assert self.operations.index(0x91) < self.operations.index(0x93)
            self.protected = self.failure != 'protect'
            r[0] = 0 if self.protected else 0xFFFFFFFF
        elif number == 0x03:
            self.exited = True
            r[15] = 0x100004
        else:
            raise AssertionError(('Unexpected SVC', hex(number)))

    def ipc(self, handle):
        assert handle in self.handles
        c = TLS+0x80
        command = self.read(c)
        result = 0
        if command == 0x10002:
            assert handle == 0x810 and self.read(c+4) == 0x20
            if self.failure == 'register': result = 0xFFFFFFFF
        elif command == 0x50100:
            name = bytes(self.read(c+4+i, 1) for i in range(self.read(c+12))).decode()
            assert self.read(c+16) == 1
            assert handle == 0x810 and name in ('fs:USER', 'ptm:sysm')
            out = 0x811 if name == 'fs:USER' else 0x813
            if self.failure == 'service' or (name == 'ptm:sysm' and self.failure == 'old3ds'):
                result = 0xFFFFFFFF
            else:
                self.handles.add(out)
                self.write(c+12, out)
        elif command == 0x8010002:
            assert handle == 0x811 and self.read(c+4) == 0x20
            if self.failure == 'initialize': result = 0xFFFFFFFF
        elif command == 0x8030204:
            assert handle == 0x811 and self.read(c+8) == 9
            assert [self.read(c+4*i) for i in (3,4,5,7,8)] == [1,1,3,1,0]
            name = self.string(self.read(c+48))
            assert name == f'/luma/titles/{TITLE}/options.dat'
            assert self.read(c+24) == len(name)+1
            if self.failure == 'missing': result = 0xFFFFFFFF
            else:
                self.file_open = True
                self.handles.add(0x812)
                self.write(c+12, 0x812)
        elif command == 0x80200C2:
            assert handle == 0x812 and self.file_open
            offset, high, size, descriptor, out = [self.read(c+4*i) for i in range(1,6)]
            assert high == 0 and descriptor == size<<4 | 12
            if offset:
                assert offset == 32 and out == MODULE and self.mapped and not self.protected
                self.loaded = True
            data = self.payload[offset:offset+size]
            if self.failure == 'short' and offset: data = data[:-1]
            for i, value in enumerate(data): self.write(out+i, value, 1)
            self.write(c+8, len(data))
        elif command == 0x8080000:
            assert handle == 0x812 and self.file_open
            if self.failure == 'close': result = 0xFFFFFFFF
            else: self.file_open = False
        elif command == 0x8180040:
            assert handle == 0x813 and self.protected
            self.cpu_speed = self.read(c+4)
            assert self.cpu_speed == 3
        else:
            raise AssertionError(('Unexpected IPC', hex(command)))
        self.write(c+4, result)
        self.r[0] = 0


def verify(dump, build):
    stock = (dump / 'exefs/code.bin').read_bytes()
    install = build / 'luma/titles' / TITLE
    code = apply_ips(stock, (install / 'code.ips').read_bytes())
    data = (install / 'options.dat').read_bytes()
    report = json.loads((build / 'manifest.json').read_text())
    assert len(code) == len(stock) and not (install / 'exheader.bin').exists()
    assert report['exheader_override'] is False
    # Sizing/version fields remain the update's real values. The package does
    # not provide anything for Luma to substitute during update selection.
    original = (dump / 'exheader.bin').read_bytes()
    assert struct.unpack_from('<H', original, 14)[0] == 1
    assert sorted(p.name for p in install.iterdir()) == ['code.ips', 'options.dat']
    module = (build / 'options.module').read_bytes()
    cases = ['connect','register','service','initialize','missing','occupied','allocate',
             'short','pid','process','protect','close','old3ds',None]
    for failure in cases:
        cpu = Loader(code, data, failure)
        saved = [0x11220000+i for i in range(13)]
        cpu.r[:13] = saved
        called = []
        def clear(m):
            assert m.r[:13] == saved and m.protected
            called.append(True)
        cpu.stubs[0x100024] = clear
        cpu.run(0x100000, stop=0x100004, limit=2000000)
        success = failure in (None, 'old3ds')
        assert cpu.exited != success and bool(called) == success, failure
        assert not cpu.handles, (failure, cpu.handles)
        assert cpu.mapped == success and cpu.protected == success
        if success:
            assert bytes(cpu.read(MODULE+i,1) for i in range(len(module))) == module
            assert all(cpu.read(a) == 0 for a in range(MODULE+RX_SIZE, END, 4))
            assert cpu.r[:13] == saved
            assert cpu.cpu_speed == (None if failure == 'old3ds' else 3)
    # Bad metadata must never map memory. A valid header with corrupt code
    # must release its allocation and must never make that code executable.
    for word in (0,1,2,3,4,5,7):
        broken = bytearray(data)
        struct.pack_into('<I',broken,word*4,0 if word != 7 else 1)
        cpu = Loader(code,bytes(broken));cpu.run(0x100000,stop=0x100004,limit=2000000)
        assert cpu.exited and not cpu.mapped and not cpu.handles and 0xA3 not in cpu.operations
    broken = bytearray(data);broken[-1] ^= 0x80
    cpu = Loader(code,bytes(broken));cpu.run(0x100000,stop=0x100004,limit=2000000)
    assert cpu.exited and not cpu.mapped and not cpu.handles and 0x70 not in cpu.operations
    # A base executable with the update IPS exits before reading or mapping.
    bad_code = bytearray(code);struct.pack_into('<I',bad_code,8,0xEB001B52)
    cpu = Loader(bytes(bad_code),data);cpu.run(0x100000,stop=0x100004)
    assert cpu.operations == [3] and cpu.exited
    result = dict(passed=True, filesystem_and_kernel_failure_cases=12,
                  metadata_and_corruption_cases=8, wrong_version_exits_before_loading=True,
                  module_loaded_from_sd=True, permissions_and_cache_order=True,
                  original_registers_and_exheader=True, missing_old3ds_cpu_service_tolerated=True,
                  real_console_tested=False)
    (build / 'sd-loader-checks.json').write_text(json.dumps(result,indent=2)+'\n')
    print('PASS: ExHeader-free SD loading, exact module/zero state, permissions, cache order, version/corruption guards and failure cleanup')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dump',type=Path,required=True)
    parser.add_argument('--build',type=Path,required=True)
    args = parser.parse_args()
    verify(args.dump,args.build)
