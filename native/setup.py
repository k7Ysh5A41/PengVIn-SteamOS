"""Install only missing native files. Check every existing file before writing."""
import argparse,hashlib,os,sys,fcntl,json,stat,tempfile,tomllib
from pathlib import Path as P
here=P(__file__).resolve().parent
home=P.home()
pv=home/'.local/share/PengVIn'
base=pv/'native-r3'
layer=base/'x71qn-r13.4'
sha=lambda b:hashlib.sha256(b).hexdigest()
def require(ok,why):
    if not ok:raise ValueError(str(why))
def plan(bundle=None):
    result={}
    for name in ['launch.sh','launch-r4.sh']:
        result[base/name]=((here/name).read_bytes(),0o700)
    if not bundle:return result
    result[base/'pv-r4.py']=((here/'pv-r4.py').read_bytes(),0o700)
    mods=pv/'mods/HardwareMonitor'
    cfg=home/'.config/PengVIn/config.toml'
    if cfg.exists():
        alt=tomllib.loads(cfg.read_text()).get('title',{}).get('mods')
        require(not alt or P(alt).expanduser()==pv/'mods','自定义模组目录，请手动核对')
    for name,digest in json.loads((here/'hdr-release.json').read_text()).items():
        p=bundle/name
        require(not p.is_symlink() and p.is_file() and p.stat().st_size<256*1024**2,'缺少 R13.5 发行文件 '+name)
        data=p.read_bytes()
        require(sha(data)==digest,'发行文件与 v1.1.5 不符 '+name)
        dest=mods/p.name if name.startswith('HardwareMonitor/') else layer/p.name
        result[dest]=(data,0o700 if p.name in ('ffmpeg','ffprobe','pv-preview','pv-shot') or p.suffix=='.so' else 0o600)
    mod=bundle/'HardwareMonitor/mod.toml'
    require(not mod.is_symlink() and mod.stat().st_size<4096,'无效模组清单')
    data=mod.read_bytes()
    info=tomllib.loads(data.decode())
    require(info.get('name')=='HardwareMonitor' and info.get('library')=='HardwareMonitor.so' and info.get('abi')=='1.4','模组清单不符')
    result[mods/'mod.toml']=(data,0o600)
    return result
def apply(items):
    todo=[]
    for p,(data,mode) in items.items():
        require(p.resolve()==p and p.is_relative_to(pv) and not p.is_symlink(),p)
        if p.exists():
            require(p.is_file() and p.stat().st_uid==os.getuid() and p.stat().st_size==len(data) and p.read_bytes()==data,
                    '已有不同内容，全部保留。若已安装采集请先查看 README。 '+str(p))
            require(not mode&0o100 or os.access(p,os.X_OK),'缺少执行权限 '+str(p))
        else:todo.append(p)
    written=[]
    try:
        for p in todo:
            data,mode=items[p]
            p.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
            require(p.parent.resolve()==p.parent and p.parent.stat().st_uid==os.getuid(),p)
            with tempfile.NamedTemporaryFile(dir=p.parent,delete=False) as f:
                temp=P(f.name)
                try:
                    f.write(data);f.flush();os.fsync(f.fileno());os.fchmod(f.fileno(),mode)
                    os.link(temp,p);written.append((p,temp.stat()))
                finally:temp.unlink(missing_ok=True)
    except BaseException:
        for p,st in reversed(written):
            if p.exists() and os.path.samestat(p.lstat(),st):p.unlink()
        raise
    return len(written)
if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('bundle',type=P,nargs='?',help='v1.1.5 解压目录，可选')
    args=parser.parse_args()
    try:
        os.umask(0o077)
        require(os.getuid()!=0 and home==P('/home/deck') and pv.resolve()==pv,'仅支持 SteamOS 的 deck 用户')
        require(os.access(pv/'current/pengvin',os.X_OK),'先通过官方启动器安装 PV 和所需组件')
        require((home/'.config/PengVIn/config.toml').is_file(),'需要官方配置')
        for name in ('PV-Native.log','PV-R13.log'):
            p=home/'pv_logs'/name
            if p.exists():fcntl.flock(os.open(p,os.O_RDONLY|os.O_NOFOLLOW),fcntl.LOCK_EX|fcntl.LOCK_NB)
        for f in P('/proc').glob('[0-9]*/comm'):
            try:active=f.stat().st_uid==os.getuid() and f.read_text().strip()=='pengvin'
            except OSError:continue
            require(not active,'请先退出 PV 与官方启动器')
        print('新增文件',apply(plan(args.bundle)))
    except (ValueError,OSError) as e:sys.exit(str(e))
