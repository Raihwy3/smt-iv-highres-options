/* Load only our compiled code, using standard Luma memory services. The
 * game's original ExHeader, update selection and executable stay in use.
 * This file and its constants fit wholly in the original text-page tail. */
#include <stdint.h>
#include "sd_loader_config.h"
typedef uint32_t U;
typedef int32_t I;
#define BOOT __attribute__((section(".bootstrap.text"),noinline))
#define DATA __attribute__((section(".bootstrap.rodata")))
static const char payload_path[] DATA=SMT_PAYLOAD_PATH;
static const char srv_name[] DATA="srv:";
static const char empty_path[] DATA="";
static BOOT volatile U *ipc(void) {
    U tls;__asm__ volatile("mrc p15,0,%0,c13,c0,3":"=r"(tls));
    return (volatile U *)(tls+0x80);
}
static BOOT I connect(U *out,const char *name) {
    register U r0 __asm__("r0")=0,r1 __asm__("r1")=(U)name;
    __asm__ volatile("svc 0x2d":"+r"(r0),"+r"(r1)::"r2","r3","r12","cc","memory");
    if((I)r0>=0)*out=r1;
    return (I)r0;
}
static BOOT I send(U handle) {
    register U r0 __asm__("r0")=handle;
    __asm__ volatile("svc 0x32":"+r"(r0)::"r1","r2","r3","r12","cc","memory");
    return (I)r0<0?(I)r0:(I)ipc()[1];
}
static BOOT void close_handle(U handle) {
    register U r0 __asm__("r0")=handle;
    __asm__ volatile("svc 0x23":"+r"(r0)::"r1","r2","r3","r12","cc","memory");
}
/* A3 is Luma's current-process allocator. Permission changes use the
 * standard process-memory SVC after acquiring a real process handle. */
static BOOT I allocate(U *out,U address,U bytes,U operation) {
    register U r0 __asm__("r0")=(U)out,r1 __asm__("r1")=address;
    register U r2 __asm__("r2")=bytes,r3 __asm__("r3")=operation,r4 __asm__("r4")=3;
    __asm__ volatile("svc 0xa3":"+r"(r0),"+r"(r1),"+r"(r2),"+r"(r3):"r"(r4):"r12","cc","memory");
    return (I)r0;
}
static BOOT I vacant(void) {
    register U r0 __asm__("r0")=0,r1 __asm__("r1")=0,r2 __asm__("r2")=SMT_MODULE_BASE;
    register U r3 __asm__("r3")=0,r4 __asm__("r4")=0;
    __asm__ volatile("svc 0x02":"+r"(r0),"+r"(r1),"+r"(r2),"+r"(r3),"+r"(r4)::"r5","r12","cc","memory");
    return (I)r0>=0 && r4==0 && r1<=SMT_MODULE_BASE &&
        r2>=SMT_MODULE_BASE+SMT_ALLOCATION_BYTES-r1;
}
static BOOT I read_file(U file,U offset,void *out,U bytes) {
    volatile U *c=ipc();
    c[0]=0x80200c2;c[1]=offset;c[2]=0;c[3]=bytes;
    c[4]=(bytes<<4)|12;c[5]=(U)out;
    if(send(file)<0 || c[2]!=bytes)return -1;
    return 0;
}
static BOOT I protect_code(void) {
    register U r0 __asm__("r0")=0;
    register U r1 __asm__("r1")=0xffff8001;
    __asm__ volatile("svc 0x35":"+r"(r0),"+r"(r1)::"r2","r3","r12","cc","memory");
    if((I)r0<0)return -1;
    __asm__ volatile("svc 0x33":"+r"(r0),"+r"(r1)::"r2","r3","r12","cc","memory");
    if((I)r0<0)return -1;
    U handle=r1;
    register U r2 __asm__("r2")=0,r3 __asm__("r3")=SMT_CODE_BYTES;
    register U r4 __asm__("r4")=6,r5 __asm__("r5")=5;
    r0=handle;r1=SMT_MODULE_BASE;
    __asm__ volatile("svc 0x70":"+r"(r0),"+r"(r1),"+r"(r2),"+r"(r3):"r"(r4),"r"(r5):"r12","cc","memory");
    I result=(I)r0;close_handle(handle);return result;
}
static BOOT void caches(void) {
    register U r0 __asm__("r0")=SMT_MODULE_BASE,r1 __asm__("r1")=SMT_CODE_BYTES;
    __asm__ volatile("svc 0x91":"+r"(r0),"+r"(r1)::"r2","r3","r12","cc","memory");
    r0=SMT_MODULE_BASE;r1=SMT_CODE_BYTES;
    __asm__ volatile("svc 0x93":"+r"(r0),"+r"(r1)::"r2","r3","r12","cc","memory");
}
static BOOT void speedup(U srv) {
    volatile U *c=ipc();
    c[0]=0x50100;c[1]=0x3a6d7470;c[2]=0x6d737973;c[3]=8;c[4]=1;
    if(send(srv)<0)return;
    U handle=c[3];c[0]=0x8180040;c[1]=3;
    (void)send(handle);close_handle(handle);
}
BOOT I smt_sd_load(void) {
    if(*(volatile U *)0x100008!=SMT_BOOT_WORD8 ||
       *(volatile U *)0x10000c!=SMT_BOOT_WORD12)return -1;
    U srv=0,fs=0,file=0,mapped=0,address=0,header[8];I result=-1;
    volatile U *c=ipc();
    if(connect(&srv,srv_name)<0)goto done;
    c[0]=0x10002;c[1]=0x20;c[2]=0;
    if(send(srv)<0)goto done;
    c[0]=0x50100;c[1]=0x553a7366;c[2]=0x524553;c[3]=7;c[4]=1;
    if(send(srv)<0)goto done;
    fs=c[3];c[0]=0x8010002;c[1]=0x20;c[2]=0;
    if(send(fs)<0)goto done;
    c[0]=0x8030204;c[1]=0;c[2]=9;c[3]=1;c[4]=1;c[5]=3;
    c[6]=sizeof(payload_path);c[7]=1;c[8]=0;
    c[9]=(1<<14)|0x802;c[10]=(U)empty_path;
    c[11]=(sizeof(payload_path)<<14)|2;c[12]=(U)payload_path;
    if(send(fs)<0)goto done;
    file=c[3];
    if(read_file(file,0,header,sizeof(header))<0 || header[0]!=0x31544d53 ||
       header[1]!=1 || header[2]!=SMT_REGION_TOKEN || !header[3] ||
       header[3]>SMT_CODE_BYTES || header[4]!=SMT_CODE_BYTES ||
       header[5]!=SMT_ALLOCATION_BYTES || header[7]!=0)goto done;
    if(!vacant() || allocate(&address,SMT_MODULE_BASE,SMT_ALLOCATION_BYTES,0x103)<0)goto done;
    mapped=1;
    if(address!=SMT_MODULE_BASE)goto done;
    for(U i=0;i<SMT_ALLOCATION_BYTES/4;i++)((volatile U *)SMT_MODULE_BASE)[i]=0;
    if(read_file(file,sizeof(header),(void *)SMT_MODULE_BASE,header[3])<0)goto done;
    U hash=2166136261u;
    for(U i=0;i<header[3];i++)hash=(hash^((volatile uint8_t *)SMT_MODULE_BASE)[i])*16777619u;
    if(hash!=header[6])goto done;
    c[0]=0x8080000;if(send(file)<0)goto done;
    close_handle(file);file=0;
    caches();
    if(protect_code()<0)goto done;
    speedup(srv);
    result=0;
done:
    if(file){c[0]=0x8080000;(void)send(file);close_handle(file);}
    if(fs)close_handle(fs);
    if(srv)close_handle(srv);
    if(result<0 && mapped)(void)allocate(&address,address,SMT_ALLOCATION_BYTES,1);
    return result;
}
