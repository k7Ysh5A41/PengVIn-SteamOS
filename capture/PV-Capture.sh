#!/usr/bin/env bash
# PV Capture 1.1  ·  SteamOS KDE / LG R6.6 / X71QN R13.4 and R13.5
# Offline, per user. --check for preflight, --remove to revert, --source for embedded code.
set -eu
export PATH=/usr/bin:/bin
unset LD_PRELOAD LD_LIBRARY_PATH LD_AUDIT PYTHONHOME PYTHONPATH
if [[ ! -t 0 && -x /usr/bin/konsole && -n "${WAYLAND_DISPLAY:-}" && -z "${PV_CAPTURE_TERM:-}" && $# -eq 0 ]]; then
  export PV_CAPTURE_TERM=1
  exec /usr/bin/konsole --hold -e /usr/bin/bash "$(readlink -f -- "$0")"
fi
exec /usr/bin/python3 -I -B -u - "$@" <<'PV_CAPTURE_OFFLINE'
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
PAYLOAD={
'screen.so': ('092a324e547d73d217245c5de764c19d269f58f9700923bde2d8f8e7f3bb6f7c',
'/Td6WFoAAATm1rRGAgAhARYAAAB0L+Wj4FTPFLldAD+RRYRoPYmm2orhgzJO8e3vZxgnM86x16dYcKfz86WC4gvLqrQ5xhCZxkUE'
'PqkjRiU5hlZRIISvqJb+Zl+ksbi8QD1aVaxk6ZIzSkuSinz5AyIYyo4tPFbFzErt8Cbv9dBKZv/y8VYaE8prVGn4nKOCQzqqB8iT'
'LB2Aa9In2CX0ogdYGT+GmxFoI2A41oO9Y4+zA5pvYKn4bDNRp2EUotqSX/2TNMl6B4uxWjhI71NqoDdiRrhO6fZjvQrDgm1YLGBp'
'8XS+Ouq6XhgXAuFoKC/3J7YHp4HyJqeiECw+byNlykG5r20jli3SmN84MiJ0kPajx7SZynNOqg/lgAS/Wv0qBxhdJu/0Zv47C4X9'
'ipYCpnkD3Hx8El+9X7lpVPJLwp9U9W1rwp8vBXe5nmXefc+BiO1mYiPF3CXS0IftAWG+16fSx7ltGq4pV3TxX1ssk3dXeGJvUTkV'
'q07ZIYSAd3VfFkfwOlZT6WKSco3LLZSZdufHqoBEc2dtuf4WoW3Op9N/uIcBCPZfC/yZ9a2lrjPcE/oBcGPnXkY7hJb0ybb55T2N'
'9/LO5r2bK5xayY4GDKgUp7wj52xAhcZp6Dr0Cli6PsLTmsDV3DRrb2F7RCFl0xvDmSFvNRxPkaZ//hJQOgMuR8baZD8x8XBxfKQQ'
'7/ir005rU+sIa4FyCM6sibS0AIvLiFVhjF2u/8N48fRFmq7P9JapMsQfQbK05SoHox85CRchrgotJe72NDm93AobShPCPxYrkn9c'
'stWUqniuccvsiqAGbCkAyVAv2dPDsRkkZEvo50s5ZED8Jrw3zf81DK5gSm5/wLBLVNwFAotHWynMkZnx/is2uFlTlgQhWw5Cszg1'
'eXGMzNgFkSqt1nzpe3A6vOwn4KXKxuAPk4stTDi8YSm3qfMNFw1I7HXFIu1J/b8MRhPEb6ErglctkWPnVGDlcoox/Y80emMKkSLL'
'ZztoBD3WvLZtx+tgPWu6j4Tnwx1tK6Ij22WY+rf8PnPPBWU+SKX/AsB+4OdsO/Rj0LHW7cPgXCbb0psXWuomrie7sJqbWmhFehcv'
'EZSHmebvw6quQrCpSlTMoqtOo5fzsoxS8QusGYqhaSuysJza9OtsHg+7dlxBYoyDlLjkED6KTxSGNIzeWuTyR2yBzhWSFPA/xRCm'
'EQod7uq5CpKOs7Uj1lXKGrqLKZMFP1u/c8+R8uoAT47fQAY7T/pn2BpQJZIW5J+JszZO/mEKftaek/4O/aBWjB2ykv7QyHe6bCg9'
'FZx6DQPNlcruUwEHZHkMrX3XGa5BoOwMae58+iZk1a7Kqr/kt7x8QnRWKsZZxtcC9lrcHol6NzA+bpxdyPMtMBqtjR3yInGnspuV'
'aeEkDBY5nOt8E9dDUB/LGtpW1bk3pV6UIQxUIHjKsDYwrH4QTdkYyHLi5p0qjbsyET+ReulB2QJ+MB/lmRNFAUOn32fHOl6JBF1K'
'uhJP86K0luOfHnEUX8j2D1DJo/06fKAIKCP9gViKgAycxrdeMSjb65rqM1Tr63egQAoJNP6M5ldCBPL5enfDN5W5wvyd1rvo8xbf'
'SUF8TyGtkj/HzuMAv0cx4Rmpp3V1GjaH6XDFw8TII54gEC1QBSIAqHVMgDXAlr57lUaTCtKoTuQ9cgIHiUOT5bY1diz6fC0JSq5s'
'7z6pYH3QYCmd2kiORy1DmInpEcCFs0GlfLa6klXEnSlg5QeU6eVlX54D6MCMoXq+T1H7sKkPOdB2vzLGwt9eChoqCdunEilqiHPq'
'VG6oDsN0jY+p/mhtib8MQWmZOwuVpbSt60e+LX/3kCGpdnH5RhdFnVYQkVn3uTfqiumiDdWM1YuFYOUEzM27u3yoJIp5Zwbq51QU'
'f1nfjykWx6ktfxHiUBT1aRqxwgRGxDoVmOOTAeO+AkETAAaaWQBbWqLwAcZIz70l1PR13v5hwY3WmMw4aoY8QgRJB1qaOx1Th+2D'
'ndr8mqH9gTHwtSFoX5ylS1UuaC9b3JqpcHNTeAjhek+DDEnaGgV4GhZB1NqSsFLWuUF0YJ6+qHwZQxtN3S8ACgaMjb1LzfyT/kCA'
'KB5wPw3rR2abDBgzHP0bbONBHBg+yAIzlTJ4TUKwB7/N3uoZX79vqZJ4VUuil+qUpfsEd0ErEcXb1jpOq2EtpDFMzDZO4nqHwmBB'
'u9b8K395o3xTdNrvMWtelDL0N0cIwHFwBTBf49xOHgtqKQW1GoEj7vIixNX/U68/GSrS3paGHp8KkrtRrgz6k2aG2C3kRTLkut98'
'A/ZapFcF9L++extFPWkDIWAP+oRHmU4qYnFl8UKFnlAZbJ4P1rmHu3EyJCQbQLd7FNtO0I+Tivb1NGTliIU4onFKTfeRa+D0CVkL'
'RfVj0FBFe/H9gy0LVROi4l0wIiwUySVfpU1Ju3YWVZDF+zRTcPLMDQMmjO4rI0rDzguYPSk5z/Fy7Um69YeO/7vezynL8nUGwQyf'
'y48gEZeB3BujaloHo2t2gclSEMIRjFiJbPK0/56kyt2gDwggr/LXu8+yAeHJ8N+uwn5C7eMvC7HXcqEncmqJypkD+dzVwFW/MGC5'
'zm5DgqnHgYoyjat7JMrHon+Hxfx8kDB5O6LR8rtf7TnAyLKLxkyleBKQZtzGueh02rZRZvfb1b9fJ3wmYgdhrFE+towmLF/Y0y8B'
'ZPJOc61k4y/ZdFzlqDuYP41y1EwSumUZAxxvISgfTGbgkGO4+0Xn2EWG1+DaD8OefvFrgtc+CGXmp9WMijUW2cMrdSAy7Cm+m2ja'
'yQNbFnjFkod6w3S+/c9S0QCqGmhpWrnjzUzgkXGD7LhwUcePUQFW42cFrbkcHukyf+ZlyLLLnEVVX4dYPjKoHiBY/oxzkqqc86XN'
'w/Im3v7XRhnQWqLOL6GYpGxGgzVh5dCItWp2mv42dePe9U0lHLEabaaW1O5DYaalnUgb1y9eRitt6qsyKEJ9HICMmR/TruuBL5PI'
'IF4G0kD0F4FztGtcdHXn/pGE1Sd5u4yecdGEjlg++MuuLefrNHk7tszLj+6avy+G/xi96I3BPt0m+s/NDgqqSF+JZMVqrY2oy2wR'
'jY4jkBijkuLmQ03BES8pWZa0rnCjQ3HwMUeAcE+AaqVRqAjON3cBbJ+4wCO/7nwHHcn5hhC9unf5eRn68nBgjkd+/3jboyOZSThZ'
'RyJjwO8z+HKm7krHuM40KRG1baaDqJkhHX9qwET4/QDfJazPEVJcmJX+ctJ6l2/Yd3W1d95vDQzGIwu94YrzplTSeMr47NfB6iD3'
'i0BzCZJ5sjBc/l7aYKtF2xxig9XiWzitP9LR5FXxVEa5nWszOacrHOBeZm0fIGc1q2L4e0iGOqryhzQOBVAlrIUO/pVtDZiIajnK'
'sp0Jao+1Gd8U7788Rt4zGJEzbXmAXct7U/lbylQHhGD80o2PL/lrJ114AuSyLsZUt5zIiIXXPqjYBrmHzocyl7daoXmrXb4TpnRw'
'Mp3TruAGAic8pZqdESvRkO4Li1CIaIM/n+s2jL29FqEHYmVwAgwaP7r2CtGo9cc8UHPYmFRoZodxapd1RZrV3nlyWWR/RbC6S1Ta'
'QqQebzepBXP/NsOyszXO6+UoNqBeKxJTTfW5MPPk+biHPYM7KezZFIdyj5CX9cYCiYLsryv1KWPNE2W34ASEOXaCXkBXTwOU8Tia'
'Oa/ypXYg1O3fXuMDgQl4jIiR5mEqYqGVCKWJ79uIluLMN9/MtS1jPpd4dQmQzCg0vmI/33UF2AGU7Z9OYfBv4Pr7Jp9kXaWbNzid'
'yXUdgck8/8vD7LqgpVzJWBBb6G8nonlLKHR2DWc/hgZz5+umOnF2DOrxI1oDEHFuQLYt2zzF4eLh8Pd5E44iIyvuH4Wci8BYlNeX'
'2RzboIYNdCs0zB4N7RHqLgq0TpU17q386zr9n7F57Xf2LrsQZL1VQQSFZy44cgOuVCWiTNFFzBRKSg6LOgcDERq71av9OQ4o4krB'
'BhQV4gcA7GzEcAY7JoR02p+VmmDJDiquoVd1kyWQ7sfm8rrD60sM6V6sjYoyBZrKy7VQfIj2LceaOGWAUjJZq01Zfbe0BHFrXRZF'
'EL+n72fJsIt/MN0Dp9Znwd83cj3thFKUKtHFidD0MFi2YM6ecE1tY05EPIbGkJ8td9yiW2d6rGvhseVFxTDptBXSNCBhshx8S59d'
'+1uL+uyrfpAq8KjLN9BciWLCInygkh643ffdsPW2AqQXNkJ/kRiZ2wdVKb9sK3Te/yuQPQa0hn8HhGbxzp8KAXW+AcNPHPhpzDaS'
'57phy4yUWhXkta9MJTw0WEFrK7u0lPrYSIFHcytNrJ3TrZfB+8YC7gEtkR/IQwiSvt3m1lav/OIMq9i4q5jrhyohOoRm3RNNJ5lk'
'a9IeFFY10OVMRi37UW2chp4yZtTjJ54lfYhhaNXBstdNTYThl0bzgNVW4MDyMkeikWbd5ynmfVwq16HV9r7lSWhx08FkCf4Iu8Pz'
'D7dafD7Z3vu5vrmUuleEZXBoWxUt0qY2wwrv3k/AjCJlhqZorfMNJ3NA7jQEpTrYiqbvySbw5V7Un3eBzn5tBVcZvRfz4fz0W46k'
'ab6rLcwaulOA8dmkynOZnPs4pArTWwzcRGT3hPz87lFHLjBLywLHvJHVmWAZN/zfta92WAHfKnSPGOLDOeU38nWagEcT5OfWbVA/'
'wGMAKdz9oy8YOaVVl90Z/bYNB6kDLMW9cPFPQWIYuLViM1J5gDqyihCgKIuKsJVv3HkYlgOy17VcBo8lxqo9U0icWQJVUT7owifd'
'D/3u4P74MGOwiWHRoCOvMvU35w4lu/llWpDPvqDjdm0dSKM3UJ8sLdmcYcOrALg5uTAjaD1Ju62wW0z1DNMKTgJ3cI44EyYQXOTi'
'hQCFxOqjCaifsYkoxbV9KRZwy+7T8nr9bByLQ757Q/zy9xqMXXFn2AaiP9YgU3PyOB0pO69hOJ8yshuVx+/XOcuT3KNWy1HLQwQ8'
'uJCc54UMRTRbmJRPGcv39ImnOgT3t5k7pQ0Shlt9TT55Hff0jslnxiqYUtDtoKI13nM0DQurQIfKRBADUrc1G2RN5X+SQnTfokOk'
'tqogG0ybip17ZyXm46BWUe15qE/HwgckSvR4cXwc8fjh/3zAVp0ApXyefSFZ8exQafdRQOuy0SJLWn45BQp3ZrdaCHIxWbv/v8U0'
'hJ7y16Etm/rJcSvMP7QO/N0EIcHPNHh09l/H2V2phgFWKQBb994vqfelgeyUI933HC6UQ71bOxJnVtNgaDEMD1DJBZth9DflGjdD'
'iXdj36sinlQqZQe9qMLd3wInBAP6VXnSN/5j7AYjnudpN/jmhbhs7OJISSXRObu7HbGrNp6kwASejA8qd2fXlkjYnUmX5A3OKLkC'
'DFmo3Sv5fDRbpYK14eFw4IUeJEqRGITKjTWNgqU1rUzq8lKK+rHpLlGtZrPOnyalDDeQTR5NxPpYeBHwwOScyIVK5x2HXqHd/VUH'
'NFNkaZ4H7+sgw5eng1+s7blKMS7J++LB6YL8DUx0Zdjpa/YNW4M0niF3JlHRi0MjAa/5dZaXEjubdheL4GpDgnwLsB5H9zrrag/R'
'y6e5KwW2JPBC44FVQdKy7M0yaSzW+/cv4CJzGIXbgxev40/LG4UkI+hV8W0AH1jBJ3zuSSoPV19FuRcShkatScg827NvXuETKO/p'
'rNg/W89SP1h/NBcPaJDF8W1k/YgyIs7tZ7prahsafyURURklGzEhAdvrnsR6+qB1hKxx7O+IE4I5z1LXVWtRS/h/FDOIS76fAMUg'
'49T5TOjU6XNEq6F/B4dn2wmuabwOIGHXhqH1rl+YiDSUTSGPTYzIsIX2ut79lLpQ2ngzigzMiH4+gdg1/PkbekQyQ5J+/O1CtelD'
'W3J9OhCwQ7pwGQmjifKdkAChj96TadqW4elIBSBtVbYCIU3y9tLhxa9P7Yni3a4ghjRMh56LnRCE7/sUzhq1qCOAqXdDMHhqZPHP'
'3F9A4x24/Fd3ARLj2nh0MT4NPz+287Sspfjyw7Chxql3pf6kUS8sBy8grOY217A72fOTqR+ntcnC311BfIuJ6WtzG+8AhmkGHpd0'
'svlnKFgfkf8j7iuCL+kp2wpSHoTEB5uZ4kuiTabQk95USmB1EF5Gphr6bwOy3wgbAaemPPzQdB0uyN1FncJ95LYlatcKlS/qwFkF'
'Coh3fXLr8qdeoqIs1mwZODzoLY0fzQQoE8uZP9YN7LxXUWcNbKnA4mtKfwiv+6lpI0hAjEoukdvLkWBCk0ZtY6GqQbCrqrcRRIkS'
'u9fw3NVWxB00I+YcGaE1gPEPEZUIpGWb3/moo0bw/AMEegjQcAeWF4j5Baivm/hxKwdv2EGj/0VoIs2tEWRFnkSOSDwIlIQEgB9F'
'eOzt7SxLLO+1AwdbXzRa9BY+w5t4v6IiaVJNjRZ5R7HyvHvkoVV6JyW/8biQJoyL2gXMLSNQHv+4QvukMj/x6f46dBZScy8fdDNv'
'HPo9zyuAhRSAaiMbcUYkL7A22yLrx7keQIqFjo6arELl6XOiYKtMzCnxjp6FOrDHz5mU5BIcjy+LouYkDxERJNrxhDYG61A2UKGv'
'+Nt2GX7rcRby4hwdx87xXBdy/+H+IGPHif7+hVwNyXXsNsg9y4MVKwWAcR+QPqOXlNYwitbtOluLEWafXaK5VUoYsghG6/DrVmy6'
'6qhWi4ckWkn1fVT4TlDluH+Xzim+i6LDECxpw6rOi0hLGX5HGQ04j6wl6g0dr0cTBAYFLNqxAFKvY0/E3pIgnOcQNgGs4tOwLlsB'
'eVjqgw4Nx6muKafmp1bOBzBZliGiP9bKms8LJONq5zFQume14Vmc2GygAD0R9/c3EEzdYVPiDLWmZu9SZtVRIzmv6sUgBgEchMkK'
'XBT6JbIjyYPUR1LitE+4cdCOiSM+zZ7/5K56AXuLl19dEfac7/zka24+We8JZ4jKlRayZlVpe+JisZjcE0nLO+wswLnXndZGV6IN'
'VQElL9Cdx10Btn4tYp4FTVlL2U48orammmxeCs2HGwK/P3xSJsPbrDbNu4QcR0t14GyOdZ1qbrk47jTDtYmwoG4C5Rn67d/bs7C7'
'WgEdZWPPkt2mV0IAAAAAxcxTqfZ7JxYAAdUp0KkBAAP6kaSxxGf7AgAAAAAEWVo='
),
'capture.png': ('f2a69ae4a1ad5502fc6290de74e0fec1574d5fceefb065bf63b1332104026c16',
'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'
),
'waiting.z': ('9527a253e210b215ac2a4ad1c7054cbf6d7153babf96387503c908782f6c2581',
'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'
),
'screen.c': ('5da48a012f022d44553dc8c2ffe9b39b351d0a383909e8e5c57ecb94eecdbf86',
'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'
),
'window.py': ('21db4ad39aaf5f372097d9a8819f4a1f93db62799a6c428e5b2b2ef57ad374d3',
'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'
),
'local.py': ('1fe3ac0f0b064bdb5ec3a42c78bd1c2100f3558d6f4453d1e954db28047c0f36',
'/Td6WFoAAATm1rRGAgAhARYAAAB0L+Wj4AkBBQpdABGIBue6Jis8+3j3a2XrkdxX2X6BfpOCpLXc6ZbSLB8yYq1efNw+iQ40LMEb'
'3SKujP6zwlmzpARZhifiQXRSfMvA0jaDmeImCHH7RgiZFEv+s35KqhszuBBVrSXvskPiyaGKyXQmiXnUQds/rgNyUQfgEQ6/HCnc'
'VDLqjYXHuCn6u7E+PiqbSQtEW8FG4KRp37vX47sAVS6HZTYB44J/CBBK0NlMqVfo5bHdwC2klm9VbQP9iV8ajMhh2hZt4i5DY/Xs'
'VLnTAGCy2+/eZQdU7mTZSWPKdI/gnX9dELbg8hKxMnOfsXH2OYnHUW3iyx4xdmSIv3kTU+OxgOwUSIKPGYl1bYLqun0VaJ/14l1B'
'oxisfwCRJ9unXqWPN3Ca9xz49xJpQpoglhVf5tum07V19iVZsAvAh9WWCDVd9DJiqkJ8zSFGgS+ZxFVMGw2/63C+TNfHX/zhaD1U'
'/nkp0g67y5MVkuIb7jTEtxM/ius3CfOSDQDqmLo5c+RSQFKLaioSQ+X5OmjPy23SuG+frfVquwlO3C7muovAXDNpJSiY7TQ/LuRI'
'hl5eLPVNZ+dC6hBCRVs1oCb7Obaeb2Vw0ZcMs64AipW2o9DCye+arZ/uyZcZlarXnt4RRGePacqjYRXPUq4npOg586XScxehk1Ck'
'Ah1+QtT25WBe/2gHH+V/P/X3WQnXM2Ufday1Uq9EhnDqDTGTJWQMZyXJkrCkF/gMIp/2ItzeVn+Qk1VmZQxGA7SXB0bexeLi+MK/'
'hwFUnqJHOonWgxBeULpMyZey3iMrbz+o3hxUr68r8OwttPxXixBVFKHX5t2JHTEiSoXu6XfjdONU/sm71GvoYJrwvFxAsJ6jMuw1'
'60N5BRG3HqVJ835i5HSzOeEh+LUXlZ26MLxg6ClZgy0ss69WVj8wMgmUTX6hB+aYJb1xF/mJAe39R2eUb62tqvJXsOc9rb59JQJZ'
'tbeq0YDnU2hA9nGJDf3VA23507rYfSnRA76m5A6EpdclDz6oAyV6Wg6WefeAjSkLRvaSWipwIhRSjHVJsXWTSxwdCCxVHzt6UnVx'
'fMt4am4Pvq8KFqOY4jR+otNPC8n1oitahPL1FbwuIew4itaBPB8gbic72wHh8oXyCPlEkF/tb/8RCkR3bXCd7LlWDvw5hFJuZril'
'Jn4q8l+vxlJmW9uYfwZ7D4HY5jb8fJvYj0ztcIkCBMQH2fK815L0HHaFW/2gsIwaX8dqPwKkhx6tV1dOI5ZOts8UEp1UK7Y+sXZw'
'wAJNAlHAHXlslt78czKFcnFoqBt50ZyUruM7mleVBY9QKIsfH4xU1Ufgj1JXkbxdvGIG6+BFOibkGlWh1AvG22HH9gtavIu16BH7'
'YpGKuum+VyvblZowp31pIrhF91FxctZODPyB649c2cEjeXblTiuPCwXP59gsJj0axORlbTz1gam4biKD6oFdJ70Qq5nafiLEVDld'
'CT8XJR8ZW+EQp5j33f6S7fYe3I2okPEsoO1dRWTKO47jsQroXWXGO7OTXKhkRj2k6fXA9WZ+vUsGCkczzFw73xZN50cgD1QNdqkq'
'n86hWyiAGxR1QgaPQKn78ZfJAMaiHx9j/bqldfeNKfij9Zz6xtppbWuP7itSv9/K8WPp3XxBkaJ88WLjdg37CrjBkAka5CetYOyF'
'f+hRMQLqQckw3WaS9e1+WzcamP/e68TGzs0tS8RCMsjDiE6zQmmXKFI9CdcwAAAAALP2wPUH2XQgAAGmCoISAAAhN1IescRn+wIA'
'AAAABFla'
),
'launch.py': ('cfb60c2dc59514d541afa08316da30b33318cf705424cae39aafa21d6aed4620',
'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'
),
'audio.py': ('a8a58dd784d61c30db203fb33e0846db0a2333f2473ed827e1022576806cb3e1',
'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'
'JZBtAAAcFGtVscRn+wIAAAAABFla'
),
'relay': ('083b46c0091fdd162a47221574bd2e532f0952dffeb5138cdcfc72b55d12c441',
'/Td6WFoAAATm1rRGAgAhARYAAAB0L+Wj4AfxA+FdABGIQkeKIzPDdw8z/VhnH14++zf1kHnelIKXmPi3G3MtfiFApkAvywsftn8u'
'/JBDxNn+3d/DdWfiYnTiICXngmRV8osJdUQNeJHi2Bu9nTxmYR5DarSDy16YYxL+l+bDPOIyUQG3TfYpF5sQjDtuDPuIUt7FqhY+'
'SqiBrNCvogQKLo2GzEw5t1d510DTrZ3IPjqWhFQIdA08LsjzzfLpA5LJhubG9picVxIClQZ3ho5WtlQi6g4gz2U9NF6hy0ZIyJvk'
'zZvE8KkT2UQ3czZ2kn1W548FBr4njvqKzudfnubUmCdPr5OzEVvkWTujFblqKLQ33PGyAQp5h5dryWbX17zZIc9AehxH5mVqgzEl'
'JT1hi3LgN+P8WDM4OeuQCOcip9rWcJ6rdgNJ0ksGatBg6FqVA09yv3QH76zniWYQVmW7ZlhAdPv+oq2KPidnr640f39BqwfNCwfw'
'hxNISW/kFnDVmPwkzuMpbBQCBod2zDNFx0/P0O6JMMOk84gAG08aEGmWFoB7MwAj7NvCeYzWKFI8TD0neQ5moE3SMZX3jx1qL+pi'
'/Qe+4o+ipNJ870Bf1a2i/gxB3mmMAGHqxipeIvp1AqB+mxy+shOnZZ5UdWr36dvNizidsl+qtsC0/mLmx19dotrrKxI9Uu6bKyvS'
'XpteJarXwCNurSCa5Mx+4L9vZ0iy4cU0TAkjDcxw2h3UTlcgeGY/dxJjodxJ9+iqp4k0saphdsezMCWdF01Q7SOD6kzCDdft6z3Z'
'tK4HINPLvm2D65thUgY3JhS3oNiKzQD963qdFSnoCmanUOoFWSdaWVNrDiuVdpCvqHZ1GFSCCsndFsetzdPnWUv9psj//j/Yqgtz'
'0qKEI9ZHtWKGBH48oW0kjHWPeC9PYqAM9cye8RRpvH68lpGYRC9HJGTyRQq7XEMcQsndNyYpPGK3EIrKR8Zo4ZoI36B6jBmNefXz'
'4d1ymdUJKNFGFHqRxjXNriASwsHRO0TXuFO5XN/Cdvo/9qXP+GqQsvGb223ewCgbyyxENvO3Le5YoZs90ObjbQjdr2Jxt8twW/yy'
'p/jEbuPwD/sfxxEmlLubbuoIEaP6aVvvT2kxht6turTSd6McGoNkBTAYkYDEkek2QWm1xzhExl9Yw9RrDa/+oBd9NvJxL9ygU9ju'
'C075TVKR/XQ//TxN9/DB4EbtUXtMyb9Xz+fepVEGKNLQGOAFizmSg56RYz09lvcurUYiyLs/mWiUeUJFtoKyMjtRWJWm4cU6r3jn'
'DseYAPWbY1IhCHpbtouDq2W7vtGm1NvOKufZkt0IWtw9DhOImM6a+F4gdLdieo9YAAAAAABvZevIH/BMSgAB/QfyDwAAG5tK/7HE'
'Z/sCAAAAAARZWg=='
),
}
if __name__=='__main__':
    try:
        os.umask(0o077)
        need(len(sys.argv)<=2,'仅接受一个参数。')
        run_installer(sys.argv[1] if len(sys.argv)>1 else '')
    except (OSError,ValueError,RuntimeError,SyntaxError,lzma.LZMAError) as exc:
        print('未完成。',exc,file=sys.stderr);sys.exit(1)
PV_CAPTURE_OFFLINE
