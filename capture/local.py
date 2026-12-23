# Session-local helpers. No network listener and no screen or input access.
import fcntl,os,re,sys,stat,struct,socket,time,subprocess as sp
from pathlib import Path
home=Path.home()
app=Path(__file__).resolve().parent
run=Path('/run/user')/str(os.getuid())
tmp=run/'pv-capture'
logs=home/'pv_logs'
def ensure(v,text):
    if not v:raise RuntimeError(text)
def private(p,parent):
    p.mkdir(mode=0o700,exist_ok=True)
    s=p.lstat()
    ensure(stat.S_ISDIR(s.st_mode) and p.resolve()==p and s.st_uid==os.getuid() and not s.st_mode&0o077 and s.st_dev==parent.stat().st_dev and not p.is_mount(),'目录权限异常 '+str(p))
def xname():
    way=Path(os.environ.get('WAYLAND_DISPLAY','')).name
    d=os.environ.get('DISPLAY','')
    ensure(re.fullmatch(r':[0-9]{1,4}(?:\.0)?',d),'当前桌面未提供本地 XWayland。')
    ensure(re.fullmatch(r'wayland-pv-lg6-[1-9][0-9]*',way) and (run/way).is_socket() and (run/way).stat().st_uid==os.getuid(),
           '请从游戏模式的 LG 副屏打开 PV 采集。普通桌面不能接收游戏模式的 Ctrl＋8 画面。')
    ensure(d.split('.')[0]!=os.getenv('PV6_OUTER','-'),'请从副屏 KDE 的应用菜单打开。')
    return way
def initialize():
    ensure(os.getuid()!=0 and Path(os.environ.get('XDG_RUNTIME_DIR',''))==run,'请在本机普通用户会话中运行。')
    private(tmp,run)
    private(logs,home)
    return tmp/(xname()+'.sock')
def openlog():
    p=logs/'PV-Capture.log'
    if os.path.lexists(p):
        st=p.lstat()
        ensure(stat.S_ISREG(st.st_mode) and st.st_uid==os.getuid() and st.st_nlink==1,'日志文件异常。')
        with p.open('rb') as f:ensure(f.readline(80).startswith(b'PV Capture 1.0'),'保留了已有的同名文件。')
    f=os.fdopen(os.open(p,os.O_WRONLY|os.O_CREAT|os.O_NOFOLLOW|os.O_TRUNC,0o600),'w',buffering=1)
    print('PV Capture 1.0',time.strftime('%F %T %z'),file=f)
    return f
def peer(s):
    p,u,g=struct.unpack('3i',s.getsockopt(socket.SOL_SOCKET,socket.SO_PEERCRED,12))
    ensure(u==os.getuid() and p>1,'不是本用户的连接。')
    return p
def clean():
    env={k:v for k,v in os.environ.items() if not k.startswith(('LD_','STEAM_RUNTIME','PYTHONHOME','PYTHONPATH'))}
    env['PATH']='/usr/bin:/bin'
    return env
def say(*a):
    print(time.strftime('%T'),*a,flush=True)
