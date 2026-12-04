/* Read-only installed DLC browser. No NIM, network, purchase, download or
 * deletion commands. Names come from the installed DLC, never bundled data.
 * AM/FS IPC layouts follow devkitPro/libctru services/am.c, services/fs.c
 * and romfs_dev.c. FS exposes the decrypted level-3 RomFS as a file. */
#include <stdint.h>
#include "offline_addons.h"
typedef uint32_t U;
typedef struct { U index; char name[52]; } Entry;
typedef struct { U count,row,first,previous,ready,error; int touch,touch_y; Entry entry[32];
    U stage,result; char diagnostic[32];
    U lines; char detail[6][64];
    U tick,blocks,kind; } Browser;
#define DLC ((Browser *)0x500720)
#define TITLE_LOW ((U)0x0004000000141C00ULL)
_Static_assert(0x500720+sizeof(Browser)<=0x501000,"DLC browser overlaps FPS tables");
extern volatile U *smt_ipc_buffer(void);
extern int smt_ipc_send(U),smt_ipc_connect(U*,const char*);
extern void smt_ipc_close(U);
extern int smt_game_key(unsigned,unsigned),smt_touch_create(int,int,int,int);
extern int smt_touch_state(int),smt_touch_y(void);
extern void smt_touch_pop(void),smt_menu_sound(unsigned),smt_game_help(const char*,unsigned);
extern void smt_addon_layout_load(unsigned);
extern void *smt_addon_texture_load(unsigned,unsigned);
extern void *smt_native_layout(unsigned,unsigned);
extern void *smt_sprite_resource(unsigned,unsigned);
extern void smt_native_sprite_descriptor(void*,void*,void*);
extern void smt_game_group(unsigned,unsigned,unsigned,int,int,unsigned);
extern void smt_game_sprite(unsigned,unsigned,unsigned,int,int,unsigned);
extern void smt_game_text(unsigned,U,const char*,float,float,float,float,float);
extern int smt_game_text_width(const char*,unsigned);
static int send(U handle) {
    int result=smt_ipc_send(handle);
    result=result<0?result:(int)smt_ipc_buffer()[1];
    DLC->result=(U)result;return result;
}
static int server(U *srv) {
    DLC->stage=1;
    int result=smt_ipc_connect(srv,"srv:");DLC->result=(U)result;
    if(result<0)return result;
    volatile U *c=smt_ipc_buffer();DLC->stage=2;
    c[0]=0x10002;c[1]=0x20;c[2]=0;return send(*srv);
}
static void failure_text(void) {
    const char *prefix="DLC ";unsigned at=0;
    while(prefix[at]){DLC->diagnostic[at]=prefix[at];at++;}
    DLC->diagnostic[at++]=(char)('0'+DLC->stage);
    DLC->diagnostic[at++]=':';DLC->diagnostic[at++]=' ';
    const char *digits="0123456789ABCDEF";
    for(unsigned shift=32;shift;shift-=4)DLC->diagnostic[at++]=digits[(DLC->result>>(shift-4))&15];
    DLC->diagnostic[at]=0;
}
static U service(U srv,U low,U high,unsigned length) {
    volatile U *c=smt_ipc_buffer();
    c[0]=0x50100;c[1]=low;c[2]=high;c[3]=length;c[4]=1;
    return send(srv)<0?0:c[3];
}
static int read_at(U file,U offset,void *out,U size) {
    volatile U *c=smt_ipc_buffer();
    c[0]=0x80200c2;c[1]=offset;c[2]=0;c[3]=size;
    c[4]=(size<<4)|12;c[5]=(U)out;
    return send(file)>=0 && c[2]==size;
}
static void file_close(U file) {
    volatile U *c=smt_ipc_buffer();c[0]=0x8080000;(void)send(file);smt_ipc_close(file);
}
static int wide_name(const unsigned char *data,unsigned bytes,const char *name) {
    unsigned i=0;
    while(name[i]) {
        if(2*i+1>=bytes || data[2*i]!=(unsigned char)name[i] || data[2*i+1])return 0;
        i++;
    }
    return bytes==2*i;
}
/* Keep descriptions in the same six text rows used by the stock details
 * pane. All strings are read from this installed pack, never a catalogue
 * copied into the patch. Wrap at native glyph advances, without shrinking. */
static void detail_line(const char *source) {
    unsigned at=0;
    while(source[at] && DLC->lines<6) {
        char *out=DLC->detail[DLC->lines];unsigned used=0,space=0;
        while(source[at+used] && used<63) {
            char ch=source[at+used];
            if(ch<32 || ch>126)break;
            out[used++]=ch;out[used]=0;
            if(ch==' ')space=used;
            if(smt_game_text_width(out,2)>295) {
                used=space?space:used-1;break;
            }
        }
        if(!used)break;
        at+=used;
        while(used && out[used-1]==' ')used--;
        out[used]=0;DLC->lines++;
        while(source[at]==' ')at++;
    }
}
static int valid_label(const unsigned char *b,unsigned max_len,unsigned *out_len) {
    if(!b[0])return 0;
    unsigned len=0;
    for(;len<max_len && b[len];len++)if(b[len]<32 || b[len]>126)return 0;
    if(len==max_len)return 0;
    /* Skip common internal placeholder entries. */
    if((len==5 && b[0]=='D' && b[1]=='u' && b[2]=='m' && b[3]=='m' && b[4]=='y') ||
       (len==4 && b[0]=='N' && b[1]=='O' && b[2]=='N' && b[3]=='E') ||
       (b[0]=='-' && b[1]=='-'))return 0;
    *out_len=len;return 1;
}
static int generic_stub(const char *s) {
    const char *stub="Leave when ready";
    unsigned i=0;
    while(stub[i]){if(s[i]!=stub[i])return 0;i++;}
    return 1;
}
static int read_quest_tbb(U file,U table,U size,Entry *entry,int details) {
    U record[4];unsigned char b[64];
    if(size<32 || !read_at(file,table,record,16) || record[0]!=0x52434254 ||
       record[1]>size-16)return 0;
    U chunk=record[1];
    if(!read_at(file,table+chunk,record,16) || record[0]!=0x314c4254 ||
       record[1]<60 || record[2]<60 || record[3]!=16 || record[1]>size-chunk-16 ||
       !read_at(file,table+chunk+16+8,b,50))return 0;
    unsigned length=0;
    if(!valid_label(b,50,&length))return 0;
    for(unsigned j=0;j<=length;j++)entry->name[j]=(char)b[j];
    if(!details)return 1;
    if(record[2]!=436)return 1;
    U payload=record[1],stride=record[2];
    int multi=(payload>=2*stride);
    for(unsigned n=0;n<3 && payload>=stride;n++,payload-=stride) {
        U row=table+chunk+16+n*stride;
        if(!read_at(file,row+8,b,48))break;
        b[48]=0;
        /* For single-quest packs, don't repeat the title; for multi-entry packs, show all entries. */
        if(multi || n>0)detail_line((char *)b);
        if(!read_at(file,row+232,b,64))break;
        b[63]=0;
        if(b[0] && !(b[0]=='0' && !b[1]) && !generic_stub((char *)b))detail_line((char *)b);
    }
    return 1;
}
static int read_named_tbb(U file,U table,U size,Entry *entry,int details,U min_stride,U max_stride,unsigned max_name) {
    U record[4];unsigned char b[52];
    if(size<32 || !read_at(file,table,record,16) || record[0]!=0x52434254 ||
       record[1]>size-16)return 0;
    U chunk=record[1],chunks=record[2];
    if(!chunks || chunks>16)chunks=1;
    int found=0;
    for(unsigned c=0;c<chunks && chunk<=size-16;c++) {
        if(!read_at(file,table+chunk,record,16) || record[0]!=0x314c4254 ||
           record[3]!=16 || record[1]>size-chunk-16)break;
        U payload=record[1],stride=record[2];
        if(stride>=min_stride && stride<=max_stride && payload>=stride) {
            U rows=0;
            for(U off=0;off<=payload-stride && rows<24;off+=stride,rows++) {
                if(!read_at(file,table+chunk+16+off,b,max_name))break;
                b[max_name-1]=0;
                unsigned length=0;
                if(!valid_label(b,max_name,&length))continue;
                if(!found) {
                    for(unsigned j=0;j<=length;j++)entry->name[j]=(char)b[j];
                    found=1;
                    if(!details)return 1;
                }
                if(details && DLC->lines<6)detail_line((char *)b);
                if(DLC->lines>=6)return 1;
            }
        }
        U advance=16+((payload+15)&~15u);
        if(advance<16 || advance>size-chunk)break;
        chunk+=advance;
    }
    return found;
}
static int contains_ci(const char *hay,const char *needle) {
    for(unsigned i=0;hay[i];i++) {
        unsigned j=0;
        while(needle[j]) {
            char a=hay[i+j],b=needle[j];
            if(a>='A' && a<='Z')a=(char)(a+32);
            if(b>='A' && b<='Z')b=(char)(b+32);
            if(a!=b)break;
            j++;
        }
        if(!needle[j])return 1;
    }
    return 0;
}
static const char *match_meta(const char *name,U *out_kind) {
    static const struct { const char *key,*desc; } quests[]={
        {"Afterlife","Challenge Quest: earn Experience Points quickly."},
        {"Applications","Challenge Quest: earn App Points quickly."},
        {"Macca","Challenge Quest: earn Macca and relics quickly."},
        {"Incense","Challenge Quest: collect stat-boosting Incense."},
        {"Clipped Wings","High-difficulty Challenge Quest with fusion unlocks."},
        {"Ancient One","Endgame Challenge Quest with a boss battle and fusion unlock."},
        {"Eternal Youth","Endgame Challenge Quest with a boss battle and fusion unlock."},
        {"For the Past","Endgame Challenge Quest with a boss battle and fusion unlock."},
        {"White Wisdom","Endgame Challenge Quest with a boss battle and fusion unlock."},
    };
    for(unsigned i=0;i<sizeof(quests)/sizeof(quests[0]);i++)
        if(contains_ci(name,quests[i].key)){*out_kind=1;return quests[i].desc;}
    if(contains_ci(name,"Hair")){*out_kind=2;return "Bonus hairstyle set for Flynn. Equip in-game.";}
    static const char *const equip[]={
        "Samurai","Apparel","Armor","Gear","Mail","Suit","Costume",
        "Helm","Greaves","Demonica","Prime","Gold","Overlord","Snake"
    };
    for(unsigned i=0;i<sizeof(equip)/sizeof(equip[0]);i++)
        if(contains_ci(name,equip[i])){*out_kind=2;return "Bonus equipment set for Flynn. Equip in-game.";}
    return 0;
}
/* Bounded RomFS lookup: reads quest, equipment/item, app, or demon names and
 * details from the installed pack's tbl/ directory, plus its size in blocks. */
static void content_name(U fs,Entry *entry) {
    U archive[4]={TITLE_LOW,0x0004008c,1,0};
    U path[5]={0,entry->index,0,0,0};
    volatile U *c=smt_ipc_buffer();
    c[0]=0x8030204;c[1]=0;c[2]=0x2345678a;c[3]=2;c[4]=sizeof(archive);
    c[5]=2;c[6]=sizeof(path);c[7]=1;c[8]=0;
    c[9]=(sizeof(archive)<<14)|0x802;c[10]=(U)archive;
    c[11]=(sizeof(path)<<14)|2;c[12]=(U)path;
    if(send(fs)<0)return;
    U file=c[3],h[10],record[24],at,dir=0xffffffffu;
    unsigned char *b=(unsigned char *)record;
    int details=(entry==&DLC->entry[DLC->row]);
    if(details) {
        DLC->blocks=0;DLC->kind=0;
        c[0]=0x8040000;
        if(send(file)>=0) {
            U lo=c[2],hi=c[3];
            U blk=(lo>>17)|(hi<<15);
            if((lo&0x1ffffu) || (!blk && (lo|hi)))blk++;
            DLC->blocks=blk;
        }
    }
    if(!read_at(file,0,h,sizeof(h)) || h[0]!=40 || h[9]>0x40000000 ||
       h[4]<24 || h[4]>0x100000 || h[8]<32 || h[8]>0x100000 ||
       h[3]>h[9] || h[4]>h[9]-h[3] || h[7]>h[9] || h[8]>h[9]-h[7])goto done;
    if(!read_at(file,h[3],record,24))goto done;
    at=record[2];
    for(unsigned n=0;n<1024 && at!=0xffffffffu;n++) {
        if(at>h[4]-24 || !read_at(file,h[3]+at,record,24) ||
           record[5]>h[4]-at-24)goto done;
        if(record[5]==6 && read_at(file,h[3]+at+24,b+24,6) && wide_name(b+24,6,"tbl")) {
            dir=at;break;
        }
        at=record[1];
    }
    if(dir==0xffffffffu || !read_at(file,h[3]+dir,record,24))goto done;
    static const char *const tbb_names[]={"SubQuestData.tbb","ItemTable.tbb","GauntletAppTable.tbb","NKMBaseTable.tbb"};
    U cand_off[4],cand_sz[4];
    for(unsigned k=0;k<4;k++)cand_off[k]=cand_sz[k]=0;
    at=record[3];
    for(unsigned n=0;n<1024 && at!=0xffffffffu;n++) {
        if(at>h[8]-32 || !read_at(file,h[7]+at,record,32) || record[7]>h[8]-at-32)goto done;
        U next=record[1],offset=record[2],size=record[4],nbytes=record[7];
        if(!record[3] && !record[5] && size<=0x1000000 && offset<=0x40000000-h[9] &&
           nbytes<=48 && read_at(file,h[7]+at+32,b+32,nbytes)) {
            for(unsigned k=0;k<4;k++)
                if(wide_name(b+32,nbytes,tbb_names[k])){cand_off[k]=h[9]+offset;cand_sz[k]=size;break;}
        }
        at=next;
    }
    U kind=0;
    if(cand_sz[0] && read_quest_tbb(file,cand_off[0],cand_sz[0],entry,details))kind=1;
    else for(unsigned k=1;k<4;k++) {
        if(cand_sz[k] && read_named_tbb(file,cand_off[k],cand_sz[k],entry,details,36,256,k==2?41:33)){kind=k+1;break;}
    }
    const char *custom=match_meta(entry->name,&kind);
    if(!custom && kind==1 && cand_sz[1])kind=2;
    entry->name[51]=(char)kind;
    if(details) {
        DLC->kind=kind;
        if(custom) { DLC->lines=0; detail_line(custom); }
        else if(kind==2 && !DLC->lines) {
            detail_line("Bonus equipment set for Flynn. Equip in-game.");
        }
    }
done:
    file_close(file);
}
static void fallback(Entry *entry,unsigned index) {
    static const char digits[]="0123456789ABCDEF";
    const char *prefix="Add-on ";unsigned i=0;
    while(prefix[i]){entry->name[i]=prefix[i];i++;}
    for(unsigned shift=16;shift;shift-=4)entry->name[i++]=digits[(index>>(shift-4))&15];
    entry->name[i]=0;entry->name[51]=0;entry->index=index;
}
__attribute__((noinline)) void smt_addons_begin(void) {
    /* Same resource setup as AOCMain's initial state, plus bank 29 (commandmenu)
     * for native 24x24 category icons. Never free shared textures on exit. */
    smt_addon_layout_load(58);
    for(unsigned i=0;i<3;i++)smt_addon_texture_load(58,i);
    smt_addon_layout_load(29);
    smt_addon_texture_load(29,0);
    DLC->count=DLC->row=DLC->first=DLC->previous=DLC->ready=DLC->error=DLC->lines=DLC->tick=DLC->blocks=DLC->kind=0;DLC->touch=-1;
    /* The native AM initializer at 0x10f564 keeps its session here. Borrow
     * it without closing/reinitializing it; a fresh session is only a fallback.
     * The same storage is referenced by all native DLC query wrappers. */
    U srv=0,am=*(volatile U *)0x472a58,fs=0,own_am=0;
    volatile U *c=smt_ipc_buffer();
    if(!am) {
        if(server(&srv)<0)goto failed;
        DLC->stage=3;am=service(srv,0x613a6d61,0x7070,6);
        if(!am)goto failed;
        own_am=1;
    }
    DLC->stage=4;
    c[0]=0x100100c0;c[1]=1;c[2]=TITLE_LOW;c[3]=0x0004008c;
    int result=send(am);
    if(result<0) {
        /* AM can pair RD_NOT_FOUND with RS_INVALIDSTATE, as in D8A083FA.
         * Inspect the description too; the summary alone is insufficient. */
        if((((U)result>>10)&255)==32 && ((U)result&1023)==1018)goto done;
        if(((U)result>>21&63)==4)goto done;
        goto failed;
    }
    U total=c[2];
    DLC->stage=5;
    if(total>512)goto failed;
    for(U offset=0;offset<total;) {
        U info[8*6]; /* AM_ContentInfo: 24 bytes, 8 records per request. */
        U wanted=total-offset;if(wanted>8)wanted=8;
        c[0]=0x10030142;c[1]=wanted;c[2]=1;c[3]=TITLE_LOW;c[4]=0x0004008c;c[5]=offset;
        c[6]=((wanted*24)<<4)|12;c[7]=(U)info;
        DLC->stage=6;
        if(send(am)<0)goto failed;
        DLC->stage=7;
        if(!c[2] || c[2]>wanted)goto failed;
        U got=c[2];
        for(unsigned i=0;i<got;i++) {
            U index=info[6*i]&0xffff;
            if(!index || !(info[6*i+4]&1))continue;
            DLC->stage=8;if(DLC->count==32)goto failed;
            fallback(&DLC->entry[DLC->count++],index);
        }
        offset+=got;
    }
    if(!srv && server(&srv)<0)goto done; /* Names are optional. */
    fs=service(srv,0x553a7366,0x524553,7);
    if(fs) {
        c[0]=0x8010002;c[1]=0x20;c[2]=0;
        if(send(fs)>=0)for(unsigned i=0;i<DLC->count;i++)content_name(fs,&DLC->entry[i]);
    }
    goto done;
failed:
    DLC->error=1;DLC->count=0;failure_text();
done:
    if(fs)smt_ipc_close(fs);
    if(own_am)smt_ipc_close(am);
    if(srv)smt_ipc_close(srv);
}
static void selection_details(void) {
    DLC->lines=0;
    U srv=0,fs=0;volatile U *c=smt_ipc_buffer();
    if(server(&srv)<0)goto done;
    fs=service(srv,0x553a7366,0x524553,7);
    if(fs) {
        c[0]=0x8010002;c[1]=0x20;c[2]=0;
        if(send(fs)>=0)content_name(fs,&DLC->entry[DLC->row]);
    }
done:
    if(fs)smt_ipc_close(fs);
    if(srv)smt_ipc_close(srv);
}
static unsigned keys(void) {
    unsigned bits=0;
    if(smt_game_key(1,2) || smt_game_key(8,2))bits|=1;
    if(smt_game_key(5,2))bits|=2;
    if(smt_game_key(6,2))bits|=4;
    return bits;
}
__attribute__((noinline)) bool smt_addons_update(void) {
    DLC->tick++;
    unsigned held=keys(),fresh=held&~DLC->previous;DLC->previous=held;
    if(!DLC->ready){DLC->ready=1;return false;}
    if(fresh&1) {
        if(DLC->touch>=0){smt_touch_pop();DLC->touch=-1;}
        smt_menu_sound(0x100016e);return true;
    }
    unsigned row=DLC->row;
    if((held&2) && smt_game_key(5,0))fresh|=2;
    if((held&4) && smt_game_key(6,0))fresh|=4;
    if(DLC->count) {
        if(fresh&2)row=row?row-1:DLC->count-1;
        if(fresh&4)row=row+1<DLC->count?row+1:0;
        if(DLC->touch>=0 && smt_touch_state(DLC->touch)==6) {
            int y=smt_touch_y()-DLC->touch_y;
            if(y>=0 && y<171){unsigned slot=0;while(y>=57){y-=57;slot++;}row=DLC->first+slot;}
        }
        if(row<DLC->count && row!=DLC->row) {
            DLC->row=row;
            if(row<DLC->first)DLC->first=row;
            if(row>=DLC->first+3)DLC->first=row-2;
            selection_details();
            smt_menu_sound(0x100016c);
        }
    }
    smt_game_help(DLC->error?"Could not read installed content.":DLC->count?
        DLC->entry[DLC->row].name:"No add-on content installed.",0x323232ff);
    return false;
}
/* Coordinates and sprite IDs come from the original AOC list renderer
 * (39151c/390c40). Three 270x54 cards are spaced 57 pixels apart. The frames
 * are untextured native primitives. Promotional images are separate draws
 * from the online catalogue and are not present in the installed packs. */
static void text(int x,int y,const char *label,U color,unsigned limit) {
    int width=smt_game_text_width(label,2);
    float scale=(unsigned)width>limit?(float)limit/(float)width:1.f;
    smt_game_text(2,color,label,(float)x,(float)y,0,0,scale);
}
static unsigned divide(unsigned value,unsigned divisor) {
    unsigned result=0;
    while(value>=divisor){value-=divisor;result++;}
    return result;
}
static void draw_sized(unsigned bank,unsigned id,int x,int y,unsigned w,unsigned h,unsigned layer,unsigned flags) {
    const unsigned char *original=smt_native_layout(bank,id);
    void *resource=smt_sprite_resource(bank,id);
    if(!original || !resource)return;
    unsigned char descriptor[20],primitive[80];unsigned options[16];
    const unsigned char *source=*(const unsigned char **)(original+12);
    if(!source)return;
    for(unsigned i=0;i<20;i++)descriptor[i]=original[i];
    for(unsigned i=0;i<80;i++)primitive[i]=source[i];
    if(flags) { *(short *)(descriptor+8)=0; *(short *)(descriptor+10)=0; }
    *(unsigned short *)(primitive+0)=(unsigned short)w;
    *(unsigned short *)(primitive+2)=(unsigned short)h;
    *(void **)(descriptor+12)=primitive;
    for(unsigned i=0;i<16;i++)options[i]=0;
    options[0]=2|flags;options[1]=(unsigned)x;options[2]=(unsigned)y;
    options[3]=layer;options[5]=w;options[6]=h;options[11]=0x10001;
    smt_native_sprite_descriptor(resource,descriptor,options);
}
static unsigned format_uint(char *out,U value) {
    char rev[16];unsigned n=0,at=0;
    do {
        U q=divide(value,10);
        rev[n++]=(char)('0'+(value-q*10));
        value=q;
    } while(value && n<12);
    while(n)out[at++]=rev[--n];
    out[at]=0;return at;
}
static unsigned kind_icon(U kind) {
    static const unsigned char icons[]={73,58,51,57,225};
    return icons[kind<5?kind:0];
}
static void plain_text(int x,int y,U color,const char *label) {
    smt_game_text(2,color,label,(float)x,(float)y,0,0,1);
}
static void right_text(int right_x,int y,const char *label) {
    plain_text(right_x-smt_game_text_width(label,2),y,0x4b4b4bff,label);
}
__attribute__((noinline)) void smt_addons_draw(int x,int y) {
    if(!smt_native_layout(58,85))return;
    smt_game_sprite(2,58,141,x,y,11);
    smt_game_group(2,58,7,x,y,16);
    if(!DLC->count) {
        text(x+20,y+65,DLC->error?"Could not read installed content.":"No add-on content installed.",0xffffffff,280);
        if(DLC->error)text(x+20,y+90,DLC->diagnostic,0xffffffff,280);
    } else {
        for(unsigned i=0;i<3;i++) {
            const short *position=smt_native_layout(58,136+i);
            if(!position)continue;
            int left=x+position[4],top=y+position[5];
            unsigned row=DLC->first+i;
            if(row>=DLC->count) {
                smt_game_sprite(2,58,88,left,top,16);
                continue;
            }
            static const unsigned char sprites[]={91,92,89,90,93,94};
            for(unsigned j=0;j<sizeof(sprites);j++)smt_game_sprite(2,58,sprites[j],left,top,16);
            smt_game_sprite(2,29,kind_icon((unsigned char)DLC->entry[row].name[51]),left-3,top+5,20);
            text(left+56,top+10,DLC->entry[row].name,0xffffffff,210);
            smt_game_group(2,58,10,left,top,20);
            smt_game_group(2,58,11,left,top,20);
            if(row==DLC->row) {
                smt_game_group(2,58,13,left,top,24);
                smt_game_group(2,58,14,left,top,24);
                unsigned phase=(DLC->tick>>3)&3;
                int bounce=(int)(phase==3?1:phase)*2;
                smt_game_sprite(2,58,132,left+bounce,top,24);
            }
        }
    }
    if(DLC->count>3) {
        smt_game_sprite(2,58,DLC->first?73:71,x,y,24);
        smt_game_sprite(2,58,DLC->first+3<DLC->count?74:72,x,y,24);
        smt_game_sprite(2,58,75,x,y,24);
        unsigned height=divide(132*3,DLC->count);
        if(height<12)height=12;
        int offset=(int)divide((132-height)*DLC->first,DLC->count-3);
        draw_sized(58,76,x,y+offset,2,height,24,0);
        draw_sized(58,77,x,y+offset,2,height,24,0);
    }
    if(DLC->ready && DLC->touch<0) {
        DLC->touch=smt_touch_create(x+20,y+18,270,171);DLC->touch_y=y+18;
    }
}

/* Called by both title upper-screen tasks. These share the stock engine's
 * active-eye render target, so the detail pane is rendered to both eyes. */
__attribute__((noinline)) void smt_addons_draw_top(void) {
    if(!smt_native_layout(58,85))return;
    smt_game_group(2,17,0,0,0,11);
    smt_game_group(2,58,0,0,0,12);
    smt_game_group(2,58,1,0,0,16);
    if(!DLC->count) {
        text(81,58,DLC->error?"Could not read installed content.":"No add-on content installed.",0x4b4b4bff,295);
        return;
    }
    const char *name=DLC->entry[DLC->row].name;
    int width=smt_game_text_width(name,2);
    float scale=width>380?380.f/(float)width:1.f;
    smt_game_text(2,0x181818ff,name,(float)(200-(width>380?190:width/2)),3.f,0,0,scale);
    static const char *const full_kind[]={"Add-On","Challenge Quest","Equipment","Gauntlet App","Demon"};
    U k=DLC->kind<5?DLC->kind:0;
    draw_sized(29,kind_icon(k),26,36,40,40,20,0x8000);
    for(unsigned i=0;i<DLC->lines;i++)
        plain_text(81,36+22*(int)i,0x4b4b4bff,DLC->detail[i]);
    if(!DLC->lines)text(81,58,"Installed content is available in-game.",0x4b4b4bff,295);
    for(unsigned s=21;s<=23;s++)smt_game_sprite(2,58,s,34,172,16);
    plain_text(39,173,0xf49800ff,"Category");
    right_text(184,189,full_kind[k]);
    if(DLC->blocks) {
        smt_game_group(2,58,3,210,172,16);
        char label[24];
        unsigned at=format_uint(label,DLC->blocks);
        const char *unit=DLC->blocks==1?" Block":" Blocks";
        for(unsigned i=0;unit[i];i++)label[at++]=unit[i];
        label[at]=0;
        right_text(360,189,label);
    }
    for(unsigned s=31;s<=35;s++)smt_game_sprite(2,58,s,0,0,16);
    plain_text(16,214,0xf49800ff,"Installed Add-Ons");
    char counter[24];
    unsigned pos=format_uint(counter,DLC->row+1);
    counter[pos++]=' ';counter[pos++]='/';counter[pos++]=' ';
    format_uint(counter+pos,DLC->count);
    right_text(384,214,counter);
}
