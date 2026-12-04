#!/usr/bin/env python3
"""Shared camp/title Settings, real audio conversions/apply and look hooks.

Widget/assets/text submission are modeled. Native input, constructors, audio
conversion tables, audio apply dispatch and camera hooks execute as A32.
"""
import argparse,json,struct,sys
from pathlib import Path
from arm_subset import Arm
from check_config_menu import fixture,OBJECT,GLOBAL,SCRIPT,MESSAGE
from check_burroughs import table_services,native_group,read_string
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from build_patch import apply_ips,branch
from analyze_config import tables
PAGE=0x4eff40
LOOK=0x4eff30
AUDIO=0x44e0f8

def touch_registry(m):
    root=0x8f0000
    m.write(0x43dcb4,root);m.write(root+0x64a,10,2);m.write(root+0x64e,0xffff,2)
    m.stubs.pop(0x29d964,None);m.stubs.pop(0x2b9068,None)
    return root

def audio_services(m):
    refresh=[];sounds=[];voices=[]
    root=0x8e0000
    for i in range(2):
        owner=root+0x100*i
        m.write(0x4e1f68+0x1210+4*i,owner);m.write(owner,100+i)
    m.stubs[0x2bcde8]=lambda cpu:refresh.append((cpu.r[0],cpu.r[1],number(cpu.fp[0])))
    m.stubs[0x2b9224]=lambda cpu:sounds.append(cpu.r[0])
    m.stubs[0x2bc26c]=lambda cpu:None
    m.stubs[0x2bfff0]=lambda cpu:cpu.r.__setitem__(0,777)
    m.stubs[0x2bfe50]=lambda cpu:voices.append((cpu.r[:4],cpu.fp[:2]))
    m.stubs[0x2c0be8]=lambda cpu:cpu.r.__setitem__(0,0x900000)
    return refresh,sounds,voices

def bits(x):return struct.unpack('<I',struct.pack('<f',x))[0]
def number(x):return struct.unpack('<f',struct.pack('<I',x))[0]

def verify(dump,build):
    # GCC uses SMLABB for the slider coordinate-to-step calculation. Check
    # signed halfword extraction and NZCV preservation before exercising it.
    for left,right,acc in ((0,6,55),(110,6,55),(-7,6,55),(0x1234ffff,3,-4)):
        cpu=Arm(b'');cpu.write(0x8200000,0xe1031283)
        cpu.r[3]=left&0xffffffff;cpu.r[2]=right&0xffffffff;cpu.r[1]=acc&0xffffffff
        cpu.n,cpu.z,cpu.c,cpu.v=True,False,True,True
        cpu.run(0x8200000,stop=0x8200004)
        short=(left&0xffff)-0x10000 if left&0x8000 else left&0xffff
        assert cpu.r[3]==(short*right+acc)&0xffffffff
        assert (cpu.n,cpu.z,cpu.c,cpu.v)==(True,False,True,True)
    report=json.loads((build/'manifest.json').read_text());syms=report['symbols']
    stock=(dump/'exefs/code.bin').read_bytes()
    code=apply_ips(stock,(build/'luma/titles/0004000000141C00/code.ips').read_bytes())
    assert report['full_settings'] and report['native_cstick']
    runtime=report.get('runtime_assets',False)
    romfs=build/('validation/titles/0004000000141C00/romfs' if runtime else 'luma/titles/0004000000141C00/romfs')
    old_title=tables((dump/'romfs/title/TitleTable.tbb').read_bytes())
    title=tables((romfs/'title/TitleTable.tbb').read_bytes())
    assert title[0][2][2*86:2*86+22].split(b'\0')[0]==b'Settings'
    assert title[0][2][:2*86]==old_title[0][2][:2*86]
    assert title[0][2][3*86:3*86+22]==old_title[0][2][3*86:3*86+22]
    assert title[0][2][3*86+22:].split(b'\0')[0]==b'View installed add-on content.'
    assert title[1][2]==old_title[1][2]
    assert struct.unpack_from('<I',code,0x1ea3d0-0x100000)[0]==branch(0x1ea3d0,syms['smt_title_settings_begin'],True)
    assert struct.unpack_from('<I',code,0x2f4ed0-0x100000)[0]==syms['smt_title_settings_update']
    assert struct.unpack_from('<I',code,0x2f4ee8-0x100000)[0]==syms['smt_title_settings_draw']
    # Exercise the complete native content route, including the outer command
    # filter that previously discarded new pages before their draw callback.
    route=Arm(code);route.write(0x43da90,0x850000)
    for address in (0x2befd0,0x2befc4):route.stubs[address]=lambda cpu:cpu.r.__setitem__(0,0)
    calls=[]
    route.stubs[syms['smt_settings_draw']]=lambda cpu:calls.append('panel')
    route.stubs[0x194a08]=lambda cpu:calls.append('playlog')
    for command,expected in ((29,['panel']),(30,['panel']),(31,['panel']),(39,['panel']),(40,[]),(41,['playlog'])):
        calls.clear();route.run(0x197054,[command,0]);assert calls==expected,(command,calls)
    # Render the actual three-icon menu, including each selected command's
    # enlarged native label. Only animation/GPU submissions are modeled.
    icon_menu=Arm(code);icon_parent=0x850000
    table_services(icon_menu,(romfs/'camp/CampComTable.tbb').read_bytes(),set())
    icon_menu.write(0x43da90,icon_parent);icon_menu.write(icon_parent+0x98,13,1)
    icon_menu.write(icon_parent+0xad,3,1);icon_menu.write(icon_parent+0x18,2)
    icon_menu.stubs[0x28f97c]=lambda cpu:cpu.r.__setitem__(0,1)
    icon_menu.stubs[0x29ec60]=lambda cpu:cpu.r.__setitem__(0,3)
    for address in (0x2befd0,0x2befc4,0x29d964,0x2bf764):icon_menu.stubs[address]=lambda cpu:cpu.r.__setitem__(0,0)
    if runtime:
        # Execute the real position hook inside the real native icon drawer.
        # A standalone descriptor test alone cannot establish visible spacing.
        raw_layout=(dump/'romfs/tex/commandmenu.ttd').read_bytes()
        for i in range(32):
            for j,b in enumerate(raw_layout[0x22e0+20*i:0x22e0+20*i+12]):icon_menu.write(0x8c0000+80*i+j,b,1)
        icon_menu.stubs[syms['smt_native_layout']]=lambda cpu:cpu.r.__setitem__(0,0x8c0000+80*cpu.r[1])
    else:icon_menu.stubs[0x2bf724]=lambda cpu:cpu.r.__setitem__(0,0x8c0000)
    submitted=[];icon_positions=[]
    def submit_icon(cpu):
        submitted.append(cpu.r[2]);icon_positions.append((cpu.r[2],cpu.r[3]))
    icon_menu.stubs[0x2bf4b4]=submit_icon
    if runtime:icon_menu.stubs[syms['smt_runtime_label']]=lambda cpu:submitted.append(cpu.r[2])
    for selection in range(3):
        icon_menu.stubs[0x29ec10]=lambda cpu,selection=selection:cpu.r.__setitem__(0,selection)
        submitted.clear();icon_positions.clear();icon_menu.run(0x1977ac)
        for i in range(3):
            selected=int(i==selection)
            assert 770+2*i+selected in submitted,(selection,submitted)
            assert ((66,75,61)[i]+43*selected if runtime else 776+2*i+selected) in submitted,(selection,submitted)
            if runtime:
                icon=(66,75,61)[i]+43*selected
                assert (icon,100+38*i) in icon_positions,(selection,icon,icon_positions)
    flags={0x405,0x408,0x464,0x556,0x555,0x557}
    m,events,inputs=fixture(code,dump,flags,object_bytes=report['native_object_bytes'])
    if 'smt_preferences_poll' in syms:m.stubs[syms['smt_preferences_poll']]=lambda cpu:None
    registry=touch_registry(m)
    refresh,sounds,voices=audio_services(m)
    parent=0x850000
    table=(romfs/'camp/CampComTable.tbb').read_bytes()
    table_services(m,table,flags);assert native_group(m,9)[-1]==40
    m.write(0x43da90,parent);m.write(parent+0x98,9,1);m.write(parent+0x18,6)
    selected=[6]
    m.stubs[0x29ec10]=lambda cpu:cpu.r.__setitem__(0,selected[0])
    assert native_group(m,13)==[29,30,31,32]
    settings_record=m.run(0x292b50,[40])
    # Execute the native child-group decision and dispatch. A group must never
    # allocate the option owner: its children are native command icons.
    m.r[4]=parent;m.r[8]=settings_record
    m.run(0x332c10,stop=0x332cc0)
    assert m.read(GLOBAL)==0
    m.r[4]=parent;m.r[8]=settings_record
    m.stubs[0x26a65c]=lambda cpu:None
    m.run(0x332d2c,stop=0x332d48)
    assert m.read(parent+0x9a,1)==13
    widget_counts=[]
    widget_init=m.stubs[0x29fb50]
    def initialize_widget(cpu):
        if cpu.r[0]==parent+0x34:widget_counts.append(cpu.r[1]);cpu.r[0]=1
        else:widget_init(cpu)
    m.stubs[0x29fb50]=initialize_widget
    m.stubs[0x29ebc0]=lambda cpu:None
    m.r[4]=parent
    m.run(0x32d15c,stop=0x32d1a0)
    assert m.read(parent+0x98,1)==13 and m.read(parent+0x99,1)==9
    assert widget_counts==[4]
    # Native Back searches for the command owning this group and finds
    # Settings's parent Burroughs, without a hardcoded custom back screen.
    m.r[4]=parent;m.run(0x332fa8,stop=0x3330a4)
    assert m.read(parent+0x9a,1)==9
    m.write(parent+0x98,13,1);selected[0]=0
    for address in (0x26a868,0x2bdb14,0x26d878,0x26a82c,0x29cf4c):m.stubs[address]=lambda cpu:None
    m.run(0x1d0648)
    assert m.read(GLOBAL)==OBJECT and m.read(parent+0x20)==43
    assert m.read(PAGE)==1 and m.read(PAGE+4)==OBJECT
    # Original Difficulty remains independently selectable and its table/help
    # are not rewritten to disguise the custom page's wrong description.
    difficulty=m.read(OBJECT+0x80)
    help_text=[]
    m.stubs[0x29f174]=lambda cpu:help_text.append(read_string(cpu,cpu.r[0]))
    m.run(syms['smt_settings_update']);assert m.read(OBJECT+0x64)==1
    assert help_text[-1]=='Select a display mode.'
    m.stubs[syms['smt_cstick_poll']]=lambda cpu:None
    m.stubs[0x11c5ec]=lambda cpu:cpu.r.__setitem__(0,1)
    m.stubs[0x124f0c]=lambda cpu:cpu.r.__setitem__(0,0)
    m.stubs[0x125c10]=lambda cpu:cpu.r.__setitem__(0,0)
    m.stubs[0x2c6c64]=lambda cpu:cpu.r.__setitem__(slice(0,2),divmod(cpu.r[0],cpu.r[1]))
    del m.stubs[0x2c1884]
    m.write(0x4650ac,12);m.write(0x4650b0,4)
    m.write(0x4c63f4,0x702);m.write(0x4e3be0,1,1)
    visible_help=[]
    def update(mask=0,alternate=False):
        m.write(0x4650a8,int(alternate))
        m.write(0x4e3c28,0 if alternate else mask);m.write(0x4e3c48,mask if alternate else 0)
        m.run(0x1078d8);m.run(syms['smt_settings_update'])
        visible_help.append(help_text[-1])
    def tap(mask,alternate=False):update(mask,alternate);update(0,alternate)
    update();assert help_text[-1]=='Select a display mode.'
    assert m.read(PAGE+56)==1
    drawn=[];sprites=[]
    m.stubs[0x2be7d0]=lambda cpu:drawn.append((read_string(cpu,cpu.r[2]),cpu.r[1],number(cpu.fp[0]),number(cpu.fp[1])))
    m.stubs[0x2b7178]=lambda cpu:cpu.r.__setitem__(0,len(read_string(cpu,cpu.r[0]))*6)
    for address in (0x2bf4b4,0x2bf5ac):
        m.stubs[address]=lambda cpu,address=address:sprites.append((address,cpu.r[:4]+[cpu.read(cpu.r[13]+i*4) for i in range(2)]))
    driver=0x8b0000;m.write(0x44ea00,driver);m.write(driver+0x12ac+28,0x8b8000)
    m.stubs[0x8b8000]=lambda cpu:None
    def draw():
        drawn.clear();sprites.clear();m.run(syms['smt_settings_draw'],[0,0])
        if runtime:
            assert drawn[0][1:]==(0xe09800ff,10.0,2.0)
            assert all(any(a==0x2bf4b4 and r[:3]==[2,47,i] for a,r in sprites) for i in (0,1))
        return [d[0] for d in drawn][1:] if runtime else [d[0] for d in drawn]
    def page():return m.read(PAGE+56)
    def back():
        tap(2)
        assert m.read(OBJECT+0x64)==3 and m.run(0x19296c)==1
        assert m.read(parent+0x98,1)==13 and m.read(registry+0x64a,2)==10
        m.run(0x1a0d7c);assert m.read(GLOBAL)==0
    def open_(section):
        if m.read(GLOBAL):back()
        selected[0]=section-1
        m.write(parent+0x18,6)
        m.run(0x1d0648)
        assert m.read(parent+0x20)==43 and page()==section
        update();update()
    def row(index):
        for _ in range(10):
            if m.read(PAGE+8)==index:return
            tap(0x80)
        raise AssertionError(('row navigation',page(),index,m.read(PAGE+8)))
    for i in range(3):
        for highlight in (0,1):
            m.run(0x2ccbcc,[29+i,0x8c0000,0x8c0004,highlight])
            assert m.read(0x8c0000)==((66,75,61)[i]+43*highlight if runtime else 776+2*i+highlight)
            assert m.read(0x8c0004)==770+2*i+highlight
    update(1);update(1);update(1);assert page()==1 and m.read(0x4eff00)==0;update()
    assert draw()==['Display Mode','Original','Frame Rate','30 FPS','Ghosting','On']
    if not runtime:assert any(a==0x2bf5ac and r[:3]==[2,47,14] for a,r in sprites)
    for expected in (1,2,3,4,0):tap(0x10);assert m.read(0x4eff00)==expected
    row(1);tap(0x10);assert m.read(0x4eff84)==1
    assert '60 FPS' in draw();tap(0x400);assert m.read(0x4eff84)==0
    for index,mask,label in ((2,1,'Ghosting'),(3,2,'Bloom')):
        row(index);tap(0x10);assert m.read(0x4eff80)==mask
        assert label in draw() and drawn[-1][0]=='Off'
        tap(0x400);assert m.read(0x4eff80)==0
    assert m.read(PAGE+12)==1
    back();assert m.read(GLOBAL)==0
    open_(2);assert help_text[-1]=='Adjust horizontal speed.'
    for expected in (125,150,175,200,200):tap(0x10);assert m.read(LOOK)==expected
    for expected in (175,150,125,100):tap(0x20);assert m.read(LOOK)==expected
    tap(0x20,True);assert m.read(LOOK)==75
    tap(0x400);assert m.read(LOOK)==100
    for index,option,label in ((1,0,'Vertical Camera'),(2,1,'Invert Camera'),(3,3,'Vertical Sensitivity'),
            (4,4,'Look Up Limit'),(5,5,'Look Down Limit'),(6,6,'Reset Tilt with L+R'),(7,7,'ZL Function'),(8,8,'ZR Function')):
        row(index);before=m.read(0x4eff90+option*4)
        tap(0x10);assert m.read(0x4eff90+option*4)!=before
        assert label in draw()
        tap(0x400);assert m.read(0x4eff90+option*4)==0
    row(2)
    for value,axes in (('X',(1,0)),('Y',(0,1)),('X+Y',(1,1)),('Off',(0,0))):
        tap(0x10)
        assert [m.run(syms['smt_camera_option'],[i]) for i in (1,2)]==list(axes)
        assert value in draw()
    tap(0x20);assert 'X+Y' in draw()
    tap(0x400);assert 'Off' in draw()
    back();assert m.read(GLOBAL)==0
    # Every native volume path remains on Audio, not a row-number-dependent
    # branch in Graphics/Controls. Sliders still use real native level tables.
    open_(3)
    for i,v in enumerate((50,80,80,48)):m.write(AUDIO+i,v,1)
    audio_rows=[]
    for channel,help_expected in enumerate(('Adjust music volume.',
                      'Adjust effects volume.','Adjust voice volume.')):
        row(channel);assert help_text[-1]==help_expected
        tap(0x20);assert m.read(AUDIO+channel,1)==(45 if channel==0 else 70)
        assert m.read(AUDIO+4,1)==1
        assert [m.read(a,1) for a in (0x44e098,0x44e0b0,0x4c5819,0x44e0b1)]==[m.read(AUDIO+i,1) for i in range(4)]
        assert [r[:2] for r in refresh[-2:]]==[(100,1),(101,1)]
        expected_gain=0 if m.read(AUDIO,1)==0 else min(2,1+(m.read(AUDIO,1)-64)*2/127)
        assert abs(refresh[-1][2]-expected_gain)<.000001
        tap(0x400)
        for _ in range(15):tap(0x10)
        assert m.read(AUDIO+channel,1)==(90 if channel==0 else 120)
        for _ in range(15):tap(0x20)
        assert m.read(AUDIO+channel,1)==0
        tap(0x400);audio_rows.append(help_expected)
    assert draw()==['BGM Volume','SE Volume','Voice Volume']
    if not runtime:assert any(a==0x2bf5ac and r[:3]==[2,47,16] for a,r in sprites)
    assert m.read(OBJECT+0x80)==difficulty
    content=m.read(PAGE+24)
    assert m.read(registry+0x64a,2)==11
    assert [m.read(registry+10+content*8+i*2,2) for i in range(4)]==[30,20,260,168]
    def touch(x,y,phase=1,target=content):
        # Execute actual native HID touch decoding, rectangle hit testing and
        # registry event production. Fast-release phase 6 is generated from
        # a real press; held phase 2 skips only the ten-frame/FP-distance wait.
        m.write(0x4e3cd4,x,2);m.write(0x4e3cd6,y,2)
        m.write(0x4e3ce4,int(phase!=0),1);m.write(0x4e3ce5,int(phase!=1),1)
        m.write(registry+8,0 if phase in (1,6) else 2,1)
        if phase==6:
            m.write(0x4e3ce4,1,1);m.write(0x4e3ce5,0,1)
            m.run(0x107ccc)
            assert m.read(registry+0x64e,2)==target
            m.write(0x4e3ce4,0,1);m.write(0x4e3ce5,1,1)
            m.write(registry+0x650,0,2)
        m.run(0x107ccc)
        assert m.read(registry+8,1)==phase
        if phase:assert m.read(registry+0x64e,2)==target
        update()
    def release():touch(0,0,0)
    # All four camera ranges use the actual audio slider hit area, snapping
    # to their own 7/7/4/5 values rather than accidentally using 11 audio steps.
    open_(2);content=m.read(PAGE+24)
    slider_cases=((0,None,7,'Horizontal Sensitivity'),(3,3,7,'Vertical Sensitivity'),
                  (4,4,4,'Look Up Limit'),(5,5,5,'Look Down Limit'))
    for index,option,count,label in slider_cases:
        row(index)
        for step in range(count):
            offset=(step*110+(count-1)//2)//(count-1)
            y=20+(index-m.read(PAGE+12))*56+30
            touch(103+offset,y);release()
            actual=m.read(LOOK) if option is None else m.run(syms['smt_camera_option'],[option])
            expected=(50+25*step) if option is None else step
            assert actual==expected,(label,step,actual)
            assert label in draw()
            knobs=[r for a,r in sprites if a==0x2bf4b4 and r[2]==49]
            assert any(r[3]==103+offset and r[4]==y-5 for r in knobs),(label,step,knobs)
        # Drag directly from max to min without a release between updates.
        touch(213,y);touch(103,y,2);release()
        assert (m.read(LOOK) if option is None else m.run(syms['smt_camera_option'],[option]))==(50 if option is None else 0)
        tap(0x400)
    back();open_(3);content=m.read(PAGE+24)
    for slot in range(3):
        touch(103,20+slot*56+30);release();assert m.read(AUDIO+slot,1)==0
        touch(213,20+slot*56+30);release();assert m.read(AUDIO+slot,1)==(90 if slot==0 else 120)
        touch(158,20+slot*56+30);touch(180,20+slot*56+30,2);release()
        assert m.read(AUDIO+slot,1)==(45 if slot==0 else 70)
    tap(0x400)
    # Category Back closes the leaf and releases its touch target. Native
    # command-group ownership remains on Settings; reopening starts fresh.
    back()
    assert m.read(0x900000+0x24b80,1)==1
    assert [m.read(0x900000+0x24b7c+i,1) for i in range(4)]==[m.read(AUDIO+i,1) for i in range(4)]
    open_(2)
    content=m.read(PAGE+24)
    for first in range(1,7):
        touch(160,150);touch(160,115,2);release();assert m.read(PAGE+12)==first
    touch(240,106);release();assert m.read(PAGE+8)==7 and m.read(0x4eff90+7*4)==1
    tap(0x400);assert m.read(0x4eff90+7*4)==0
    touch(240,162);release();assert m.read(PAGE+8)==8 and m.read(0x4eff90+8*4)==1
    tap(0x400);assert m.read(0x4eff90+8*4)==0
    back()
    for section in (1,2,3)*3:
        open_(section);assert m.read(registry+0x64a,2)==11
        back();assert m.read(registry+0x64a,2)==10
    assert 0x100016c in sounds and 0x100016d in sounds and voices
    assert m.read(PAGE+28)==0xffffffff and m.read(PAGE+32)==0xffffffff
    # Descriptor additions preserve all pre-existing native command sprites.
    command=(romfs/'tex/commandmenu.ttd').read_bytes()
    original=(dump/'romfs/tex/commandmenu.ttd').read_bytes()
    assert struct.unpack_from('<I',command,32)[0]==782
    command_base=struct.unpack_from('<I',command,28)[0]
    for i in range(770):
        if i not in (162,205):assert command[command_base+20*i:command_base+20*(i+1)]==original[8928+20*i:8928+20*(i+1)]
    # A sprite's texture rectangle and native quad must have the same size;
    # mismatched primitives used to squeeze labels/stretch page headings.
    for i in range(770,776):
        layout=command[command_base+20*i:command_base+20*(i+1)]
        primitive=struct.unpack_from('<I',layout,12)[0]
        assert primitive>=111
        assert struct.unpack_from('<2H',layout,4)==struct.unpack_from('<2H',command,48+primitive*80)
    config=(romfs/'tex/config.ttd').read_bytes()
    original_config=(dump/'romfs/tex/config.ttd').read_bytes()
    config_base=struct.unpack_from('<I',config,28)[0]
    assert config[48:48+51*80]==original_config[48:48+51*80]
    assert config[config_base:config_base+102*20]==original_config[4128:6168]
    for i in range(102,106):
        layout=config[config_base+20*i:config_base+20*(i+1)]
        primitive=struct.unpack_from('<I',layout,12)[0]
        assert primitive==51
        assert struct.unpack_from('<2H',layout,4)==struct.unpack_from('<2H',config,48+primitive*80)==(64,10)
    # Private orange headers retain all stock config groups and glyphs.
    from menu_assets import groups,decode_la8
    stock_groups=groups((dump/'romfs/tex/configGroupTable.tgd').read_bytes())
    new_groups=groups((romfs/'tex/configGroupTable.tgd').read_bytes())
    assert new_groups[:13]==stock_groups and len(new_groups)==17
    for i in range(4):assert [r[1] for r in new_groups[13+i]]==[0,1,102+i]
    assert struct.unpack_from('<I',(romfs/'tex/config.ttd').read_bytes(),32)[0]==106
    atlas=decode_la8((romfs/'tex/stex/config/config001.stex').read_bytes())
    stock_atlas=decode_la8((dump/'romfs/tex/stex/config/config001.stex').read_bytes())
    assert atlas.crop((0,0,256,96)).tobytes()==stock_atlas.crop((0,0,256,96)).tobytes()
    for x,y in ((0,96),(64,96),(0,112),(64,112)):
        assert atlas.crop((x,y,x+64,y+10)).getchannel('A').getbbox()
    icon_atlas=decode_la8((romfs/'tex/stex/commandmenu/menu_icon001.stex').read_bytes())
    stock_icons=decode_la8((dump/'romfs/tex/stex/commandmenu/menu_icon001.stex').read_bytes())
    for i,(sx,sy) in enumerate(((96,72),(72,168),(72,48))):
        assert icon_atlas.crop((160+32*i,104,184+32*i,128)).tobytes()==stock_icons.crop((sx,sy,sx+24,sy+24)).tobytes()
    assert all(len(value)<=24 for value in visible_help),visible_help
    normal,_,normal_input=fixture(code,dump,flags,object_bytes=report['native_object_bytes'])
    native_diff=[0]
    normal.stubs[syms['smt_get_difficulty_raw']]=lambda cpu:cpu.r.__setitem__(0,native_diff[0])
    normal.stubs[syms['smt_set_difficulty_raw']]=lambda cpu:native_diff.__setitem__(0,cpu.r[0])
    normal.write(0x4eff88, 0)
    normal.run(0x18b660);normal.run(syms['smt_settings_update'])
    # Cycle Prentice(1) -> Master(2) -> War(3) -> Apocalypse(4) -> Fellow(0) -> Prentice(1)
    for exp_native, exp_ov in ((2,0), (2,1), (2,2), (1,0), (0,0)):
        normal_input.add((3,2));normal.run(syms['smt_settings_update'])
        normal_input.clear();normal.run(syms['smt_settings_update'])
        assert native_diff[0]==exp_native
        assert ((normal.read(0x4eff88)>>8)&3)==exp_ov
    # Title path executes its real initializer, registers our callback pointers
    # and preserves the native entry/exit state machine and destructor.
    t=Arm(code);obj=0x890000
    title_registry=touch_registry(t);title_refresh,title_sounds,title_voices=audio_services(t)
    for i,v in enumerate((50,80,80,48)):t.write(AUDIO+i,v,1)
    callbacks=[]
    def allocation(cpu):
        assert cpu.r[3]==344
        cpu.r[0]=obj
    t.stubs[0x2c4bd8]=allocation
    t.stubs[0x2c59cc]=lambda cpu:(callbacks.append(('update',cpu.read(cpu.r[13]))),cpu.r.__setitem__(0,0x8a0000))
    t.stubs[0x2c4c54]=lambda cpu:(callbacks.append(('draw',cpu.read(cpu.r[13]))),cpu.r.__setitem__(0,1))
    for address in (0x2c3398,0x2c334c,0x2bdb80,0x2bdb14,0x29fb50,0x27ee60,0x2b8bd8,0x29f174):
        t.stubs[address]=lambda cpu:cpu.r.__setitem__(0,0)
    def asset(cpu):t.write(cpu.r[1],SCRIPT if 'bf' in read_string(cpu,cpu.r[0]) else MESSAGE);cpu.r[0]=1
    t.stubs[0x29776c]=asset
    t.run(0x1ea3d0,stop=0x1ea3d4)
    assert t.read(0x44e2d0)==obj and t.read(PAGE)==2 and t.read(PAGE+4)==obj
    assert callbacks==[('update',syms['smt_title_settings_update']),('draw',syms['smt_title_settings_draw'])]
    title_help=[]
    t.stubs[0x29f174]=lambda cpu:title_help.append(read_string(cpu,cpu.r[0]))
    keys=set()
    t.stubs[0x2c1884]=lambda cpu:cpu.r.__setitem__(0,int(tuple(cpu.r[:2]) in keys))
    # Let the original audio state-0 update complete its native readiness,
    # script/touch setup and description before our page replaces that help.
    for address in (0x2a645c,0x2bfa44):t.stubs[address]=lambda cpu:cpu.r.__setitem__(0,1)
    for address in (0x29f2c8,0x29f2b0,0x25a140):t.stubs[address]=lambda cpu:cpu.r.__setitem__(0,0)
    t.stubs[0x2b8924]=lambda cpu:cpu.r.__setitem__(0,1)
    t.stubs[0x297360]=lambda cpu:cpu.r.__setitem__(0,SCRIPT)
    at=0x8e0000;data=(romfs/'title/TitleTable.tbb').read_bytes()
    for i,b in enumerate(data):t.write(at+i,b,1)
    t.stubs[0x2c0f18]=lambda cpu:cpu.r.__setitem__(0,at+title[cpu.r[1]][0])
    t.run(syms['smt_title_settings_update']);assert t.read(obj+8)==1
    assert title_help[-1]=='Graphics options.'
    # Main-menu Settings uses the actual title list treatment. It must not
    # draw the old three 56px config cards or any Burroughs icon commands.
    title_draws=[];title_groups=[]
    t.stubs[0x2befd0]=lambda cpu:cpu.r.__setitem__(0,0)
    t.stubs[0x2befc4]=lambda cpu:cpu.r.__setitem__(0,0)
    title_font=(dump/'romfs/font/rodin_16_16.bcfnt').read_bytes();cwdh=title_font.index(b'CWDH')
    title_widths={s:sum(title_font[cwdh+18+3*(ord(c)-32)] for c in s) for s in ('Graphics','Controls','Audio','Gameplay')}
    assert title_widths['Graphics']==57 and title_widths['Controls']==56 and title_widths['Audio']==38
    t.stubs[0x2b7178]=lambda cpu:cpu.r.__setitem__(0,title_widths[read_string(cpu,cpu.r[0])])
    def title_text(cpu):
        assert cpu.r[0]==4 and number(cpu.fp[4])==1
        title_draws.append((read_string(cpu,cpu.r[2]),cpu.r[1],number(cpu.fp[0]),number(cpu.fp[1])))
    t.stubs[0x2be7d0]=title_text
    t.stubs[0x2bf5ac]=lambda cpu:title_groups.append(cpu.r[:4]+[cpu.read(cpu.r[13]+i*4) for i in range(2)])
    t.stubs[0x2bf4b4]=lambda cpu:(_ for _ in ()).throw(AssertionError('Title categories drew option-card/icon sprite'))
    def title_draw():
        title_draws.clear();title_groups.clear();t.run(syms['smt_title_settings_draw'])
        assert title_groups==[[2,17,1,0,0,0],[2,17,2,0,51+27*t.read(PAGE+8),2]]
        assert [d[0] for d in title_draws]==['Graphics','Controls','Audio','Gameplay']
        for i,(name,color,x,y) in enumerate(title_draws):
            assert y==56+27*i and x==76+(168-title_widths[name])//2
            assert x==int(x), 'Half-pixel title text blurs odd-width words'
            assert color==(0x72e027ff if i==t.read(PAGE+8) else 0xff)
    title_draw()
    target=t.read(PAGE+24)
    assert [t.read(title_registry+10+target*8+i*2,2) for i in range(4)]==[0,51,320,108]
    keys.add((6,2));t.run(syms['smt_title_settings_update']);keys.clear();t.run(syms['smt_title_settings_update'])
    assert t.read(PAGE+8)==1 and title_help[-1]=='Camera and buttons.'
    title_draw()
    keys.add((0,2));t.run(syms['smt_title_settings_update']);keys.clear();t.run(syms['smt_title_settings_update'])
    assert t.read(PAGE+56)==2 and title_help[-1]=='Adjust horizontal speed.'
    t.write(LOOK,150)
    keys.add((1,2));t.run(syms['smt_title_settings_update']);assert t.read(obj+8)==1 and t.read(PAGE+56)==0
    keys.clear();t.run(syms['smt_title_settings_update'])
    title_draw()
    # Native touch rectangles are rebuilt on every root/child transition.
    # Touch the compact Audio row and release: entering must consume the tap,
    # so it cannot change the destination page's volume.
    def title_touch(x,y,phase):
        target=t.read(PAGE+24)
        t.write(0x4e3cd4,x,2);t.write(0x4e3cd6,y,2)
        t.write(0x4e3ce4,int(phase!=0),1);t.write(0x4e3ce5,int(phase!=1),1)
        t.write(title_registry+8,0 if phase in (1,6) else 2,1)
        if phase==6:
            t.write(0x4e3ce4,1,1);t.write(0x4e3ce5,0,1)
            t.run(0x107ccc)
            assert t.read(title_registry+0x64e,2)==target
            t.write(0x4e3ce4,0,1);t.write(0x4e3ce5,1,1)
            t.write(title_registry+0x650,0,2)
        t.run(0x107ccc)
        assert t.read(title_registry+8,1)==phase
        t.run(syms['smt_title_settings_update'])
    audio_before=[t.read(AUDIO+i,1) for i in range(4)]
    title_touch(160,115,1);assert t.read(PAGE+8)==2
    title_touch(160,115,6);assert t.read(PAGE+56)==3 and t.read(PAGE+20)==0
    t.run(syms['smt_title_settings_update'])
    assert [t.read(AUDIO+i,1) for i in range(4)]==audio_before
    target=t.read(PAGE+24)
    assert [t.read(title_registry+10+target*8+i*2,2) for i in range(4)]==[30,20,260,168]
    keys.add((1,2));t.run(syms['smt_title_settings_update']);keys.clear();t.run(syms['smt_title_settings_update'])
    assert t.read(PAGE+56)==0 and t.read(PAGE+8)==2
    title_draw()
    keys.add((1,2));t.run(syms['smt_title_settings_update']);assert t.read(obj+8)==3
    assert t.read(title_registry+0x64a,2)==10
    t.stubs[0x2bfa44]=lambda cpu:cpu.r.__setitem__(0,1)
    assert t.run(syms['smt_title_settings_update'])==0 and t.read(obj+8)==4
    assert t.run(syms['smt_title_settings_update'])==0xffffffff
    for address in (0x2b9068,0x2a75c0,0x2c43b4,0x2bf470,0x2c460c):t.stubs[address]=lambda cpu:cpu.r.__setitem__(0,0)
    t.run(0x2caf44);assert t.read(0x44e2d0)==0 and t.read(LOOK)==150
    # Gain changes the C-stick only; physical shoulders keep exactly 1.0.
    h=Arm(code);gain_cases=[]
    for percent in (50,75,100,125,150,175,200):
        h.write(LOOK,percent)
        for x in (-120,0,120):
            h.write(0x4eff28,x)
            for physical in (0,0x100,0x200):
                h.write(0x4e3c28,physical)
                h.run(syms['smt_look_gain'])
                expected=percent/100 if x and not physical else 1
                assert h.fp[0]==bits(expected),(percent,x,physical,h.fp[0])
            gain_cases.append((percent,x))
    for percent in (50,100,200):
        for hook,stop in ((0x2643fc,0x264400),(0x2d2074,0x2d2078)):
            h.write(LOOK,percent);h.write(0x4eff28,-120);h.write(0x4e3c28,0)
            h.r[:13]=list(range(13));h.r[9]=0x8c0000;h.write(0x8c0004,0x8d0000)
            h.fp[:]=[bits(2)]*32;h.fp[16],h.fp[17],h.fp[18]=[bits(7),bits(.5),bits(3)]
            expected_fp=h.fp[:]
            for index in ((17,) if hook==0x2643fc else (16,17,18)):
                expected_fp[index]=bits((3 if hook==0x2643fc else number(h.fp[index]))*percent/100)
            saved=h.r[:13];h.n,h.z,h.c,h.v=True,False,True,True
            h.run(hook,stop=stop)
            expected_regs=saved[:]
            if hook==0x2d2074:expected_regs[0]=0x8d0000
            assert h.r[:13]==expected_regs and h.fp==expected_fp
            assert (h.n,h.z,h.c,h.v)==(True,False,True,True) and h.r[13]==0x10000000
    # Full native world-camera output responds to sensitivity while physical
    # shoulder output stays at its original 3-degree-per-frame step.
    camera,scene=0x8c0000,0x8d0000
    h.write(0x4474f4,camera);h.write(0x447060,scene)
    h.stubs[0x2765b8]=lambda cpu:cpu.r.__setitem__(0,0)
    for percent in (50,75,100,125,150,175,200):
        h.write(LOOK,percent)
        for physical in (False,True):
            h.write(0x4eff28,0 if physical else -120)
            h.write(0x4e3c28,0x200 if physical else 0)
            h.write(scene+0x50,bits(90));h.write(camera+0xb0,0);h.write(camera+0xb4,0)
            h.run(0x2643d0)
            assert h.read(scene+0x50)==bits(93 if physical else 90+3*percent/100)
    return dict(passed=True,shared_camp_title_page=True,rows=16,categories=['Graphics','Controls','Audio'],category_counts=[4,9,3],nested_back_navigation=True,native_text_geometry=True,whole_font_glyphs=True,native_camera_sliders=True,combined_inversion=True,short_help=True,native_command_group=True,native_category_dispatch=True,visible_native_rows=3,fps_directional_touch_and_reset=True,
                real_native_audio_tables_and_apply=True,active_bgm_refresh=True,native_touch_registry_and_sliders=True,menu_sounds_and_voice_preview=True,audio_help=audio_rows,
                original_difficulty_preserved=True,title_callbacks_and_lifecycle=True,title_categories_use_native_title_list=True,
                look_percentages=[50,75,100,125,150,175,200],look_gain_cases=len(gain_cases),
                camera_hook_registers_flags_preserved=True,
                limitation='CPU/native instructions with widget/audio-output/GPU services modeled; hardware layout, audio and camera feel need console verification')

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--dump',type=Path,default=(Path(__file__).resolve().parents[1]/'local/game'));p.add_argument('--build',type=Path,required=True)
    a=p.parse_args();result=verify(a.dump,a.build)
    (a.build/'native-ui-checks.json').write_text(json.dumps(result,indent=2)+'\n')
    print('PASS: shared Settings, active music refresh, volume caches, voice preview/menu sounds, native touch hit testing/sliders/swipes/cleanup, labels and sensitivity')
