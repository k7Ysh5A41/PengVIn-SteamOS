import os,sys,pwd,platform,hashlib,tempfile,subprocess as sp,tarfile,shutil,stat,json,re,fcntl,contextlib,time
from pathlib import Path as P
IMAGE_SHA='db9d2fdd5f6e6273240bb62cd057a8076a7319e275eec86afe3c75e711e65b3e'
HERE=None
HOME=P.home()
BASE=HOME/'.local/share/DeckPinyin'
APP=BASE/'app'
TAG='# DeckDesk Pinyin v1'
CFG=HOME/'.config'
DESK=HOME/'.local/share/applications/deckdesk-pinyin.desktop'
ENV=CFG/'plasma-workspace/env/91-deckdesk-pinyin.sh'
LG=HOME/'.local/share/PV-LG-R6'
OLD='org.fcitx.Fcitx5'
TARGETS={OLD,OLD+'.Addon.Rime',OLD+'.Addon.ChineseAddons'}
STATE=BASE/'integration.json'


AUTH=False
def require(x,msg):
    if not x:raise RuntimeError(msg)
def say(*a):
    print(*a,flush=True)
def call(cmd,ok=(0,),timeout=30,**kw):
    r=sp.run([str(s) for s in cmd],text=True,stdout=sp.PIPE,stderr=sp.STDOUT,timeout=timeout,**kw)
    if r.returncode not in ok:raise RuntimeError(' '.join(map(str,cmd[:3]))+'  '+(r.stdout.strip()[-660:] or '退出代码 '+str(r.returncode)))
    return r.stdout.strip()
def parent_ok(p):
    require(p.is_absolute() and p.is_relative_to(HOME) and p.parent.resolve().is_relative_to(HOME.resolve()),'非用户目录 '+str(p))
    require(not p.is_symlink(),'拒绝修改链接 '+str(p))
    if p.exists():require(p.stat().st_uid==os.getuid(),'文件不属于当前用户 '+str(p))
def put(p,s,mode=0o600):
    parent_ok(p)
    p.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile('w',encoding='utf-8',dir=p.parent,delete=False) as f:
        f.write(s);os.fchmod(f.fileno(),mode)
    os.replace(f.name,p)
def erase(p):
    parent_ok(p)
    if not p.exists():return
    if p.is_dir():
        # Never traverse a mount nested inside an app data directory.
        for line in P('/proc/self/mountinfo').read_text().splitlines():
            if P(line.split()[4].replace('\\040',' ')).is_relative_to(p):
                raise RuntimeError('目录内存在其他挂载点 '+str(p))
        shutil.rmtree(p)
    else:p.unlink()
def unpack(app):
    say('校验离线拼音包，解压至用户目录…')
    with HERE.open('rb') as s:
        line=b''
        for _ in range(3000):
            line=s.readline(250000)
            if line==b'__DECKDESK_ARCHIVE__\n':break
        require(line==b'__DECKDESK_ARCHIVE__\n','找不到内置资源。请重新下载完整脚本。')
        offset=s.tell()
        h=hashlib.sha256()
        while chunk:=s.read(1024*1024):h.update(chunk)
        require(h.hexdigest()==IMAGE_SHA,'离线包校验失败，请重新下载。')
        s.seek(offset)
        app.mkdir()
        # Only regular files from the fixed archive, no symlinks or special files.
        with tarfile.open(fileobj=s,mode='r|xz') as z:
            for m in z:
                name=P(m.name)
                require(m.isfile() and not name.is_absolute() and '..' not in name.parts,'压缩包路径错误')
                out=app/name
                out.parent.mkdir(parents=True,exist_ok=True)
                with z.extractfile(m) as inp,out.open('xb') as f:shutil.copyfileobj(inp,f,1024**2)
                out.chmod(0o755 if m.mode&0o111 else 0o644)
def engine(app):
    with tempfile.TemporaryDirectory(dir=app.parent) as test:
        t=P(test);l=app/'lib/x86_64-linux-gnu';a=l/'fcitx5'
        shutil.copytree(app/'profile',t/'config')
        env=dict(HOME=test,PATH='/usr/bin:/bin',XDG_RUNTIME_DIR=test,LANG='C.UTF-8',LD_LIBRARY_PATH=str(l),
              FCITX_CONFIG_HOME=str(t/'config'),FCITX_DATA_HOME=str(t/'data'),LIBIME_MODEL_DIRS=str(l/'libime'),
              FCITX_DATA_DIRS=f'{app}/selftest:{app}/share/fcitx5',FCITX_ADDON_DIRS=f'{app}/selftest:{a}',
              XDG_DATA_DIRS=f'{app}/share:/usr/local/share:/usr/share')
        for i in ('classicui','wayland','waylandim','xcb','xim','dbus','dbusfrontend','ibusfrontend','pinyin'):
            out=call(['ldd',a/('lib'+i+'.so')],env=env)
            missing=[x.strip() for x in out.splitlines() if 'not found' in x]
            require(not missing,i+' 依赖缺失  '+', '.join(missing))
        r=call([app/'bin/fcitx5','-D','--disable=all','--enable=keyboard,pinyin,punctuation,pinyinhelper,emoji,quickphrase,pvtest'],timeout=60,env=env)
        require('SELFTEST_OK' in r and 'commit=你好' in r,'拼音自测失败  '+r[-740:])
        say('通过  nihao + 空格 → 你好，Shift → 英文，Ctrl+空格 → 拼音。')
def kwread(path):
    return call(['kreadconfig6','--file',path,'--group','Wayland','--key','InputMethod'])
def kwwrite(path,value):
    parent_ok(path)
    path.parent.mkdir(parents=True,exist_ok=True)
    call(['kwriteconfig6','--file',path,'--group','Wayland','--key','InputMethod',*([value] if value else ['--delete'])])
    require(kwread(path)==value,'未能写入桌面输入法选项 '+str(path))
def desktops():
    paths=[CFG/'kwinrc']
    if LG.is_dir() and ((LG/'secondary.py').is_file() or (LG/'desktop-config').is_dir()):
        paths.append(LG/'desktop-config/kwinrc')
    return paths
def integrate():
    require(HOME==P('/home/deck') and os.getuid()!=0 and not os.getenv('PV6_INNER') and 'KDE' in os.getenv('XDG_CURRENT_DESKTOP',''),'请在普通 KDE 桌面安装')
    require(not BASE.exists(),'已有输入法目录，保留原配置')
    require(not ENV.exists() and not DESK.exists(),'已有输入法入口，保留原配置')
    paths=desktops()
    for p in (BASE,APP,STATE,ENV,DESK,BASE/'config',BASE/'data',*paths):parent_ok(p)
    for p in (ENV,DESK):
        require(not p.exists() or TAG in p.read_text(),'已有同名文件，已保留 '+str(p))
    require(not BASE.exists() or STATE.is_file() or not any(BASE.iterdir()),'同名程序目录不属于本安装器。')
    if STATE.is_file():rec=json.loads(STATE.read_text())
    else:rec={'owner':TAG,'previous':{}}
    require(rec['owner']==TAG,'已有其他输入法配置')
    for p in paths:
        old=kwread(p)
        if str(p) not in rec['previous']:
            rec['previous'][str(p)]='' if OLD in old or old==str(DESK) else old
    BASE.mkdir(mode=0o700,parents=True,exist_ok=True)
    require(shutil.disk_usage(BASE).free>210*1024**2,'主目录至少要有 210 MiB 可用空间。')
    with tempfile.TemporaryDirectory(dir=BASE) as work:
        tmp=P(work);new=tmp/'app'
        unpack(new);engine(new)
        files=[DESK,ENV,STATE]
        missing_config=not (BASE/'config').exists()
        original={p:p.read_text() if p.exists() else None for p in files}
        saved={p:kwread(p) for p in paths}
        if APP.exists():APP.rename(tmp/'previous')
        try:
            new.rename(APP)
            if missing_config:shutil.copytree(APP/'profile',BASE/'config')
            (BASE/'data').mkdir(mode=0o700,exist_ok=True)
            put(DESK,'[Desktop Entry]\n'+TAG+'\nType=Application\nName=Deck Pinyin\nName[zh_CN]=中文拼音\nComment=Fcitx 5 · 简体中文\nNoDisplay=true\nIcon=input-keyboard\nX-KDE-Wayland-VirtualKeyboard=true\nX-KDE-Wayland-Interfaces=org_kde_plasma_window_management\nExec='+str(APP/'launch')+'\n',0o644)
            put(ENV,TAG+"""
# This environment is scoped to Plasma, not Steam's gamescope service.
export XMODIFIERS=@im=fcitx
if [ -n "${WAYLAND_DISPLAY:-}" ] || [ "${XDG_SESSION_TYPE:-}" = wayland ]; then
    case "${GTK_IM_MODULE:-}" in fcitx|fcitx5|ibus) unset GTK_IM_MODULE ;; esac
    case "${QT_IM_MODULE:-}" in fcitx|fcitx5|ibus) unset QT_IM_MODULE ;; esac
fi
""",0o700)
            put(STATE,json.dumps(rec,ensure_ascii=False))
            for p in paths:kwwrite(p,str(DESK))
        except BaseException:
            for p,v in saved.items():
                with contextlib.suppress(Exception):kwwrite(p,v)
            for p,v in original.items():
                if v is None:p.unlink(missing_ok=True)
                else:put(p,v,0o700 if p==ENV else 0o644)
            if missing_config and (BASE/'config').exists():erase(BASE/'config')
            if not original[STATE] and (BASE/'data').is_dir() and not any((BASE/'data').iterdir()):(BASE/'data').rmdir()
            if APP.exists():erase(APP)
            if (tmp/'previous').exists():(tmp/'previous').rename(APP)
            raise
    say('已接入 KDE 普通桌面。'+('同时接入 LG 独立桌面。' if len(paths)==2 else '未发现独立 LG 桌面配置。'))

if __name__=='__main__':
    os.umask(0o077)
    if len(sys.argv)!=2:sys.exit('需提供原 Deck-Setup.sh 文件，只提取校验过的输入法资源。')
    HERE=P(sys.argv[1]).resolve(strict=True)
    require(HERE.is_file() and HERE.stat().st_size==70019262,'不匹配的离线包')
    integrate()
