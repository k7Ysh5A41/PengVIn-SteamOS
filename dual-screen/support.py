"""Local status and private runtime paths for PV LG R6."""
import os, pathlib, pwd, re, subprocess as sp, tempfile, time
from pathlib import Path as P

HOME=P.home()
BASE=HOME/'.local/share/PV-LG-R6'
def local_log():
    # libseat opens the original name with O_NOFOLLOW. Keep both names on one inode.
    original=HOME/'PV-LG-R6.6.log'
    folder=HOME/'pv_logs'
    dest=folder/original.name
    try:
        private(folder)
        if folder.resolve()!=folder or folder.is_mount() or folder.stat().st_dev!=HOME.stat().st_dev:return original
        import stat
        for path in (original,dest):
            if os.path.lexists(path):
                info=path.lstat()
                if not stat.S_ISREG(info.st_mode) or info.st_uid!=os.getuid():return original
        if not original.exists():
            if dest.exists():os.link(dest,original,follow_symlinks=False)
            else:
                with original.open('xb') as f:f.write(b'PV-LG-R6.6\n')
        if not dest.exists():os.link(original,dest,follow_symlinks=False)
        if original.samefile(dest):return dest
    except (ValueError,OSError,RuntimeError):pass
    return original

UNIT='gamescope-session.service'
DROP=HOME/'.config/systemd/user'/(UNIT+'.d')/'85-pv-lg-r6.conf'
FLAG=BASE/'armed'
RUN=P('/run/user')/str(os.getuid())/'pv-lg-r6'
STOCK=P('/usr/lib/steamos/gamescope-session')
GS=P('/usr/bin/gamescope')
CARD='card0'
PA_HINT=BASE/'pa-folder'
BOOT=P('/proc/sys/kernel/random/boot_id')
def require(ok,message):
    if not ok: raise ValueError(message)

def private(d):
    d.mkdir(mode=0o700,exist_ok=True)
    s=d.lstat()
    require(d.is_dir() and not d.is_symlink() and s.st_uid==os.getuid() and not s.st_mode&0o077,'运行目录权限异常')
    return d

LOG=local_log()

def atomic(path,data,mode=0o600):
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as f:
        tmp=P(f.name)
        try:
            f.write(data); f.flush()
            if mode is not None: os.fchmod(f.fileno(),mode)
            os.fsync(f.fileno())
            os.replace(tmp,path)
        finally: tmp.unlink(missing_ok=True)

def log(msg):
    try:
        fd=os.open(LOG,os.O_APPEND|os.O_CREAT|os.O_WRONLY|os.O_NOFOLLOW|os.O_CLOEXEC,0o600)
        with os.fdopen(fd,'a',encoding='utf-8') as f: print(time.strftime('%H:%M:%S'),msg,file=f)
    except OSError: pass

def run(*args,timeout=10,env=None):
    return sp.run(args,stdin=sp.DEVNULL,capture_output=True,text=True,errors='replace',timeout=timeout,env=env)

def status():
    for port in ('DP-1','HDMI-A-1'):
        d=P('/sys/class/drm')/(CARD+'-'+port)
        try: log(port+' '+(d/'status').read_text().strip()+' '+(d/'enabled').read_text().strip())
        except OSError: log(port+' sysfs unavailable')
    try:
        def prop(key): return run('systemctl','--user','show',UNIT,'-p',key,'--value',timeout=3).stdout
        value=prop('ActiveState').strip()
        if value not in ('active','inactive','activating','failed','deactivating','reloading'): value='unknown'
        log('Unit='+value+' R6.6-entry='+str(str(BASE/'session.py') in prop('ExecStart'))+
            ' flag='+str(FLAG.is_file())+' drop-in='+str(DROP.is_file()))
    except Exception: log('Unit status unavailable')
    try:
        gs=[p.parent for p in P('/proc').glob('[0-9]*/comm') if own_gs(p)]
        log('Gamescope processes='+str(len(gs))+' private='+str(any(is_copy(p) for p in gs)))
    except OSError: pass

def own_gs(f):
    try:
        return f.stat().st_uid==os.getuid() and (is_copy(f.parent) or (f.parent/'exe').samefile(GS))
    except OSError: return False
def is_copy(d):
    try: return (d/'exe').samefile(BASE/'bin/gamescope')
    except OSError: return False

def fresh(name,age=4):
    f=RUN/name
    try:
        if f.is_symlink() or f.stat().st_uid!=os.getuid() or not -1<time.time()-f.stat().st_mtime<age:return ''
        return f.read_text().strip()
    except OSError:return ''

def ready():
    try:
        pid,hz,screen=fresh('ready').split()
        if int(pid)>1 and is_copy(P('/proc')/pid) and 47<float(hz)<78 and re.fullmatch(':[0-9]{1,3}',screen):return hz
    except (ValueError,OSError):pass
    return None

def pa_at(path):
    # Only a real, already mounted volume. Never mount, unmount or change disk settings.
    try:
        p=path.resolve(strict=True)
        if p.name!='PA' or not p.is_dir() or not os.path.ismount(p.parent): return None
        if not any(root in p.parents for root in (P('/run/media'),P('/media'),P('/mnt'))): return None
        if not (p.parent/'Windows').is_dir() and not (p/'PV-LG-R6.6/Install.sh').is_file(): return None
        return p
    except (OSError,RuntimeError): return None

def pa_target(source=None):
    if source:
        for f in P(source).resolve().parents:
            if f.name=='PA' and (r:=pa_at(f)): return r
    if PA_HINT.is_file() and not PA_HINT.is_symlink():
        try:
            path=P(PA_HINT.read_text().strip())
            if path.is_absolute() and (r:=pa_at(path)): return r
        except (OSError,ValueError): pass
    name=pwd.getpwuid(os.getuid()).pw_name
    found=set()
    for root in (P('/run/media')/name,P('/media')/name,P('/mnt'),P('/run/media'),P('/media')):
        try:
            for f in root.glob('*/PA'):
                if f.is_symlink(): continue
                if (r:=pa_at(f)) and (r/'PV-LG-R6.6/Install.sh').is_file(): found.add(r)
        except OSError: pass
    return found.pop() if len(found)==1 else None

def export(source=None):
    # Never search for PA, even if a different Windows disk is mounted.
    return local_log()

def reason(exc):
    if isinstance(exc,ValueError): return str(exc)[:240]
    if isinstance(exc,OSError): return type(exc).__name__+' errno='+str(exc.errno)
    return type(exc).__name__

