#!/usr/bin/env python3
"""Execute native C-stick code with explicit kernel/IPC responses, no GPU.

Checks protocol and register contracts rather than claiming hardware coverage.
"""
import argparse
import json
from pathlib import Path
import struct
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from build_patch import apply_ips,branch
from arm_subset import Arm,signed

ROOT=Path(__file__).resolve().parents[1]
STATE=0x4eff10
SHARED=0x13fff000
TLS=0x1ff82000
CMD=TLS+0x80
ERR=0xd8e007f7

class KernelArm(Arm):
    def __init__(self,code,fail=None,rx_size=None):
        super().__init__(code)
        self.fail=fail;self.calls=[];self.closed=[];self.protected=False
        self.mapped=False;self.initialized=False;self.exited=False
        self.rx_size=rx_size or len(code)+0x100000-0x4f1000
        self.now=268123480*10
        self.open_handles=set()
        self.stubs[0x11c5ec]=lambda cpu: cpu.r.__setitem__(0,0x1234)
    def step(self):
        pc=self.r[15];word=self.read(pc)
        if word==0xee1d0f70:
            self.r[0]=TLS;self.r[15]+=4;return
        if word>>24==0xef:
            self.r[15]+=4;self.svc(word&0xffffff);return
        super().step()
    def svc(self,n):
        r=self.r;self.calls.append(n)
        assert r[13]%8==0,(hex(r[15]),'unaligned kernel stack')
        if n==0x35:
            assert r[1]==0xffff8001
            r[0],r[1]=(ERR,0) if self.fail=='pid' else (0,39)
        elif n==0x33:
            assert r[1]==39
            r[0],r[1]=(ERR,0) if self.fail=='open' else (0,0x123)
            if not r[0]:self.open_handles.add(0x123)
        elif n==0x70:
            assert r[:6]==[0x123,0x4f1000,0,self.rx_size,6,5],r[:6]
            r[0]=ERR if self.fail=='protect' else 0
            self.protected=not r[0]
        elif n==0x23:
            assert r[0] in self.open_handles,('invalid close',r[0],self.open_handles)
            self.open_handles.remove(r[0]);self.closed.append(r[0]);r[0]=0
        elif n==0x03:
            self.exited=True;self.r[15]=0x100004
        elif n==0x2d:
            name=bytes(self.read(r[1]+i,1) for i in range(5))
            assert name==b'srv:\0'
            r[0],r[1]=(ERR,0xdead) if self.fail=='connect' else (0,0x101)
            if not r[0]:self.open_handles.add(0x101)
        elif n==0x32:
            handle=r[0];cmd=self.read(CMD)
            assert handle in self.open_handles
            if handle==0x101:
                if cmd==0x10002:
                    assert self.read(CMD+4)==0x20
                    failure=self.fail=='register'
                else:
                    assert cmd==0x50100
                    name=bytes(self.read(CMD+4+i,1) for i in range(8))
                    assert self.read(CMD+16)==1,'GetServiceHandle must not block'
                    if name==b'ir:rst\0\0':
                        assert self.read(CMD+12)==6
                        failure=self.fail=='service'
                        if not failure:
                            self.write(CMD+12,0x102);self.open_handles.add(0x102)
                    elif name==b'hid:USER':
                        assert self.read(CMD+12)==8
                        failure=False
                        self.write(CMD+12,0x202);self.open_handles.add(0x202)
                    else:
                        raise AssertionError(('service',name))
            elif handle==0x202:
                if cmd==0xa0000:
                    self.write(CMD+12,0x203);self.open_handles.add(0x203)
                    for i in range(5):
                        self.write(CMD+16+i*4,0x210+i);self.open_handles.add(0x210+i)
                    failure=False
                elif cmd==0x130000:
                    self.gyro_enabled=True;failure=False
                elif cmd==0x140000:
                    assert getattr(self,'gyro_enabled',False)
                    self.gyro_enabled=False;failure=False
                else:raise AssertionError(('hid cmd',hex(cmd)))
            elif handle==0x102:
                if cmd==0x10000:
                    failure=self.fail=='handles'
                    if not failure:
                        self.write(CMD+12,0x103);self.write(CMD+16,0x104)
                        self.open_handles.update((0x103,0x104))
                elif cmd==0x20080:
                    assert self.read(CMD+4)==10 and self.read(CMD+8)==0
                    failure=self.fail=='initialize'
                    self.initialized=not failure
                else:
                    assert cmd==0x30000 and self.initialized
                    self.initialized=False;failure=False
            else:raise AssertionError(('IPC handle',handle))
            transport=self.fail=='transport'
            r[0]=ERR if transport else 0
            self.write(CMD+4,ERR if failure else 0)
        elif n==0x02:
            assert r[2] in (SHARED,0x13ffe000)
            addr=r[2]
            r[0]=ERR if (addr==SHARED and self.fail=='query') else 0
            r[1:6]=[addr,4096,0,1 if (addr==SHARED and self.fail=='occupied') else 0,0]
        elif n==0x1f:
            if r[0]==0x103:
                assert r[:4]==[0x103,SHARED,1,0x10000000]
                r[0]=ERR if self.fail=='map' else 0
                self.mapped=not r[0]
            else:
                assert r[:4]==[0x203,0x13ffe000,1,0x10000000]
                r[0]=0;self.gyro_mapped=True
        elif n==0x20:
            if r[0]==0x103:
                assert r[:2]==[0x103,SHARED] and self.mapped
                self.mapped=False;r[0]=0
            else:
                assert r[:2]==[0x203,0x13ffe000] and getattr(self,'gyro_mapped',False)
                self.gyro_mapped=False;r[0]=0
        elif n==0x28:
            r[0],r[1]=self.now&0xffffffff,self.now>>32
        else:raise AssertionError(('unexpected SVC',hex(n)))
    def sample(self,x,index=1,age=10000,keys=0):
        t=self.now-age
        self.write(SHARED,t&0xffffffff);self.write(SHARED+4,t>>32)
        self.write(SHARED+8,(t-1000)&0xffffffff);self.write(SHARED+12,(t-1000)>>32)
        self.write(SHARED+16,index)
        self.write(SHARED+24+index*16,keys)
        self.write(SHARED+36+index*16,x&0xffff)


def verify(build,dump):
    manifest=json.loads((build/'manifest.json').read_text());syms=manifest['symbols']
    stock=((dump/'exefs/code.bin')).read_bytes()
    patch=(build/'luma/titles/0004000000141C00/code.ips').read_bytes()
    code=apply_ips(stock,patch)
    header=(build/'luma/titles/0004000000141C00/exheader.bin').read_bytes()
    original=((dump/'exheader.bin')).read_bytes()
    rx_size=manifest.get("extension_rx_bytes",0x1000)
    image_end=int(manifest.get('extension_image_end',hex(0x4f1000+rx_size)),16)
    image_size=image_end-0x4f1000
    assert len(code)==image_end-0x100000 and len(header)==len(original)
    assert header[:0x34]==original[:0x34]
    assert struct.unpack_from('<3I',header,0x34)==((0xc6000+image_size)//4096,0xc6000+image_size,0)
    expected=bytearray(original)
    if manifest.get('fps_switch'):
        for offset in (0x20c,0x60c):expected[offset]|=3
        for offset in (0x248,0x648):expected[offset]|=0x80
        for offset in (0x3f1,0x7f1):expected[offset]|=2
    assert header[0x40:0x250]==expected[0x40:0x250]
    assert header[0x600:]==expected[0x600:]
    old_services=[original[i:i+8] for i in range(0x250,0x350,8) if any(original[i:i+8])]
    new_services=[header[i:i+8] for i in range(0x250,0x350,8) if any(header[i:i+8])]
    assert new_services==old_services+[b'ir:rst\0\0']
    caps=struct.unpack_from('<28I',header,0x370)
    for number in (2,3,0x1f,0x20,0x23,0x28,0x2d,0x32,0x33,0x35,0x70):
        assert any(w>>27==30 and (w>>24)&7==number//24 and w & 1<<(number%24) for w in caps)
    assert code[0x377000:0x3f1000]==bytes(0x3f1000-0x377000),'Original BSS must start zeroed'
    # LayeredFS's loader may overwrite only its reservation, never bootstrap.
    poisoned=bytearray(code)
    loader_start=struct.unpack_from('<I',original,0x18)[0]
    loader_end=0x3fe800-0x100000
    assert loader_start < loader_end
    poisoned[loader_start:loader_end]=bytes([0xff])*(loader_end-loader_start)
    assert len(poisoned)==len(code)
    code=bytes(poisoned)
    boot=[]
    for fail in (None,'pid','open','protect'):
        m=KernelArm(code,fail,rx_size)
        saved=[0x11220000+i for i in range(13)];m.r[:13]=saved
        cleared=[]
        def clear(cpu):
            assert cpu.r[:13]==saved and cpu.protected
            cleared.append(True)
        if 'smt_sd_load' in syms:
            # The SD loader has its own file/mapping/permissions integration
            # suite. Here check its entry wrapper's register/exit contract.
            def loaded(cpu):
                cpu.protected=fail is None
                cpu.r[0]=0 if fail is None else 0xffffffff
            m.stubs[syms['smt_sd_load']]=loaded
        m.stubs[0x100024]=clear
        m.run(0x100000,stop=0x100004)
        assert m.exited==bool(fail) and len(cleared)==int(not fail)
        assert not m.open_handles
        boot.append(dict(failure=fail,protected=m.protected,exit=m.exited))
    failures=[]
    for fail in ('connect','register','service','handles','initialize','query','occupied','map','transport'):
        m=KernelArm(code,fail);m.sample(-120,keys=0x8000)
        m.run(syms['smt_cstick_poll'])
        assert signed(m.read(STATE))==-1 and m.read(STATE+24)==0 and m.read(STATE+28)==0
        assert not m.open_handles and not m.mapped and not m.initialized
        calls=len(m.calls);m.run(syms['smt_cstick_poll']);assert len(m.calls)==calls
        for key in (7,8):assert m.run(syms['smt_camera_key'],[key])==0
        failures.append(fail)
    m=KernelArm(code);m.sample(-120)
    if 'smt_preferences_poll' in syms:m.stubs[syms['smt_preferences_poll']]=lambda cpu:None
    saved=m.r[4:12]=[0x22330000+i for i in range(8)]
    assert m.run(syms['smt_input_frame'],[0x11,0x22])==0x1234
    assert m.r[4:12]==saved and m.r[13]==0x10000000
    assert m.read(STATE)==1 and signed(m.read(STATE+24))==-120
    assert m.open_handles=={0x102,0x103,0x104}
    # Check every position, ring index and dead-zone boundary; released or
    # invalid/stale samples must never retain the previous camera direction.
    cases=0
    for index in range(8):
        for x in (-32768,-157,-156,-120,-41,-40,-1,0,1,40,41,120,156,157,32767):
            m.sample(x,index);m.run(syms['smt_cstick_poll'])
            for key in (7,8):
                expected=int(-156<=x<=156 and (x < -40 if key==8 else x > 40))
                assert m.run(syms['smt_camera_key'],[key])==expected,(index,x,key)
            cases+=1
    for index,age in ((8,10000),(1,67030871),(1,-1)):
        m.sample(-120,index,age);m.run(syms['smt_cstick_poll'])
        assert m.read(STATE+24)==0
    # Crossing the low 32-bit tick boundary exercises real SBC borrow logic.
    for now in ((1<<32)+100,(1<<33)+100):
        m.now=now;m.sample(120,1,200);m.run(syms['smt_cstick_poll'])
        assert m.read(STATE+24)==120
    m.sample(-120,0);m.write(SHARED+8,m.read(SHARED));m.write(SHARED+12,m.read(SHARED+4))
    m.run(syms['smt_cstick_poll']);assert m.read(STATE+24)==0
    m.sample(-120);m.write(SHARED,0);m.write(SHARED+4,0)
    m.run(syms['smt_cstick_poll']);assert m.read(STATE+24)==0
    # Both original input buffers still supply physical shoulders; C-stick
    # does not enter the global key service or interfere with other buttons.
    for alternate in (0,1):
        m.write(0x4650a8,alternate)
        for physical in (0,0x100,0x200,0x300):
            m.write(0x4e3c28,physical if not alternate else 0)
            m.write(0x4e3c48,physical if alternate else 0)
            for x in (-120,0,120):
                m.sample(x);m.run(syms['smt_cstick_poll'])
                for key,mask in ((7,0x100),(8,0x200)):
                    expected=bool(physical&mask) or (x<-40 if key==8 else x>40)
                    assert m.run(syms['smt_camera_key'],[key])==int(expected)
                    assert m.run(0x2c1828,[key])==int(bool(physical&mask))
    m.write(0x4e3c28,0);m.write(0x4e3c48,0)
    # Execute both native camera input blocks, which populate L/R intent.
    for x,expected in ((-120,[1,0]),(0,[0,0]),(120,[0,1])):
        m.sample(x);m.run(syms['smt_cstick_poll'])
        m.r[5:7]=[0,0]
        m.run(0x2644b8,stop=0x2644dc)
        assert m.r[5:7]==expected
        m.r[5:7]=[0,0]
        m.run(0x2d1ea0,stop=0x2d1ec0)
        assert m.r[5:7]==expected
    # Run the complete native world-camera routine. C-stick and matching
    # physical L/R must produce the exact same yaw step at native speed.
    camera,scene=0x870000,0x880000
    m.write(0x4474f4,camera);m.write(0x447060,scene)
    m.stubs[0x2765b8]=lambda cpu: cpu.r.__setitem__(0,0)
    def bits(x):return struct.unpack('<I',struct.pack('<f',x))[0]
    yaw=[]
    m.write(0x4650a8,0)
    for x,button,expected in ((-120,0x200,93.0),(0,0,90.0),(120,0x100,87.0)):
        outputs=[]
        for use_stick in (True,False):
            m.write(0x4e3c28,0 if use_stick else button)
            m.write(scene+0x50,bits(90.0))
            m.write(camera+0xb0,0);m.write(camera+0xb4,0)
            m.sample(x if use_stick else 0);m.run(syms['smt_cstick_poll'])
            saved=m.r[4:12]
            m.run(0x2643d0)
            assert m.r[4:12]==saved and m.r[13]==0x10000000
            outputs.append(m.read(scene+0x50))
        assert outputs==[bits(expected)]*2,(x,outputs,expected)
        yaw.append(expected)
    # Global native query is byte-identical: C-stick cannot generate menu L/R.
    assert code[0x2c1828-0x100000:0x2c1a80-0x100000]==stock[0x2c1828-0x100000:0x2c1a80-0x100000]
    zr_cases=0
    if manifest.get('native_zr_attack'):
        sites=(0x1fa998,0x2c9948,0x2c9978,0x2c999c,0x2c99c0)
        for site in sites:
            assert struct.unpack_from('<I',code,site-0x100000)[0]==branch(site,syms['smt_attack_input'],True)
        assert code[0x2567c0-0x100000:0x2567f0-0x100000]==stock[0x2567c0-0x100000:0x2567f0-0x100000]
        # Execute the real X + bottom-touch helper and preserve input locks.
        for index in range(8):
            for keys,expected in ((0,0),(0x4000,0),(0x8000,1),(0x8000,0),(0,0),(0x8000,1),(0,0)):
                m.sample(0,index,keys=keys);m.run(syms['smt_cstick_poll'])
                assert m.run(syms['smt_attack_input'])==expected,(index,keys,expected)
                assert m.run(0x2c0010,[9])==0
                assert m.run(0x2c1884,[9,2])==0
                zr_cases+=1
        for index,age,x in ((8,10000,0),(1,67030871,0),(1,-1,0),(1,10000,157)):
            m.sample(0,keys=0);m.run(syms['smt_cstick_poll'])
            m.sample(x,index,age,0x8000);m.run(syms['smt_cstick_poll'])
            assert m.read(STATE+28)==0 and m.run(syms['smt_attack_input'])==0
        m.sample(0,keys=0);m.run(syms['smt_cstick_poll'])
        m.sample(0,keys=0x8000);m.run(syms['smt_cstick_poll'])
        m.write(0x4650a8,1);assert m.run(syms['smt_attack_input'])==0
        m.write(0x4650a8,0)
        # Original physical X and the existing bottom touch Attack event still
        # pass through the unmodified native helper, independent of IR input.
        m.sample(0);m.run(syms['smt_cstick_poll'])
        m.write(0x4e3c58+9*4,1);assert m.run(syms['smt_attack_input'])==1
        m.write(0x4e3c58+9*4,0)
        touch_owner=0x8a0000;m.write(0x43da2c,touch_owner)
        m.write(touch_owner+0x494,3,1);m.write(touch_owner+0x4be,1,1)
        assert m.run(syms['smt_attack_input'])==1
        m.write(touch_owner+0x4be,0,1)
        # Execute native start gates and real state-3 transition. Compare X,
        # ZR and simultaneous X+ZR, including cooldown/script/camera blocks.
        player,work,camera=0x8b0000,0x8c0000,0x8d0000
        m.write(0x447e88,player);m.write(0x4474f4,camera)
        m.stubs[0x29c164]=lambda cpu:None
        for physical,zr,cooldown,script,scene_id,camera_lock,expected in (
                (0,0,0,0,0,0,False),(1,0,0,0,0,0,True),
                (0,1,0,0,0,0,True),(1,1,0,0,0,0,True),
                (0,1,2,0,0,0,False),(0,1,0,1,0,0,False),
                (0,1,0,0,0x24,0,False),(0,1,0,0,0,1,False)):
            m.sample(0);m.run(syms['smt_cstick_poll'])
            m.sample(0,keys=0x8000 if zr else 0);m.run(syms['smt_cstick_poll'])
            m.write(0x4e3c58+9*4,physical)
            m.write(0x49f91c+0x368,script);m.write(0x49f91c,scene_id)
            m.write(camera+0xac,camera_lock);m.write(player+0x188,cooldown)
            m.write(player,1);m.write(player+4,123);m.write(player+8,456)
            m.r[0]=player;m.r[4]=work;m.r[8]=0x447e88;m.r[9]=0x49f91c;m.r[10]=0;m.r[11]=0x4474f4
            m.run(0x1fa974,stop=0x1fa9e4 if expected else 0x1fa9bc)
            assert m.read(player)==(3 if expected else 1)
            if expected:assert m.read(player+4)==0 and m.read(player+8)==0
        m.write(0x4e3c58+9*4,0)
        # Each weapon's native follow-up gate accepts ZR, and retains its
        # original animation timing gate (6/3/8/8 frames respectively).
        for start,threshold in ((0x2c9938,6),(0x2c9968,3),(0x2c998c,8),(0x2c99b0,8)):
            for zr,frame,expected in ((0,threshold+1,False),(1,threshold,False),(1,threshold+1,True)):
                m.sample(0);m.run(syms['smt_cstick_poll'])
                m.sample(0,keys=0x8000 if zr else 0);m.run(syms['smt_cstick_poll'])
                m.write(player+4,2);m.write(player+8,frame)
                m.r[4]=0x447e88;m.r[6]=1
                m.run(start,stop=0x2c9964 if expected else 0x2c99d0)
                assert m.read(player+4)==(1 if expected else 2)
                if expected:assert m.read(player+8)==1
        # ZR is never inserted into physical/counter buffers or menu X.
        m.sample(0,keys=0x8000);m.run(syms['smt_cstick_poll'])
        assert m.run(0x2c1884,[9,2])==0
    m.run(syms['smt_cstick_shutdown'])
    assert m.read(STATE+28)==0
    assert not m.open_handles and not m.mapped and not m.initialized
    assert m.read(STATE+24)==0
    return dict(passed=True,bootstrap=boot,initialization_failures=failures,ring_position_cases=cases,
                input_wrapper_registers_preserved=True,camera_intent_both_paths=True,
                full_native_camera_matches_shoulders=yaw,
                no_global_shoulder_injection=True,release_stale_invalid_data=True,
                native_zr_attack_cases=zr_cases,attack_gates_and_weapon_followups=bool(zr_cases),
                header_ir_service_only=True,display_checks='Separate full native UI/renderer suites',
                limitation='Kernel/IPC results modeled; no hardware input, protection or GPU execution')

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--build',type=Path,required=True)
    parser.add_argument('--dump',type=Path,default=Path(__file__).resolve().parents[1]/'local/game')
    args=parser.parse_args();report=verify(args.build,args.dump)
    (args.build/'native-cstick-checks.json').write_text(json.dumps(report,indent=2)+'\n')
    print('PASS: native C-stick/IR input, startup/cleanup, both camera paths; ZR attack edges, native attack gates and four weapon follow-ups')
