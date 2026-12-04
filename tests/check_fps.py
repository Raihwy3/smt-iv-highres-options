#!/usr/bin/env python3
"""Execute FPS gates, native bypass contracts and ARM interpolation routines.
External game services and Thumb table helpers are explicitly modeled; no GPU
or real console performance is modeled here.
"""
import argparse,json,struct,subprocess,sys
from pathlib import Path
from arm_subset import Arm,signed
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
from build_patch import apply_ips
S=0x506000
ACTIVE=S+0x1d8
F32=lambda v:struct.unpack('<I',struct.pack('<f',v))[0]

class Cpu(Arm):
    pass

def verify(dump,build):
    stock=(dump/'exefs/code.bin').read_bytes()
    code=apply_ips(stock,(build/'code.ips').read_bytes()) if (build/'code.ips').exists() else apply_ips(stock,(build/'luma/titles/0004000000141C00/code.ips').read_bytes())
    syms={p[2]:int(p[0],16) for line in subprocess.check_output(['/opt/devkitpro/devkitARM/bin/arm-none-eabi-nm',str(build/'options.elf')],text=True).splitlines() if len(p:=line.split())==3}
    sites=json.loads((build/'fps-hooks.json').read_text())
    bypasses=0;enabled_cases=0
    for s in sites:
        if s['wrapper']=='smt_fps_frame':continue
        a=s['eu'];word=s['original']
        for flags in range(16):
            native=Cpu(stock);patched=Cpu(code)
            for cpu in (native,patched):
                cpu.r[:13]=[0x8200000+i*0x100 for i in range(13)]
                cpu.fp=[i+1 for i in range(32)]
                cpu.n,cpu.z,cpu.c,cpu.v=[bool(flags&(1<<i)) for i in range(4)]
                cpu.write(cpu.r[4]+0x34,0);cpu.write(cpu.r[4]+0x20,0x65)
                if (word>>25)&7==5:
                    dest=a+8+(((word&0xffffff)^0x800000)-0x800000)*4
                    cpu.stubs[dest]=lambda m: m.r.__setitem__(0,0x9876)
            # Call the wrapper directly so conditional source branches don't
            # skip coverage depending on the starting flag combination.
            native.run(a,stop=a+4)
            if s.get('cond',14)!=14 and not patched.condition(s['cond']):
                continue
            patched.run(syms[s['wrapper']],stop=a+4)
            assert native.r[:15]==patched.r[:15],(hex(a),flags,native.r,patched.r)
            assert native.fp==patched.fp,(hex(a),'VFP')
            assert (native.n,native.z,native.c,native.v)==(patched.n,patched.z,patched.c,patched.v),(hex(a),'NZCV')
            bypasses+=1
        for flags in range(16):
            cpu=Cpu(code);cpu.write(ACTIVE,1)
            cpu.r[:13]=[0x8200000+i*0x100 for i in range(13)]
            cpu.n,cpu.z,cpu.c,cpu.v=[bool(flags&(1<<i)) for i in range(4)]
            saved=cpu.r[:13];seen=[]
            cpu.stubs[syms[s['to']]]=lambda m:seen.append((m.r[:13],(m.n,m.z,m.c,m.v)))
            cpu.run(syms[s['wrapper']],stop=a+4)
            assert seen==[(saved,tuple(bool(flags&(1<<i)) for i in range(4)))],hex(a)
            enabled_cases+=1
    cpu=Cpu(code)
    cpu.write(0x4e3ba0,1);cpu.write(0x4e3ba4,F32(33427.48))
    now=[100000000];restored=[]
    cpu.stubs[syms['smt_system_tick']]=lambda m:m.r.__setitem__(0,now[0])
    # Mode transition callbacks are Thumb; verify calls and the actual native
    # selector arithmetic, and separately exercise ARM interpolation below.
    for key in ('__frame_c_from_arm','__spr_restore_from_arm'):
        cpu.stubs[syms[key]]=lambda m,key=key:restored.append(key)
    cpu.run(syms['smt_fps_begin']);assert cpu.read(ACTIVE)==0
    assert cpu.read(0x4e3ba0)==1
    cpu.write(0x4eff84,1)
    cpu.run(syms['smt_fps_begin']);assert cpu.read(ACTIVE)==1
    logic=[];dts=[]
    def step(elapsed):
        now[0]=(now[0]+elapsed)&0xffffffff
        cpu.run(syms['smt_fps_begin'])
        c=cpu.read(S)+1;cpu.write(S,c)
        logic.append(int(not(c&1)));dts.append(cpu.read(S+0x1c0))
    # Complete the first frame's core increment.
    cpu.write(S,cpu.read(S)+1)
    for _ in range(12):step(4481157)
    assert logic==[0,1]*6,logic
    assert all(abs(struct.unpack('<f',struct.pack('<I',d))[0]-.5)<.000001 for d in dts)
    logic.clear();dts.clear()
    for _ in range(8):step(8962315)
    assert logic==[1]*8,logic
    assert dts[-7:]==[F32(1)]*7
    # HOME/sleep stalls, 32-bit tick wrap and repeated transitions stay bounded.
    step(8962315*20);assert -8962315<=signed(cpu.read(S+0x204))<=8962315
    now[0]=0xffff0000;cpu.write(S+0x200,now[0]);step(4481157)
    assert -8962315<=signed(cpu.read(S+0x204))<=8962315
    for _ in range(10):
        cpu.write(0x4eff84,0);cpu.run(syms['smt_fps_begin'])
        assert cpu.read(ACTIVE)==0 and cpu.read(0x4e3ba0)==1
        assert cpu.read(0x4e3ba4)==F32(33427.48)
        cpu.write(0x4eff84,1);cpu.run(syms['smt_fps_begin'])
        assert cpu.read(ACTIVE)==1 and cpu.read(S)&1
    assert len(restored)==20
    # Execute the entire frame wrapper and upstream parity/input path.
    full=Cpu(code);clock=[100000000];inputs=[]
    full.stubs[syms['smt_system_tick']]=lambda m:m.r.__setitem__(0,clock[0])
    full.stubs[syms['__frame_c_from_arm']]=lambda m:None
    full.stubs[syms['InputUpdate']]=lambda m:inputs.append(full.read(S))
    full.write(0x4e3ba0,1);full.write(0x4e3ba4,F32(33427.48))
    full.run(syms['smt_fps_frame']);assert len(inputs)==1
    full.write(0x4eff84,1)
    parity=[]
    for _ in range(12):
        full.run(syms['smt_fps_frame']);parity.append(full.read(S+4,1))
        clock[0]+=4481157
        assert full.read(0x4e3ba0)==0
    assert parity==[1,0]*6 and len(inputs)==7,(parity,inputs)
    # Regression: the former parity gate ran 60 logic ticks/sec at 120
    # presentations/sec. Verify the actual frame wrapper over six seconds,
    # including draw-task dt, across both faster/slower presentation rates.
    rates=[]
    for hz in (30,60,90,120,240):
        m=Cpu(code);ticks=[100000000];calls=[]
        m.stubs[syms['smt_system_tick']]=lambda m:m.r.__setitem__(0,ticks[0])
        m.stubs[syms['__frame_c_from_arm']]=lambda m:None
        m.stubs[syms['InputUpdate']]=lambda m:calls.append(m.read(S))
        m.write(0x4eff84,1);m.run(syms['smt_fps_frame'])
        dt_total=0.0
        for i in range(1,hz*6+1):
            ticks[0]=100000000+round(i*268111856/hz)
            m.run(syms['smt_fps_frame'])
            dt_total+=struct.unpack('<f',struct.pack('<I',m.read(S+0x1c0)))[0]
        count=len(calls)-1
        assert 179<=count<=180,(hz,count)
        assert abs(dt_total-179.493)<.02,(hz,dt_total)
        rates.append(dict(presentation_hz=hz,logic_ticks_in_six_seconds=count,draw_animation_ticks=dt_total))
    # Task gate: logic/draw priorities, model whitelist, delayed tasks and
    # adaptive dt use the actual upstream assembly.
    task=0x8300000
    for logic_frame in (0,1):
        cpu.write(S+4,logic_frame,1);cpu.write(S+0x1c0,F32(1))
        for priority,name,every in ((0x40,0,False),(0x65,0,True),(0x67,0,False),(0x67,0x610,True),(0x67,0x658,True),(0x78,0,True)):
            cpu.write(task+0x34,0,2);cpu.write(task+0x20,priority);cpu.write(task+0x18,name)
            cpu.r[4]=task;cpu.write(S+0x1c0,F32(1))
            assert cpu.run(syms['hk_task_gate'])==int(not every and not logic_frame)
            assert cpu.read(S+8)==F32(1)
            cpu.write(S+0x1c0,F32(.5));cpu.r[4]=task
            cpu.run(syms['hk_task_gate'])
            assert cpu.read(S+8)==F32(.5 if every else 1)
        cpu.write(task+0x34,3,2);cpu.r[4]=task
        assert cpu.run(syms['hk_task_gate'])==3
    # Camera + model midpoint is visible to ModelCalc only. Model translation
    # restores afterwards; camera is restored by next frame's frame_c.
    cam=0x8400000;node=0x8500000
    cpu.stubs[syms['GetGameCamera']]=lambda m:m.r.__setitem__(0,cam)
    mid=[];model=[]
    cpu.stubs[syms['__cam_apply_bits_from_arm']]=lambda m:mid.append([m.read(m.r[1]+i*4) for i in range(9)])
    cpu.stubs[syms['ModelCalc']]=lambda m:model.append([m.read(node+0x58+i*16) for i in range(3)])
    cpu.write(S+4,1,1);cpu.write(S,100)
    cpu.write(S+5,1,1);cpu.write(S+0x7c,cam)
    for i in range(9):cpu.write(cam+4+i*4,F32(i+2));cpu.write(S+0x10+i*4,F32(i))
    cpu.write(S+0x90,node);cpu.write(S+0x94,50)
    for i in range(3):cpu.write(S+0x98+i*4,F32(i));cpu.write(node+0x58+i*16,F32(i+4))
    cpu.run(syms['hk_modelcalc'])
    assert mid[-1]==[F32(i+1) for i in range(9)]
    assert model[-1]==[F32(i+2) for i in range(3)]
    assert [cpu.read(node+0x58+i*16) for i in range(3)]==[F32(i+4) for i in range(3)]
    # Cut/teleport guard vetoes blending large jumps.
    cpu.write(S+0x80,0,1);cpu.write(cam+4,F32(1000))
    count=len(mid);cpu.run(syms['hk_modelcalc']);assert len(mid)==count
    # Final source/ELF audit: no per-frame patch/cache SVCs survive adaptation;
    # a separate startup loader may flush its newly read code once.
    # upstream sections and writable tables have disjoint page ranges.
    dis=subprocess.check_output(['/opt/devkitpro/devkitARM/bin/arm-none-eabi-objdump','-d','-j','.text',str(build/'options.elf')],text=True)
    assert not any('svc' in line and any(f'0x000000{x:02x}' in line for x in (0x91,0x92,0x93,0x94)) for line in dis.splitlines())
    assert len(code)+0x100000==0x507000
    return dict(passed=True,native_30fps_bypass_cases=bypasses,enabled_dispatch_cases=enabled_cases,frame_wrapper_input_parity=True,real_time_rate_cases=rates,hooks=len(sites),adaptive_60_and_30hz=True,
        repeated_switches=10,task_gate_and_model_whitelist=True,camera_and_model_midpoints=True,
        cut_veto=True,hardware_performance_tested=False,thumb_helpers_modeled=True)

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--dump',type=Path,default=(Path(__file__).resolve().parents[1]/'local/game'));p.add_argument('--build',type=Path,required=True)
    a=p.parse_args();result=verify(a.dump,a.build)
    (a.build/'fps-checks.json').write_text(json.dumps(result,indent=2)+'\n')
    print('PASS: native 30 FPS bypasses, live mode transitions, adaptive timing, task gates and camera/model interpolation')
