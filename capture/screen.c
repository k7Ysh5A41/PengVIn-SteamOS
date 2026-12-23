// PV Capture: a normal X11 client. The only pixel input is the game's SDR preview.
#define _GNU_SOURCE
#include <xcb/xcb.h>
#include <xcb/shm.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <stdlib.h>
#include <stdint.h>
#include <string.h>
#include <unistd.h>
#include <fcntl.h>
#include <stdio.h>
enum { W=1920, H=1080, STRIDE=W*4, BYTES=STRIDE*H };
static xcb_connection_t *c;
static xcb_window_t win;
static xcb_gcontext_t gc;
static xcb_atom_t del, proto;
static int depth, use_shm;
static uint8_t *mem[3];
static uint32_t seg[3];
static int check(xcb_void_cookie_t id) {
 xcb_generic_error_t *e=xcb_request_check(c,id);
 if(e){fprintf(stderr,"X11 error=%d request=%d minor=%d\n",e->error_code,e->major_code,e->minor_code);free(e);return -1;}
 return xcb_connection_has_error(c)?-1:0;
}
static xcb_atom_t atom(const char *s){
 xcb_intern_atom_reply_t *r=xcb_intern_atom_reply(c,xcb_intern_atom(c,0,strlen(s),s),NULL);
 if(!r)return 0;
 xcb_atom_t a=r->atom; free(r);return a;
}
static void prop(xcb_atom_t name,xcb_atom_t type,int fmt,int n,const void *bytes){
 xcb_change_property(c,XCB_PROP_MODE_REPLACE,win,name,type,fmt,n,bytes);
}
static int syncdraw(void){
 xcb_get_input_focus_reply_t *r=xcb_get_input_focus_reply(c,xcb_get_input_focus(c),NULL);
 if(!r)return -1;
 free(r);return 0;
}
int pv_open(int testfd){
 int n=0;
#ifdef PV_TEST
 c=xcb_connect_to_fd(testfd,NULL);
#else
 (void)testfd;
 c=xcb_connect(NULL,&n);
#endif
 if(!c||xcb_connection_has_error(c))return -1;
 const xcb_setup_t *cfg=xcb_get_setup(c);
 xcb_screen_iterator_t it=xcb_setup_roots_iterator(cfg);
 for(int i=0;i<n&&it.rem;i++)xcb_screen_next(&it);
 if(!it.rem)return -2;
 xcb_screen_t *s=it.data; depth=s->root_depth;
 if(depth!=24 || cfg->image_byte_order!=XCB_IMAGE_ORDER_LSB_FIRST)return -3;
 int px=s->width_in_pixels>W?(s->width_in_pixels-W)/2:0;
 int py=s->height_in_pixels>H?(s->height_in_pixels-H)/2:0;
 win=xcb_generate_id(c);gc=xcb_generate_id(c);
 uint32_t attrs[2]={s->black_pixel,XCB_EVENT_MASK_STRUCTURE_NOTIFY|XCB_EVENT_MASK_EXPOSURE|XCB_EVENT_MASK_KEY_PRESS};
 if(check(xcb_create_window_checked(c,depth,win,s->root,px,py,W,H,0,XCB_WINDOW_CLASS_INPUT_OUTPUT,
                  s->root_visual,XCB_CW_BACK_PIXEL|XCB_CW_EVENT_MASK,attrs)))return -4;
 if(check(xcb_create_gc_checked(c,gc,win,0,NULL)))return -5;
 static const char title[]="PengVIn Game";
 static const char klass[]="pv-capture\0PV-Capture";
 prop(XCB_ATOM_WM_NAME,XCB_ATOM_STRING,8,sizeof(title)-1,title);
 prop(atom("_NET_WM_NAME"),atom("UTF8_STRING"),8,sizeof(title)-1,title);
 prop(XCB_ATOM_WM_CLASS,XCB_ATOM_STRING,8,sizeof(klass),klass);
 uint32_t pid=getpid(),zero=0,normal=atom("_NET_WM_WINDOW_TYPE_NORMAL");
 prop(atom("_NET_WM_PID"),XCB_ATOM_CARDINAL,32,1,&pid);
 prop(atom("_NET_WM_WINDOW_TYPE"),XCB_ATOM_ATOM,32,1,&normal);
 prop(atom("_NET_WM_USER_TIME"),XCB_ATOM_CARDINAL,32,1,&zero);
 uint32_t h[18]={0};
 h[0]=(1<<2)|(1<<3)|(1<<4)|(1<<5);
 h[1]=px;h[2]=py;h[3]=h[5]=h[7]=W;h[4]=h[6]=h[8]=H;
 prop(XCB_ATOM_WM_NORMAL_HINTS,XCB_ATOM_WM_SIZE_HINTS,32,18,h);
 uint32_t motif[5]={2,0,0,0,0};xcb_atom_t mt=atom("_MOTIF_WM_HINTS");
 prop(mt,mt,32,5,motif);
 proto=atom("WM_PROTOCOLS");del=atom("WM_DELETE_WINDOW");
 prop(proto,XCB_ATOM_ATOM,32,1,&del);
 if(check(xcb_map_window_checked(c,win)))return -6;
 return 0;
}
int pv_fd(void){return xcb_get_file_descriptor(c);}
int pv_events(void){
 int b=0;
 xcb_generic_event_t *e;
 while((e=xcb_poll_for_event(c))){
   int t=e->response_type&127;
   if(t==XCB_DESTROY_NOTIFY)b|=1;
   if(t==XCB_CLIENT_MESSAGE){
     xcb_client_message_event_t *m=(void*)e;
     if(m->type==proto && m->data.data32[0]==del)b|=1;
   }
   if(t==XCB_EXPOSE)b|=2;
   if(!t){xcb_generic_error_t *x=(void*)e;fprintf(stderr,"X11 failure: %d, opcode %d\n",x->error_code,x->major_code);b|=1;}
   free(e);
 }
 return xcb_connection_has_error(c)?1:b;
}
void pv_black(void){if(c&&win){xcb_clear_area(c,0,win,0,0,W,H);xcb_flush(c);}}
static void unshm(void){
 for(int i=0;i<3;i++)if(seg[i]){xcb_shm_detach(c,seg[i]);seg[i]=0;}
 use_shm=0;
}
void pv_detach(void){
 unshm();
 for(int i=0;i<3;i++)if(mem[i]){munmap(mem[i],BYTES);mem[i]=NULL;}
 if(c)xcb_flush(c);
}
int pv_attach(int f0,int f1,int f2){
 int fds[3]={f0,f1,f2};pv_detach();
 for(int i=0;i<3;i++){
   int fd=fds[i];struct stat st;
   int seals=fcntl(fd,F_GET_SEALS);
   if(seals<0||!(seals&F_SEAL_SHRINK)||fstat(fd,&st)||!S_ISREG(st.st_mode)||st.st_size!=BYTES)goto bad;
   void *p=mmap(NULL,BYTES,PROT_READ,MAP_SHARED,fd,0);
   if(p==MAP_FAILED)goto bad;
   mem[i]=p;
 }
 const xcb_query_extension_reply_t *ex=xcb_get_extension_data(c,&xcb_shm_id);
 if(!ex||!ex->present)return 0;
 xcb_shm_query_version_reply_t *v=xcb_shm_query_version_reply(c,xcb_shm_query_version(c),NULL);
 if(!v)return 0;
 int ok=(v->major_version>1 || (v->major_version==1 && v->minor_version>=2));
 free(v);if(!ok)return 0;
 for(int i=0;i<3;i++){
   uint32_t id=xcb_generate_id(c);
   int transfer=fcntl(fds[i],F_DUPFD_CLOEXEC,3);
   if(transfer<0||check(xcb_shm_attach_fd_checked(c,id,transfer,1))){unshm();return 0;}
   seg[i]=id;
 }
 use_shm=1;return 1;
bad:
 pv_detach();return -1;
}
static int blit(const uint8_t *p){
 int lines=((int)xcb_get_setup(c)->maximum_request_length*4-64)/STRIDE;
 if(lines<1)return -1;
 for(int y=0;y<H;y+=lines){
   int part=y+lines<=H?lines:H-y;
   xcb_put_image(c,XCB_IMAGE_FORMAT_Z_PIXMAP,win,gc,W,part,0,y,0,depth,part*STRIDE,p+y*STRIDE);
 }
 return syncdraw();
}
int pv_still(const void *data,int size){return size==BYTES && data?blit(data):-1;}
int pv_frame(int slot){
 if(slot<0||slot>=3||!mem[slot])return -1;
 if(use_shm){
   if(!check(xcb_shm_put_image_checked(c,win,gc,W,H,0,0,W,H,0,0,depth,XCB_IMAGE_FORMAT_Z_PIXMAP,0,seg[slot],0)))return 0;
   unshm();
 }
 return blit(mem[slot]);
}
void pv_close(void){
 if(!c)return;
 pv_detach();
 if(win)xcb_destroy_window(c,win);
 xcb_disconnect(c);c=NULL;win=0;
}
