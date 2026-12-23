"""Install the tray helper for DeckPinyin 1.3 and KDE NumLock preference."""
import os, sys, tempfile, subprocess, shutil, fcntl
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import tray
def put(p, data, mode):
    p.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=p.parent,delete=False) as f:
        tmp=Path(f.name)
        try:
            f.write(data)
            f.flush()
            os.fchmod(f.fileno(),mode)
            os.replace(tmp,p)
        finally:tmp.unlink(missing_ok=True)
def main():
    h=Path.home()
    if h!=Path('/home/deck') or not os.getuid() or not shutil.which('kwriteconfig6'):
        sys.exit('请用 deck 用户在 KDE 桌面运行')
    os.umask(0o077)
    lock=os.open(h,os.O_DIRECTORY|os.O_RDONLY)
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    plan=tray.prepare(h)
    for d in [h/'.config',h/'.local/share/PV-LG-R6/desktop-config']:
        if not d.is_dir():continue
        p=d/'kcminputrc'
        if p.resolve()!=p or p.is_symlink() or p.exists() and (not p.is_file() or p.stat().st_uid!=os.getuid()):
            sys.exit('键盘配置路径异常')
        with tempfile.TemporaryDirectory(dir=d) as t:
            temp=Path(t)/p.name
            temp.write_bytes(p.read_bytes() if p.exists() else b'')
            subprocess.run(['kwriteconfig6','--file',str(temp),'--group','Keyboard','--key','NumLock','0'],check=True)
            plan[p]=(temp.read_bytes(),0o600)
    for p,(data,mode) in plan.items():
        if not p.exists() or p.read_bytes()!=data:put(p,data,mode)
    print('已设置拼音托盘与数字锁定。下次登录生效。')
if __name__=='__main__':main()
