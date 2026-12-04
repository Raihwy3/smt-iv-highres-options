"""Build native menu artwork/layouts from the supplied EU assets.

Labels use the game's font and existing artwork, not a host substitute font.
Existing sprites/primitive records remain intact except the unused command's
label UVs. New config groups are appended for the custom page only.
"""
from pathlib import Path
import struct
from PIL import Image, ImageFilter, ImageChops


def morton(x, y):
    return sum((((x >> i) & 1) << (2*i)) | (((y >> i) & 1) << (2*i+1)) for i in range(3))


def decode_la8(data):
    assert data[:4] == b'STEX'
    w, h = struct.unpack_from('<II', data, 12)
    assert struct.unpack_from('<II', data, 20) == (0x1401, 0x6758)
    assert len(data) == 128 + w*h*2
    out = Image.new('RGBA', (w, h))
    for y in range(h):
        for x in range(w):
            offset = 128 + 2*((y//8)*(w//8)*64 + (x//8)*64 + morton(x%8, y%8))
            alpha, light = data[offset:offset+2]
            out.putpixel((x, y), (light, light, light, alpha))
    return out


def encode_la8(original, image):
    out = bytearray(original)
    w, h = image.size
    for y in range(h):
        for x in range(w):
            light, _, _, alpha = image.getpixel((x, y))
            offset = 128 + 2*((y//8)*(w//8)*64 + (x//8)*64 + morton(x%8, y%8))
            out[offset:offset+2] = bytes((alpha, light))
    return bytes(out)


def settings_label(atlas, selected):
    # Core glyph bounds measured from Stock, Delete, Config and Shops. Both
    # sizes retain their own original rasterization and baseline.
    if selected:
        boxes = [(352,42), (256,112), (352,0), (352,154)]
        spans = [(0,9,15), (1,16,19), (1,28,30), (1,28,30),
                 (2,30,31), (2,20,25), (2,33,37), (3,33,37)]
        width, height, radius = 44, 14, 2
        gaps = [1]*8
    else:
        boxes = [(438,216), (400,96), (438,180), (476,60)]
        # Column 12 of Stock already belongs to its t. Including it adds a
        # detached vertical stroke after S, making Settings read as Slettings.
        spans = [(0,6,12), (1,12,16), (1,23,25), (1,23,25),
                 (2,25,26), (2,17,21), (2,28,32), (3,28,32)]
        # A 36-pixel box forced t/t/i to touch. Keep a full pixel between all
        # letters and widen only this label, centered within the 44-pixel slot.
        width, height, radius = 40, 12, 1
        gaps = [2,1,1,1,1,1,1,0]
    core_width = sum(end-start+gap for (_, start, end), gap in zip(spans, gaps))
    if not selected:
        # Preserve the native grey shading and alpha of every small glyph.
        # Reconstructing an outline from white coverage changes its weight.
        out = Image.new('RGBA',(width,height))
        dest = (width-core_width)//2
        for index, ((source,start,end),gap) in enumerate(zip(spans,gaps)):
            x,y = boxes[source]
            glyph = atlas.crop((x+start-1,y,x+end+1,y+height))
            for gy in range(height):
                for gx in (0,glyph.width-1):
                    r,g,b,a = glyph.getpixel((gx,gy))
                    if r > 39:
                        glyph.putpixel((gx,gy),(0,0,0,0))
            out.alpha_composite(glyph,(dest-1+int(index==0),-1 if index==0 else 0))
            dest += end-start+gap
        return out
    mask = Image.new('L', (width, height))
    dest = (width-core_width)//2
    for index, ((source, start, end), gap) in enumerate(zip(spans, gaps)):
        x, y = boxes[source]
        glyph = atlas.crop((x+start, y, x+end, y+height))
        # Keep grayscale coverage of the original white glyph, exclude its
        # black outline and neighboring letters; restore a uniform outline.
        coverage = ImageChops.multiply(glyph.getchannel('R'), glyph.getchannel('A'))
        # Stock's small capital S sits one pixel below the glyphs borrowed
        # from Delete/Config/Shops. Align its baseline before outlining.
        small_s = not selected and index == 0
        mask.paste(coverage, (dest + int(small_s), -1 if small_s else 0))
        dest += end-start+gap
    outline = mask.filter(ImageFilter.MaxFilter(radius*2+1))
    rgba = Image.new('RGBA', mask.size)
    rgba.putalpha(outline)
    # LA8 uses luminance plus alpha, so un-premultiply white coverage against
    # the outline alpha to preserve the original antialiased white strokes.
    for y in range(height):
        for x in range(width):
            a = outline.getpixel((x,y))
            l = min(255, round(mask.getpixel((x,y))*255/a)) if a else 0
            # The game's small labels use dark grey (39), not pure black,
            # for their border. Keep the selected label's separate treatment.
            if a and not selected:
                l = max(39, l)
            rgba.putpixel((x,y), (l,l,l,a))
    return rgba


def native_font_face(font,text,height):
    """Lay out complete Rodin glyphs with their native bearings and advances."""
    t=font.index(b'TGLP');cw,ch=font[t+8:t+10]
    size=struct.unpack_from('<I',font,t+12)[0]
    count,fmt,cols,rows,sw,sh=struct.unpack_from('<6H',font,t+16)
    ptr=struct.unpack_from('<I',font,t+28)[0]
    cmap=font.index(b'CMAP');first,last,method=struct.unpack_from('<3H',font,cmap+8)
    # The supplied font's first CMAP maps ASCII directly from glyph zero.
    assert (first,last,method)==(32,126,0) and struct.unpack_from('<H',font,cmap+20)[0]==0
    widths=font.index(b'CWDH');assert struct.unpack_from('<H',font,widths+8)[0]==0
    assert fmt==8 and all(32<=ord(c)<=126 for c in text)
    out=Image.new('L',(len(text)*(cw+4),ch));x=0
    for char in text:
        glyph=ord(char)-32
        left,_,advance=struct.unpack_from('<bBB',font,widths+16+glyph*3)
        sheet=glyph//(cols*rows);index=glyph%(cols*rows)
        assert sheet<count
        sx=(index%cols)*(cw+1)+1;sy=(index//cols)*(ch+1)+1
        for y in range(ch):
            for xx in range(cw):
                tx,ty=sx+xx,sy+y
                alpha=font[ptr+sheet*size+(ty//8)*(sw//8)*64+(tx//8)*64+morton(tx%8,ty%8)]
                dx=x+left+xx
                if alpha and 0<=dx<out.width:out.putpixel((dx,y),max(alpha,out.getpixel((dx,y))))
        x+=advance
    # Keep one shared baseline/scale for every word, including descenders.
    box=out.getbbox();assert box
    out=out.crop((box[0],0,box[2],ch))
    return out.resize((max(1,round(out.width*height/ch)),height),Image.Resampling.LANCZOS)


def command_category_label(font,name,selected):
    # The original game font supplies whole, correctly spaced glyphs. Both
    # label states use one baseline rather than slices from unrelated words.
    face=native_font_face(font,name,11 if selected else 9)
    width=max(44 if selected else 36,face.width+4)
    mask=Image.new('L',(width,14 if selected else 12))
    mask.paste(face,((width-face.width)//2,1 if selected else 2))
    outline=mask.filter(ImageFilter.MaxFilter(5 if selected else 3))
    out=Image.new('RGBA',mask.size)
    for y in range(mask.height):
        for x in range(mask.width):
            a=outline.getpixel((x,y));l=min(255,round(mask.getpixel((x,y))*255/a)) if a else 0
            if a and not selected:l=max(39,l)
            out.putpixel((x,y),(l,l,l,a))
    return out


def category_command_assets(atlas,ttd,output,font):
    # Append descriptors so all original 770 sprites remain intact.
    # All new pixels occupy checked empty atlas space.
    source=bytes(ttd);layouts=[];primitives=[];preview=Image.new('RGBA',(180,114),(32,32,32,255))
    for i,name in enumerate(('Graphics','Controls','Audio')):
        for selected in (False,True):
            label=command_category_label(font,name,selected)
            x=160+48*selected;y=48+16*i
            assert not atlas.crop((x,y,x+label.width,y+label.height)).getchannel('A').getbbox()
            atlas.paste(label,(x,y))
            layout=bytearray(source[0x22e0+(165 if selected else 122)*20:0x22e0+(166 if selected else 123)*20])
            struct.pack_into('<4Hh',layout,0,x,y,label.width,label.height,(44-label.width)//2)
            primitive=bytearray(source[48+(11 if selected else 9)*80:48+(12 if selected else 10)*80])
            struct.pack_into('<2H',primitive,0,label.width,label.height)
            struct.pack_into('<I',layout,12,111+len(primitives))
            primitives.append(primitive);layouts.append(layout)
            preview.alpha_composite(label,(i*60+8,78 if selected else 58))
    # Reuse original command artwork, with the game's own antialiasing and
    # silhouette treatment: magnifier, wrench and speaker cabinet.
    for i,(sx,sy) in enumerate(((96,72),(72,168),(72,48))):
        icon=atlas.crop((sx,sy,sx+24,sy+24))
        x=160+32*i;y=104
        assert not atlas.crop((x,y,x+24,y+24)).getchannel('A').getbbox()
        atlas.paste(icon,(x,y));preview.alpha_composite(icon,(i*60+18,18))
        for selected in (False,True):
            template=79 if selected else 36
            layout=bytearray(source[0x22e0+template*20:0x22e0+(template+1)*20])
            struct.pack_into('<2H',layout,0,x,y);layouts.append(layout)
    end=0x22e0+770*20
    new=bytearray(source[:0x22e0]+b''.join(primitives)+source[0x22e0:end]+b''.join(layouts)+source[end:])
    struct.pack_into('<I',new,24,111+len(primitives))
    struct.pack_into('<I',new,28,0x22e0+len(primitives)*80)
    struct.pack_into('<I',new,32,782)
    for field in (36,44):struct.pack_into('<I',new,field,struct.unpack_from('<I',source,field)[0]+240+len(primitives)*80)
    preview.resize((900,570),Image.Resampling.NEAREST).save(output.parents[2]/'settings-native-icons-preview.png')
    return new


def groups(data):
    count = struct.unpack_from('<I', data, 32)[0]
    at, result = 64, []
    for i in range(count):
        index, n, zero = struct.unpack_from('<3I', data, at)
        assert index == i and zero == 0
        at += 12
        rows = [struct.unpack_from('<5i', data, at+j*20) for j in range(n)]
        at += n*20
        result.append(rows)
    assert at == len(data)
    return result


def header_label(config, quest):
    # Native header rasterization: S from Sound, e/t/i/n/s from Main Quest,
    # and the descending g from Challenge Quest. Core bounds exclude adjacent
    # letters; retain their native antialiasing without generating new outlines.
    out = Image.new('RGBA',(120,10))
    sources = [(config,0,65,10,16,-1),
               (quest,160,0,52,58,0),(quest,160,0,65,68,0),
               (quest,160,0,65,68,0),(quest,160,0,22,24,0),
               (quest,160,0,25,31,0),(quest,148,10,45,51,0),
               (quest,160,0,59,64,0)]
    dest = 10
    for atlas,x,y,start,end,dy in sources:
        glyph = atlas.crop((x+start,y,x+end,y+10))
        out.alpha_composite(glyph,(dest,dy))
        dest += end-start+1
    return out


def config_skin(ttd, tgd, categories=False):
    # Restore the exact stock assets, including removal of the previous custom
    # tall panel and mode buttons. The C adapter now draws stock groups only.
    assert struct.unpack_from('<4I', ttd, 20) == (48,51,4128,102)
    assert len(groups(tgd)) == 13
    # Append a private title layout/group. Native Sound keeps layout 10 and
    # group 12 unchanged; our page uses group 13 and the new Settings artwork.
    count=4 if categories else 1
    layouts=[]
    for i in range(count):
        layout=bytearray(ttd[4128+10*20:4128+11*20])
        if categories:struct.pack_into('<4H',layout,0,(i&1)*64,96+(i//2)*16,64,10)
        else:struct.pack_into('<2H',layout,0,0,96)
        layouts.append(layout)
    extra=b''
    if categories:
        primitive=bytearray(ttd[48+2*80:48+3*80])
        struct.pack_into('<2H',primitive,0,64,10)
        extra=bytes(primitive)
        for layout in layouts:struct.pack_into('<I',layout,12,51)
    new=bytearray(ttd[:4128]+extra+ttd[4128:6168]+b''.join(layouts)+ttd[6168:])
    struct.pack_into('<I',new,24,51+bool(extra))
    struct.pack_into('<I',new,28,4128+len(extra))
    struct.pack_into('<II',new,32,102+count,6168+20*count+len(extra))
    struct.pack_into('<I',new,44,6184+20*count+len(extra))
    new_groups=bytearray(tgd)
    struct.pack_into('<I',new_groups,32,13+count)
    for i in range(count):
        new_groups+=struct.pack('<3I',13+i,3,0)
        new_groups+=b''.join(struct.pack('<5i',0,index,0,0,0) for index in (0,1,102+i))
    return bytes(new),bytes(new_groups)


def category_headers(font):
    # Use the same complete native glyphs as the icon labels, on the title's
    # baseline and without the command-label outline (the stock header is plain).
    out=[]
    for name in ('Graphics','Controls','Audio'):
        face=native_font_face(font,name,9)
        rgba=Image.new('RGBA',face.size,(255,255,255));rgba.putalpha(face)
        title=Image.new('RGBA',(120,10));title.alpha_composite(rgba,(10,1))
        out.append(title)
    return out


def build_assets(dump, output, categories=False):
    root = dump/'romfs'
    texture_path = 'tex/stex/commandmenu/menu_icon001.stex'
    original = (root/texture_path).read_bytes()
    atlas = decode_la8(original)
    assert encode_la8(original,atlas) == original
    changed = atlas.copy()
    ttd = bytearray((root/'tex/commandmenu.ttd').read_bytes())
    assert struct.unpack_from('<II',ttd,28) == (0x22e0,770)
    for sprite, selected, position in [(162,False,(160,16)),(205,True,(160,32))]:
        label = settings_label(atlas,selected)
        x,y = position
        # This region has no existing sprite artwork; native UVs are retained
        # for every other command and only the custom label UVs are redirected.
        assert not changed.crop((x,y,x+label.width,y+label.height)).getchannel('A').getbbox()
        changed.paste(label,position)
        struct.pack_into('<2H',ttd,0x22e0+sprite*20,x,y)
        if not selected:
            struct.pack_into('<H',ttd,0x22e0+sprite*20+4,label.width)
            struct.pack_into('<h',ttd,0x22e0+sprite*20+8,2)
    if categories:ttd=category_command_assets(changed,ttd,output,(root/'font/rodin_14_14.bcfnt').read_bytes())
    skin, skin_groups = config_skin((root/'tex/config.ttd').read_bytes(),
                                   (root/'tex/configGroupTable.tgd').read_bytes(),categories)
    title_path = 'tex/stex/config/config001.stex'
    original_config = (root/title_path).read_bytes()
    config = decode_la8(original_config)
    quest = decode_la8((root/'tex/stex/quest/quest001.stex').read_bytes())
    title = header_label(config,quest)
    assert not config.crop((0,96,120,106)).getchannel('A').getbbox()
    config.paste(title,(0,96))
    if categories:
        for i,extra in enumerate(category_headers((root/'font/rodin_14_14.bcfnt').read_bytes())):
            cell=i+1;x=(cell&1)*64;y=96+(cell//2)*16
            assert not config.crop((x,y,x+64,y+10)).getchannel('A').getbbox()
            config.paste(extra.crop((0,0,64,10)),(x,y))
        sheet=Image.new('RGBA',(120,58),(0,0,0,255))
        for i in range(4):
            x=(i&1)*64;y=96+(i//2)*16
            sheet.alpha_composite(config.crop((x,y,x+64,y+10)),(0,i*16))
        sheet.resize((960,464),Image.Resampling.NEAREST).save(output.parents[2]/'settings-category-headers-preview.png')
    title_preview = Image.new('RGBA',(120,13),(0,0,0,255))
    # The native primitive supplies the orange tint at submission time.
    tint = title.copy()
    r,g,b,a = tint.split()
    tint = Image.merge('RGBA',(r,g.point(lambda x:round(x*.6)),b.point(lambda x:0),a))
    title_preview.alpha_composite(tint,(0,2))
    title_preview.resize((960,104),Image.Resampling.NEAREST).save(output.parents[2]/'settings-header-preview.png')
    files = {texture_path:encode_la8(original,changed), 'tex/commandmenu.ttd':bytes(ttd),
             'tex/config.ttd':skin,'tex/configGroupTable.tgd':skin_groups,
             title_path:encode_la8(original_config,config)}
    for name,data in files.items():
        dest = output/'romfs'/name
        dest.parent.mkdir(parents=True,exist_ok=True)
        dest.write_bytes(data)
    preview = Image.new('RGBA',(200,48),(32,32,32,255))
    for x,selected in [(8,False),(88,True)]:
        preview.alpha_composite(settings_label(atlas,selected),(x,16))
    preview.resize((800,192),Image.Resampling.NEAREST).save(output.parents[2]/'settings-label-preview.png')
    return files
