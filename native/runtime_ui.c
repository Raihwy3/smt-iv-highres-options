/* Native menu resources are read from the installed game. Only our strings,
 * command additions and drawing logic live in the patch. No texture/font
 * pixels or complete game tables are embedded here. */
#include <stdint.h>
#include <stddef.h>
typedef struct { void *layout,*camp,*camp_source,*title,*title_source; } RuntimeUI;
#define UI ((volatile RuntimeUI *)0x4effd0)
_Static_assert(0x4effd0+sizeof(RuntimeUI)<=0x4f0000,"Runtime UI state exceeds writable tail");
extern void *smt_native_table(unsigned,unsigned);
extern void *smt_native_layout(unsigned,unsigned);
extern void smt_game_sprite(unsigned,unsigned,unsigned,int,int,unsigned);
extern void *smt_sprite_resource(unsigned,unsigned);
extern void smt_native_sprite_descriptor(void*,void*,void*);
#include "command_glyphs.h"
static void copy(void *dst,const void *src,unsigned n) {
    unsigned char *d=dst;const unsigned char *s=src;
    for(unsigned i=0;i<n;i++)d[i]=s[i];
}
static void string(unsigned char *dst,const char *src,unsigned n) {
    for(unsigned i=0;i<n;i++){dst[i]=(unsigned char)*src;if(*src)src++;}
}
static unsigned multiple(unsigned n,unsigned unit){while(n>=unit)n-=unit;return n==0;}
/* These two already-mapped writable pages lie after the ten RX pages and
 * before the FPS tables at 0x4ff000. No heap ownership/allocation is needed. */
#define CAMP_BUFFER ((unsigned char *)0x4fd000)
#define CAMP_CAPACITY 0x1400
#define TITLE_BUFFER ((unsigned char *)0x4fe400)
#define TITLE_CAPACITY 0x200
#define LAYOUT_BUFFER ((unsigned char *)0x4fe600)
_Static_assert(0x4fd000+CAMP_CAPACITY<=0x4fe400,"Runtime table buffers overlap");
_Static_assert(0x4fe400+TITLE_CAPACITY<=0x4fe600,"Title/layout buffers overlap");
_Static_assert(0x4fe600<=0x4fe700,"Runtime UI overlaps preferences");
/* The original table service remains responsible for resource readiness and
 * chunk lookup. Clone only the two chunks we actually extend/change. */
void *smt_runtime_table(unsigned id,unsigned chunk) {
    unsigned char *src=smt_native_table(id,chunk);
    if(!src || chunk || (id!=21 && id!=58))return src;
    unsigned size=*(unsigned *)(src+4),stride=*(unsigned *)(src+8);
    if(*(unsigned *)src!=0x314c4254 || *(unsigned *)(src+12)!=16 || size>0x10000)return src;
    void *cached=id==21?UI->camp:UI->title;
    void *previous=id==21?UI->camp_source:UI->title_source;
    if(src==previous && cached)return cached;
    unsigned char *out;
    if(id==21) {
        if(stride!=100 || !multiple(size,100) || size>CAMP_CAPACITY-616)return src;
        const unsigned char *play=0;
        for(unsigned i=0;i<size;i+=100) {
            if(src[16+i]==40)return src; /* tolerate an older installed table */
            if(src[16+i]==41)play=src+16+i;
        }
        if(!play || play[1]!=9)return src;
        out=CAMP_BUFFER;
        copy(out,src,size+16);*(unsigned *)(out+4)=size+600;
        static const char *const help[]={"Change game settings.","Graphics options.","Camera and buttons.","Audio options.","Apocalypse combat and partner options.","Choose your active battle partner."};
        for(unsigned i=0;i<6;i++) {
            unsigned char *row=out+16+size+100*i;copy(row,play,100);
            row[0]=i==5?35:i?28+i:40;row[1]=i==5?4:i?13:9;row[2]=i?0:13;row[3]=0;
            string(row+4,help[i],82);
        }
        UI->camp=out;UI->camp_source=src;
    } else {
        if(size<3*86 || !multiple(size,86) || size>TITLE_CAPACITY-16 || (stride && stride!=86))return src;
        out=TITLE_BUFFER;
        copy(out,src,size+16);
        string(out+16+2*86,"Settings",22);
        string(out+16+2*86+22,"Change game settings.",64);
        if(size>=4*86)string(out+16+3*86+22,"View installed add-on content.",64);
        UI->title=out;UI->title_source=src;
    }
    return out;
}
/* Preserve the installed game's positions exactly, including its 38px
 * command spacing and native touch geometry. */
void *smt_runtime_layout(unsigned id,unsigned sprite) {
    return smt_native_layout(id,sprite);
}
/* Draw unscaled glyph rectangles from the loaded command atlas through the
 * same native descriptor renderer as smt_game_sprite. The existing primitive
 * supplies idle/selected vertex colors and blend behavior. No font renderer,
 * opacity approximation or generated outline is involved. */
void smt_runtime_label(unsigned screen,unsigned id,unsigned sprite,int x,int y,unsigned layer) {
    unsigned word;
    if(id==29 && (sprite==162 || sprite==205))word=3;
    else if(id==29 && sprite>=770 && sprite<776)word=(sprite-770)>>1;
    else if(id==29 && (sprite==776 || sprite==777))word=4;
    else if(id==29 && (sprite==778 || sprite==779))word=5;
    else {smt_game_sprite(screen,id,sprite,x,y,layer);return;}
    unsigned selected=sprite==205 || (sprite>=770 && (sprite&1));
    const uint8_t *letters=command_words[word];
    void *original=smt_native_layout(29,selected?165:122);
    void *resource=smt_sprite_resource(29,selected?165:122);
    if(!original || !resource)return;
    unsigned width=1;
    for(unsigned i=0;letters[i]!=255;i++)width+=command_glyphs[letters[i]][selected].width-1;
    if(word==1 && selected)width++; /* o/l border separation */
    if(word==2)width++; /* retain space after Audio's fuller i */
    int left=x+22-(int)(width/2),top=y+(selected?32:30);
    unsigned char descriptor[80];unsigned options[16];
    copy(descriptor,original,80);
    for(unsigned i=0;i<16;i++)options[i]=0;
    options[0]=screen|0x8000;options[3]=layer;
    options[11]=0x10001;
    *(short *)(descriptor+8)=0;*(short *)(descriptor+10)=0;
    for(unsigned i=0;letters[i]!=255;i++) {
        const CommandGlyph *g=&command_glyphs[letters[i]][selected];
        if(word==1 && selected && i==6)left++;
        *(uint16_t *)descriptor=g->x;*(uint16_t *)(descriptor+2)=g->y;
        *(uint16_t *)(descriptor+4)=g->width;*(uint16_t *)(descriptor+6)=g->height;
        options[1]=(unsigned)left;options[2]=(unsigned)(top+g->dy);options[5]=g->width;options[6]=g->height;
        smt_native_sprite_descriptor(resource,descriptor,options);
        if(word==2 && i==3) {
            /* Copy the native i's center stroke into its adjacent coverage
             * column. Keep its dot/gap and original native vertex color. */
            *(uint16_t *)descriptor=g->x+1;*(uint16_t *)(descriptor+4)=1;
            options[1]=(unsigned)(left+2);options[5]=1;
            smt_native_sprite_descriptor(resource,descriptor,options);
            left++;
        }
        left+=g->width-1;
    }
}
