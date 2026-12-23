# SPDX-License-Identifier: GPL-3.0-or-later
"""SDL2 native Game Mode window. Cairo and Pango render the 1280x720 logical surface."""
import ctypes as C, os, math
V=C.c_void_p; I=C.c_int; D=C.c_double; S=C.c_char_p; F=C.c_float; U=C.c_uint32
def bind(lib,name,out,*args):
    f=getattr(lib,name);f.restype=out;f.argtypes=args;return f
class Screen:
    def __init__(self,headless=False):
        self.headless=headless
        cr=C.CDLL('libcairo.so.2')
        pa=C.CDLL('libpango-1.0.so.0')
        pc=C.CDLL('libpangocairo-1.0.so.0')
        self.sf=bind(cr,'cairo_image_surface_create',V,I,I,I)(0,1280,720)
        self.c=bind(cr,'cairo_create',V,V)(self.sf)
        for name,args in [('move_to',[D,D]),('line_to',[D,D]),('arc',[D,D,D,D,D]),('set_source_rgba',[D,D,D,D]),('new_path',[]),('close_path',[]),('fill',[]),('stroke',[]),('set_line_width',[D]),('paint',[])]:
            setattr(self,name,bind(cr,'cairo_'+name,None,V,*args))
        self.save=bind(cr,'cairo_surface_write_to_png',I,V,S)
        self.flush=bind(cr,'cairo_surface_flush',None,V)
        self.buffer=bind(cr,'cairo_image_surface_get_data',V,V)(self.sf)
        self.layout=bind(pc,'pango_cairo_create_layout',V,V)(self.c)
        self.show=bind(pc,'pango_cairo_show_layout',None,V,V)
        self.desc=bind(pa,'pango_font_description_from_string',V,S)
        self.font=bind(pa,'pango_layout_set_font_description',None,V,V)
        self.size=bind(pa,'pango_font_description_set_absolute_size',None,V,D)
        self.txt=bind(pa,'pango_layout_set_text',None,V,S,I)
        self.wid=bind(pa,'pango_layout_set_width',None,V,I)
        bind(pa,'pango_layout_set_ellipsize',None,V,I)(self.layout,3)
        bind(pa,'pango_layout_set_single_paragraph_mode',None,V,I)(self.layout,1)
        self.fonts={}
        self.align=bind(pa,'pango_layout_set_alignment',None,V,I)
        if headless:return
        os.environ.setdefault('SDL_VIDEO_MINIMIZE_ON_FOCUS_LOSS','0')
        lib=C.CDLL('libSDL2-2.0.so.0')
        def s(n,o,*a):return bind(lib,'SDL_'+n,o,*a)
        err=s('GetError',S)
        if s('Init',I,U)(0x20|0x2000):raise RuntimeError(err())
        fs=0x1001 if os.getenv('GAMESCOPE_WAYLAND_DISPLAY') or os.getenv('SteamGamepadUI')=='1' or 'gamescope' in os.getenv('XDG_CURRENT_DESKTOP','').lower() else 0x20
        self.win=s('CreateWindow',V,S,I,I,I,I,U)('PV 键位编辑器'.encode(),0x2fff0000,0x2fff0000,1120,630,fs|0x2000)
        if not self.win:raise RuntimeError(err())
        make=s('CreateRenderer',V,V,I,U)
        self.renderer=make(self.win,-1,2) or make(self.win,-1,1)
        if not self.renderer:raise RuntimeError(err())
        s('SetHint',I,S,S)(b'SDL_RENDER_SCALE_QUALITY',b'linear')
        s('RenderSetLogicalSize',I,V,I,I)(self.renderer,1280,720)
        self.tex=s('CreateTexture',V,V,U,I,I,I)(self.renderer,0x16362004,1,1280,720)
        if not self.tex:raise RuntimeError(err())
        self.update=s('UpdateTexture',I,V,V,V,I)
        self.clear=s('RenderClear',I,V)
        self.copy=s('RenderCopy',I,V,V,V,V)
        self.present=s('RenderPresent',None,V)
        self.poll=s('PollEvent',I,V)
        self.gc=s('GameControllerOpen',V,I)
        self.pads={}
        self.inputmode=s('StartTextInput',None)
        self.endinput=s('StopTextInput',None)
        self.endinput()
        self.closepad=s('GameControllerClose',None,V)
        self.joy=s('GameControllerGetJoystick',V,V)
        self.joyid=s('JoystickInstanceID',I,V)
        self.axis={}
        self.input_active=False
        self.keyname=s('GetKeyName',S,I)

        self.quit=s('Quit',None)
    def colour(self,color,alpha=1):
        self.set_source_rgba(self.c,((color>>16)&255)/255,((color>>8)&255)/255,(color&255)/255,alpha)
    def rect(self,x,y,w,h,color,r=0):
        self.new_path(self.c);self.colour(color)
        if not r:
            self.move_to(self.c,x,y);self.line_to(self.c,x+w,y);self.line_to(self.c,x+w,y+h);self.line_to(self.c,x,y+h)
        else:
            for i,(a,b) in enumerate([(x+w-r,y+r),(x+w-r,y+h-r),(x+r,y+h-r),(x+r,y+r)]):
                self.arc(self.c,a,b,r,(i-1)*math.pi/2,i*math.pi/2)
        self.close_path(self.c);self.fill(self.c)
    def text(self,x,y,word,px,col,width=1150,bold=False):
        k=px,bold
        if k not in self.fonts:
            f=self.desc(b'Noto Sans CJK SC Bold' if bold else b'Noto Sans CJK SC')
            self.size(f,px*1024);self.fonts[k]=f
        self.font(self.layout,self.fonts[k])
        self.txt(self.layout,str(word).encode(),-1);self.wid(self.layout,int(width*1024))
        self.colour(col);self.move_to(self.c,x,y);self.show(self.c,self.layout)
    def center(self,x,y,w,word,px,col,bold=True):
        self.align(self.layout,1)
        self.text(x,y,word,px,col,w,bold)
        self.align(self.layout,0)
    def output(self):
        self.flush(self.sf)
        if not self.headless:
            self.update(self.tex,None,self.buffer,1280*4)
            self.clear(self.renderer); self.copy(self.renderer,self.tex,None,None); self.present(self.renderer)
    def typing(self,on):
        if on!=self.input_active:
            (self.inputmode if on else self.endinput)()
            self.input_active=on
    def events(self):
        b=(I*24)()
        while self.poll(b):
            e=b[0]
            if e==0x100:yield ('cmd','exit')
            elif e==0x200:
                if b[3]&255==14:yield ('cmd','exit')
                else:yield ('redraw',)
            elif e==0x300:
                code=b[4];key=SCANS.get(code)
                if key:yield ('key',key, bool(b[3]&0xff00),b[6]&65535)
            elif e==0x303:yield ('text',C.string_at(C.addressof(b)+12,32).split(b'\0')[0].decode('utf8','replace'))
            elif e==0x401:yield ('mouse',b[5],b[6],b[4]&255)
            elif e==0x403 and b[5]:yield ('wheel',1 if (b[5]>0) != (b[6]==1) else -1)
            elif e==0x653:
                pad=self.gc(b[2])
                if pad:
                    n=self.joyid(self.joy(pad))
                    if n in self.pads:self.closepad(pad)
                    else:self.pads[n]=pad
            elif e==0x654:
                pad=self.pads.pop(b[2],None)
                if pad:self.closepad(pad)
                self.axis.clear()
            elif e==0x651:
                cmd={0:'ok',1:'back',2:'grid',3:'filter',4:'menu',6:'save',7:'menu',8:'reset',
                     9:'left',10:'right',11:'up',12:'down',13:'left',14:'right'}.get(b[3]&255)
                if cmd:yield ('cmd',cmd)
            elif e==0x650:
                a=b[3]&255;v=C.c_short(b[4]&65535).value
                if abs(v)<10500:self.axis[a]=0
                if abs(v)>20500 and not self.axis.get(a):
                    self.axis[a]=1
                    cmd={0:'left' if v<0 else 'right',1:'up' if v<0 else 'down',4:'pgup',5:'pgdown'}.get(a)
                    if cmd:yield ('cmd',cmd)
SCANS={i+4:chr(65+i) for i in range(26)}
SCANS.update({i+30:k for i,k in enumerate('1234567890')})
SCANS.update({i+58:'F'+str(i+1) for i in range(12)})
SCANS.update({i+89:'Numpad'+k for i,k in enumerate('1234567890')})
SCANS.update({40:'Enter',41:'Esc',42:'Backspace',43:'Tab',44:'Space',45:'Minus',46:'Equals',47:'LeftBracket',
              48:'RightBracket',49:'Backslash',51:'Semicolon',52:'Quote',53:'Backquote',54:'Comma',55:'Period',
              56:'Slash',57:'CapsLock',73:'Insert',74:'Home',75:'PageUp',76:'Delete',77:'End',78:'PageDown',
              79:'ArrowRight',80:'ArrowLeft',81:'ArrowDown',82:'ArrowUp',88:'Enter',100:'Backslash',
              224:'Ctrl',225:'Shift',226:'Alt',228:'RightCtrl',229:'RightShift',230:'RightAlt'})
