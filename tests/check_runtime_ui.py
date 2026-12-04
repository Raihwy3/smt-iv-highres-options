#!/usr/bin/env python3
"""Execute in-memory resource extensions, native label centering and isolation."""
import argparse,json,struct,sys
from pathlib import Path
from arm_subset import Arm
from check_burroughs import put_bytes,read_string
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from build_patch import apply_ips
from analyze_config import tables

def verify(dump,build):
    report=json.loads((build/'manifest.json').read_text());syms=report['symbols']
    code=apply_ips((dump/'exefs/code.bin').read_bytes(),(build/'luma/titles/0004000000141C00/code.ips').read_bytes())
    assert report['runtime_assets']
    m=Arm(code)
    # Runtime resources live in the already-reserved RW gap, not the heap.
    m.stubs[0x2c4bd8]=lambda cpu:(_ for _ in ()).throw(AssertionError('Unexpected allocation'))
    m.stubs[0x2c43b4]=lambda cpu:(_ for _ in ()).throw(AssertionError('Unexpected free'))
    chunks={};original={}
    for id,name in ((21,'camp/CampComTable.tbb'),(58,'title/TitleTable.tbb')):
        data=(dump/'romfs'/name).read_bytes()
        for chunk,(offset,stride,payload) in enumerate(tables(data)):
            address=0x800000+id*0x10000+chunk*0x1000
            raw=data[offset:offset+16+len(payload)];put_bytes(m,address,raw)
            chunks[id,chunk]=address;original[id,chunk]=raw
    m.stubs[syms['smt_native_table']]=lambda cpu:cpu.r.__setitem__(0,chunks.get(tuple(cpu.r[:2]),0))
    def get(id,chunk=0):return m.run(0x2c0f18,[id,chunk],limit=150000)
    camp=get(21);title=get(58)
    reference=build/'validation/titles/0004000000141C00/romfs'
    for id,address,name in ((21,camp,'camp/CampComTable.tbb'),(58,title,'title/TitleTable.tbb')):
        data=(reference/name).read_bytes();off,_,payload=tables(data)[0]
        expected=data[off:off+16+len(payload)]
        assert bytes(m.read(address+i,1) for i in range(len(expected)))==expected
        assert bytes(m.read(chunks[id,0]+i,1) for i in range(len(original[id,0])))==original[id,0]
    assert get(58,1)==chunks[58,1] and get(11)==0
    writes=dict(m.mem)
    for _ in range(10):assert get(21)==camp and get(58)==title
    assert all(m.mem.get(k)==v for k,v in writes.items() if k<0x10000000-4096)
    # Unready tables and oversized/unrecognized chunks preserve the original.
    old=chunks[21,0];chunks[21,0]=0;assert get(21)==0
    relocated=old+0x8000;put_bytes(m,relocated,original[21,0]);chunks[21,0]=relocated
    m.write(relocated+4,6000);assert get(21)==relocated
    put_bytes(m,relocated,original[21,0]);replacement=get(21);assert replacement==camp
    assert m.read(0x4effd0+8)==relocated
    assert camp==0x4ff000 and title==0x500400
    # Native command geometry must be returned untouched. Use the actual EU
    # descriptor positions rather than another custom spacing constant.
    raw_ttd=(dump/'romfs/tex/commandmenu.ttd').read_bytes()
    original_layout=0x880000
    for sprite in range(32):
        raw=bytearray(range(80));raw[:12]=raw_ttd[0x22e0+20*sprite:0x22e0+20*sprite+12]
        struct.pack_into('<I',raw,12,0x881000)
        put_bytes(m,original_layout+80*sprite,raw)
    m.write(0x881000,44,2);m.write(0x881002,44,2)
    m.stubs[syms['smt_native_layout']]=lambda cpu:cpu.r.__setitem__(0,original_layout+80*cpu.r[1])
    before=dict(m.mem)
    for sprite in (22,23,24,29,30,31):
        assert m.run(0x2bf724,[29,sprite])==original_layout+80*sprite
    assert all(m.mem.get(k)==v for k,v in before.items() if k<0x10000000-4096)
    registry=0x8a0000;m.write(0x43dcb4,registry);m.write(registry+0x64a,10,2)
    for i in range(3):
        target=m.run(0x2b8924,[29,22+i]);assert target==10+i
        rectangle=[m.read(registry+10+target*8+j*2,2) for j in range(4)]
        assert rectangle==[100+38*i,146,44,44],rectangle
    from command_lettering import GLYPHS,header,glyph,layout
    from menu_assets import decode_la8
    atlas=decode_la8((dump/'romfs/tex/stex/commandmenu/menu_icon001.stex').read_bytes())
    # All letters share the actual native ink baseline. In particular a must
    # not inherit Talk's one-pixel vertical offset or its overhanging T.
    for char in GLYPHS:
        for selected in (0,1):
            sx,sy,w,h,dy=glyph(char,selected)
            ink=[(x,y) for y in range(h) for x in range(w)
                 if atlas.getpixel((sx+x,sy+y))[0]*atlas.getpixel((sx+x,sy+y))[3]>180*255]
            assert ink
            if char not in 'pgy':assert max(y for x,y in ink)+dy==(9 if selected else 8),(char,selected)
    for char in 'Audio':assert glyph(char,1)[3]+glyph(char,1)[4]<=12
    assert glyph('A',0)[3]==10
    controls,_=layout('Controls',1)
    assert controls[6][0]-(controls[5][0]+controls[5][1][2]-1)==1
    assert (Path(__file__).resolve().parents[1]/'native/command_glyphs.h').read_text()==header()
    sprites=[];glyphs=[]
    m.stubs[0x2bf4b4]=lambda cpu:sprites.append(cpu.r[:4])
    # Use the actual idle/selected descriptors and primitives from the game.
    raw_ttd=(dump/'romfs/tex/commandmenu.ttd').read_bytes()
    for selected in (0,1):
        ptr=0x8c0000+selected*0x100;primitive=ptr+0x50
        raw=bytearray(80);at=0x22e0+20*(165 if selected else 122)
        raw[:12]=raw_ttd[at:at+12];struct.pack_into('<I',raw,12,primitive)
        put_bytes(m,ptr,raw);put_bytes(m,primitive,raw_ttd[48+80*(11 if selected else 9):48+80*(12 if selected else 10)])
    m.stubs[syms['smt_native_layout']]=lambda cpu:cpu.r.__setitem__(0,0x8c0000+0x100*int(cpu.r[1]==165))
    m.stubs[0x2b01e8]=lambda cpu:cpu.r.__setitem__(0,0x8d0000)
    def descriptor(cpu):
        assert cpu.r[0]==0x8d0000
        p=cpu.r[1];options=cpu.r[2]
        uv=tuple(cpu.read(p+2*i,2) for i in range(4))
        primitive=cpu.read(p+12)
        assert cpu.read(p+8,2)==cpu.read(p+10,2)==0
        glyphs.append((uv,[cpu.read(options+4*i) for i in range(16)],primitive))
    m.stubs[0x2af930]=descriptor
    # These are textured sprite submissions: no substitute font, artificial
    # alpha reduction, or multiple outline passes may be used for icon labels.
    for address in (0x2be7d0,0x2b2dcc):
        m.stubs[address]=lambda cpu:(_ for _ in ()).throw(AssertionError('Icon label used font approximation'))
    for selected in (0,1):
        centers=[]
        for i,name in enumerate(('Graphics','Controls','Audio','Settings')):
            glyphs.clear();x=100+38*(i%3)
            sprite=(205 if selected else 162) if i==3 else 770+2*i+selected
            m.run(syms['smt_runtime_label'],[2,29,sprite,x],[146,221 if selected else 211])
            expected,width=layout(name,selected);left=x+22-width//2
            assert len(glyphs)==len(expected)
            for (uv,opts,primitive),(offset,(sx,sy,w,h,dy)) in zip(glyphs,expected):
                assert uv==(sx,sy,w,h)
                assert opts[:4]==[0x8002,left+offset,146+(32 if selected else 30)+dy,221 if selected else 211]
                assert opts[5:7]==[w,h] and opts[11]==0x10001
                assert primitive==0x8c0050+0x100*selected
                # The native vertex color/opacity is retained verbatim.
                assert m.read(primitive+28)==0x3f800000
            centers.append(x+22)
        assert centers[:3]==[122,160,198]
    m.run(syms['smt_runtime_label'],[2,29,122,10],[20,211]);assert sprites[-1]==[2,29,122,10]
    installed=[str(p.relative_to(build)) for p in (build/'luma').rglob('*') if p.is_file()]
    assert sorted(installed)==['luma/titles/0004000000141C00/code.ips','luma/titles/0004000000141C00/exheader.bin']
    return dict(passed=True,no_installed_romfs=True,table_reconstruction_byte_identical=True,original_resources_unchanged=True,
        safe_readiness_and_size_validation=True,no_heap_allocation=True,table_reload_replacement=True,
        trimmed_neighbor_shadows=True,selected_ol_separation=True,font='original command atlas pixels',original_native_color_and_opacity=True,no_generated_outline=True,no_glyph_scaling=True,
        common_baselines=True,centered_labels=True,icon_centers=[122,160,198],position_descriptors_shared_by_native_draw_and_touch=True,
        limitation='CPU tests with text/GPU services modeled; real font appearance and menu touch/animation still require hardware verification')
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--dump',type=Path,default=(Path(__file__).resolve().parents[1]/'local/game'));p.add_argument('--build',type=Path,required=True)
    a=p.parse_args();result=verify(a.dump,a.build);(a.build/'runtime-ui-checks.json').write_text(json.dumps(result,indent=2)+'\n');print('PASS: runtime tables, reload/size isolation, unscaled command-atlas glyphs, native colors/opacity, centered baselines and no installed RomFS assets')
