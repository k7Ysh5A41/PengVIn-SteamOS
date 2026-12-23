import sys,os,ctypes as C,subprocess as sp,signal,select,contextlib,zlib
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from local import *
def api(lib):
    x=C.CDLL(str(lib))
    for n,args,ret in [('pv_open',[C.c_int],C.c_int),('pv_fd',[],C.c_int),('pv_events',[],C.c_int),
         ('pv_black',[],None),('pv_close',[],None),('pv_attach',[C.c_int]*3,C.c_int),
         ('pv_detach',[],None),('pv_frame',[C.c_int],C.c_int),('pv_still',[C.c_char_p,C.c_int],C.c_int)]:
        f=getattr(x,n);f.argtypes=args;f.restype=ret
    return x
def recv(wire,tag,count):
    msg,fds,flags,_=socket.recv_fds(wire,16,count,socket.MSG_CMSG_CLOEXEC)
    if msg!=tag or len(fds)!=count or flags&(socket.MSG_CTRUNC|socket.MSG_TRUNC):
        for f in fds:os.close(f)
        raise ValueError('预览协议不匹配 '+repr(msg[:6]))
    return fds
def view_sock(path):
    if os.path.lexists(path):
        st=path.lstat()
        ensure(stat.S_ISSOCK(st.st_mode) and st.st_uid==os.getuid(),'已有同名文件。')
        path.unlink()
    s=socket.socket(socket.AF_UNIX,socket.SOCK_SEQPACKET)
    s.bind(str(path));s.listen(4)
    return s
class AudioBus:
    def __init__(self):
        self.p=None
        self.out=None
        try:
            rd,wr=os.pipe2(os.O_CLOEXEC)
            self.out=wr
            try:
                self.p=sp.Popen(['/usr/bin/python3','-I','-B','-u',str(app/'audio.py'),'--control-fd',str(rd)],
                   cwd=home,env=clean(),stdin=sp.DEVNULL,pass_fds=(rd,))
            finally:os.close(rd)
        except OSError as e:say('audio unavailable',e)
    def set(self,pid):
        if self.p is not None and self.p.poll() is None:
            try:os.write(self.out,('%d\n'%pid).encode('ascii'))
            except OSError:say('audio controller unavailable')
        elif pid:say('game audio not running')
    def close(self):
        if self.out is not None:os.close(self.out)
        if self.p is not None:
            try:self.p.wait(timeout=3.2)
            except sp.TimeoutExpired:
                self.p.terminate()
                try:self.p.wait(timeout=1.2)
                except sp.TimeoutExpired:self.p.kill();self.p.wait()

class Stats:
    # Print numeric fields only, never log arbitrary content, paths or frame data.
    def __init__(self,pid):
        self.folder=home/'.local/state/PengVIn/runs'
        self.file=None
        self.pid=pid
        self.pos=0
        self.backend=''
    def read(self):
        if self.file is None:
            if self.folder.resolve()!=self.folder:return ''
            paths=[p for p in self.folder.glob('*-%d.log'%self.pid) if re.fullmatch(r'\d{8}-\d{6}-\d+\.log',p.name)
                   and not p.is_symlink() and p.is_file()]
            if not paths:return ''
            self.file=max(paths)
        fd=os.open(self.file,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
        with os.fdopen(fd,'rb') as f:
            st=os.fstat(fd)
            if st.st_uid!=os.getuid() or not stat.S_ISREG(st.st_mode) or time.time()-st.st_mtime>25:return ''
            if not self.pos or self.pos>st.st_size:
                head=f.read(32768)
                self.pos=max(st.st_size-196608,0)
            else:head=b''
            offset=max(self.pos,st.st_size-196608)
            f.seek(offset)
            data=f.read(196608)
            if b'\n' in data:
                data=data[:data.rfind(b'\n')+1]
                self.pos=offset+len(data)
            names=re.findall(rb'\bfg_backend=([a-zA-Z0-9_-]{1,20})',head+data)
            if names:self.backend=names[-1].decode('ascii')
            out=' | PV backend='+self.backend if self.backend else ''
            samples=re.findall(rb'last 5 s of paced presents[^\n]{0,300}?\bpresents=(\d+) generated=(\d+) plain=(\d+)',data)
            if samples:
                out+=' | PV 5s presents=%s generated=%s plain=%s (upstream only)'%tuple(s.decode('ascii') for s in samples[-1])
            return out
    def get(self):
        try:return self.read()
        except (ValueError,OSError,RuntimeError):return ''
class Session:
    def __init__(self,x,launch,quiet=None):
        self.x=x
        self.start_audio=launch
        self.quiet=quiet
        self.ctl=self.game=None
        self.count=0;self.seen=False;self.blanked=False;self.attached=False
        self.wait_start=self.t0=time.monotonic()
        self.stopnow=False
    def end(self,flag=b'close'):
        if self.ctl:
            with contextlib.suppress(OSError):self.ctl.send(flag,socket.MSG_DONTWAIT)
            self.ctl.close();self.ctl=None
        if self.game:self.game.close();self.game=None
        self.x.pv_black()
        self.x.pv_detach()
        self.attached=False;self.blanked=True
        if self.quiet:self.quiet(0)
        say('capture stopped; frames',self.count)
        self.count=0
    def contact(self,c):
        try:
            peer(c)
            c.settimeout(.3)
            token=c.recv(16)
            if token==b'ping':c.send(b'alive');return
            if token!=b'PV8' or self.ctl:c.send(b'busy');return
            c.send(b'accept')
            c.setblocking(False)
            self.ctl=c;self.wait_start=time.monotonic()
            say('Ctrl+8 accepted')
        except (OSError,RuntimeError):pass
        finally:
            if c!=self.ctl:c.close()
    def link(self):
        if self.game:
            self.end();return
        fd,=recv(self.ctl,b'link',1)
        self.game=socket.socket(fileno=fd)
        self.pid=peer(self.game)
        ensure(self.game.family==socket.AF_UNIX and self.game.type==socket.SOCK_SEQPACKET,'游戏画面连接错误。')
        self.game.setblocking(False)
        self.wait_start=time.monotonic()
    def update(self):
        if not self.attached:
            fds=recv(self.game,b'S',3)
            try:
                mode=self.x.pv_attach(*fds)
                ensure(mode>=0,'共享缓冲区异常。')
                self.attached=True
                say('1920x1080 SDR | '+('MIT-SHM' if mode else 'X11 copy')+' | PV PID',self.pid)
            finally:
                for f in fds:os.close(f)
            return
        token=self.game.recv(8)
        if not token:self.end();return
        ensure(len(token)==1 and token[0]<3,'帧编号异常。')
        ensure(self.x.pv_frame(token[0])==0,'X11 提交失败。')
        self.game.send(token)
        now=time.monotonic()
        self.last=now;self.blanked=False
        if not self.count:
            self.ctl.send(b'live')
            self.seen=True
            self.t0=now;self.mark=1
            say('first game frame')
            self.stats=Stats(self.pid)
            try:self.start_audio(self.pid)
            except OSError as e:say('audio failed',e)
        self.count+=1
        if now-self.t0>=5:
            fps=(self.count-self.mark)/(now-self.t0)
            say('Ctrl+8 received and submitted %.2f fps | frames %d'%(fps,self.count)+self.stats.get())
            self.t0=now;self.mark=self.count
    def loop(self,server,still):
        x=self.x;xf=x.pv_fd()
        ensure(x.pv_still(still,len(still))==0,'等待画面初始化失败。')
        while not self.stopnow:
            events=x.pv_events()
            if events&1:return
            if events&2 and not self.seen:x.pv_still(still,len(still))
            if self.ctl and not self.count and time.monotonic()-self.wait_start>11:self.end(b'error')
            if self.count and not self.blanked and time.monotonic()-self.last>2:
                x.pv_black();self.blanked=True
            r=[server,xf]
            if self.ctl:r.append(self.ctl)
            if self.game:r.append(self.game)
            ready=select.select(r,[],[],.15)[0]
            try:
                if self.ctl in ready:self.link()
                if self.game in ready:self.update()
            except (RuntimeError,OSError,ValueError) as e:
                say('preview link ended',str(e)[:130]);self.end(b'error')
            if server in ready:
                c,_=server.accept()
                self.contact(c)
def main():
    where=initialize()
    lock=os.open(tmp,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except BlockingIOError:return
    log=openlog()
    os.dup2(log.fileno(),1);os.dup2(log.fileno(),2)
    say('KDE secondary',xname(),'DISPLAY',os.environ.get('DISPLAY'))
    x=api(app/'screen.so')
    rc=x.pv_open(-1)
    ensure(not rc,'无法建立副屏 X11 采集窗口 '+str(rc))
    srv=view_sock(where)
    bus=AudioBus()
    s=Session(x,bus.set,bus.set)
    def handle(*a):s.stopnow=True
    for sig in (signal.SIGHUP,signal.SIGTERM,signal.SIGINT):signal.signal(sig,handle)
    try:
        s.loop(srv,zlib.decompress((app/'waiting.z').read_bytes()))
    finally:
        srv.close();where.unlink(missing_ok=True)
        s.end();x.pv_close();bus.close()
        os.close(lock)
if __name__=='__main__':
    os.umask(0o077)
    main()
