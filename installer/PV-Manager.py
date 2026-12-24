#!/usr/bin/python3 -IB
"""SteamOS desktop manager for the official PengVIn CPU priority directory."""
import collections, errno, time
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
OLD_DESKTOP = """[Desktop Entry]
Type=Application
Name=PV CPU 优先级映射
Comment=管理 SteamOS 只读系统上的 PengVIn 官方助手目录
Exec=/usr/bin/python3 -IB /home/deck/.local/share/PV-Map/manager.py --menu
Icon=preferences-system-performance
Categories=System;Settings;
Terminal=false
"""
DESKTOP = OLD_DESKTOP.replace("PV CPU 优先级映射","PV Manager · 系统与组件").replace("管理 SteamOS 只读系统上的 PengVIn 官方助手目录","容器依赖、CPU 映射与诊断")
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

LAST=P('/run/pv-steamos-map.last-error')

def service_log():
    parts=[]
    for cmd in (['/usr/bin/systemctl','show',NAME,'-p','Result,ExecMainCode,ExecMainStatus,ActiveState'],
                ['/usr/bin/journalctl','--no-pager','-u',NAME,'-n','35','-o','short-iso-precise']):
        try:
            proc=sp.run(cmd,capture_output=True,text=True,errors='replace',timeout=5)
            parts.append((proc.stdout+proc.stderr)[-9000:])
        except (OSError,sp.SubprocessError) as e:
            parts.append(str(e))
    return '\n'.join(parts)

def start_map():
    LAST.unlink(missing_ok=True)
    try:
        ctl('start',NAME)
    except (OSError,sp.SubprocessError) as e:
        print('映射启动失败，回滚前的服务记录（可能含前次启动）',file=sys.stderr)
        print(service_log(),file=sys.stderr)
        print('本次服务错误',read(LAST) or str(e),file=sys.stderr,flush=True)
        raise

def run(*args, check=True):
    if args[0] in ('/usr/bin/mount','/usr/bin/umount'):
        result=sp.run(args,timeout=12,capture_output=True,text=True,errors='replace')
        if check and result.returncode:
            raise ValueError(' '.join(map(str,args))+' 退出码 '+str(result.returncode)+' '+result.stderr.strip())
        return result.returncode==0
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

def subvolume_state(path):
    # Each Btrfs subvolume has its own st_dev. Never infer a nested
    # subvolume's state from an unrelated root or parent filesystem.
    dev=path.stat().st_dev
    for root in (path,*path.parents):
        info=root.stat()
        if info.st_dev!=dev:break
        if info.st_ino!=256:continue
        try:
            result=sp.run(['/usr/bin/btrfs','property','get','-t','s',str(root),'ro'],
                          capture_output=True,text=True,errors='replace',timeout=2)
        except (OSError,sp.TimeoutExpired) as e:
            return None,str(e)
        value=result.stdout.strip()
        if result.returncode==0 and value in ('ro=true','ro=false'):
            return value=='ro=true',f'Btrfs {root} {value}'
        return None,'Btrfs '+(result.stderr.strip() or value)[:180]
    return None,'未定位到同一文件系统的 Btrfs 子卷根'

def readonly_reason(path):
    if os.statvfs(path).f_flag & os.ST_RDONLY:
        return '挂载标志 ST_RDONLY'
    ro,detail=subvolume_state(path)
    if ro is True:return detail
    # With no mount-level read-only flag, require positive evidence.
    # Never create a named probe or interpret access denials as EROFS.
    try:
        fd=os.open(path,os.O_TMPFILE|os.O_EXCL|os.O_WRONLY|os.O_CLOEXEC,0o600)
    except OSError as e:
        if e.errno==errno.EROFS:return detail+'，匿名文件检查返回 EROFS'
        raise ValueError(f'{path} 只读状态未确认，停止映射。{detail}，匿名文件检查 {e}') from e
    os.close(fd)
    raise ValueError(f'{path} 允许创建匿名文件，未覆盖。{detail}。请先在官方 PV 中尝试 Turn on。')

def up():
    validate_data()
    secure(LOCAL)
    if present(STAMP):
        owned()
        return
    kind=plan(LOCAL,TARGET,mounts())
    parent=LOCAL if kind=='overlay' else TARGET
    if parent==TARGET:secure(TARGET)
    reason=readonly_reason(parent)
    print(f'只读确认 {parent} {reason}，准备 {kind}',flush=True)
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
        current=mounts()
        require(TARGET in current,'绑定后未找到目标挂载')
        flags=current[TARGET][2]
        require({'rw','nosuid','nodev'}<=flags and 'noexec' not in flags,'挂载选项不符 '+str(sorted(flags)))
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
            '发现旧版独立服务。先运行 本工具的 --remove-legacy，不要同时启用两套服务')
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
        start_map()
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
    idle()
    if action=='remove-legacy':return remove_legacy()
    inspect_files()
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
    current=H/'.local/share/PengVIn/current'
    build=current.resolve().name if current.is_dir() else '未找到'
    key,signal=evidence()
    rows=['PV 当前构建  '+build,'上次原生运行  '+key+'  CPU priority  '+signal,'目录映射  '+mapping,'开机启用  '+('是' if present(WANTS/NAME) else '否'),
          '官方套接字  '+('已监听' if active(SOCKET) else '未监听'),
          '本机 PV 助手  '+version(H/'.local/share/PengVIn/current'/HELPER),
          '映射内助手  '+version(TARGET/HELPER),
          '内核调度  '+(read(scx/'state') or '未知')+'  '+(read(scx/'root/ops') or ''),
          '旧独立服务  '+('存在' if legacy() else '未发现')]
    return '\n'.join(rows)

def desktop(remove=False):
    for p in (APP,MENU):
        require(p.resolve()==p and not p.is_symlink(),'桌面入口路径异常')
        if present(p):
            secure(p,1000,True)
            require((p==APP and p.read_bytes().startswith(b'#!/usr/bin/python3 -IB\n"""SteamOS desktop manager for the official PengVIn')) or
                    (p==MENU and p.read_text() in (OLD_DESKTOP,DESKTOP)),'同名文件不属于本工具')
    if remove:
        MENU.unlink(missing_ok=True)
        APP.unlink(missing_ok=True)
        try:APP.parent.rmdir()
        except OSError:pass
        return
    for p,b in ((APP,P(__file__).read_bytes()),(MENU,DESKTOP.encode())):
        p.parent.mkdir(parents=True,exist_ok=True)
        put(p,b,0o700 if p==APP else 0o644)

def report(msg, failure=False):
    folder=H/'pv_logs'
    folder.mkdir(mode=0o700,exist_ok=True)
    secure(folder,1000)
    require(folder.stat().st_dev==H.stat().st_dev,'日志必须存放在本地')
    body=(time.strftime('%F %T %z')+'\n'+msg+'\n').encode()
    if failure:put(folder/'PV-Map-Failure.log',body,0o600)
    put(folder/'PV-Manager.log',body,0o600)


BOX="pengvin-steamos"
LOG=H/"pv_logs"
PACKAGES=r"""
set -eu
[[ ${CONTAINER_ID:-} == pengvin-steamos && -f /etc/arch-release && ( -f /run/.containerenv || -f /.dockerenv ) && $EUID != 0 ]] || { echo '容器身份或发行版不符'; exit 2; }
cd "$HOME"
needs=()
check_dep() { command -v "$1" >/dev/null || needs+=("$2"); }
inspect() {
  needs=()
  check_dep curl curl
  check_dep tar tar
  check_dep g++ gcc
  check_dep glslangValidator glslang
  check_dep cmake cmake
  check_dep ninja ninja
  check_dep make make
  check_dep patch patch
  check_dep unzip unzip
  command -v 7zz >/dev/null || command -v 7za >/dev/null || check_dep 7z 7zip
  test -f /usr/include/vulkan/vulkan.h || needs+=(vulkan-headers)
  test -e /usr/lib/libvulkan.so || needs+=(vulkan-icd-loader)
  if ! command -v python3 >/dev/null; then needs+=(python python-numpy)
  elif ! python3 -B -c 'import numpy' 2>/dev/null; then needs+=(python-numpy); fi
}
inspect
if ((${#needs[@]})); then
  echo "Arch 容器缺项 ${needs[*]}"
  [[ $1 == apply ]] || exit 3
  # Never run pacman on the SteamOS host. No partial sync or unattended upgrade.
  if ! sudo /usr/bin/pacman -S --needed "${needs[@]}"; then
    echo '单包安装未完成。可能是容器软件源索引过期。'
    read -r -p '仅在 pengvin-steamos 容器内同步并完整升级 Arch 软件包后安装缺项？输入 YES 继续，其他输入跳过 ' answer
    [[ $answer == YES ]] || exit 4
    sudo /usr/bin/pacman -Syu --needed "${needs[@]}"
  fi
  inspect
  ((${#needs[@]}==0)) || { echo "仍缺少 ${needs[*]}，检查当前 Python 环境"; exit 5; }
fi
python3 -B -c 'import sys,numpy;print("容器 Python",sys.executable,"NumPy",numpy.__version__)'
rustc --version || { echo '容器 Rust 工具链不可用，检查 rustup 默认工具链'; exit 6; }
"""
def tail(p):
    try:
        if not p.is_file() or p.is_symlink() or not p.resolve().is_relative_to(H):return ''
        with p.open('rb') as f:
            f.seek(max(0,p.stat().st_size-4*1024*1024))
            return f.read().decode(errors='replace')
    except OSError:return ''
def evidence():
    launch=tail(LOG/'PV-Native.log')
    hits=re.findall(r'(?m)^run (\d{8}-\d{6}-\d+), log ',launch)
    if not hits:return '无原生运行编号','未知'
    key=hits[-1]
    name=H/'.local/state/PengVIn/runs'/(key+'.log')
    report=tail(name)
    lines=[l for l in report.splitlines() if 'CPU priority:' in l]
    if not lines:lines=[l for l in launch.rsplit('run '+key,1)[-1].splitlines() if 'CPU priority:' in l]
    if not lines:return key,'未见 CPU priority 记录'
    status=lines[-1].split('CPU priority:',1)[1].strip()
    return key,'on' if re.match(r'on\b',status) else status[:160]

def deps(check):
    require(shutil.which('distrobox'),'宿主机未找到 distrobox')
    lst=sp.check_output(['distrobox','list','--no-color'],text=True,timeout=30)
    require(any(len(row.split('|'))>=2 and row.split('|')[1].strip()==BOX for row in lst.splitlines()),'没有找到 pengvin-steamos 容器')
    # Leave stdin attached so pacman can request confirmation.
    cmd=['distrobox','enter','-n',BOX,'--','/usr/bin/bash','-c',PACKAGES,'pv-check','check' if check else 'apply']
    rc=sp.run(cmd,cwd=H).returncode
    require(rc==0,'容器依赖检查未通过，代码 '+str(rc)+'。请查看上面的提示。')

LEGACY=P("/var/lib/pv-steamos-priority")
LEGACY_HASHES={'pv-steamos-priority.socket': 'f9ec7f62ffb3a15187f3b4c1ad6f4f0a3698675c26804cfd219e9e63b3a3fdb9', 'pv-steamos-priority.service': '13803134d65d2893b28b8b9e2ba400fc0c64b5dbba6d816438dde31f1d2ce58d'}

def legacy():
    return present(LEGACY) or any(present(ETC/u) for u in LEGACY_HASHES)

def remove_legacy():
    if not legacy():return
    secure(LEGACY)
    binary=LEGACY/HELPER
    checksum=LEGACY/'sha256'
    require(set(LEGACY.iterdir())=={binary,checksum},'旧服务目录内容不符，未移除')
    for p in (binary,checksum):secure(p,file=True)
    require(hashlib.sha256(binary.read_bytes()).hexdigest()==read(checksum),'旧助手哈希不匹配')
    for u,digest in LEGACY_HASHES.items():
        secure(ETC/u,file=True)
        require(hashlib.sha256((ETC/u).read_bytes()).hexdigest()==digest,'旧服务配置有改动，未移除')
        link=WANTS/u
        if present(link):require(link.is_symlink() and link.resolve()==ETC/u,'旧启动链接不符')
    ctl('stop',*LEGACY_HASHES)
    ctl('disable','pv-steamos-priority.socket')
    for u in LEGACY_HASHES:(ETC/u).unlink()
    binary.unlink()
    checksum.unlink()
    LEGACY.rmdir()
    ctl('daemon-reload')

def diagnostics():
    lines=[status()]
    for proc in P('/proc').glob('[0-9]*/comm'):
        try:
            if proc.stat().st_uid!=1000 or read(proc)!='pengvin':continue
            counts=collections.Counter()
            for t in (proc.parent/'task').glob('[0-9]*/stat'):
                fields=read(t).rsplit(')',1)[-1].split()
                if len(fields)>38:counts[(fields[16],fields[38])]+=1
            lines.append('PV '+proc.parent.name+' 线程 (nice, policy) '+str(dict(counts)))
        except OSError:continue
    return '\n'.join(lines)

def authorize(action):
    cmd=['/usr/bin/pkexec','/usr/bin/python3','-IB',str(P(__file__).resolve()),'--internal',action]
    result=sp.run(cmd,text=True,capture_output=True)
    if result.returncode:
        error=result.stderr.strip()[-15000:] or '已取消管理员授权'
        if action=='enable' and result.returncode not in (126,127):
            report(error,failure=True)
            raise ValueError('映射启用失败。详情见 ~/pv_logs/PV-Map-Failure.log\n'+error[-600:])
        raise ValueError(error[-1200:])

def change(action):
    if action=='status':return status()
    if action=='export':return diagnostics()+'\n'+service_log()+'\n已导出到 ~/pv_logs/PV-Manager.log'
    if action=='watch':
        samples=[]
        for _ in range(120):
            msg=time.strftime('%F %T')+'\n'+diagnostics()
            print(msg,flush=True)
            samples.append(msg)
            report('\n\n'.join(samples))
            time.sleep(5)
        return '\n\n'.join(samples)
    if action=='check':
        deps(True)
        return '容器依赖检查通过。\n'+status()
    if action in ('fix','deps'):
        idle()
        if action=='fix':
            require(not legacy(),'请先选「移除旧独立服务」，再执行一键修复')
        deps(False)
        if action=='deps':return '依赖已核验，请从官方 PV 重试图形组件。'
        print('容器依赖已通过，正在检查映射。',flush=True)
    if action in ('fix','enable'):
        desktop()
        if active(NAME):
            owned()
            if read(ENGINE)!=read(P(__file__)):
                require(action=='fix','管理器版本已变化，请用一键修复更新映射服务')
                authorize('disable')
        authorize('enable')
        msg='映射已启用。重开官方 PV，用 Turn on 开启 CPU priority。'
    elif action=='remove':
        require(not legacy(),'请先单独移除旧独立服务')
        if present(ROOT) or present(ETC/NAME):authorize('remove')
        desktop(True)
        return '管理器和映射已移除，保留容器依赖及诊断日志。'
    elif action=='remove-legacy':
        if legacy():authorize(action)
        msg='旧独立服务已清理。'
    elif action=='disable':
        authorize(action)
        msg='映射已禁用，保留官方安装数据。'
    else:raise ValueError('未知操作')
    return msg+'\n\n'+status()

OPTIONS={'status':'查看当前状态','fix':'一键安装及修复（容器依赖和开机映射）',
         'check':'检查图形组件依赖','deps':'仅修复容器依赖','enable':'启用映射并开机挂载',
         'disable':'禁用映射并保留数据','export':'导出诊断日志','watch':'连续监测 10 分钟',
         'remove-legacy':'移除旧独立服务','remove':'卸载管理器与映射'}
ERRORS=(OSError,ValueError,sp.SubprocessError)

def menu():
    k=['/usr/bin/kdialog','--title','PV Manager']
    while True:
        choices=[v for key,label in OPTIONS.items() if key!='remove-legacy' or legacy() for v in (key,label)]
        ui=sp.run(k+['--menu',status()+'\n\n日常 CPU 开关请使用 PV 官方按钮。',*choices],
                  text=True,stdout=sp.PIPE)
        action=ui.stdout.strip()
        if ui.returncode or action not in OPTIONS:return
        if action.startswith('remove') and sp.run(k+['--yesno','确认'+OPTIONS[action]+'？']).returncode:continue
        try:
            if action in ('fix','deps','check','watch'):
                # Keep interactive pacman prompts in a real terminal, including from a menu launch.
                sp.run(['/usr/bin/konsole','--separate','-e','/usr/bin/python3','-IB',str(APP),'--terminal','--'+action])
                continue
            msg=change(action)
            report(msg)
            sp.run(k+['--msgbox',msg.splitlines()[-1] if action=='export' else msg])
            if action=='remove':return
        except ERRORS as e:
            sp.run(k+['--error',str(e)])
            report(str(e))

def main():
    parser=argparse.ArgumentParser(description='PV Manager · SteamOS 桌面工具')
    group=parser.add_mutually_exclusive_group()
    for flag,label in {**OPTIONS,'menu':'打开图形菜单'}.items():
        group.add_argument('--'+flag,action='store_const',const=flag,dest='action',help=label)
    group.add_argument('--internal',choices=['enable','disable','remove','remove-legacy','up','down'],help=argparse.SUPPRESS)
    parser.add_argument('--terminal',action='store_true',help=argparse.SUPPRESS)
    args=parser.parse_args()
    require(re.search(r'(?m)^ID=["\x27]?steamos["\x27]?$',read(P('/etc/os-release'))) and
            pwd.getpwuid(1000).pw_name=='deck' and not present(P('/run/.containerenv')) and not present(P('/.dockerenv')),
            '仅限 SteamOS 宿主机 deck 用户')
    if args.internal:
        try:return manage(args.internal)
        except ERRORS as e:
            if args.internal=='up' and os.geteuid()==0 and P(__file__)==ENGINE:
                try:put(LAST,str(e).encode(),0o600)
                except OSError:pass
            raise
    require(os.getuid()==os.geteuid()==1000 and P.home()==H,'用 deck 账号运行，不要给整份脚本加 sudo')
    if not args.action or args.action=='menu':
        require(P('/usr/bin/kdialog').exists(),'需要 KDE kdialog，或用 --fix 等命令行选项')
        desktop()
        return menu()
    try:
        msg=change(args.action)
        if args.action!='watch':print(msg)
        report(msg)
        print('操作完成。')
    except ERRORS as e:
        print('操作失败，命令已结束。',e,file=sys.stderr,flush=True)
        report(str(e))
        sys.exit(1)
    finally:
        if args.terminal and sys.stdin.isatty():
            try:input('按 Enter 返回管理器，无需重启。')
            except EOFError:pass

if __name__=='__main__':
    try:main()
    except ERRORS as e:sys.exit(str(e))
