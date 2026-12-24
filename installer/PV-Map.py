#!/usr/bin/python3 -IB
"""SteamOS desktop manager for the official PengVIn CPU priority directory."""
import argparse, fcntl, hashlib, os, pwd, re, shutil, stat, subprocess as sp, sys, tempfile
from pathlib import Path as P

H = P('/home/deck')
ROOT = P('/opt/pv-steamos-map')
DATA = ROOT/'libexec'
ENGINE = ROOT/'manager.py'
LOCAL = P('/usr/local')
TARGET = LOCAL/'libexec'
HELPER = 'pengvin-priority'
RUN = P('/run/pv-steamos-map')
STUB = RUN/'stub'
STAMP = RUN/'mounts'
ETC = P('/etc/systemd/system')
NAME = 'pv-steamos-map.service'
SOCKET = 'pengvin-priority@1000.socket'
SERVICE = 'pengvin-priority@1000.service'
WANTS = ETC/'sockets.target.wants'
APP = H/'.local/share/PV-Map/manager.py'
MENU = H/'.local/share/applications/pv-steamos-map.desktop'
DESKTOP = """[Desktop Entry]
Type=Application
Name=PV CPU 优先级映射
Comment=管理 SteamOS 只读系统上的 PengVIn 官方助手目录
Exec=/usr/bin/python3 -IB /home/deck/.local/share/PV-Map/manager.py --menu
Icon=preferences-system-performance
Categories=System;Settings;
Terminal=false
"""
UNIT = """[Unit]
Description=Prepare the PengVIn helper directory on SteamOS
DefaultDependencies=no
RequiresMountsFor=/opt/pv-steamos-map
After=local-fs.target
Before=sockets.target shutdown.target
Conflicts=shutdown.target

[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=/usr/bin/python3 -IB /opt/pv-steamos-map/manager.py --internal up
ExecStop=/usr/bin/python3 -IB /opt/pv-steamos-map/manager.py --internal down
TimeoutStartSec=15s
TimeoutStopSec=15s

[Install]
WantedBy=sockets.target
"""
GUARD = """# PV-Map
[Unit]
After=pv-steamos-map.service
ConditionPathIsMountPoint=/usr/local/libexec
ConditionFileIsExecutable=/usr/local/libexec/pengvin-priority
"""
CONFIG = {ETC/NAME:UNIT, **{ETC/(u+'.d')/'75-pv-map.conf':GUARD for u in (SOCKET,SERVICE)}}

def require(ok, why):
    if not ok:
        raise ValueError(why)

def present(p):
    return os.path.lexists(p)

def secure(p, uid=0, file=False):
    s = p.lstat()
    valid = stat.S_ISREG(s.st_mode) and s.st_nlink == 1 if file else stat.S_ISDIR(s.st_mode)
    require(valid and p.resolve()==p and s.st_uid==uid and not s.st_mode & 0o022, '路径或权限异常 '+str(p))

def put(p, data, mode=0o644):
    with tempfile.NamedTemporaryFile(dir=p.parent, delete=False) as f:
        name=P(f.name)
        try:
            f.write(data)
            f.flush()
            os.fchmod(f.fileno(),mode)
            os.fsync(f.fileno())
            os.replace(name,p)
        finally:
            name.unlink(missing_ok=True)

def run(*args, check=True):
    return sp.run(args,check=check,timeout=35).returncode==0

def ctl(*args,check=True):
    return run('/usr/bin/systemctl',*args,check=check)

def active(unit):
    return ctl('is-active','--quiet',unit,check=False)

def mounts():
    result={}
    for row in P('/proc/self/mountinfo').read_text().splitlines():
        a=row.split()
        p=P(a[4])
        if p==LOCAL or LOCAL in p.parents:
            require(p not in result,'存在叠加挂载，保留现场')
            result[p]=(a[0],a[a.index('-')+2],set(a[5].split(',')))
    return result

def plan(local,target,existing):
    require(not existing,'/usr/local 内有其他挂载，未遮挡')
    require(local.is_dir() and local.resolve()==local,'/usr/local 不是独立实体目录')
    if not present(target):
        return 'overlay'
    require(target.is_dir() and target.resolve()==target and not any(target.iterdir()),
            '系统已有 libexec 内容或链接，未覆盖')
    return 'bind'

def validate_data():
    secure(ROOT)
    secure(DATA)
    require({p.name for p in DATA.iterdir()} <= {HELPER,HELPER+'.new'},'映射目录包含未知文件')
    for p in DATA.iterdir():
        secure(p,file=True)
    flags=os.statvfs(DATA).f_flag
    require(not flags & (os.ST_RDONLY|os.ST_NOEXEC),'/opt 数据目录只读或不允许执行')

def identity():
    m=mounts()
    require(set(m) in ({TARGET},{LOCAL,TARGET}) and TARGET.samefile(DATA),'挂载来源不符')
    if LOCAL in m:
        require(m[LOCAL][1]=='pv-steamos-map' and 'ro' in m[LOCAL][2],'上层来源不符')
    return ' '.join(m[p][0] for p in sorted(m))

def owned():
    secure(STAMP,file=True)
    require(identity()==STAMP.read_text(),'挂载编号已变更，未卸载')

def up():
    validate_data()
    secure(LOCAL)
    if present(STAMP):
        owned()
        return
    require(os.statvfs(LOCAL).f_flag & os.ST_RDONLY,'当前 /usr/local 可写，请核对系统原生支持')
    kind=plan(LOCAL,TARGET,mounts())
    for p in (RUN,STUB,STUB/'libexec'):
        p.mkdir(exist_ok=True,mode=0o755)
        secure(p)
    require(set(STUB.iterdir())=={STUB/'libexec'} and not any((STUB/'libexec').iterdir()),'占位目录异常')
    done=[]
    try:
        if kind=='overlay':
            opts='ro,nosuid,nodev,lowerdir='+str(STUB)+':'+str(LOCAL)
            run('/usr/bin/mount','-t','overlay','-o',opts,'pv-steamos-map',LOCAL)
            done.append(LOCAL)
        require(TARGET.is_dir() and not any(TARGET.iterdir()),'目标目录不可用')
        run('/usr/bin/mount','--bind',DATA,TARGET)
        done.append(TARGET)
        run('/usr/bin/mount','-o','remount,bind,rw,nosuid,nodev',TARGET)
        flags=mounts()[TARGET][2]
        require({'rw','nosuid','nodev'}<=flags and 'noexec' not in flags,'挂载选项不符')
        put(STAMP,identity().encode())
    except BaseException:
        for path in reversed(done):
            run('/usr/bin/umount',path)
        raise

def down():
    if not present(STAMP):
        require(not mounts(),'存在未登记挂载，未卸载')
        return
    owned()
    layer=LOCAL in mounts()
    run('/usr/bin/umount',TARGET)
    if layer:
        try:
            run('/usr/bin/umount',LOCAL)
        except BaseException:
            run('/usr/bin/mount','--bind',DATA,TARGET)
            run('/usr/bin/mount','-o','remount,bind,rw,nosuid,nodev',TARGET)
            put(STAMP,identity().encode())
            raise
    STAMP.unlink()

def idle():
    for f in P('/proc').glob('[0-9]*/comm'):
        try:
            name=f.read_text().strip()
        except OSError:
            continue
        require(name not in ('pengvin','pengvin-gui','pengvin-priority'),'请退出游戏和官方启动器，等待助手结束')
    require(not active(SERVICE),'官方助手仍在运行，请退出游戏后重试')

def inspect_files():
    for p in (P('/opt'),ETC,WANTS):
        secure(p)
    for p,content in CONFIG.items():
        if present(p.parent):
            secure(p.parent)
        if present(p):
            secure(p,file=True)
            require(p.read_text()==content,'同名配置有修改，保留 '+str(p))
    if present(ROOT):
        validate_data()
        require(set(ROOT.iterdir())=={ENGINE,DATA,ROOT/'owner'},'管理目录内容异常')
        for p in (ENGINE,ROOT/'owner'):
            secure(p,file=True)
        require((ROOT/'owner').read_text()=='PV-Map 1\n'+hashlib.sha256(ENGINE.read_bytes()).hexdigest(),'管理工具校验失败')
    else:
        require(not any(present(p) for p in CONFIG),'发现残留配置，请核对')
    link=WANTS/NAME
    if present(link):
        require(link.is_symlink() and link.resolve()==ETC/NAME,'启动链接异常')

def remove_files():
    for p in CONFIG:
        p.unlink(missing_ok=True)
        if p.parent!=ETC:
            try:p.parent.rmdir()
            except OSError:pass
    if present(ROOT):
        for p in (DATA/HELPER,DATA/(HELPER+'.new'),ENGINE,ROOT/'owner'):
            p.unlink(missing_ok=True)
        DATA.rmdir()
        ROOT.rmdir()
    ctl('daemon-reload')

def enable():
    require(not present(P('/var/lib/pv-steamos-priority')) and not present(ETC/'pv-steamos-priority.socket'),
            '发现旧版独立服务。先运行 PV-Repair.py --remove，不要同时启用两套服务')
    require(P('/opt').is_mount() or any(r.split()[4]=='/opt' for r in P('/proc/self/mountinfo').read_text().splitlines()),
            '/opt 未单独挂载，未确认持久化')
    if active(NAME):
        owned()
        require(ENGINE.read_bytes()==P(__file__).read_bytes(),'工具版本变化，请先禁用再启用映射')
        ctl('enable',NAME)
        return
    plan(LOCAL,TARGET,mounts())
    require(not active(SOCKET),'官方套接字仍在运行，请先核对状态')
    new=not ROOT.exists()
    previous={p:p.read_bytes() if present(p) else None for p in [ENGINE,ROOT/'owner',*CONFIG]}
    was_enabled=present(WANTS/NAME)
    content=P(__file__).read_bytes()
    try:
        ROOT.mkdir(exist_ok=True,mode=0o755)
        DATA.mkdir(exist_ok=True,mode=0o755)
        validate_data()
        put(ENGINE,content)
        put(ROOT/'owner',('PV-Map 1\n'+hashlib.sha256(content).hexdigest()).encode())
        for p,body in CONFIG.items():
            p.parent.mkdir(exist_ok=True,mode=0o755)
            put(p,body.encode())
        ctl('daemon-reload')
        ctl('start',NAME)
        owned()
        ctl('enable',NAME)
        if present(WANTS/SOCKET) and (DATA/HELPER).is_file():
            ctl('start',SOCKET)
    except BaseException:
        if active(NAME):
            ctl('stop',NAME)
        require(not mounts(),'挂载未释放，保留配置以便检查')
        if not was_enabled:ctl('disable',NAME,check=False)
        if new:remove_files()
        else:
            for p,b in previous.items():
                if b is None:p.unlink(missing_ok=True)
                else:put(p,b)
            ctl('daemon-reload')
        raise

def manage(action):
    require(os.geteuid()==0,'需要管理员授权')
    os.environ.clear()
    os.environ.update(PATH='/usr/bin:/bin',LANG='C.UTF-8')
    os.chdir('/')
    os.umask(0o022)
    require(P("/proc/self/ns/mnt").samefile("/proc/1/ns/mnt"),"不在宿主挂载命名空间，停止操作")
    if action in ('up','down'):
        require(P(__file__)==ENGINE,'仅由系统服务调用')
        return up() if action=='up' else down()
    lock=os.open('/run/pv-steamos-map.lock',os.O_RDWR|os.O_CREAT|os.O_NOFOLLOW,0o600)
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    inspect_files()
    idle()
    if action=='enable':return enable()
    if not present(ROOT):return
    if action=='remove':
        require(not any(present(ETC/('pengvin-priority@.'+s)) for s in ('socket','service')) and not present(WANTS/SOCKET),
                '请先启用映射，再从 PV 官方 Turn off 卸载官方助手，退出启动器后重试')
    if present(STAMP):
        owned()
        if active(SOCKET):ctl('stop',SOCKET)
        if active(NAME):ctl('stop',NAME)
        else:down()
    require(not mounts(),'仍有挂载，未删除文件')
    ctl('disable',NAME)
    if action=='remove':
        remove_files()
        for p in (STUB/'libexec',STUB,RUN):
            try:p.rmdir()
            except OSError:pass

def read(p):
    try:return p.read_text(errors='replace').strip()
    except OSError:return ''

def version(p):
    try:
        if not p.is_file():return '未安装'
        value=sp.check_output([p,'version'],text=True,timeout=4,stderr=sp.DEVNULL)
        return value.strip()[:48]
    except (OSError,sp.SubprocessError):return '无法读取'

def status():
    try:
        owned()
        mapping='已挂载且来源一致'
    except (ValueError,OSError):
        mapping='挂载异常或外部挂载' if mounts() else '未挂载'
    scx=P('/sys/kernel/sched_ext')
    rows=['目录映射  '+mapping,'开机启用  '+('是' if present(WANTS/NAME) else '否'),
          '官方套接字  '+('已监听' if active(SOCKET) else '未监听'),
          '本机 PV 助手  '+version(H/'.local/share/PengVIn/current'/HELPER),
          '映射内助手  '+version(TARGET/HELPER),
          '内核调度  '+(read(scx/'state') or '未知')+'  '+(read(scx/'root/ops') or ''),
          '旧独立服务  '+('存在' if present(ETC/'pv-steamos-priority.socket') else '未发现')]
    return '\n'.join(rows)

def desktop(remove=False):
    for p in (APP,MENU):
        require(p.resolve()==p and not p.is_symlink(),'桌面入口路径异常')
        if present(p):
            secure(p,1000,True)
            require((p==APP and p.read_bytes().startswith(b'#!/usr/bin/python3 -IB\n"""SteamOS desktop manager for the official PengVIn')) or
                    (p==MENU and p.read_text()==DESKTOP),'同名文件不属于本工具')
    if remove:
        MENU.unlink(missing_ok=True)
        APP.unlink(missing_ok=True)
        try:APP.parent.rmdir()
        except OSError:pass
        return
    for p,b in ((APP,P(__file__).read_bytes()),(MENU,DESKTOP.encode())):
        p.parent.mkdir(parents=True,exist_ok=True)
        put(p,b,0o700 if p==APP else 0o644)

def report(msg):
    folder=H/'pv_logs'
    folder.mkdir(mode=0o700,exist_ok=True)
    secure(folder,1000)
    require(folder.stat().st_dev==H.stat().st_dev,'日志必须存放在本地')
    put(folder/'PV-Map.log',(msg+'\n').encode(),0o600)

def change(action):
    if action=='status':return status()
    if action=='enable':desktop()
    cmd=['/usr/bin/pkexec','/usr/bin/python3','-IB',str(P(__file__).resolve()),'--internal',action]
    result=sp.run(cmd,text=True,capture_output=True)
    require(result.returncode==0,result.stderr.strip()[-1600:] or '已取消管理员授权')
    if action=='remove':desktop(True)
    return {'enable':'已启用映射。重开官方启动器，用 Turn on 开启 CPU priority。',
            'disable':'已禁用映射，保留官方安装数据。',
            'remove':'已移除本工具。'}[action]+'\n\n'+status()

def menu():
    k=['/usr/bin/kdialog','--title','PV CPU 优先级映射']
    while True:
        ui=sp.run(k+['--menu',status()+'\n\n日常开关请使用 PV 官方按钮。','status','刷新状态',
            'enable','启用映射并开机自动挂载','disable','禁用映射并保留数据','remove','彻底卸载映射工具'],text=True,stdout=sp.PIPE)
        if ui.returncode:return
        action=ui.stdout.strip()
        if action not in ('status','enable','disable','remove'):return
        if action=='remove' and sp.run(k+['--yesno','确认移除本工具的配置、专用目录和桌面入口？']).returncode:continue
        try:
            msg=change(action)
            report(msg)
        except (ValueError,OSError,sp.SubprocessError) as e:
            report(str(e))
            sp.run(k+['--error',str(e)])
            continue
        sp.run(k+['--msgbox',msg])
        if action=='remove':return

def main():
    parser=argparse.ArgumentParser()
    group=parser.add_mutually_exclusive_group()
    for flag in ('menu','enable','disable','remove','status'):
        group.add_argument('--'+flag,action='store_const',const=flag,dest='action')
    group.add_argument('--internal',choices=['enable','disable','remove','up','down'],help=argparse.SUPPRESS)
    args=parser.parse_args()
    require(re.search(r'(?m)^ID=["\x27]?steamos["\x27]?$',read(P('/etc/os-release'))) and
            pwd.getpwuid(1000).pw_name=='deck' and not present(P('/run/.containerenv')) and not present(P('/.dockerenv')),
            '仅限 SteamOS 宿主机 deck 用户')
    if args.internal:return manage(args.internal)
    require(os.getuid()==os.geteuid()==1000 and P.home()==H,'用 deck 账号运行，不要给整个工具加 sudo')
    if not args.action or args.action=='menu':
        require(P('/usr/bin/kdialog').exists(),'需要 KDE kdialog，或用 --enable 等命令行选项')
        if not args.action:desktop()
        return menu()
    try:msg=change(args.action)
    except (ValueError,OSError,sp.SubprocessError) as e:
        report(str(e))
        raise
    print(msg)
    report(msg)

if __name__=='__main__':
    try:main()
    except (ValueError,OSError,sp.SubprocessError,KeyError) as e:sys.exit(str(e))
