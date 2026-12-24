#!/usr/bin/python3 -IB
"""PengVIn SteamOS. Run as deck in Konsole. Only the host service step uses sudo."""
import argparse, collections, fcntl, hashlib, os, pwd, re, shutil, stat
import subprocess as sp
import sys, tempfile, time
from pathlib import Path as P

BASE=P('/var/lib/pv-steamos-priority')
UNITS=P('/etc/systemd/system')
HOME=P('/home/deck')
PV=HOME/'.local/share/PengVIn'
LOG=HOME/'pv_logs'
SOCK=P('/run/pengvin-priority/1000.sock')
OFFICIAL=P('/usr/local/libexec/pengvin-priority')
SCX=P('/sys/kernel/sched_ext')
NAME='pv-steamos-priority'
UNIT=NAME+'.socket'
SERVICE=NAME+'.service'
VERSION='a8c5a31389ff35ca'
LIMIT=32*1024*1024
EXE=BASE/'pengvin-priority'
BOX='pengvin-steamos'
MARK='# PengVIn-SteamOS managed v1\n'
SOCKET=MARK+"""[Unit]
Description=PengVIn CPU priority (deck)
ConditionPathExists=/sys/kernel/sched_ext
ConditionPathExists=/sys/kernel/btf/vmlinux

[Socket]
ListenSequentialPacket=/run/pengvin-priority/1000.sock
SocketUser=1000
SocketMode=0600
RemoveOnStop=yes

[Install]
WantedBy=sockets.target
"""
DAEMON=MARK+"""[Unit]
Description=PengVIn CPU priority helper
Requires=pv-steamos-priority.socket

[Service]
ExecStart=/var/lib/pv-steamos-priority/pengvin-priority serve
CapabilityBoundingSet=CAP_BPF CAP_PERFMON CAP_SYS_ADMIN CAP_DAC_OVERRIDE
NoNewPrivileges=yes
OOMScoreAdjust=-900
ProtectSystem=strict
ReadWritePaths=/sys/fs/cgroup
ProtectHome=yes
PrivateTmp=yes
PrivateDevices=yes
PrivateNetwork=yes
RestrictAddressFamilies=AF_UNIX
RestrictNamespaces=yes
LockPersonality=yes
MemoryDenyWriteExecute=yes
MemoryMax=256M
"""
# Same protocol as upstream 46cf46ab. No modification of /usr or the official units.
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
def need(ok,msg):
    if not ok:raise ValueError(msg)
def digest(data):return hashlib.sha256(data).hexdigest()
def read(p):
    try:return p.read_text().strip()
    except OSError:return ''
def ctl(*args,strict=True):
    return sp.run(['/usr/bin/systemctl',*args],check=strict,timeout=45).returncode==0
def socket_ok():
    try:
        s=SOCK.lstat()
        return stat.S_ISSOCK(s.st_mode) and s.st_uid==1000 and stat.S_IMODE(s.st_mode)==0o600
    except OSError:return False
def ready():
    return socket_ok() and ctl('is-active','--quiet',UNIT,strict=False)
def machine():
    need(os.uname().machine=='x86_64' and pwd.getpwuid(1000).pw_name=='deck','仅适用 x86_64 SteamOS deck UID 1000')
    need(re.search(r'(?m)^ID=["\x27]?steamos["\x27]?$',read(P('/etc/os-release'))),'请在 SteamOS 宿主机运行')
    need(not any(p.exists() for p in (P('/run/.containerenv'),P('/.dockerenv'))) and not os.getenv('CONTAINER_ID'),'请退出容器后运行')
    need(P('/run/systemd/system').is_dir(),'需要 systemd')
def idle():
    for p in P('/proc').glob('[0-9]*/comm'):
        try:
            if p.stat().st_uid==1000 and read(p) in ('pengvin','pengvin-gui'):
                raise ValueError('请先退出 PV 游戏和启动器')
        except OSError:pass
def kernel():
    need((SCX/'state').is_file() and P('/sys/kernel/btf/vmlinux').is_file(),'内核缺少 sched_ext 或 BTF')
    need(read(SCX/'state')=='disabled' and not read(SCX/'root/ops'),'已有调度器活动，未抢占，请先核对')
def bundle():
    version=(PV/'current').resolve(strict=True)
    need(version.parent==PV/'versions' and re.fullmatch('[a-f0-9]{12}-[a-f0-9]{8}',version.name),'无法确认官方 current 版本目录')
    tool=version/'pengvin-priority'
    s=tool.lstat()
    need(stat.S_ISREG(s.st_mode) and 0<s.st_size<=LIMIT and s.st_uid==1000 and not s.st_mode&0o6022 and os.access(tool,os.X_OK),'官方助手权限、大小或类型异常')
    data=tool.read_bytes()
    need(data.startswith(b'\x7fELF\x02\x01') and data[18:20]==b'\x3e\x00','需要官方 x86_64 助手')
    result=sp.check_output([tool,'version'],timeout=6,env={'PATH':'/usr/bin:/bin'},text=True).strip()
    need(result==VERSION,'助手版本未核对，停止部署。版本 '+result[:32])
    need(data==tool.read_bytes() and version==(PV/'current').resolve(),'PV 正在更新，请稍后重试')
    print('官方目录',version.name,'助手接口',result,'SHA256',digest(data),flush=True)
    return data
def files():
    return (EXE,BASE/'sha256',UNITS/SERVICE,UNITS/UNIT)
def verify_owner():
    need(not SOCK.parent.is_symlink() and (not SOCK.parent.exists() or SOCK.parent.stat().st_uid==0 and not SOCK.parent.stat().st_mode&0o022),'套接字目录异常')
    for p in (P('/var'),P('/var/lib'),UNITS.parent,UNITS,BASE,*files()):
        need(not p.is_symlink() and p.resolve()==p,'系统路径被重定向 '+str(p))
        if p.exists():
            s=p.stat()
            need(s.st_uid==0 and not s.st_mode&0o022 and (p.is_file() if p in files() else p.is_dir()),'系统路径权限不符 '+str(p))
    if BASE.exists():
        need(set(BASE.iterdir())=={EXE,BASE/'sha256'} and digest(EXE.read_bytes())==read(BASE/'sha256') and
             read(UNITS/SERVICE)==DAEMON.strip() and read(UNITS/UNIT)==SOCKET.strip(),'已有文件和本工具记录不符，未覆盖')
    else:
        need(not any(p.exists() for p in files()),'同名服务已存在')
    link=UNITS/'sockets.target.wants'/UNIT
    if os.path.lexists(link):need(BASE.exists() and link.is_symlink() and link.resolve()==UNITS/UNIT,'同名启动项不属于本工具')
def atomic(p,b,mode):
    with tempfile.NamedTemporaryFile(dir=p.parent,delete=False) as f:
        tmp=P(f.name)
        try:
            f.write(b); f.flush(); os.fchmod(f.fileno(),mode); os.fsync(f.fileno())
            os.replace(tmp,p)
        finally:tmp.unlink(missing_ok=True)
def install(data):
    need(0<len(data)<=LIMIT and data[:4]==b'\x7fELF','助手数据异常')
    need(not any((UNITS/('pengvin-priority@.'+suffix)).exists() for suffix in ('socket','service')) and not os.path.lexists(OFFICIAL),'检测到官方安装，请用官方入口管理')
    need(not os.path.lexists(SOCK) or BASE.exists() and ready(),'存在其他优先级服务')
    if BASE.exists() and EXE.read_bytes()==data and ready() and ctl('is-enabled','--quiet',UNIT,strict=False):
        print('助手与服务已就绪');return
    old={p:p.read_bytes() for p in files() if p.exists()}
    active=ready()
    enabled=ctl('is-enabled','--quiet',UNIT,strict=False) if old else False
    if old:ctl('stop',SERVICE,UNIT)
    else:
        BASE.mkdir(mode=0o755)
        BASE.chmod(0o755)
    try:
        for p,b in zip(files(),(data,(digest(data)+'\n').encode(),DAEMON.encode(),SOCKET.encode())):
            atomic(p,b,0o755 if p==EXE else 0o644)
        ctl('daemon-reload')
        ctl('enable','--now',UNIT)
        need(ready(),'服务未能建立官方套接字')
    except BaseException:
        ctl('disable','--now',UNIT,strict=False)
        for p in files():
            if p in old:atomic(p,old[p],0o755 if p==EXE else 0o644)
            else:p.unlink(missing_ok=True)
        if not old:BASE.rmdir()
        ctl('daemon-reload')
        if enabled:ctl('enable',UNIT)
        if active:ctl('start',UNIT)
        raise
def remove():
    if not BASE.exists():return
    ctl('stop',SERVICE,UNIT)
    ctl('disable',UNIT)
    for p in files():p.unlink()
    BASE.rmdir()
    ctl('daemon-reload')
def admin(action,sha):
    need(os.getuid()==0 and os.getenv('SUDO_UID')=='1000','管理员步骤只接受 deck 的 sudo 授权')
    os.environ.clear();os.environ.update(PATH='/usr/bin:/bin',LANG='C.UTF-8')
    os.chdir('/')
    machine()
    lock=os.open('/run/pv-steamos-priority.lock',os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    idle();verify_owner()
    if action=='remove':remove();return
    kernel()
    data=sys.stdin.buffer.read(LIMIT+1)
    need(sha==digest(data),'传输中的助手内容发生变化')
    install(data)
def log(msg):
    print(msg,flush=True)
    dest=LOG/'PV-Repair.log'
    fd=os.open(dest,os.O_WRONLY|os.O_APPEND|os.O_CREAT|os.O_NOFOLLOW|os.O_NONBLOCK,0o600)
    with os.fdopen(fd,'a',encoding='utf-8') as f:
        s=os.fstat(fd)
        need(stat.S_ISREG(s.st_mode) and s.st_uid==1000 and s.st_nlink==1 and not s.st_mode&0o077,'日志权限异常')
        f.write(time.strftime('%F %T ')+msg+'\n')
def prepare_log():
    LOG.mkdir(mode=0o700,exist_ok=True)
    s=LOG.stat()
    need(LOG.resolve()==LOG and s.st_dev==HOME.stat().st_dev and s.st_uid==1000 and not s.st_mode&0o077,'需要 deck 本地私有 pv_logs 目录')
    dest=LOG/'PV-Repair.log'
    if dest.exists():
        need(dest.is_file() and not dest.is_symlink(),'日志路径异常')
        if dest.stat().st_size>512*1024:dest.unlink()
def tail(p):
    try:
        if not p.is_file() or p.is_symlink() or not p.resolve().is_relative_to(HOME):return ''
        with p.open('rb') as f:
            f.seek(max(0,p.stat().st_size-4*1024*1024))
            return f.read().decode(errors='replace')
    except OSError:return ''
def evidence():
    launch=tail(LOG/'PV-Native.log')
    hits=re.findall(r'(?m)^run (\d{8}-\d{6}-\d+), log ',launch)
    if not hits:return '无原生运行编号','未知'
    key=hits[-1]
    name=HOME/'.local/state/PengVIn/runs'/(key+'.log')
    report=tail(name)
    lines=[l for l in report.splitlines() if 'CPU priority:' in l]
    if not lines:lines=[l for l in launch.rsplit('run '+key,1)[-1].splitlines() if 'CPU priority:' in l]
    if not lines:return key,'未见 CPU priority 记录'
    status=lines[-1].split('CPU priority:',1)[1].strip()
    return key,'on' if re.match(r'on\b',status) else status[:160]
def stats():
    for p in P('/proc').glob('[0-9]*/comm'):
        try:
            if p.stat().st_uid!=1000 or read(p)!='pengvin':continue
            pid=int(p.parent.name)
            counts=collections.Counter()
            for file in (p.parent/'task').glob('[0-9]*/stat'):
                fields=read(file).rsplit(')',1)[-1].split()
                if len(fields)>38:counts[(fields[16],fields[38])]+=1
            if counts:log('进程 %d 的线程分组 (nice,policy) → 数量 %s'%(pid,dict(counts)))
        except OSError:pass
def status():
    key,result=evidence()
    live=read(SCX/'root/ops') or '-'
    log('宿主机 sched_ext='+ (read(SCX/'state') or '不可用')+' ops='+live+
        ' BTF='+str(P('/sys/kernel/btf/vmlinux').is_file())+' socket='+str(socket_ok())+
        ' 本工具服务待命='+str(ready()))
    log('最近一次原生运行 '+key+'，游戏日志 '+result+'。历史记录不能证明当前仍在生效。')
    if EXE.is_file():
        current=PV/'current/pengvin-priority'
        match=current.is_file() and current.stat().st_size<=LIMIT and digest(current.read_bytes())==digest(EXE.read_bytes())
        log('服务副本与 current 逐字节一致='+str(match))
    stats()
    return key,result,live
def deps(check):
    need(shutil.which('distrobox'),'宿主机未找到 distrobox')
    lst=sp.check_output(['distrobox','list','--no-color'],text=True,timeout=30)
    need(any(len(row.split('|'))>=2 and row.split('|')[1].strip()==BOX for row in lst.splitlines()),'没有找到 pengvin-steamos 容器')
    # Leave stdin attached so pacman can request confirmation.
    cmd=['distrobox','enter','-n',BOX,'--','/usr/bin/bash','-c',PACKAGES,'pv-check','check' if check else 'apply']
    rc=sp.run(cmd,cwd=HOME).returncode
    log('容器依赖检查 '+('通过' if rc==0 else '失败，代码 '+str(rc)))
    need(rc==0,'请查看上面的容器提示。尚未自动重试官方 DLSS 安装。')
def priority(removing):
    idle()
    data=b''
    if not removing:
        need(not (UNITS/'pv-steamos-map.service').exists(),'已安装目录映射，请从官方 PV 管理优先级')
        kernel()
        data=bundle()
        log('将使用本机官方助手副本 '+digest(data)+'。仅在信任该版本时授权。')
        if EXE.is_file() and ready() and EXE.read_bytes()==data and ctl('is-enabled','--quiet',UNIT,strict=False):
            log('无需重复安装');return
    elif not BASE.exists():
        log('未安装本工具管理的服务');return
    print('宿主机将'+('移除' if removing else '安装')+' PV 的按需调度服务。不会解锁系统盘。',flush=True)
    sp.run(['/usr/bin/sudo','/usr/bin/python3','-IB',str(P(__file__).resolve()),'--admin',
            'remove' if removing else 'install',digest(data)],input=data,check=True)
    log('已移除本工具的服务' if removing else '套接字已待命。运行游戏后再验证调度器。')
def main():
    os.umask(0o077)
    if sys.argv[1:2]==['--admin']:
        need(len(sys.argv)==4 and sys.argv[2] in ('install','remove'),'参数异常')
        admin(*sys.argv[2:]);return
    ap=argparse.ArgumentParser(description='SteamOS 普通桌面使用。默认仅修复容器依赖。--priority 为旧版独立服务。')
    group=ap.add_mutually_exclusive_group()
    for mode in ['check','deps','priority','remove','watch','status']:group.add_argument('--'+mode,action='store_true')
    opts=ap.parse_args()
    if not any(vars(opts).values()):opts.deps=True
    need(os.getuid()==1000 and os.geteuid()==1000 and P.home()==HOME,'在 SteamOS 桌面用 deck 普通用户运行，请勿给整份脚本加 sudo')
    machine()
    prepare_log()
    log('PV-Repair 2026-12-24 开始')
    if opts.status:status();return
    if opts.check:
        log('检查官方助手、内核和容器，不安装软件。')
        try:
            data=bundle()
            log('助手接口已核对，SHA256='+digest(data))
        except (OSError,ValueError,sp.SubprocessError) as e:
            log('助手检查失败 '+str(e)[:180])
            status()
            raise
    if opts.watch:
        log('每 5 秒采样一次，最多 10 分钟。Ctrl+C 停止。')
        for _ in range(120):
            status()
            time.sleep(5)
        return
    if opts.remove:priority(True);return
    if not opts.check:idle()
    failures=[]
    for name,func in [('依赖',lambda:deps(opts.check)),('优先级',lambda:priority(False))]:
        if name=='依赖' and opts.priority or name=='优先级' and (opts.deps or opts.check):continue
        try:func()
        except (OSError,ValueError,sp.SubprocessError) as e:
            failures.append(name)
            log(name+'失败 '+(str(e)[:230] if not isinstance(e,sp.CalledProcessError) else '命令退出码 '+str(e.returncode)))
    status()
    if failures:sys.exit('未完成 '+', '.join(failures)+'。见 ~/pv_logs/PV-Repair.log')
    if not opts.check and not opts.priority:print('请在官方启动器的 Graphics Components 中重试 DLSS。')
if __name__=='__main__':
    try:main()
    except (OSError,ValueError,sp.SubprocessError) as e:sys.exit(str(e))
