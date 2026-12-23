#!/usr/bin/python3
import sys,os,shutil
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from local import *
targets={
 'chrome':[('com.google.Chrome',('google-chrome-stable','google-chrome')),('org.chromium.Chromium',('chromium','chromium-browser'))],
 'obs':[('com.obsproject.Studio',('obs',))]
}
def exists(name):
    return shutil.which(name,path='/usr/local/bin:/usr/bin:/bin')
def err(msg):
    print(msg,file=sys.stderr,flush=True)
    if exists('kdialog') and (os.getenv('DISPLAY') or os.getenv('WAYLAND_DISPLAY')):
        sp.run([exists('kdialog'),'--title','PV 采集','--error',msg],env=clean(),check=False)
def app_env():
    env=clean()
    if 'PV6_USER_STATE' in env:
        state=env.pop('PV6_USER_STATE')
        if state:env['XDG_STATE_HOME']=state
        else:env.pop('XDG_STATE_HOME',None)
    if 'PV6_NORMAL_CONFIG' in env:env['XDG_CONFIG_HOME']=env.pop('PV6_NORMAL_CONFIG')
    env.pop('KWIN_FORCE_SW_CURSOR',None)
    return env
def find(kind):
    flat=exists('flatpak')
    for appid,bins in targets[kind]:
        if flat:
            try:
                test=sp.run([flat,'info',appid],stdout=sp.DEVNULL,stderr=sp.DEVNULL,env=app_env(),timeout=6)
                if not test.returncode:
                    if kind=='chrome' and any(exists(binary) for binary in bins):
                        return choose_browser(appid,flat,bins)
                    return (appid,flat)
            except (OSError,sp.TimeoutExpired):pass
        for bin in bins:
            if exists(bin):return (None,exists(bin))
    raise RuntimeError('未找到 '+('Google Chrome 或 Chromium' if kind=='chrome' else 'OBS Studio')+'。可在 Discover 安装后重试。')
def choose_browser(appid,flat,bins):
    # Both editions have separate default profiles. Ask only when both are installed.
    native=next(exists(binary) for binary in bins if exists(binary))
    dialog=exists('kdialog')
    if dialog:
        prompt=sp.run([dialog,'--title','PV 采集 · Chrome','--menu',
                       '检测到两种安装方式，请选平时有书签的版本。','flat','Flatpak（Discover）','native','原生安装'],
                      env=app_env(),stdout=sp.PIPE,text=True)
        if prompt.returncode or prompt.stdout.strip() not in ('flat','native'):
            raise SystemExit(0)
        if prompt.stdout.strip()=='native':return (None,native)
    return (appid,flat)
def command(kind,identifier,path):
    # Per-process only. Keep the exact DISPLAY and X authorization supplied by KWin.
    env=app_env()
    env.update(XDG_SESSION_TYPE='x11',GDK_BACKEND='x11',QT_QPA_PLATFORM='xcb')
    for name in ['WAYLAND_DISPLAY','WAYLAND_SOCKET','DISPLAY_SESSION_TYPE','PV6_INNER','PV6_OUTER','QT_WAYLAND_SHELL_INTEGRATION','DESKTOP_STARTUP_ID','XDG_ACTIVATION_TOKEN']:
        env.pop(name,None)
    args=[path]
    if identifier:
        args+=['run','--nosocket=wayland','--socket=x11','--socket=pulseaudio','--env=XDG_SESSION_TYPE=x11',
               '--env=GDK_BACKEND=x11','--env=QT_QPA_PLATFORM=xcb','--unset-env=WAYLAND_DISPLAY','--unset-env=WAYLAND_SOCKET',identifier]
    if kind=='chrome':
        # Let the normal browser select its own directory, profile and startup tabs.
        args+=['--ozone-platform=x11']
    return args,env
def running(path):
    try:
        with socket.socket(socket.AF_UNIX,socket.SOCK_SEQPACKET) as c:
            c.settimeout(.45)
            c.connect(str(path));peer(c)
            c.send(b'ping')
            return c.recv(16)==b'alive'
    except OSError:return False
def start_window(path):
    if running(path):return
    child=sp.Popen(['/usr/bin/python3','-I','-B','-u',str(app/'window.py')],env=clean(),cwd=home,start_new_session=True,stdin=sp.DEVNULL,stdout=sp.DEVNULL,stderr=sp.DEVNULL)
    for i in range(65):
        if running(path):return
        if child.poll() is not None and i>10:break
        time.sleep(.08)
    raise RuntimeError('未能启动 PengVIn Game 窗口。请检查 ~/pv_logs/PV-Capture.log，并确认在 LG 副屏启动。')
def main(kind):
    ensure(kind in ('obs','chrome','window'),'未知入口。')
    path=initialize()
    target=find(kind) if kind!='window' else None
    start_window(path)
    if target:
        args,env=command(kind,*target)
        os.chdir(home)
        os.execve(args[0],args,env)
if __name__=='__main__':
    try:
        os.umask(0o077)
        main(sys.argv[1] if len(sys.argv)>1 else 'window')
    except Exception as e:err(str(e));sys.exit(1)
