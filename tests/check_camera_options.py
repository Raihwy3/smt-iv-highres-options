#!/usr/bin/env python3
"""Execute real native input remapping, pitch controls and camera hooks.
Only kernel/IRRST responses are modeled, as in check_cstick.py. No GPU.
"""
import argparse,json,math,struct,sys
from pathlib import Path
from check_cstick import KernelArm,SHARED
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
from build_patch import apply_ips,branch
C=0x4eff90
F=lambda x:struct.unpack('<I',struct.pack('<f',x))[0]
V=lambda x:struct.unpack('<f',struct.pack('<I',x))[0]

def verify(build,dump):
    report=json.loads((build/'manifest.json').read_text());syms=report['symbols']
    code=apply_ips((dump/'exefs/code.bin').read_bytes(),(build/'luma/titles/0004000000141C00/code.ips').read_bytes())
    m=KernelArm(code)
    def get(o):return m.run(syms['smt_camera_option'],[o])
    def set_(o,v):m.run(syms['smt_camera_set_option'],[o,v])
    def sample(x=0,y=0,keys=0,index=1):
        m.sample(x,index,keys=keys)
        m.write(SHARED+36+index*16,(x&65535)|((y&65535)<<16))
        m.run(syms['smt_cstick_poll'])
    assert [get(o) for o in range(12)]==[0,0,0,2,1,3,0,4,1,5,6,0]
    for o,count in enumerate((2,2,2,7,4,5,2,7,7,7,7,4)):
        for v in range(count):set_(o,v);assert get(o)==v
        set_(o,count);assert get(o)==count-1
    for o,v in enumerate((0,0,0,2,1,3,0,4,1,5,6,0)):set_(o,v)
    # Each button independently offers all actions. Native X/Y query buffers
    # stay untouched; actions emit one edge and never repeat while held.
    remaps=0
    for button,mask in ((7,0x4000),(8,0x8000)):
        set_(7,0);set_(8,0)
        for action in range(4):
            set_(button,action);sample();sample(keys=mask)
            assert m.run(syms['smt_attack_input'])==int(action==1)
            assert m.run(syms['smt_menu_input'])==int(action==2)
            assert [m.run(syms['smt_camera_key'],[k]) for k in (7,8)]==[int(action==3)]*2
            assert m.run(0x2c0010,[9])==m.run(0x2c0010,[10])==0
            m.write(0x4650a8,1)
            assert m.run(syms['smt_attack_input'])==m.run(syms['smt_menu_input'])==0
            assert m.run(syms['smt_camera_key'],[7])==0
            m.write(0x4650a8,0)
            sample(keys=mask)
            assert m.run(syms['smt_attack_input'])==m.run(syms['smt_menu_input'])==0
            assert m.run(syms['smt_camera_key'],[7])==0
            sample();remaps+=1
    for site in (0x2c9c94,0x39784c,0x3a7258,0x3a76e4,0x3b8c74):
        assert m.read(site)==branch(site,syms['smt_menu_input'],True)
    # Native Y and native touch Menu remain effective with both extra buttons Off.
    set_(7,0);set_(8,0);sample()
    m.write(0x4e3c58+10*4,1);assert m.run(syms['smt_menu_input'])==1
    m.write(0x4e3c58+10*4,0)
    owner=0x8a0000;m.write(0x43da2c,owner)
    m.write(owner+0x494,4,1);m.write(owner+0x4be,1,1)
    assert m.run(syms['smt_menu_input'])==1
    m.write(owner+0x4be,0,1)
    # Torn/invalid vertical samples clear both axes and both action edges.
    sample(y=157,keys=0xc000)
    assert m.read(C+36)==m.read(C+40)==m.read(0x4eff28)==m.read(0x4eff2c)==0
    # Inversion changes only C-stick intent; physical L/R remain native.
    for invert in (0,1):
        set_(1,invert);sample(x=-120)
        assert [m.run(syms['smt_camera_key'],[k]) for k in (8,7)]==([1,0] if not invert else [0,1])
        m.write(0x4e3c28,0x200);assert m.run(syms['smt_camera_key'],[8])==1
        m.write(0x4e3c28,0)
    set_(1,0)
    cam=0x870000;m.write(0x4474f4,cam)
    def step(y,keys=0):
        sample(y=y,keys=keys);m.run(syms['smt_camera_step'],[cam])
        return V(m.read(C+44))
    pitch_cases=0
    for invert in (0,1):
        set_(2,invert)
        for speed,gain in enumerate((.5,.75,1,1.25,1.5,1.75,2)):
            set_(3,speed);m.write(C+44,F(0))
            p=step(156)
            assert abs(p-((1 if invert else -1)*.0525*gain))<.000001
            # Two camera paths cannot apply the same sample twice.
            m.run(syms['smt_camera_step'],[cam]);assert V(m.read(C+44))==p
            pitch_cases+=1
    set_(2,0);set_(3,2)
    for option,values,sign in ((4,(10,20,30,40),-1),(5,(10,20,30,35,40),1)):
        for index,degrees in enumerate(values):
            set_(option,index);m.write(C+44,F(0))
            for _ in range(25):p=step(156 if sign<0 else -156)
            assert abs(p-sign*math.radians(degrees))<.00001,(option,index,p)
        # Bounds apply even with a stationary stick.
        set_(option,0);assert abs(V(m.read(C+44)))<=math.radians(10)+.000001
    m.write(C+44,F(.1));step(40);assert abs(V(m.read(C+44))-.1)<.000001
    set_(0,1);assert m.read(C+44)==0
    step(-156);assert m.read(C+44)==0
    set_(0,0)
    for lock in (0x4650a8,0x49f91c+0x18,0x49f91c+0x1c):
        m.write(lock,1);m.write(C+44,F(0));step(156);assert m.read(C+44)==0;m.write(lock,0)
    for button,mask in ((7,0x4000),(8,0x8000)):
        set_(button,3);m.write(C+44,F(.3));step(0,mask);assert m.read(C+44)==0;step(0);set_(button,0)
    m.write(cam+0xb0,1,1)
    for enabled in (0,1):
        set_(6,enabled);m.write(C+44,F(.3));p=step(0)
        assert abs(p-(.21 if not enabled else .3))<.000001
    m.write(cam+0xb0,0,1);set_(6,0)
    # Both native camera paths start their own horizontal recenter state,
    # rather than changing yaw directly or injecting global shoulders.
    set_(7,3);set_(8,0);set_(0,0)
    scene=0x8c0000;m.write(0x447060,scene)
    m.stubs[0x2765b8]=lambda cpu:cpu.r.__setitem__(0,0)
    m.stubs[0x27f1a4]=lambda cpu:cpu.r.__setitem__(0,1)
    m.write(scene+0x50,F(90));m.write(cam+0xb0,0);m.write(cam+0xb4,0)
    m.write(C+44,F(.3));sample(keys=0x4000)
    m.run(0x2643d0,stop=0x264580)
    assert m.read(cam+0xb0,1)==1 and m.read(C+44)==0
    m.write(cam+0xb0,0);m.write(cam+0xb4,0);m.write(cam+0xa8,0)
    m.write(C+44,F(.3));sample();sample(keys=0x4000)
    m.r[0]=cam;m.r[9]=0x4474f0;m.r[10]=0;m.r[11]=0;m.r[5:9]=[0]*4
    context=0x8d0000
    m.run(0x2d1e80,stack=[0]*6+[context],stop=0x2d2098)
    assert m.read(cam+0xb0,1)==1 and m.read(C+44)==0
    m.write(cam+0xb0,0);set_(7,0);sample()
    # Actual camera math and both submission hooks preserve registers/flags.
    map_=0x880000;pos=0x890000
    for p in (-.35,.2,.6):
        for hook in ('smt_camera_pitch_hook','smt_camera_view_hook'):
            for flags in range(16):
                m.write(C+44,F(p));m.r[:13]=[0x8100000+i*0x100 for i in range(13)]
                m.fp=[F(.125*i) for i in range(32)]
                m.fp[:6]=[F(v) for v in (10,4,0,0,0,0)]
                m.r[4]=map_;m.r[1]=pos
                for i,v in enumerate((10,4,0,0,0,0)):m.write(map_+0x60+i*4,F(v))
                m.n,m.z,m.c,m.v=[bool(flags&(1<<i)) for i in range(4)]
                saved=(m.r[:13],m.fp[:],(m.n,m.z,m.c,m.v))
                m.run(syms[hook])
                assert (m.r[:13],m.fp[:],(m.n,m.z,m.c,m.v))==saved,hook
                a=map_+0x60 if hook=='smt_camera_pitch_hook' else pos
                out=[V(m.read(a+i*4)) for i in range(3)]
                # Pitch hook's displaced store uses s0 (=10), not initial y=4.
                vy=10 if hook=='smt_camera_pitch_hook' else 4
                expected=[10*math.cos(p)-vy*math.sin(p),10*math.sin(p)+vy*math.cos(p),0]
                assert max(abs(x-y) for x,y in zip(out,expected))<.0001,(hook,p,out,expected)
    # L/R rebinding + Gyro Look yaw integration (deadzone, Invert X, 360 wrap).
    set_(9,5);set_(10,6) # L=Cam Left (key 8), R=Cam Right (key 7)
    m.write(0x4e3c28,0x200) # hold physical L
    assert m.run(syms['smt_camera_key'],[8])==1 and m.run(syms['smt_camera_key'],[7])==0
    set_(9,4) # L=Gyro Look -> must NOT trigger Cam Left
    assert m.run(syms['smt_camera_key'],[8])==0 and m.run(syms['smt_camera_key'],[7])==0
    set_(9,6) # L=Cam Right
    assert m.run(syms['smt_camera_key'],[8])==0 and m.run(syms['smt_camera_key'],[7])==1
    m.write(0x4e3c28,0);set_(9,5)
    # Gyro free-look: updates GYRO->yaw_off (+24) and pitch_off (+28) without
    # modifying cam+24 or C->pitch, and smoothly springs back when released.
    G=0x5006c0
    m.write(0x4eff30,100);m.write(cam+24,F(10.0));m.write(cam+0xb0,0);m.write(cam+0xb2,0,2)
    m.write(C+44,F(0.0));m.write(G+24,F(0.0));m.write(G+28,F(0.0))
    set_(7,4);m.write(C+40,1) # hold ZL (ACTION_GYRO)
    m.write(C+60,5000,2);m.write(C+62,4000,2);m.write(C+48,m.read(C+48)+1)
    m.run(syms['smt_camera_step'],[cam])
    assert abs(V(m.read(cam+24))-10.0)<1e-4 and abs(V(m.read(C+44)))<1e-4 # base camera untouched!
    yw0,gp0=V(m.read(G+24)),V(m.read(G+28))
    assert yw0>0.1 and gp0<-0.1
    # Release ZL -> smoothly returns toward 0
    m.write(C+40,0);m.write(C+60,0,2);m.write(C+62,0,2);m.write(C+48,m.read(C+48)+1)
    m.run(syms['smt_camera_step'],[cam])
    assert 0.0<V(m.read(G+24))<yw0 and gp0<V(m.read(G+28))<0.0
    # Separate Invert Gyro (CAM_GYRO_INV=11: 3=X+Y) flips both gyro axes
    m.write(G+24,F(0.0));m.write(G+28,F(0.0));set_(11,3);m.write(C+40,1)
    m.write(C+60,5000,2);m.write(C+62,4000,2);m.write(C+48,m.read(C+48)+1)
    m.run(syms['smt_camera_step'],[cam])
    assert V(m.read(G+24))<-0.1 and V(m.read(G+28))>0.1
    set_(11,0);m.write(C+40,0);m.write(G+24,F(0.0));m.write(G+28,F(0.0))
    # D-pad Left = normal left-side camera, D-pad Right = mirrored right-side camera (slots 1 & 4)
    m.write(0x4474f4,cam)
    m.write(cam+0x14c,F(40.0));m.write(cam+0x150,F(0.0));m.write(cam+0x158,F(40.0))
    m.write(0x4e3c28,0x10) # D-pad Right (key 3 -> bit 4 = 0x10)
    m.write(C+48,m.read(C+48)+1);m.run(syms['smt_camera_step'],[cam])
    assert abs(V(m.read(cam+0x14c))-(-40.0))<1e-4 and abs(V(m.read(cam+0x150)))<1e-4 and abs(V(m.read(cam+0x158))-(-40.0))<1e-4
    m.write(0x4e3c28,0x20) # D-pad Left (key 4 -> bit 5 = 0x20)
    m.write(C+48,m.read(C+48)+1);m.run(syms['smt_camera_step'],[cam])
    assert abs(V(m.read(cam+0x14c))-40.0)<1e-4 and abs(V(m.read(cam+0x150)))<1e-4 and abs(V(m.read(cam+0x158))-40.0)<1e-4
    m.write(0x4e3c28,0)
    return dict(passed=True,settings_defaults=True,independent_button_action_cases=remaps,physical_y_touch_menu=True,
        no_global_xy_injection=True,vertical_sensitivity_inversion_cases=pitch_cases,pitch_limits_immediate=True,
        reset_both_buttons=True,native_horizontal_recenter_both_paths=True,optional_lr_tilt_reset=True,tilt_hook_register_flag_cases=96,hardware_tested=False)
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--build',type=Path,required=True);p.add_argument('--dump',type=Path,default=Path(__file__).resolve().parents[1]/'local/game');a=p.parse_args()
    result=verify(a.build,a.dump);(a.build/'camera-options-checks.json').write_text(json.dumps(result,indent=2)+'\n')
    print('PASS: camera settings, independent ZL/ZR actions, native Menu, pitch/sensitivity/inversion/limits and hook contracts')
