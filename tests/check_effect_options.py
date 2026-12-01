#!/usr/bin/env python3
"""Execute optional Ghosting/Bloom hooks against original EU instructions."""
import argparse,json,struct,sys
from pathlib import Path
from arm_subset import Arm
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from build_patch import apply_ips,branch

def bits(x):return struct.unpack('<I',struct.pack('<f',x))[0]
def verify(dump,build):
    report=json.loads((build/'manifest.json').read_text());syms=report['symbols']
    stock=(dump/'exefs/code.bin').read_bytes()
    code=apply_ips(stock,(build/'luma/titles/0004000000141C00/code.ips').read_bytes())
    for address,name in ((0x1dd068,'smt_ghosting_uv'),(0x108300,'smt_bloom_left'),(0x1084f0,'smt_bloom_right')):
        assert struct.unpack_from('<I',code,address-0x100000)[0]==branch(address,syms[name])
    cases=[]
    for flags in range(4):
        for x,y in ((0,0),(.125,.25),(-.5,1.25)):
            a,b=Arm(stock),Arm(code)
            for cpu in (a,b):
                cpu.r[:13]=list(range(13));cpu.r[4]=0x900000
                cpu.fp[:]=[bits(2)]*32
                cpu.fp[0:7]=[bits(v) for v in (x,y,9,1,1,8,0)]
                cpu.n,cpu.z,cpu.c,cpu.v=True,False,True,True
            b.write(0x4eff80,flags)
            a.run(0x1dd068,stop=0x1dd07c);b.run(0x1dd068,stop=0x1dd07c)
            assert b.r[:13]==a.r[:13] and b.r[13]==a.r[13]
            assert (b.n,b.z,b.c,b.v)==(a.n,a.z,a.c,a.v)
            expected=a.fp[:]
            if flags&1:
                expected[2]=expected[5]=bits(0);expected[0]=expected[1]=bits(1)
            assert b.fp==expected,(flags,x,y,b.fp[:7],expected[:7])
            cases.append((flags,x,y))
        for entry in (0x108300,0x1084f0):
            cpu=Arm(code);cpu.write(0x4eff80,flags)
            saved=cpu.r[:13]=list(range(13));cpu.n,cpu.z,cpu.c,cpu.v=True,False,True,True
            if flags&2:
                assert cpu.run(entry)==0
                assert cpu.r[1:13]==saved[1:13] and cpu.r[13]==0x10000000
            else:
                cpu.run(entry,stop=entry+4)
                assert cpu.r[:13]==saved and cpu.r[13]==0x10000000-32
                assert [cpu.read(cpu.r[13]+i*4) for i in range(8)]==saved[4:11]+[entry+4]
            assert (cpu.n,cpu.z,cpu.c,cpu.v)==(True,False,True,True)
    return dict(passed=True,ghost_uv_cases=cases,independent_switches=True,
                original_operations_restored=True,bloom_both_eyes=True,
                limitation='Native instruction/register checks; GPU appearance requires console testing')
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--dump',type=Path,default=(Path(__file__).resolve().parents[1]/'local/game'));p.add_argument('--build',type=Path,required=True)
    a=p.parse_args();report=verify(a.dump,a.build)
    (a.build/'effect-options-checks.json').write_text(json.dumps(report,indent=2)+'\n')
    print('PASS: independent Ghosting/Bloom switches, original operations, both bloom eyes and register/flag preservation')
