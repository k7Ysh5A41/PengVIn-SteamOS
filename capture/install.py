import base64,ctypes as C,fcntl,hashlib,lzma,os,platform,re,shutil,stat,subprocess as sp,sys,tempfile
from pathlib import Path
home=Path.home()
share=home/'.local/share'
roots=share/'PengVIn/native-r3'
dest=share/'PV-Capture'
apps=share/'applications'
logs=home/'pv_logs'
run=Path('/run/user')/str(os.getuid())/'pv-capture'
old=dest/'wayland-preview'
orig='f09052dc4c07ee45cb2f5d9dcb8c9239e03f0aa1bfc9094d0b962c11e2993148'
launch10='466f8180b0de8674bdd042e62d1a1cb65736b2e904eb46eb646da914b02494d3'
sha=lambda b:hashlib.sha256(b).hexdigest()
exists=os.path.lexists
def need(ok,err):
    if not ok:raise RuntimeError(err)
def decode(key):
    digest,z=PAYLOAD[key]
    b=lzma.decompress(base64.b64decode(z,validate=True))
    need(sha(b)==digest,'内置资源校验不通过 '+key)
    return b
def folder(p,private=False):
    st=p.lstat()
    need(p.resolve()==p and stat.S_ISDIR(st.st_mode) and st.st_uid==os.getuid()
         and not st.st_mode&(0o077 if private else 0o022),'目录或权限不符 '+str(p))
    if p!=run:need(st.st_dev==home.stat().st_dev and (p==home or not p.is_mount()),'请使用主目录所在的本地分区 '+str(p))
def fetch(p):
    if not exists(p):return None
    st=p.lstat()
    need(stat.S_ISREG(st.st_mode) and st.st_nlink==1 and st.st_uid==os.getuid()
         and st.st_size<32*1024**2 and p.resolve()==p,'不能确认文件归属 '+str(p))
    with os.fdopen(os.open(p,os.O_RDONLY|os.O_NOFOLLOW),'rb') as f:
        return f.read(),st.st_mode&0o777
def lock(p,message):
    fd=os.open(p,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    try:fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except BlockingIOError:raise RuntimeError(message)
    # The file descriptor remains held for the installer lifetime.
def put(p,item):
    if item is None:
        p.unlink(missing_ok=True)
    else:
        b,mode=item
        fd,path=tempfile.mkstemp(prefix='.pv-capture-',dir=p.parent)
        try:
            with os.fdopen(fd,'wb') as f:
                f.write(b);f.flush();os.fchmod(fd,mode);os.fsync(fd)
            os.replace(path,p)
        finally:Path(path).unlink(missing_ok=True)
    fd=os.open(p.parent,os.O_RDONLY|os.O_DIRECTORY)
    try:os.fsync(fd)
    finally:os.close(fd)
def entry(key,title):
    return f"""[Desktop Entry]
Type=Application
Name=PV 采集 · {title}
Comment=从游戏模式副屏打开 PengVIn Game，主屏游戏中按 Ctrl+8
Exec=/usr/bin/python3 -I -B {dest}/launch.py {key}
Icon={dest}/capture.png
Terminal=false
StartupNotify=false
Categories=AudioVideo;
Keywords=PV;PengVIn;Capture;采集;
""".encode()
def check_tools():
    for lib in ('libxcb.so.1','libxcb-shm.so.0'):C.CDLL(lib)
    for key,title,flat,native in [('chrome','Chrome',['com.google.Chrome','org.chromium.Chromium'],['google-chrome-stable','google-chrome','chromium','chromium-browser']),('obs','OBS',['com.obsproject.Studio'],['obs'])]:
        found=None
        if shutil.which('flatpak'):
            for appid in flat:
                try:
                    if not sp.run(['flatpak','info',appid],timeout=5,stdout=sp.DEVNULL,stderr=sp.DEVNULL).returncode:
                        found=appid;break
                except (sp.TimeoutExpired,OSError):pass
        if not found:found=next((item for item in native if shutil.which(item)),None)
        print('  '+title+'  '+(found or '未检测到，可用 Discover 安装后再开相应入口'))
    missing=[b for b in ('pw-loopback','pw-link','pw-dump') if not shutil.which(b)]
    print('  音频  '+('缺少 '+', '.join(missing)+'，视频仍可用' if missing else '已找到 PipeWire 工具，实际声道将在收到游戏画面后检查'))
def run_installer(arg):
    if arg in ('--help','-h'):
        print('默认安装。--check 只检查。--remove 移除采集并恢复预览。--source 查看内置源代码。')
        return
    if arg=='--source':
        for key in PAYLOAD:
            if key.endswith(('.py','.c')) or key=='relay':
                print('\n# ---- '+key+' ----\n'+decode(key).decode())
        return
    check=arg=='--check'
    remove=arg=='--remove'
    need(arg in ('','--check','--remove'),'参数不支持。可用 --help 查看。')
    print('PV Capture 1.1  ·  '+('只读检查' if check else '恢复原预览' if remove else '安装或更新副屏采集'))
    need(os.getuid()!=0 and os.getuid()==os.geteuid(),'请使用 SteamOS 普通用户，不用 sudo。')
    need(sys.version_info>=(3,10) and platform.machine()=='x86_64','需要 x86-64 和 Python 3.10 或更新版本。')
    need(re.fullmatch(r'/[a-zA-Z0-9_./-]+',str(home)) and home.resolve()==home,'请使用标准 SteamOS 主目录。')
    for d in [home,home/'.local',share,share/'PengVIn',roots]:
        need(exists(d),'未找到 PV Native 目录 '+str(d))
        folder(d)
    for d in [apps,dest,logs,run]:
        if exists(d):folder(d,d!=apps)
    lock(roots,'安装正在运行。')
    if exists(dest):lock(dest,'另一个安装进程正在运行。')
    files={k:decode(k) for k in PAYLOAD if k!='screen.c'}
    for k,data in files.items():
        if k.endswith('.py') or k=='relay':compile(data,k,'exec')
    wrapper=files.pop('relay')
    components={dest/k:(data,0o600) for k,data in files.items()}
    for key,name in (('chrome','Chrome'),('obs','OBS'),('window','游戏窗口')):
        components[apps/('pv-capture-'+key+'.desktop')]=(entry(key,name),0o644)
    saved=fetch(old)
    if saved:need(sha(saved[0])==orig,'原版预览程序校验失败，保留现场。')
    target=None
    if not remove:
        source=fetch(roots/'pv-r4.py')
        need(source,'没有找到 PV 的 Ctrl+8 入口。')
        s=source[0].decode()
        m=re.search(r"(?m)^layer_dir\s*=\s*base\s*/\s*['\"](x71qn-r13\.[45])['\"]\s*$",s)
        need(m and all(k in s for k in ('pv-preview','preview.sock','wayland-pv-lg6-','mirror-target','ready dma','live dma','SOCK_SEQPACKET')),
             '当前 HDR 预览协议尚未适配。没有改动任何文件。')
        target=roots/m[1]/'pv-preview'
        folder(target.parent)
        print('  预览  '+m[1])
        check_tools()
    installed=[];recognized=[];unknown=[]
    for name in ['x71qn-r13.4','x71qn-r13.5']:
        base=roots/name
        if not exists(base):continue
        folder(base)
        path=base/'pv-preview'
        current=fetch(path)
        if current and sha(current[0])==orig:recognized.append(path)
        elif current and current[0]!=wrapper:unknown.append(path)
        if current and current[0]==wrapper:
            installed.append(path)
            need(saved,'缺少可用的原版预览程序，已停止。')
        elif path==target:
            need(current and sha(current[0])==orig and current[1]&0o100,'预览程序与已验证的版本不一致，已停止。')
    if saved and (unknown or (remove and not (installed or recognized))):
        raise RuntimeError('检测到其他版本或预览文件缺失。已保留原版和采集组件，请先核对 HDR 版本。')
    changes=[]
    def add(p,item,allowed):
        before=fetch(p)
        from10=before and p==dest/'launch.py' and sha(before[0])==launch10
        need(before is None or before[0] in allowed or from10,'已有同名文件内容不同，保留原样 '+str(p))
        if before!=item:changes.append((p,before,item))
    # Install fallback first. Restore any old launcher before removing dependencies.
    for path in installed:
        if path!=target:add(path,(saved[0],0o700),[wrapper])
    if not remove:
        if not saved:saved=fetch(target)
        add(old,(saved[0],0o700),[saved[0]])
    for p,item in components.items():
        add(p,None if remove else item,[item[0]])
    if not remove:add(target,(wrapper,0o700),[wrapper,saved[0]])
    elif saved:add(old,None,[saved[0]])
    if check:
        print('  已完整安装，文件校验正常。' if not changes and exists(logs) else '  兼容，可以运行默认安装。')
        return
    # Updating only the idle launch command never touches a running capture.
    launcher_only=(not remove and exists(logs) and len(changes)==1 and changes[0][0]==dest/'launch.py'
                   and changes[0][1] is not None and sha(changes[0][1][0])==launch10)
    if not remove and not changes and exists(logs):
        print('已安装 1.1。请从 Chrome 菜单退出全部实例，再打开「PV 采集 · Chrome」。')
        return
    if not launcher_only:
        if exists(run):lock(run,'请先结束采集并关闭 PengVIn Game 窗口。')
        for log in [logs/'PV-R13.log',home/'PV-R13.log']:
            if exists(log):
                st=log.lstat()
                need(stat.S_ISREG(st.st_mode) and st.st_uid==os.getuid(),'日志路径不安全。')
                lock(log,'请先退出游戏，回到普通桌面后再运行。')
    created=[];done=[]
    try:
        if not remove:
            for d in (logs,apps,dest):
                if not exists(d):d.mkdir(mode=0o700);created.append(d)
                folder(d,d!=apps)
        for p,before,after in changes:
            need(fetch(p)==before,'文件被其他进程修改 '+str(p))
            done.append((p,before))
            put(p,after)
            need(fetch(p)==after,'写入校验失败 '+str(p))
        if not remove:
            C.CDLL(str(dest/'screen.so'))
    except BaseException:
        for p,before in reversed(done):
            try:put(p,before)
            except Exception as exc:print('恢复异常',p,exc)
        for d in reversed(created):
            try:d.rmdir()
            except OSError:pass
        raise
    if launcher_only:
        print('已更新 Chrome 启动参数。OBS、预览与浏览器资料均未改动。')
        print('请从菜单退出所有 Chrome 实例，再从 LG 副屏打开「PV 采集 · Chrome」。')
        return
    if remove:
        if exists(dest):
            try:dest.rmdir()
            except OSError:print('保留目录中其他文件。')
        print('已移除本工具管理的入口。原版预览可用，Chrome 独立资料和采集日志保留。')
    else:
        print('安装完成。先关闭原来的预览与 OBS。在游戏模式的 LG 副屏菜单搜索 PV 采集。')
        print('打开 Chrome 或 OBS 入口后，切回主屏游戏，按 Ctrl+8。')
        print('共享窗口选择 PengVIn Game，音频输入选择 PV Game Audio。')
        print('Chrome 沿用原资料。请先在菜单中彻底退出 Chrome，再打开采集入口。')
        print('用完先离开语音，再关闭窗口。日志位于',logs/'PV-Capture.log')
if __name__=='__main__':
    try:
        os.umask(0o077)
        need(len(sys.argv)<=2,'仅接受一个参数。')
        run_installer(sys.argv[1] if len(sys.argv)>1 else '')
    except (OSError,ValueError,RuntimeError,SyntaxError,lzma.LZMAError) as exc:
        print('未完成。',exc,file=sys.stderr);sys.exit(1)
