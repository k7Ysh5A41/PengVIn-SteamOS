"""Wire-level test for testscreen.so. Uses a private Unix socketpair, no X server.
Run from stage using python3 -B fakex.py [path/to/testscreen.so] [-v] [--session].
The receiver consumes the descriptors sent via SCM_RIGHTS; no filesystem pixel I/O.
Expect one synthetic BadAccess error for each of the 'deny' and 'putfail' cases.
"""
import argparse, array, ctypes, fcntl, mmap, os, socket, struct, threading, time, traceback
from pathlib import Path
from collections import deque, Counter

W, H, ROOT, VIS, SHM = 1920, 1080, 0x51, 0x21, 130
MODES = ('ok', 'absent', 'old', 'deny', 'putfail')
SIZE = W * H * 4
PACK = lambda fmt, *a: struct.pack('<'+fmt,*a)
GET = lambda fmt, data, offset=0: struct.unpack_from('<'+fmt,data,offset)
ATOMS = {4:'ATOM', 6:'CARDINAL', 31:'STRING', 35:'WM_HINTS', 39:'WM_NAME',
         40:'WM_NORMAL_HINTS', 41:'WM_SIZE_HINTS', 67:'WM_CLASS'}
def setup():
    vendor=b'PV test '
    body=PACK('IIIIHH8B4x',1,0x200000,0x1fffff,0,len(vendor),65535,1,2,0,0,32,32,8,255)+vendor
    body+=PACK('BBB5xBBB5x',1,1,32,24,32,32)
    body+=PACK('IIIII6HI4B',ROOT,0x20,0xffffff,0,0,2560,1080,600,260,1,1,VIS,0,0,24,1)
    body+=PACK('BxH4x',24,1)+PACK('IBBHIII4x',VIS,4,8,256,0xff0000,0xff00,0xff)
    return PACK('BBHHH',1,0,11,0,len(body)//4)+body

class XPeer(threading.Thread):
    def __init__(self, sock, mode, verbose):
        super().__init__(daemon=True)
        self.sock,self.mode,self.verbose=sock,mode,verbose
        self.sock.settimeout(6)
        self.buf=bytearray(); self.fds=deque(); self.attached={}; self.error=''
        self.seq=0; self.window=None; self.mapped=False; self.props={}; self.atoms=dict(ATOMS)
        self.pixels={}; self.background={}; self.gc={}; self.count=Counter()
        self.frame_seq=0; self.sync_seq=0; self.last_attach_readonly=[]
    def read(self,n):
        while len(self.buf)<n:
            b,c,flags,_=self.sock.recvmsg(131072,socket.CMSG_SPACE(16*4))
            assert not (flags & (socket.MSG_CTRUNC|socket.MSG_TRUNC))
            if not b:raise EOFError
            for level,kind,data in c:
                assert level==socket.SOL_SOCKET and kind==socket.SCM_RIGHTS
                q=array.array('i'); q.frombytes(data); self.fds.extend(q)
            self.buf+=b
        v=bytes(self.buf[:n]); del self.buf[:n]
        return v
    def reply(self, fmt='', *a, code=0):
        p=PACK('BBHI'+fmt,1,code,self.seq,0,*a)
        assert len(p)<=32
        self.sock.sendall(p.ljust(32,b'\0'))
    def run(self):
        try:
            hdr=self.read(12)
            assert hdr[0]==ord('l') and GET('H',hdr,2)[0]==11
            for n in GET('HH',hdr,6):self.read((n+3)&~3)
            self.sock.sendall(setup())
            while True:
                header=self.read(4)
                op,arg,n=GET('BBH',header); self.seq=(self.seq+1)&65535
                assert n and n<=65535
                pkt=header+self.read(n*4-4)
                if self.verbose:print('request', self.seq, op,arg,n,flush=True)
                self.count[op]+=1
                self.handle(op,arg,pkt)
        except EOFError: pass
        except Exception: self.error=traceback.format_exc()
        finally:
            for f in self.fds:os.close(f)
            for m in self.attached.values():m.close()
            self.sock.close()
    def handle(self,op,arg,p):
        def u32(off=4):return GET('I',p,off)[0]
        def values(mask,start):
            v=iter(GET('I'*mask.bit_count(),p,start))
            return {i:next(v) for i in range(32) if mask & (1<<i)}
        if op==98: # QueryExtension
            name=p[8:8+GET('H',p,4)[0]].decode()
            supported=name=='MIT-SHM' and self.mode!='absent'
            self.reply('BBBB',int(supported),SHM if supported else 0,64,128)
        elif op==43: # GetInputFocus, also used by xcb_request_check
            self.sync_seq=self.seq
            self.reply('I',self.window or ROOT)
        elif op==16:
            name=p[8:8+GET('H',p,4)[0]].decode()
            atom=next((a for a,s in self.atoms.items() if s==name),80+len(self.atoms))
            self.atoms[atom]=name
            self.reply('I',atom)
        elif op==1:
            wid,parent,x,y,w,h,b,typ,vis,mask=GET('IIhhHHHHII',p,4)
            assert arg in (0,24) and parent==ROOT and typ in (0,1) and vis in (0,VIS)
            assert (x,y)==(320,0)
            assert (w,h)==(W,H),(w,h)
            v=values(mask,32)
            assert not v.get(9,0),'override-redirect makes window picker unreliable'
            self.background[wid]=v.get(1,0)
            self.window=wid; self.pixels[wid]=bytearray(SIZE)
        elif op==8:
            assert u32()==self.window; self.mapped=True
        elif op==18:
            wid,atom,t,fmt,num=GET('IIIB3xI',p,4)
            assert wid==self.window and fmt in (8,16,32) and arg==0
            name=self.atoms[atom]
            data=p[24:24+num*fmt//8]
            if self.verbose:print('property',name,t,fmt,data[:96],flush=True)
            self.props[name]=(t,fmt,data)
        elif op==53:
            pix,draw,w,h=GET('IIHH',p,4)
            assert arg==24 and (w,h)==(W,H)
            self.pixels[pix]=bytearray(SIZE)
        elif op in (55,56):
            at=12 if op==55 else 8
            self.gc.setdefault(u32(),{}).update(values(u32(at),at+4))
        elif op==SHM:
            self.count['shm'+str(arg)]+=1
            if arg==0:
                self.reply('HHHHB',1,1 if self.mode=='old' else 2,os.getuid()&65535,os.getgid()&65535,2,code=1)
            elif arg==6:
                seg=u32()
                assert self.fds,'missing SCM_RIGHTS'
                f=self.fds.popleft()
                try:
                    assert os.fstat(f).st_size>=SIZE
                    self.last_attach_readonly.append(p[8])
                    if self.mode=='deny' and self.count['shm6']==2:
                        self.sock.sendall(PACK('BBHIHB21x',0,10,self.seq,seg,arg,SHM))
                    else:
                        assert seg not in self.attached
                        self.attached[seg]=mmap.mmap(f,SIZE,access=mmap.ACCESS_READ)
                finally:os.close(f)
            elif arg==2:
                seg=u32()
                if seg in self.attached:self.attached.pop(seg).close()
            elif arg==3:
                dest,gc,w,h,sx,sy,sw,sh,x,y,d,fmt,event,seg,off=GET('IIHHHHHHhhBBBxII',p,4)
                assert (w,h,sx,sy,sw,sh,x,y,d,fmt,off)==(W,H,0,0,W,H,0,0,24,2,0)
                if self.mode=='putfail' and self.count['shm3']==2:
                    self.sock.sendall(PACK('BBHIHB21x',0,10,self.seq,seg,arg,SHM))
                    return
                self.pixels[dest][:]=self.attached[seg][:]
                self.frame_seq=self.seq
            else:raise AssertionError(('unsupported shm request',arg))
        elif op==72:
            dest,gc,w,h,x,y,pad,depth=GET('IIHHhhBB',p,4)
            assert (arg,pad,depth)==(2,0,24)
            self.draw(dest,x,y,w,h,memoryview(p)[24:])
            self.frame_seq=self.seq
        elif op==62:
            src,dest,gc,sx,sy,x,y,w,h=GET('IIIhhhhHH',p,4)
            assert (sx,sy,w,h)==(0,0,W,H)
            self.draw(dest,x,y,w,h,self.pixels[src])
        elif op==61:
            wid,x,y,w,h=GET('IhhHH',p,4)
            self.draw(wid,x,y,w or W-x,h or H-y,PACK('I',self.background[wid])*((w or W-x)*(h or H-y)))
        elif op==70:
            dest,gc=GET('II',p,4)
            for at in range(12,len(p),8):
                x,y,w,h=GET('hhHH',p,at); self.draw(dest,x,y,w,h,PACK('I',self.gc[gc].get(2,0))*(w*h))
        elif op in (2,4,10,12,19,54,60,127): pass
        else:raise AssertionError(('unsupported X request',op,arg))
    def draw(self,dest,x,y,w,h,payload):
        assert 0<=x<x+w<=W and 0<=y<y+h<=H and len(payload)==w*h*4
        a=self.pixels[dest]
        if x==0 and w==W:a[y*W*4:(y+h)*W*4]=payload
        else:
            for r in range(h):
                offset=4*((y+r)*W+x)
                a[offset:offset+w*4]=payload[r*w*4:(r+1)*w*4]
    def wait(self,predicate,what):
        deadline=time.monotonic()+1.5
        while not predicate():
            assert not self.error,self.error
            assert time.monotonic()<deadline,(self.mode,what,self.count)
            time.sleep(.005)

def test(dll,mode,verbose):
    a,b=socket.socketpair(socket.AF_UNIX,socket.SOCK_STREAM)
    peer=XPeer(b,mode,verbose); peer.start()
    files=[]; owned=[]
    try:
        result=dll.pv_open(a.detach())
        assert result==0,(mode,'pv_open',result,peer.error)
        peer.wait(lambda:peer.mapped,'mapped')
        title=peer.props['WM_NAME'][2].decode().strip('\0')
        assert title=='PengVIn Game' and title==peer.props['_NET_WM_NAME'][2].decode().strip('\0')
        assert peer.atoms[peer.props['_NET_WM_NAME'][0]]=='UTF8_STRING'
        assert peer.props['WM_CLASS'][2].count(b'\0')>=2
        assert peer.atoms[GET('I',peer.props['_NET_WM_WINDOW_TYPE'][2])[0]]=='_NET_WM_WINDOW_TYPE_NORMAL'
        assert GET('I',peer.props['_NET_WM_PID'][2])[0]==os.getpid()
        assert GET('I',peer.props['_NET_WM_USER_TIME'][2])[0]==0
        hints=GET('18I',peer.props['WM_NORMAL_HINTS'][2])
        assert (hints[0]&60)==60 and hints[1:9]==(320,0,W,H,W,H,W,H)
        assert dll.pv_fd()>=0
        assert dll.pv_frame(-1)<0 and dll.pv_frame(0)<0 and dll.pv_frame(3)<0
        for slot in range(3):
            f=os.memfd_create('pv-test-frame',os.MFD_CLOEXEC|os.MFD_ALLOW_SEALING)
            os.ftruncate(f,SIZE); files.append(f)
            if slot==2:assert dll.pv_attach(*files)<0, 'accepted unsealed buffer'
            fcntl.fcntl(f,getattr(fcntl,'F_ADD_SEALS',1033),7)  # Linux, seal against resize and new seals
            arr=mmap.mmap(f,SIZE)
            owned.append(arr)
            arr[:]=b''.join(bytes([21+slot,row%256,144+slot,255])*W for row in range(H))
        result=dll.pv_attach(*files)
        assert result==int(mode in ('ok','putfail')),(mode,'pv_attach',result,peer.error)
        for slot in (0,2,1,2):
            src=owned[slot]
            src[0:4]=bytes([slot+2,slot+3,slot+4,255])
            result=dll.pv_frame(slot)
            assert result==0,(mode,'pv_frame',slot,result,peer.error)
            peer.wait(lambda:peer.pixels[peer.window]==src[:],f'full frame {slot}')
            assert peer.sync_seq>peer.frame_seq,'buffer reused before server confirmation'
            for f in files:os.fstat(f)
        dll.pv_black()
        peer.wait(lambda:not any(peer.pixels[peer.window][i::4].count(0)!=W*H for i in range(3)),'black frame')
        dll.pv_detach()
        assert dll.pv_frame(1)<0
        peer.wait(lambda:not peer.attached,'all segments detached')
        if mode=='ok':
            assert peer.count['shm6']==3 and peer.count['shm3']==4 and peer.count[72]==0
            assert peer.last_attach_readonly==[1]*3
        elif mode=='putfail':
            assert peer.count['shm6']==3 and peer.count['shm3']==2 and peer.count[72]==96
        else:assert peer.count[72]>=4 and peer.count['shm3']==0
        puts=peer.count[72]
        assert dll.pv_still(None,SIZE)<0
        first=ctypes.c_uint8.from_buffer(owned[0])
        assert dll.pv_still(ctypes.byref(first),SIZE-1)<0
        assert dll.pv_still(ctypes.byref(first),SIZE)==0
        del first
        assert peer.pixels[peer.window]==owned[0][:]
        assert peer.count[72]-puts==32
        # Simulate expose and WM_DELETE_WINDOW from a window manager.
        peer.sock.sendall(PACK('BBHIHHHHH14x',12,0,peer.seq,peer.window,0,0,W,H,0))
        peer.wait(lambda:dll.pv_events()==2,'expose')
        atoms={v:k for k,v in peer.atoms.items()}
        peer.sock.sendall(PACK('BBHIII16x',161,32,peer.seq,peer.window,atoms['WM_PROTOCOLS'],atoms['WM_DELETE_WINDOW']))
        peer.wait(lambda:dll.pv_events()==1,'WM_DELETE_WINDOW')
        print(mode,repr(title),'SHM attach/put',peer.count['shm6'],peer.count['shm3'],'PutImage',puts,'black, still, events OK',flush=True)
    finally:
        dll.pv_close()
        peer.join(2)
        for m in owned:m.close()
        for f in files:os.close(f)
        if peer.error:print(peer.error)
        assert not peer.is_alive(),'peer did not disconnect'
    assert not peer.error,peer.error

def session_test(binding,mode):
    import window
    x=window.api(binding.resolve())
    a,b=socket.socketpair(socket.AF_UNIX,socket.SOCK_STREAM)
    p=XPeer(b,mode,False);p.start()
    assert x.pv_open(a.detach())==0
    assert x.pv_still(b'\xff'*SIZE,SIZE)==0
    l=[]
    sess=window.Session(x,l.append)
    c,v=socket.socketpair(socket.AF_UNIX,socket.SOCK_SEQPACKET)
    c.settimeout(.6)
    c.send(b'PV8')
    sess.contact(v)
    assert c.recv(16)==b'accept'
    game,relay=socket.socketpair(socket.AF_UNIX,socket.SOCK_SEQPACKET)
    game.settimeout(.6)
    assert socket.send_fds(c,[b'link'],[relay.fileno()])==4
    relay.close()
    sess.link()
    assert sess.pid==os.getpid()
    fds=[os.memfd_create('test',os.MFD_CLOEXEC|os.MFD_ALLOW_SEALING) for _ in range(3)]
    src=[]
    for i,f in enumerate(fds):
        os.ftruncate(f,SIZE)
        fcntl.fcntl(f,1033,7)
        src.append(mmap.mmap(f,SIZE))
        src[-1][:]=bytes([i+10,i+20,i+30,255])*(W*H)
    assert socket.send_fds(game,[b'S'],fds)==1
    for f in fds:os.close(f)
    sess.update()
    assert sess.attached
    for j,ix in enumerate([0,2,1,0,1,2]):
        token=bytes([ix])
        src[ix][:4]=bytes([0,1,j,255])
        game.send(token)
        sess.update()
        assert game.recv(4)==token and p.pixels[p.window]==src[ix][:]
        if j==0:assert c.recv(16)==b'live'
    assert l==[os.getpid()]
    game.close();sess.update()
    assert c.recv(16)==b'close'
    assert not sess.attached and sess.blanked
    c.close()
    p.wait(lambda: not p.attached and p.pixels[p.window]==bytearray(SIZE),'fully black')
    x.pv_close()
    p.join(1)
    for m in src:m.close()
    assert not p.error and not p.is_alive()
    print(mode,'integration OK')

def run():
    ap=argparse.ArgumentParser()
    ap.add_argument('binding',nargs='?',default=Path(__file__).with_name('testscreen.so'),type=Path)
    ap.add_argument('-v','--verbose',action='store_true')
    ap.add_argument('--session',action='store_true',help='Also simulate window.Session with two private socketpairs')
    ap.add_argument('--mode',choices=MODES)
    args=ap.parse_args()
    dll=ctypes.CDLL(str(args.binding.resolve()))
    for symbol,n in [('pv_open',1),('pv_attach',3),('pv_frame',1),('pv_black',0),('pv_detach',0),('pv_close',0)]:
        func=getattr(dll,symbol);func.argtypes=[ctypes.c_int]*n;func.restype=ctypes.c_int if n else None
    dll.pv_still.argtypes=[ctypes.c_void_p,ctypes.c_int]
    for mode in ([args.mode] if args.mode else MODES): test(dll,mode,args.verbose)
    if args.session:
        for mode in ([args.mode] if args.mode else MODES): session_test(args.binding,mode)
if __name__=='__main__':run()
