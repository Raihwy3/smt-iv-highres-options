"""Small fail-closed A32 executor for native integer builder checks.

Not a 3DS/GPU emulator. External calls must be explicitly stubbed by the test.
VFP supports raw single-register loads/stores and finite F32 add/divide checks.
The exclusive monitor and CP15 drain-write-buffer instruction are modeled only
for single-threaded queue publication checks, without CPU/cache/GPU timing.
"""
import math
import struct
MASK = 0xFFFFFFFF


def signed(value):
    return value if value < 0x80000000 else value - 0x100000000


class Arm:
    def __init__(self, code):
        self.code = code
        self.mem = {}
        self.r = [0] * 16
        self.fp = [0] * 32
        self.fp_flags = None
        self.n = self.z = self.c = self.v = False
        self.stubs = {}
        self.steps = 0
        self.exclusive_address = None
        self.exclusive_failures = 0
        self.barriers = 0

    def read(self, address, size=4):
        def byte(a):
            if a in self.mem:
                return self.mem[a]
            if 0x100000 <= a < 0x100000 + len(self.code):
                return self.code[a - 0x100000]
            return 0
        return sum(byte(address + i) << (8 * i) for i in range(size))

    def write(self, address, value, size=4):
        for i in range(size):
            self.mem[address + i] = (value >> (i * 8)) & 255

    def condition(self, code):
        return [self.z, not self.z, self.c, not self.c, self.n, not self.n,
                self.v, not self.v, self.c and not self.z, not self.c or self.z,
                self.n == self.v, self.n != self.v, not self.z and self.n == self.v,
                self.z or self.n != self.v, True, False][code]

    def run(self, entry, registers=(), stack=(), stop=0x70000000, limit=20000):
        self.r[:len(registers)] = registers
        self.r[13] = 0x10000000
        self.r[14] = stop
        self.r[15] = entry
        for i, word in enumerate(stack):
            self.write(self.r[13] + 4 * i, word)
        for _ in range(limit):
            pc = self.r[15]
            if pc == stop:
                return self.r[0]
            if pc in self.stubs:
                self.stubs[pc](self)
                self.r[15] = self.r[14]
                continue
            self.step()
        raise AssertionError(f'ARM execution did not return; pc={self.r[15]:x}')

    def step(self):
        pc = self.r[15]
        word = self.read(pc)
        self.r[15] = pc + 4
        self.steps += 1
        if not self.condition(word >> 28):
            return

        def reg(index):
            return pc + 8 if index == 15 else self.r[index]

        # Exact CPSR flag save/restore forms used by the look-speed hooks.
        if word & 0x0fff0fff == 0x010f0000:
            self.r[(word>>12)&15]=(int(self.n)<<31)|(int(self.z)<<30)|(int(self.c)<<29)|(int(self.v)<<28)
            return
        if word & 0x0ffffff0 == 0x0128f000:
            flags=reg(word&15)
            self.n,self.z,self.c,self.v=[bool(flags & (1<<bit)) for bit in (31,30,29,28)]
            return

        # CLZ overlaps the broad data-processing encoding class. Decode it
        # first; interpreting it as CMN silently corrupts boolean results.
        if word & 0x0FFF0FF0 == 0x016F0F10:
            self.r[(word >> 12) & 15] = 32 - reg(word & 15).bit_length()
            return

        def shift(value, kind, amount, by_register=False):
            if by_register and amount == 0:
                return value, self.c
            if kind == 0:
                if amount == 0:
                    return value, self.c
                return (value << amount) & MASK, bool(value & (1 << (32 - amount))) if amount <= 32 else False
            if kind in (1, 2):
                amount = amount or 32
                result = value >> amount if kind == 1 else signed(value) >> amount
                carry = bool(value & (1 << (amount - 1))) if amount <= 32 else kind == 2 and bool(value >> 31)
                return result & MASK, carry
            if not amount and not by_register:
                return (int(self.c) << 31) | (value >> 1), bool(value & 1)
            amount %= 32
            result = ((value >> amount) | (value << (32 - amount))) & MASK if amount else value
            return result, bool(result >> 31)

        if word & 0x0FFFFFF0 in (0x012FFF10, 0x012FFF30):
            target = reg(word & 15)
            if word & 0x20:
                self.r[14] = pc + 4
            assert not target & 1, 'Thumb execution is unsupported'
            self.r[15] = target
        elif word & 0x0FFFFFFF == 0x0320F000:
            pass
        elif word & 0x0FF00FFF == 0x01900F9F:
            # LDREX Rt,[Rn], single-threaded exclusive reservation.
            address = reg(word >> 16 & 15)
            assert address % 4 == 0
            self.exclusive_address = address
            self.r[word >> 12 & 15] = self.read(address)
        elif word & 0x0FF00FF0 == 0x01800F90:
            # STREX Rd,Rt,[Rn]. Optional failed reservations exercise retries.
            address = reg(word >> 16 & 15)
            value = reg(word & 15)
            success = self.exclusive_address == address
            if self.exclusive_failures:
                self.exclusive_failures -= 1
                success = False
            if success:
                self.write(address, value)
            self.r[word >> 12 & 15] = 0 if success else 1
            self.exclusive_address = None
        elif word & 0x0FFF0FFF == 0x0E070F9A:
            # MCR p15,0,Rt,c7,c10,4: drain write buffer. Record, no timing.
            self.barriers += 1
        elif word & 0x0E000000 == 0x0A000000:
            delta = word & 0xFFFFFF
            if delta & 0x800000:
                delta -= 1 << 24
            if word & (1 << 24):
                self.r[14] = pc + 4
            self.r[15] = pc + 8 + 4 * delta
        elif word & 0x0E000000 == 0x08000000:
            ids = [i for i in range(16) if word & (1 << i)]
            rn = word >> 16 & 15
            base = reg(rn)
            up, pre = bool(word & 0x800000), bool(word & 0x1000000)
            start = base + (4 if pre else 0) if up else base - 4 * len(ids) + (0 if pre else 4)
            values = [reg(i) for i in ids]
            for j, i in enumerate(ids):
                if word & 0x100000:
                    self.r[i] = self.read(start + j * 4)
                else:
                    self.write(start + j * 4, values[j])
            if word & 0x200000:
                self.r[rn] = (base + (4 * len(ids) if up else -4 * len(ids))) & MASK
        elif word & 0x0FC000F0 == 0x00800090:
            # UMULL/UMLAL used by the native graphics startup clock setup.
            lo, hi = word >> 12 & 15, word >> 16 & 15
            result = reg(word & 15) * reg(word >> 8 & 15)
            if word & 0x200000:
                result += reg(lo) | (reg(hi) << 32)
            result &= (1 << 64) - 1
            self.r[lo], self.r[hi] = result & MASK, result >> 32
            if word & 0x100000:
                self.n, self.z = bool(result >> 63), result == 0
        elif word & 0x0FC000F0 == 0x00000090:
            acc = reg(word >> 12 & 15) if word & 0x200000 else 0
            result = (reg(word & 15) * reg(word >> 8 & 15) + acc) & MASK
            self.r[word >> 16 & 15] = result
            if word & 0x100000:
                self.n, self.z = bool(result >> 31), result == 0
        elif word & 0x0FF000F0 == 0x01000080:
            # SMLABB: signed bottom halfwords plus signed accumulator.
            # NZCV are preserved; Q overflow is outside this subset.
            assert word & 0x60 == 0, 'Only bottom-half SMLA is supported'
            left, right = reg(word & 15) & 0xFFFF, reg(word >> 8 & 15) & 0xFFFF
            left -= 0x10000 if left & 0x8000 else 0
            right -= 0x10000 if right & 0x8000 else 0
            result = left * right + signed(reg(word >> 12 & 15))
            assert -(1 << 31) <= result < (1 << 31), 'SMLABB Q overflow is unsupported'
            self.r[word >> 16 & 15] = result & MASK
        elif word & 0x0FF000F0 == 0x01600080:
            # SMULBB: signed low halfwords; no flags are changed.
            assert word & 0x60 == 0, 'Only bottom-half SMUL is supported'
            left, right = reg(word & 15) & 0xFFFF, reg(word >> 8 & 15) & 0xFFFF
            left -= 0x10000 if left & 0x8000 else 0
            right -= 0x10000 if right & 0x8000 else 0
            self.r[word >> 16 & 15] = (left * right) & MASK
        elif word & 0x0FB00FF0 in (0x06A00070, 0x06B00070):
            # SXTB / SXTH, no rotate form used by the checked routines.
            assert word & 0xC00 == 0
            bits = 16 if word & 0x100000 else 8
            value = reg(word & 15) & ((1 << bits) - 1)
            if value & (1 << (bits - 1)):
                value -= 1 << bits
            self.r[word >> 12 & 15] = value & MASK
        elif word & 0x0FFF0FF0 == 0x06FF0070:
            self.r[word >> 12 & 15] = reg(word & 15) & 0xFFFF
        elif word & 0x0FF000F0 == 0x00C00090:
            # SMULL without accumulation or flag updates. The native sprite
            # lookup uses the high half for signed division by 1000.
            hi, lo = word >> 16 & 15, word >> 12 & 15
            assert hi != lo and hi != 15 and lo != 15
            result = signed(reg(word & 15)) * signed(reg(word >> 8 & 15))
            self.r[lo], self.r[hi] = result & MASK, (result >> 32) & MASK
        elif word & 0x0E000090 == 0x00000090:
            rn, rd = word >> 16 & 15, word >> 12 & 15
            delta = ((word >> 4) & 0xF0) | (word & 15) if word & 0x400000 else reg(word & 15)
            delta *= 1 if word & 0x800000 else -1
            base = reg(rn)
            address = base + delta if word & 0x1000000 else base
            kind = word >> 5 & 3
            if word & 0x100000:
                size = 1 if kind == 2 else 2
                value = self.read(address, size)
                if kind in (2, 3) and value & (1 << (size * 8 - 1)):
                    value -= 1 << (size * 8)
                self.r[rd] = value & MASK
            elif kind == 1:
                self.write(address, reg(rd), 2)
            elif kind == 2:
                self.r[rd], self.r[rd + 1] = self.read(address), self.read(address + 4)
            elif kind == 3:
                self.write(address, reg(rd))
                self.write(address + 4, reg(rd + 1))
            else:
                raise AssertionError((hex(pc), hex(word)))
            if not word & 0x1000000 or word & 0x200000:
                self.r[rn] = (base + delta) & MASK
        elif word & 0x0FBF0F00 in (0x0D2D0B00, 0x0CBD0B00):
            # VPUSH/VPOP of complete double registers, as raw paired singles.
            first = ((word >> 12 & 15) + (word >> 22 & 1)*16)*2
            count = word & 255
            assert count % 2 == 0 and 0 < count and first+count <= len(self.fp)
            popping = bool(word & 0x100000)
            base = self.r[13] if popping else self.r[13]-count*4
            for i in range(count):
                if popping:
                    self.fp[first+i] = self.read(base+i*4)
                else:
                    self.write(base+i*4,self.fp[first+i])
            self.r[13] = base+count*4 if popping else base
        elif word & 0x0F800F00 == 0x0C800A00:
            # Increment-after VLDM/VSTM single registers, raw bit transfers.
            first = (word >> 12 & 15) * 2 + (word >> 22 & 1)
            count = word & 255
            assert 0 < count <= 32 and first + count <= 32
            rn = word >> 16 & 15
            base = reg(rn)
            for i in range(count):
                if word & 0x100000:
                    self.fp[first + i] = self.read(base + i * 4)
                else:
                    self.write(base + i * 4, self.fp[first + i])
            if word & 0x200000:
                self.r[rn] = (base + count * 4) & MASK
        elif word & 0x0FE00F7F == 0x0E000A10:
            # VMOV between a core register and one raw single register.
            single = (word >> 16 & 15) * 2 + (word >> 7 & 1)
            core = word >> 12 & 15
            if word & 0x100000:
                self.r[core] = self.fp[single]
            else:
                self.fp[single] = reg(core)
        elif word & 0x0FFFFFFF == 0x0EF1FA10:
            # VMRS APSR_nzcv,FPSCR after a modeled finite comparison.
            assert self.fp_flags is not None
            self.n,self.z,self.c,self.v = self.fp_flags
        elif word & 0x0FBF0F50 in (0x0EB40A40,0x0EB50A40):
            # VCMP/VCMPE.F32 registers or zero; finite values only.
            left = (word >> 12 & 15) * 2 + (word >> 22 & 1)
            right = (word & 15) * 2 + (word >> 5 & 1)
            a,b = [struct.unpack('<f',struct.pack('<I',self.fp[i]))[0] for i in (left,right)]
            if word & 0x10000:b=0.0
            assert math.isfinite(a) and math.isfinite(b)
            self.fp_flags = (a < b,a == b,a >= b,False)
        elif word & 0x0FBF0FD0 == 0x0EB10AC0:
            # VSQRT.F32, finite nonnegative camera distances.
            dst = (word >> 12 & 15) * 2 + (word >> 22 & 1)
            src = (word & 15) * 2 + (word >> 5 & 1)
            value = struct.unpack('<f',struct.pack('<I',self.fp[src]))[0]
            assert math.isfinite(value) and value >= 0
            self.fp[dst] = struct.unpack('<I',struct.pack('<f',math.sqrt(value)))[0]
        elif word & 0x0FBF0FD0 == 0x0EB10A40:
            # VNEG.F32, including the sign of zero.
            dst = (word >> 12 & 15) * 2 + (word >> 22 & 1)
            src = (word & 15) * 2 + (word >> 5 & 1)
            self.fp[dst] = self.fp[src] ^ 0x80000000
        elif word & 0x0FBF0FD0 in (0x0EB80AC0,0x0EB80A40):
            # VCVT.F32.S32/U32 for exact integer UI coordinates.
            dst = (word >> 12 & 15) * 2 + (word >> 22 & 1)
            src = (word & 15) * 2 + (word >> 5 & 1)
            value = signed(self.fp[src]) if word & 0x80 else self.fp[src]
            assert -(1 << 24) <= value <= 1 << 24, 'Only exact UI coordinate conversions are supported'
            self.fp[dst] = struct.unpack('<I', struct.pack('<f', float(value)))[0]
        elif word & 0x0FBF0FD0 == 0x0EB00A40:
            # VMOV.F32 between single registers: preserve raw bits.
            dst = (word >> 12 & 15) * 2 + (word >> 22 & 1)
            src = (word & 15) * 2 + (word >> 5 & 1)
            self.fp[dst] = self.fp[src]
        elif word & 0x0FB00E50 in (0x0E000A00,0x0E000A40,0x0E100A00,0x0E100A40):
            # VMLA/VMLS/VNMLA/VNMLS.F32, non-fused VFPv2 rounding.
            dst = (word >> 12 & 15) * 2 + (word >> 22 & 1)
            left = (word >> 16 & 15) * 2 + (word >> 7 & 1)
            right = (word & 15) * 2 + (word >> 5 & 1)
            values=[struct.unpack('<f',struct.pack('<I',self.fp[i]))[0] for i in (dst,left,right)]
            assert all(math.isfinite(x) for x in values)
            product=struct.unpack('<f',struct.pack('<f',values[1]*values[2]))[0]
            if word & 0x40:product=-product
            accumulator=-values[0] if word & 0x100000 else values[0]
            self.fp[dst]=struct.unpack('<I',struct.pack('<f',accumulator+product))[0]
        elif word & 0x0FB00E50 in (0x0E800A00, 0x0E300A00, 0x0E300A40, 0x0E200A00):
            dst = (word >> 12 & 15) * 2 + (word >> 22 & 1)
            left = (word >> 16 & 15) * 2 + (word >> 7 & 1)
            right = (word & 15) * 2 + (word >> 5 & 1)
            a = struct.unpack('<f', struct.pack('<I', self.fp[left]))[0]
            b = struct.unpack('<f', struct.pack('<I', self.fp[right]))[0]
            assert math.isfinite(a) and math.isfinite(b)
            operation = word & 0x0FB00E50
            result = a / b if operation == 0x0E800A00 else a * b if operation == 0x0E200A00 else a - b if operation == 0x0E300A40 else a + b
            assert math.isfinite(result)
            self.fp[dst] = struct.unpack('<I', struct.pack('<f', result))[0]
        elif word & 0x0F200F00 == 0x0D000A00:
            # VLDR/VSTR single precision raw bit patterns.
            index = (word >> 12 & 15) * 2 + (word >> 22 & 1)
            address = reg(word >> 16 & 15) + (word & 255) * (4 if word & 0x800000 else -4)
            if word & 0x100000:
                self.fp[index] = self.read(address)
            else:
                self.write(address, self.fp[index])
        elif word & 0x0C000000 == 0x04000000:
            rn, rd = word >> 16 & 15, word >> 12 & 15
            if word & 0x2000000:
                assert not word & 0x10
                delta, _ = shift(reg(word & 15), word >> 5 & 3, word >> 7 & 31)
            else:
                delta = word & 4095
            delta *= 1 if word & 0x800000 else -1
            base = reg(rn)
            address = base + delta if word & 0x1000000 else base
            size = 1 if word & 0x400000 else 4
            if word & 0x100000:
                self.r[rd] = self.read(address, size)
            else:
                self.write(address, reg(rd), size)
            if not word & 0x1000000 or word & 0x200000:
                self.r[rn] = (base + delta) & MASK
        elif word & 0x0C000000 == 0:
            if word & 0x2000000:
                value, rotation = word & 255, (word >> 8 & 15) * 2
                b = ((value >> rotation) | (value << (32 - rotation))) & MASK if rotation else value
                carry = bool(b >> 31) if rotation else self.c
            else:
                by_register = bool(word & 0x10)
                amount = (reg(word >> 8 & 15) & 255) if by_register else word >> 7 & 31
                b, carry = shift(reg(word & 15), word >> 5 & 3, amount, by_register)
            op, rd, a = word >> 21 & 15, word >> 12 & 15, reg(word >> 16 & 15)
            if op in (0, 8): result = a & b
            elif op == 1: result = a ^ b
            elif op in (2, 10): result = a - b
            elif op == 3: result = b - a
            elif op in (4, 11): result = a + b
            elif op == 5: result = a + b + int(self.c)
            elif op == 6:
                signed_full = signed(a) - signed(b) - int(not self.c)
                result = a - b - int(not self.c)
            elif op == 12: result = a | b
            elif op == 13: result = b
            elif op == 14: result = a & ~b
            elif op == 15: result = ~b
            else: raise AssertionError((hex(pc), hex(word)))
            full, result = result, result & MASK
            if op in (8, 10, 11) or word & 0x100000:
                self.n, self.z = bool(result >> 31), result == 0
                if op in (2, 10):
                    self.c, self.v = a >= b, bool((a ^ b) & (a ^ result) & 0x80000000)
                elif op == 6:
                    self.c, self.v = full >= 0, not -(1 << 31) <= signed_full < (1 << 31)
                elif op == 3:
                    self.c, self.v = b >= a, bool((b ^ a) & (b ^ result) & 0x80000000)
                elif op in (4, 5, 11):
                    self.c, self.v = full > MASK, bool(~(a ^ b) & (a ^ result) & 0x80000000)
                else:
                    self.c = carry
            if op not in (8, 10, 11):
                self.r[rd] = result
        else:
            raise AssertionError(f'Unsupported ARM instruction {word:08x} at {pc:08x}')
