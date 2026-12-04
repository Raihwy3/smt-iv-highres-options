"""Relocate navewave's MIT 60 Hz code; replace runtime installs with IPS hooks.
All hooks have exact native instruction bypasses for 30 FPS. No plugin or
runtime executable writes/cache SVCs are used.
"""
import json,re,struct,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
UP=ROOT/'vendor/smt4-60fps-patch-master'
STATE=0x506000
ACTIVE=STATE+0x1d8
RX_END=0x4ff000
IMAGE_END=0x507000

def translate(a,mapping):
    if 0x4efe38<=a<0x4f0000:return STATE+a-0x4efe38
    if 0x4f0000<=a<0x4f5000:return a+0x11000
    return mapping.get(a,a)

def replace_body(src,name,body):
    m=re.search(r'(?:static\s+)?(?:inline\s+)?(?:__attribute__\(\(noinline\)\)\s+)?(?:void|int)\s+'+name+r'\([^)]*\)\s*\{',src)
    assert m,name
    end=m.end();depth=1
    while depth:
        if src[end]=='{':depth+=1
        if src[end]=='}':depth-=1
        end+=1
    return src[:m.end()]+'\n'+body+'\n}'+src[end:]

def encode_branch(src,dst,link=False,cond=14):
    diff=dst-src-8
    assert diff%4==0 and -(1<<25)<=diff<(1<<25)
    return cond<<28|0x0a000000|(int(link)<<24)|((diff>>2)&0xffffff)

def prepare(output,stock,arm,region='eu'):
    out=output/'fps';out.mkdir(exist_ok=True)
    mapping={int(k,16):int(v,16) for k,v in json.loads((UP/f'ports/{region}.json').read_text()).items()}
    game={'InputUpdate':0x10b578,'ScreenFadeUpdate':0x102438,'UpdateFrame_cont':0x368810,
        'SetPosA_cont':0x28c8b0,'SetPosB_cont':0x29a2b8,'GetGameCamera':0x2c5218,
        'ModelCalc':0x115b74,'CamSetLookAt_abs':0x2c20a8,'CamUpdateStereo_abs':0x2bcbb0,
        'CamSetProj_abs':0x2c1ffc,'GameAlloc_abs':0x2c4b84,'Anim_cont':0x2bf9f4,
        'AnimSlide_cont':0x2b9224,'AnimV2_cont':0x295390,'AnimV3_cont':0x29652c,
        'BeforeDraw_cont':0x103b5c,'CellPut':0x2bf460,'QuadFn_cont':0x2b1594,
        'SetScale_cont':0x25c0f4,'TaskAlive':0x2bf41c,'CellA_cont':0x2bf464,
        'CellB_cont':0x2bf55c,'CellC_cont':0x2b06a4,'CellW_cont':0x2b090c,'CurveEval':0x235794}
    (out/'game.ld').write_text('\n'.join(f'{k} = 0x{mapping.get(v,v):x};' for k,v in game.items()))
    src=(UP/'tools/build_phase1.py').read_text().split('SITES = [',1)[1].split('\n]',1)[0]
    release=(UP/'tools/build_release.py').read_text().split("SITES = ns['SITES'] + [",1)[1].split('\n]',1)[0]
    sites=[]
    for line in (src+'\n'+release).splitlines():
        if 'dict(addr=' not in line:continue
        fields={k:v for k,v in re.findall(r"(addr|kind|to|expect|cond)\s*=\s*(0x[0-9A-Fa-f]+|'[^']*')",line)}
        sites.append({k:(v[1:-1] if v.startswith("'") else int(v,16)) for k,v in fields.items()})
    extras=[(0x1ece64,'bl','ext_combg_line',None),(0x1ecf54,'bl','ext_combg_dot',None),
        (0x1fc4ac,'bl','ext_navi',None),(0x25c0f0,'b','ext_setscale',0xe590002c),
        (0x2b1590,'b','ext_quad',0xee305a01),(0x20dd60,'bl','ext_relic_begin',0xe5946044),
        (0x20dd8c,'bl','ext_relic_fade',0xeeb81ac1),(0x20ddc8,'bl','ext_relic_fade',0xeeb81ac1),
        (0x20e200,'bl','ext_relic_rise',0xeeb80ac0),(0x20e384,'bl','ext_relic_rise',0xeeb80ac0),
        (0x2bf460,'b','ext_cell_a',0xe92d4070),(0x2bf558,'b','ext_cell_b',0xe92d4fff),
        (0x2b06a0,'b','ext_cell_c',0xe92d40f0),(0x2b0908,'b','ext_cell_w',0xe92d41f0)]
    for a,kind,to,expect in extras:sites.append(dict(addr=a,kind=kind,to=to,expect=expect))
    wrappers=['.syntax unified','.arch armv6k','.fpu vfp','.arm','.section .text.fps_gate,"ax",%progbits']
    for s in sites:
        a=mapping.get(s['addr'],s['addr']);s['eu']=a
        word=struct.unpack_from('<I',stock,a-0x100000)[0];expected=s['expect']
        if expected is not None:
            assert (word>>24==expected>>24 if (expected>>25)&7==5 else word==expected),(hex(a),hex(word),hex(expected))
        elif s['to'].startswith('ext_combg'):assert word==encode_branch(a,mapping[0x2bf460],True)
        else:assert word==encode_branch(a,mapping[0x39f238],True)
        s['original']=word
        if s['to']=='hk_frame_begin':s['wrapper']='smt_fps_frame';continue
        if s['to']=='hk_updframe':s['to']='ext_updframe'
        if s['to']=='hk_fade':s['to']='ext_fade'
        name=f'smt_fps_hook_{a:x}';s['wrapper']=name
        wrappers.extend([f'.global {name}',f'{name}:','push {r12}','mrs r12,cpsr','push {r12}',
            f'ldr r12,=0x{ACTIVE:x}','ldr r12,[r12]','cmp r12,#0','bne 1f',
            'pop {r12}','msr cpsr_f,r12','pop {r12}'])
        if (word>>25)&7==5:
            target=a+8+(((word&0xffffff)^0x800000)-0x800000)*4
            wrappers.append(f'b smt_fps_native_{target:x}');game[f'smt_fps_native_{target:x}']=target
        elif a==mapping[0x108878]:wrappers.extend([f'ldr r1,=0x{mapping[0x108a78]:x}','bx lr'])
        else:
            wrappers.append(f'.word 0x{word:x}')
            wrappers.append('bx lr' if s['kind']=='bl' else f'b smt_fps_native_{a+4:x}')
            if s['kind']!='bl':game[f'smt_fps_native_{a+4:x}']=a+4
        wrappers.extend(['1: pop {r12}','msr cpsr_f,r12','pop {r12}',f'b {s["to"]}','.ltorg'])
    wrappers.extend(['.global smt_fps_frame','smt_fps_frame:','push {r0-r3,r12,lr}',
        'vpush {d0-d7}','bl smt_fps_begin','vpop {d0-d7}',
        'pop {r0-r3,r12,lr}',f'ldr r12,=0x{ACTIVE:x}','ldr r12,[r12]',
        'cmp r12,#0','bne hk_frame_begin','b InputUpdate','.ltorg'])
    (out/'game.ld').write_text('\n'.join(f'{k} = 0x{v if k.startswith("smt_fps_native_") else mapping.get(v,v):x};' for k,v in game.items()))
    (out/'wrappers.S').write_text('\n'.join(wrappers)+'\n')
    for file in ('interp.h','interp_arm.c','interp_thumb.c','interp_ext.c','phase3b.S'):
        t=(UP/'patch'/file).read_text()
        if file=='interp.h':t=t.replace('0x4F0000 - 0x4EFE38', '0x1C8')
        if file=='interp_ext.c':
            for name in ('ext_install','ext5_install','ci_install','put_branch','hook_call','put_bl','ci_hook','icache_inval'):
                t=replace_body(t,name,'/* All hooks are installed statically by our IPS builder. */')
            t=t.replace('if (!CAMPAGE) CAMPAGE = *(volatile u32 *)0x004F1000u == 0x4D414343u ? 1 : 2;','CAMPAGE = 1;')
        if file=='interp_thumb.c':t=replace_body(t,'is_emulator','return 1; /* Full extension is linked natively. */')
        if file=='phase3b.S':t=t.replace('mov     r2, #0x3F000000','ldr     r2, [r1, #0x1C0]')
        t=re.sub(r'0[xX]([0-9a-fA-F]{6,8})(?![0-9a-fA-F])',lambda m:f'0x{translate(int(m[1],16),mapping):08X}',t)
        (out/file).write_text(t)
    objects=[]
    for file in ('phase3b.S','interp_arm.c','interp_thumb.c','interp_ext.c','wrappers.S'):
        obj=out/(Path(file).stem+'.o')
        subprocess.run(['clang','--target=armv6k-none-eabi','-mthumb' if file=='interp_thumb.c' else '-marm',
            '-mfloat-abi=hard','-mfpu=vfpv2','-DREGION_EU','-Oz','-ffreestanding','-fno-builtin',
            '-fno-math-errno','-nostdlib','-fno-unwind-tables','-fno-asynchronous-unwind-tables',
            '-fshort-enums','-ffunction-sections','-fdata-sections','-c',str(out/file),'-o',str(obj)],check=True)
        objects.append(obj)
    (output/'fps-hooks.json').write_text(json.dumps(sites,indent=2)+'\n')
    return objects,sites,out/'game.ld'
