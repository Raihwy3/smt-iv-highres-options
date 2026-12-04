#!/usr/bin/env python3
"""Execute real preference code and its FS IPC packets with a modeled SD file."""
import argparse,json,struct,sys
from pathlib import Path
from arm_subset import Arm
from check_burroughs import read_string,put_bytes
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from build_patch import apply_ips
STATE=0x500700

def verify(dump,build):
    report=json.loads((build/'manifest.json').read_text());syms=report['symbols']
    code=apply_ips((dump/'exefs/code.bin').read_bytes(),(build/'luma/titles/0004000000141C00/code.ips').read_bytes())
    class SD(Arm):
        def __init__(self,disk=None,has_dir=True):
            super().__init__(code);self.disk=disk;self.handles=set();self.writes=0;self.requests=0;self.fail=None;self.applied=[]
            self.has_dir=has_dir;self.dirs=[];self.archive_open=False
            self.stubs[syms['smt_ipc_buffer']]=lambda cpu:cpu.r.__setitem__(0,0x8e0000)
            self.stubs[syms['smt_ipc_connect']]=self.connect
            self.stubs[syms['smt_ipc_send']]=self.send
            self.stubs[syms['smt_ipc_close']]=self.close
            self.stubs[syms['smt_renderer_apply']]=self.apply
        def connect(self,cpu):
            assert read_string(cpu,cpu.r[1])=='srv:'
            if self.fail=='connect':cpu.r[0]=0xffffffff;return
            self.handles.add(0x810);cpu.write(cpu.r[0],0x810);cpu.r[0]=0
        def close(self,cpu):
            assert cpu.r[0] in self.handles;self.handles.remove(cpu.r[0])
        def apply(self,cpu):
            self.applied.append(cpu.r[0]);cpu.write(0x4eff00,cpu.r[0]);cpu.r[0]=1
        def send(self,cpu):
            self.requests+=1;c=0x8e0000;h=cpu.r[0];cmd=cpu.read(c)
            assert h in self.handles
            result=0;extra=None
            if cmd==0x10002:assert h==0x810
            elif cmd==0x50100:
                assert h==0x810 and cpu.read(c+4)==0x553a7366 and cpu.read(c+8)==0x524553
                assert cpu.read(c+12)==7
                self.handles.add(0x811);cpu.write(c+12,0x811)
            elif cmd==0x8010002:assert h==0x811 and cpu.read(c+4)==0x20
            elif cmd==0x8030204:
                assert h==0x811
                assert [cpu.read(c+4*i) for i in range(1,6)]==[0,9,1,1,3]
                path=read_string(cpu,cpu.read(c+48))
                assert path=='/luma/titles/0004000000141C00/settings.dat'
                assert cpu.read(c+24)==len(path)+1 and cpu.read(c+44)==((len(path)+1)<<14)|2
                flags=cpu.read(c+28);assert flags in (1,6)
                if (flags==1 and self.disk is None) or self.fail=='write' or (flags==6 and not self.has_dir):result=0xffffffff
                else:self.handles.add(0x812);cpu.write(c+12,0x812)
            elif cmd==0x80c00c2:
                assert h==0x811 and [cpu.read(c+4*i) for i in range(1,4)]==[9,1,1] and cpu.read(c+16)==((1<<14)|2)
                self.archive_open=True;cpu.write(c+8,0x11223344);cpu.write(c+12,0x55667788)
            elif cmd==0x8090182:
                assert h==0x811 and self.archive_open and cpu.read(c+4)==0
                assert cpu.read(c+8)==0x11223344 and cpu.read(c+12)==0x55667788 and cpu.read(c+16)==3 and cpu.read(c+24)==0
                dpath=read_string(cpu,cpu.read(c+32))
                assert cpu.read(c+20)==len(dpath)+1 and cpu.read(c+28)==((len(dpath)+1)<<14)|2
                self.dirs.append(dpath)
                if dpath=='/luma/titles/0004000000141C00':self.has_dir=True
            elif cmd==0x80e0080:
                assert h==0x811 and self.archive_open and cpu.read(c+4)==0x11223344 and cpu.read(c+8)==0x55667788
                self.archive_open=False
            elif cmd in (0x80200c2,0x8030102):
                assert h==0x812 and cpu.read(c+4)==cpu.read(c+8)==0 and cpu.read(c+12)==28
                writing=cmd==0x8030102
                if writing:
                    assert cpu.read(c+16)==1 and cpu.read(c+20)==(28<<4)|10
                    p=cpu.read(c+24);self.disk=bytes(cpu.read(p+i,1) for i in range(28));self.writes+=1;extra=28
                else:
                    assert cpu.read(c+16)==(28<<4)|12
                    put_bytes(cpu,cpu.read(c+20),self.disk[:28]);extra=min(28,len(self.disk))
            elif cmd==0x8080000:assert h==0x812
            else:raise AssertionError(hex(cmd))
            cpu.write(c+4,result)
            if extra is not None:cpu.write(c+8,extra)
            cpu.r[0]=0
        def poll(self):self.run(syms['smt_preferences_poll'],limit=100000)
        def flush(self):self.run(syms['smt_preferences_flush'],limit=100000)
    m=SD();m.poll();assert m.read(STATE)==1 and m.disk is None and not m.handles
    m.write(0x4eff00,4);m.write(0x4eff30,150);m.write(0x4eff84,1);m.write(0x4eff80,3)
    for i,n in enumerate((2,2,2,7,4,5,2,4,4)):m.write(0x4eff90+4*i,(i+1)%n)
    desired=[m.read(0x4eff90+4*i) for i in range(9)]
    for _ in range(31):m.poll()
    assert m.writes==1 and len(m.disk)==28 and not m.handles
    saved=m.disk
    # Cold process: preferences restore through the actual input-frame hook,
    # including display application before any Settings menu is opened.
    n=SD(saved);n.stubs[0x11c5ec]=lambda cpu:cpu.r.__setitem__(0,0x1234)
    n.stubs[syms['smt_cstick_poll']]=lambda cpu:None
    assert n.run(syms['smt_input_frame'])==0x1234
    assert n.applied==[4] and n.read(0x4eff30)==150 and n.read(0x4eff84)==1 and n.read(0x4eff80)==3
    assert [n.read(0x4eff90+4*i) for i in range(9)]==desired and not n.handles
    requests=n.requests
    for _ in range(40):n.poll()
    assert n.requests==requests and not n.writes
    n.write(0x4eff30,200);n.flush();assert n.writes==1 and not n.handles
    # Damaged, truncated, future-version and out-of-range records must leave
    # defaults intact rather than apply partial preferences or touch saves.
    def hash_record(raw):
        h=2166136261
        for b in raw[:24]:h=((h^b)*16777619)&0xffffffff
        struct.pack_into('<I',raw,24,h);return bytes(raw)
    bad=bytearray(saved);bad[8]=255
    future=bytearray(saved);struct.pack_into('<I',future,4,2)
    corrupt=bytearray(saved);corrupt[11]^=1
    for data in (saved[:13],bytes(corrupt),hash_record(bad),hash_record(future)):
        q=SD(data);q.poll();assert q.read(0x4eff00)==q.read(0x4eff30)==0 and not q.applied and not q.handles
    n.write(0x4eff30,75);n.fail='write';n.flush();assert n.writes==1 and n.read(STATE+4)==300 and not n.handles
    n.fail=None;n.flush();assert n.writes==2 and n.read(STATE+4)==0 and not n.handles
    q=SD();q.fail='connect';q.poll();assert q.read(STATE)==0 and q.read(STATE+4)==300 and not q.handles
    # Emulator scenario: /luma/titles/<TITLE_ID> does not exist yet on virtual SDMC.
    e=SD(has_dir=False);e.poll();assert e.read(STATE)==1 and not e.dirs
    e.write(0x4eff30,125);e.flush()
    assert e.dirs==['/luma','/luma/titles','/luma/titles/0004000000141C00'] and not e.archive_open
    assert e.writes==1 and e.disk is not None and not e.handles
    return dict(passed=True,cold_start_restore=True,all_graphics_and_controls=True,coalesced_auto_save=True,
                immediate_flush=True,original_saves_untouched=True,corrupt_record_defaults=True,io_failure_retry=True,
                fs_ipc_packets_checked=True,handles_closed=True,
                limitation='FS server and SD storage modeled; actual SD writes and restart restore still require console validation')
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--dump',type=Path,default=(Path(__file__).resolve().parents[1]/'local/game'));p.add_argument('--build',type=Path,required=True)
    a=p.parse_args();r=verify(a.dump,a.build);(a.build/'preferences-checks.json').write_text(json.dumps(r,indent=2)+'\n')
    print('PASS: preference FS IPC, cold-start restore, every graphics/control field, autosave, corruption and failure recovery')
