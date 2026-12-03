#!/usr/bin/env python3
"""Execute offline DLC routing, local IPC, RomFS names and list interaction.

Kernel/services and GPU submissions are modeled. The compiled browser and
native title-entry branch execute as A32; no console/network test is implied.
"""
import argparse
import json
from pathlib import Path
import struct
import sys
from arm_subset import Arm
from check_burroughs import read_string
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from build_patch import apply_ips
from integrate_fps import encode_branch
STATE=0x4fe720
PAGE=0x4eff40
TITLE='0004000000141C00'
IPC=0x920000


def put(cpu,where,data):
    for i,b in enumerate(data):cpu.write(where+i,b,1)


def romfs(name='Installed quest',quests=None):
    # Synthetic level-3 image with exactly tbl/SubQuestData.tbb.
    quests=quests or [(name,f'Objective for {name}.')]
    payload=436*len(quests);file_size=48+payload
    b=bytearray(max(0x500,0x100+file_size))
    struct.pack_into('<10I',b,0,40,40,4,0x30,56,0x68,4,0x70,64,0x100)
    struct.pack_into('<6I',b,0x30,0xffffffff,0xffffffff,24,0xffffffff,0xffffffff,0)
    struct.pack_into('<6I',b,0x48,0,0xffffffff,0xffffffff,0,0xffffffff,6)
    b[0x60:0x66]='tbl'.encode('utf-16le')
    struct.pack_into('<IIQQII',b,0x70,24,0xffffffff,0,file_size,0xffffffff,32)
    b[0x90:0xb0]='SubQuestData.tbb'.encode('utf-16le')
    struct.pack_into('<4I',b,0x100,0x52434254,32,1,0)
    struct.pack_into('<4I',b,0x120,0x314c4254,payload,436,16)
    for i,(title,objective) in enumerate(quests):
        at=0x130+436*i
        assert len(title)<48 and len(objective)<64
        b[at+8:at+8+len(title)+1]=title.encode()+b'\0'
        b[at+232:at+232+len(objective)+1]=objective.encode()+b'\0'
    return bytes(b)


def romfs_items(items, filename='ItemTable.tbb', stride=48):
    # Synthetic level-3 image with tbl/<filename> containing a multi-chunk TBCR/TBL1 table.
    chunk0_payload = stride * len(items)
    file_size = 32 + 16 + chunk0_payload
    fname_utf16 = filename.encode('utf-16le')
    b = bytearray(max(0x500, 0x100 + file_size))
    struct.pack_into('<10I', b, 0, 40, 40, 4, 0x30, 56, 0x68, 4, 0x70, 32 + len(fname_utf16), 0x100)
    struct.pack_into('<6I', b, 0x30, 0xffffffff, 0xffffffff, 24, 0xffffffff, 0xffffffff, 0)
    struct.pack_into('<6I', b, 0x48, 0, 0xffffffff, 0xffffffff, 0, 0xffffffff, 6)
    b[0x60:0x66] = 'tbl'.encode('utf-16le')
    struct.pack_into('<IIQQII', b, 0x70, 24, 0xffffffff, 0, file_size, 0xffffffff, len(fname_utf16))
    b[0x90:0x90 + len(fname_utf16)] = fname_utf16
    struct.pack_into('<4I', b, 0x100, 0x52434254, 32, 1, 0)
    struct.pack_into('<4I', b, 0x120, 0x314c4254, chunk0_payload, stride, 16)
    for i, name in enumerate(items):
        at = 0x130 + stride * i
        raw = name.encode()
        b[at:at + len(raw) + 1] = raw + b'\0'
    return bytes(b)


class LocalServices:
    def __init__(self,cpu,syms,records=(),failure=None):
        self.cpu=cpu;self.syms=syms;self.records=records;self.failure=failure
        self.handles=set();self.commands=[];self.paths=[];self.keys=set()
        self.thumbs=[];self.sprites=[];self.groups=[];self.loads=[];self.draws=[];self.help=[];self.pops=0;self.rects=[];self.touch=0;self.y=0
        self.images={index:romfs(f'Installed quest {index}') for index,flags in records if index}
        cpu.stubs[syms['smt_ipc_buffer']]=lambda m:m.r.__setitem__(0,IPC)
        cpu.stubs[syms['smt_ipc_connect']]=self.connect
        cpu.stubs[syms['smt_ipc_send']]=self.send
        cpu.stubs[syms['smt_ipc_close']]=self.close
        cpu.stubs[0x2c1884]=lambda m:m.r.__setitem__(0,int(tuple(m.r[:2]) in self.keys))
        cpu.stubs[0x29f174]=lambda m:self.help.append(read_string(m,m.r[0]))
        cpu.stubs[0x2b9224]=lambda m:None
        cpu.stubs[0x2bf4b4]=lambda m:self.sprites.append(tuple(m.r[:4]))
        cpu.stubs[0x2bf5ac]=lambda m:self.groups.append(tuple(m.r[:4]))
        cpu.stubs[0x2c4e7c]=lambda m:self.loads.append(('layout',m.r[0]))
        cpu.stubs[0x2c5b0c]=lambda m:self.loads.append(('texture',m.r[0],m.r[1]))
        cpu.stubs[syms['smt_native_layout']]=self.layout
        cpu.stubs[0x2b01e8]=lambda m:m.r.__setitem__(0,0x960000)
        cpu.stubs[0x2af930]=self.thumb
        cpu.stubs[0x2be7d0]=lambda m:self.draws.append((read_string(m,m.r[2]),m.r[1]))
        cpu.stubs[0x2b7178]=lambda m:m.r.__setitem__(0,7*len(read_string(m,m.r[0])))
        cpu.stubs[0x29e35c]=self.create
        cpu.stubs[0x29d964]=lambda m:m.r.__setitem__(0,self.touch)
        cpu.stubs[0x1c35a0]=lambda m:m.r.__setitem__(0,self.y)
        cpu.stubs[0x2b9068]=self.pop

    def thumb(self,m):
        assert m.r[0]==0x960000
        descriptor,options=m.r[1:3]
        primitive=m.read(descriptor+12)
        width=m.read(primitive,2);height=m.read(primitive+2,2)
        if width==40 and height==40:
            assert m.read(options+20)==40 and m.read(options+24)==40 and m.read(options+12)==20
            return
        assert m.read(options+24)==height and 12<=height<=132
        assert m.read(options+20)==2 and m.read(options+12)==24
        self.thumbs.append((height,m.read(options+8)))

    def layout(self,m):
        assert m.r[0] in (29,58)
        slot=m.r[1]
        if m.r[0]==29:
            at=0x948000+slot*20
            m.write(at+8,10,2);m.write(at+10,10,2)
            prim=0x958000+slot*4
            m.write(at+12,prim);m.write(prim,24,2);m.write(prim+2,24,2)
            m.r[0]=at;return
        at=0x940000+slot*20
        coords={
            4:(88,3),27:(34,172),28:(210,172),98:(56,10),
            12:(81,36),13:(81,58),14:(81,80),15:(81,102),16:(81,124),17:(81,146),
        }
        if 136<=slot<=138:x,y=20,18+57*(slot-136)
        else:x,y=coords.get(slot,(0,0))
        m.write(at+8,x,2);m.write(at+10,y,2)
        prim=0x950000+slot*4
        m.write(at+12,prim)
        if slot==4:m.write(prim,224,2);m.write(prim+2,14,2)
        else:m.write(prim,2,2);m.write(prim+2,132,2)
        m.r[0]=at

    def connect(self,m):
        assert read_string(m,m.r[1])=='srv:'
        if self.failure=='connect':m.r[0]=0xffffffff;return
        self.handles.add(10);m.write(m.r[0],10);m.r[0]=0

    def close(self,m):
        assert m.r[0] in self.handles
        self.handles.remove(m.r[0]);m.r[0]=0

    def create(self,m):
        self.rects.append(m.r[:4]);m.r[0]=13

    def pop(self,m):self.pops+=1

    def send(self,m):
        c=[m.read(IPC+4*i) for i in range(13)]
        cmd=c[0];handle=m.r[0]
        assert handle in self.handles
        self.commands.append((handle,cmd));m.r[0]=0;m.write(IPC+4,0)
        if handle==10:
            if cmd==0x10002:
                assert c[1:3]==[0x20,0]
                if self.failure=='register':m.write(IPC+4,0xffffffff)
            else:
                assert cmd==0x50100 and c[4]==1
                if c[1:4]==[0x613a6d61,0x7070,6]:
                    if self.failure=='am':m.write(IPC+4,0xffffffff);return
                    self.handles.add(11);m.write(IPC+12,11)
                else:
                    assert c[1:4]==[0x553a7366,0x524553,7]
                    if self.failure=='fs':m.write(IPC+4,0xffffffff);return
                    self.handles.add(12);m.write(IPC+12,12)
        elif handle==11:
            if cmd==0x100100c0:
                assert c[1:4]==[1,int(TITLE,16)&0xffffffff,0x4008c]
                if self.failure in ('count','missing','missing_hardware'):
                    result=0xffffffff if self.failure=='count' else 0xd8a083fa if self.failure=='missing_hardware' else 0xc8800001
                    m.write(IPC+4,result);return
                m.write(IPC+8,len(self.records))
            else:
                assert cmd==0x10030142
                assert c[2:5]==[1,int(TITLE,16)&0xffffffff,0x4008c]
                assert c[6]==(c[1]*24<<4)|12
                if self.failure=='list':m.write(IPC+4,0xffffffff);return
                rows=self.records[c[5]:c[5]+c[1]]
                for i,(index,flags) in enumerate(rows):
                    put(m,c[7]+24*i,struct.pack('<HHIQB7x',index,0x4000,index+100,500,flags))
                m.write(IPC+8,len(rows))
        elif handle==12:
            if cmd==0x8010002:
                assert c[1:3]==[0x20,0]
            else:
                assert cmd==0x8030204 and c[1:9]==[0,0x2345678a,2,16,2,20,1,0]
                archive=[m.read(c[10]+4*i) for i in range(4)]
                path=[m.read(c[12]+4*i) for i in range(5)]
                assert archive==[int(TITLE,16)&0xffffffff,0x4008c,1,0]
                assert path[0]==0 and path[2:]==[0,0,0]
                assert (path[1],1) in [(index,flags&1) for index,flags in self.records]
                self.paths.append(path[1]);self.index=path[1]
                if self.failure=='open':m.write(IPC+4,0xffffffff);return
                self.handles.add(13);m.write(IPC+12,13)
        else:
            assert handle==13
            if cmd==0x8080000:return
            image=self.images[self.index]
            if cmd==0x8040000:
                if self.failure=='read':m.write(IPC+4,0xffffffff);return
                m.write(IPC+8,len(image)&0xffffffff);m.write(IPC+12,len(image)>>32);return
            assert cmd==0x80200c2 and c[2]==0 and c[4]==(c[3]<<4)|12
            if self.failure=='read':m.write(IPC+4,0xffffffff);return
            out=image[c[1]:c[1]+c[3]]
            put(m,c[5],out);m.write(IPC+8,len(out))


def verify(dump,build):
    # The installed game's descriptors, rather than host-made artwork or
    # spacing constants, define the header, card geometry and native frame.
    ttd=(dump/'romfs/tex/dlc.ttd').read_bytes()
    offset,count=struct.unpack_from('<II',ttd,28)
    assert count==163
    for slot,y in enumerate((18,75,132)):
        record=struct.unpack_from('<4H2h2I',ttd,offset+(136+slot)*20)
        assert record[4:6]==(20,y)
        assert struct.unpack_from('<2H',ttd,48+80*record[6])==(270,54)
    for i in range(1,4):
        assert (dump/f'romfs/tex/stex/dlc/dlc00{i}.stex').read_bytes()[:4]==b'STEX'
    manifest=json.loads((build/'manifest.json').read_text());syms=manifest['symbols']
    patch=build/f'luma/titles/{TITLE}/code.ips'
    if manifest.get('sd_payload'):patch=build/'validation-full.ips'
    code=apply_ips((dump/'exefs/code.bin').read_bytes(),patch.read_bytes())
    assert struct.unpack_from('<I',code,0x1ea208-0x100000)[0]==encode_branch(0x1ea208,0x1ea1f8,cond=0)
    for site in (0x1eb21c,0x1eb230):
        assert struct.unpack_from('<I',code,site-0x100000)[0]==syms['smt_title_addons_top']
    # The selected DLC row joins the same normal panel transition as Settings;
    # it never reaches the original Add-On title shutdown/shop state.
    route=Arm(code);route.r[5]=0x910000;route.r[7]=1;route.z=True
    route.run(0x1ea208,stop=0x1ea2b0)
    assert route.read(0x910000+97,1)==1 and route.r[4]==0
    route=Arm(code);route.z=False;route.run(0x1ea208,stop=0x1ea648)
    for records in [[],[(0,1)],[(0,1),(1,3),(2,0),(3,2),(4,1)],[(i,3) for i in range(18)]]:
        m=Arm(code);s=LocalServices(m,syms,records)
        m.run(syms['smt_addons_begin'],limit=300000)
        expected=[index for index,flags in records if index and flags&1]
        assert m.read(STATE)==len(expected) and m.read(STATE+20)==0
        assert not s.handles and s.paths==expected
        for i,index in enumerate(expected):
            entry=STATE+32+56*i
            assert m.read(entry)==index
            assert read_string(m,entry+4)==f'Installed quest {index}'
        m.run(syms['smt_addons_update'])
        m.run(syms['smt_addons_draw'],[0,0])
        assert s.loads==[('layout',58)]+[('texture',58,i) for i in range(3)]+[('layout',29),('texture',29,0)]
        assert (2,58,7,0) in s.groups and (2,58,141,0) in s.sprites
        assert not any(sprite[1]==47 for sprite in s.sprites)
        assert all(sprite[2]!=96 for sprite in s.sprites)
        assert s.rects==[[20,18,270,171]]
        assert sum(sprite[2]==91 for sprite in s.sprites)==min(3,len(expected))
        assert len(s.thumbs)==(2 if len(expected)>3 else 0)
        if s.thumbs:assert s.thumbs==[(max(12,396//len(expected)),0)]*2
        if expected:
            assert (2,58,13,20) in s.groups and (2,58,14,20) in s.groups
            assert sum(g[2]==10 for g in s.groups)==min(3,len(expected))
            assert sum(g[2]==11 for g in s.groups)==min(3,len(expected))
            assert sum(sprite[2]==88 for sprite in s.sprites)==max(0,3-len(expected))
        if not expected:assert 'No add-on content installed.' in [name for name,color in s.draws]
        else:
            s.keys.add((5,2));m.run(syms['smt_addons_update']);s.keys.clear()
            assert m.read(STATE+4)==len(expected)-1
            assert not s.handles
            assert read_string(m,STATE+1868)==f'Objective for Installed quest {expected[-1]}.'
            assert m.read(STATE+8)==max(0,len(expected)-3)
            m.run(syms['smt_addons_update']);s.touch=6;s.y=18
            m.run(syms['smt_addons_update']);s.touch=0
            assert m.read(STATE+4)==m.read(STATE+8)
        s.keys.add((1,2));assert m.run(syms['smt_addons_update'])==1
        assert s.pops==1 and m.read(STATE+24)==0xffffffff
    for failure in ('connect','register','am','count','list','missing','missing_hardware','fs','open','read'):
        m=Arm(code);s=LocalServices(m,syms,[(0,1),(1,3)],failure)
        m.run(syms['smt_addons_begin'],limit=300000)
        assert not s.handles,failure
        error=failure in ('connect','register','am','count','list')
        assert m.read(STATE+20)==int(error),failure
        if error:
            stages={'connect':1,'register':2,'am':3,'count':4,'list':6}
            m.run(syms['smt_addons_draw'],[0,0])
            assert f'DLC {stages[failure]}: FFFFFFFF' in [name for name,color in s.draws],failure
        if failure in ('fs','open','read'):assert read_string(m,STATE+36)=='Add-on 0001'
        if failure in ('missing','missing_hardware'):
            assert m.read(STATE)==0
            m.run(syms['smt_addons_draw'],[0,0])
            assert 'No add-on content installed.' in [name for name,color in s.draws]
    # Native AM session stays open. A second am:app connection may be refused
    # or uninitialized on hardware; it is unnecessary when the game owns one.
    for failure in (None,'am','connect','register','fs','missing_hardware'):
        m=Arm(code);s=LocalServices(m,syms,[(1,3)],failure)
        m.write(0x472a58,11);s.handles.add(11)
        m.run(syms['smt_addons_begin'],limit=300000)
        assert s.handles=={11} and m.read(0x472a58)==11
        assert m.read(STATE)==(0 if failure=='missing_hardware' else 1) and m.read(STATE+20)==0
        assert s.commands[0]==(11,0x100100c0)
    # Malformed local metadata cannot poison menu strings or escape bounds.
    for offset,value in [(0,0),(16,0xffffffff),(0x48+20,0xffffffff),(0x70+28,0xffffffff),(0x104,0xffffffff),(0x124,0xffffffff),(0x138,1)]:
        m=Arm(code);s=LocalServices(m,syms,[(1,3)])
        image=bytearray(s.images[1]);struct.pack_into('<I',image,offset,value);s.images[1]=bytes(image)
        m.run(syms['smt_addons_begin'],limit=300000)
        assert not s.handles and m.read(STATE)==1
        assert read_string(m,STATE+36)=='Add-on 0001',(offset,value)
    # The title callback chooses the DLC browser only for original row 3.
    for selection in (2,3):
        m=Arm(code);s=LocalServices(m,syms,[(1,3)])
        obj,title=0x890000,0x891000;m.write(0x44e300,title);m.write(title+8,selection)
        m.stubs[0x2f4cf0]=lambda cpu:cpu.write(0x44e2d0,obj)
        m.run(syms['smt_title_settings_begin'],limit=300000)
        assert m.read(PAGE)==(3 if selection==3 else 2)
        assert bool(s.commands)==(selection==3)
        s.groups.clear();s.draws.clear()
        for eye in range(2):
            m.run(syms['smt_title_addons_top'])
            assert m.read(title+4,1)==1
        if selection!=3:
            assert not s.groups and not s.draws
            continue
        assert sum(g[:3]==(2,17,0) for g in s.groups)==2
        assert sum(g[:3]==(2,58,3) for g in s.groups)==2
        assert not any(g[:3]==(2,58,11) for g in s.groups)
        assert ('Installed quest 1',0x181818ff) in s.draws
        assert ('1 Block',0x4b4b4bff) in s.draws
        assert ('Category',0xf49800ff) in s.draws
        assert ('Challenge Quest',0x4b4b4bff) in s.draws
        assert ('Installed Add-Ons',0xf49800ff) in s.draws
        assert ('1 / 1',0x4b4b4bff) in s.draws
        assert sum(name=='Objective for Installed quest 1.' for name,color in s.draws)==2
        # When the shared title panel has gone away, the top scene is native.
        m.write(0x44e2d0,0);s.groups.clear();s.draws.clear()
        m.run(syms['smt_title_addons_top']);assert not s.groups and not s.draws
        m.write(0x44e2d0,obj)
        m.write(obj+8,1)
        m.stubs[0x2bdb14]=lambda cpu:None
        m.stubs[0x2befd0]=lambda cpu:cpu.r.__setitem__(0,0)
        m.stubs[0x2befc4]=lambda cpu:cpu.r.__setitem__(0,0)
        m.run(syms['smt_title_settings_update'])
        m.run(syms['smt_title_settings_draw'])
        assert 'Graphics' not in [name for name,color in s.draws]
        s.keys.add((1,2));m.run(syms['smt_title_settings_update']);assert m.read(obj+8)==3
        assert s.pops==1
    # Details come from each selected pack, including multiple quests. The
    # six original text rows bound wrapping even for malformed metadata.
    m=Arm(code);s=LocalServices(m,syms,[(1,3)])
    quests=[('First quest','First objective.'),('Second quest','Second objective.'),('Third quest','Third objective.')]
    s.images[1]=romfs(quests=quests)
    m.run(syms['smt_addons_begin'],limit=300000)
    assert m.read(STATE+1864)==6
    assert [read_string(m,STATE+1868+64*i) for i in range(6)]==[v for pair in quests for v in pair]
    m.write(0x44e2d0,0x890000);m.write(PAGE,3)
    m.run(syms['smt_title_addons_top'])
    assert all(value in [name for name,color in s.draws] for value in ['First quest','First objective.','Second quest','Second objective.','Third quest','Third objective.'])
    s.images[1]=romfs(quests=[('A long quest title with many separate words','A description that needs to wrap across several of the rows.')])
    m.run(syms['smt_addons_begin'],limit=300000)
    assert 1<m.read(STATE+1864)<=6
    for i in range(m.read(STATE+1864)):
        assert len(read_string(m,STATE+1868+64*i))*7<=295
    # Non-quest DLC packs (equipment/items) resolve names from ItemTable.tbb.
    m=Arm(code);s=LocalServices(m,syms,[(2,3)])
    s.images[2]=romfs_items(['Dummy','White Samurai Apparel','Samurai Hair'])
    m.run(syms['smt_addons_begin'],limit=300000)
    assert read_string(m,STATE+36)=='White Samurai Apparel'
    assert m.read(STATE+1864)>=1
    assert 'equipment set' in read_string(m,STATE+1868)
    assert not s.handles
    report=dict(passed=True,real_console_tested=False,installed_only=True,
                ipc='srv registration, am:app count/list, FS read-only RomFS access',
                checks=['title routing','names from DLC RomFS','absent/unowned content filtering',
                        'native DLC resources/header/cards/frame','original card geometry',
                        'both top eyes','top scene restoration','selected pack descriptions','bounded wrapping',
                        'empty list','scroll/wrap','touch and cleanup','service failures','malformed metadata'])
    (build/'offline-addons-checks.json').write_text(json.dumps(report,indent=2)+'\n')
    print('PASS: offline DLC title route, installed-only local IPC, RomFS names, empty/error states, scrolling, touch and cleanup')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--dump',type=Path,required=True);p.add_argument('--build',type=Path,required=True)
    a=p.parse_args();verify(a.dump,a.build)
