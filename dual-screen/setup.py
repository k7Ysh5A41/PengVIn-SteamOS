#!/usr/bin/python3
import os,sys,re,time,struct,subprocess,tempfile,zlib,json,hashlib,shutil,fcntl
from pathlib import Path as P
HERE=P(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import support as s
import session,secondary,appearance,icons,viewfix
from support import BASE, HOME as home, DROP, LOG, FLAG, RUN, GS, STOCK, UNIT, atomic, run, require, log
def check(ok,msg):
    if not ok: raise ValueError(msg)
def closed():
    for f in P('/proc').glob('[0-9]*/comm'):
        try:
            if f.stat().st_uid==os.getuid() and f.read_text(errors='replace').strip()=='steam':
                raise ValueError('请在桌面模式选择 Steam → 退出 Steam，等几秒后重新运行。')
        except OSError: pass

def parse(data):
    if not data:return {b'shortcuts':(0,{})}
    i=0
    def take(n):
        nonlocal i
        check(i+n<=len(data),'Steam 快捷方式文件不完整')
        v=data[i:i+n];i+=n;return v
    def string():
        end=data.find(b'\0',i)
        check(end>=0,'Steam 字符串损坏')
        return take(end-i+1)[:-1]
    def read(level):
        check(level<32,'VDF 嵌套过深')
        obj={};seen=set()
        while True:
            kind=take(1)[0]
            if kind==8:return obj
            key=string()
            check(key.lower() not in seen,'VDF 出现重复字段')
            seen.add(key.lower())
            if kind==0:v=read(level+1)
            elif kind==1:v=string()
            elif kind in (2,3,4,6):v=take(4)
            elif kind in (7,10):v=take(8)
            else:raise ValueError('未知 VDF 类型 '+str(kind))
            obj[key]=(kind,v)
    result=read(0)
    check(i==len(data),'VDF 尾部异常')
    return result
def encode(obj):
    pieces=[]
    for key,(t,v) in obj.items():
        pieces.extend((bytes([t]),key,b'\0',encode(v) if t==0 else v))
        if t==1:pieces.append(b'\0')
    return b''.join(pieces)+b'\x08'
def get(obj,k):
    return next((v for key,v in obj.items() if key.lower()==k.lower()),(None,None))
def text(obj,k):
    t,v=get(obj,k)
    return v.decode(errors='replace') if t==1 else ''
def setkey(obj,k,v):
    obj[next((key for key in obj if key.lower()==k.lower()),k)]=v
def num(n):return (2,struct.pack('<I',n))
def string(s):return (1,s.encode())
def account():
    root=next(((home/d).resolve() for d in ('.local/share/Steam','.steam/root','.steam/steam') if (home/d/'userdata').is_dir()),None)
    check(root,'未找到 SteamOS 原生 Steam 的 userdata 目录')
    configs={p.name:p/'config' for p in (root/'userdata').iterdir() if p.name.isdigit() and int(p.name)>0 and (p/'config').is_dir()}
    if len(sys.argv)>1:
        check(len(sys.argv)==2 and sys.argv[1] in configs,'请指定有效的 Steam userdata 账号编号')
        return configs[sys.argv[1]]
    if len(configs)==1:return next(iter(configs.values()))
    login=root/'config/loginusers.vdf'
    if login.exists():
        recent=[str(int(k)&0xffffffff) for k,v in re.findall(r'"(\d{17})"\s*\{([^{}]*)\}',login.read_text(errors='ignore')) if re.search(r'"MostRecent"\s*"1"',v,re.I)]
        if len(recent)==1 and recent[0] in configs:return configs[recent[0]]
    raise ValueError('无法确定当前账号。请在命令最后加空格和账号编号，可选 '+', '.join(configs))

LAST=home/'.local/share/PV-LG-R4'
LASTDROP=DROP.with_name('85-pv-lg-r4.conf')
PREV=home/'.local/share/PV-LG-R3'
PREVDROP=DROP.with_name('85-pv-lg-r3.conf')
OLD=home/'.local/share/PV-LG-R2'
OLDDROP=DROP.with_name('85-pv-lg-r2.conf')
FIFTH=home/'.local/share/PV-LG-R5'
FIFTHDROP=DROP.with_name('85-pv-lg-r5.conf')
TITLE='LG 副屏桌面'
RUNTIME=['icons.py','appearance.py','lib/libseat.so.1','check','controls','desk-check','session.py','secondary.py','support.py','Desktop.sh','viewfix.py',*viewfix.FILES]
def report(msg):
    print(msg,flush=True)
    log(msg)

def update_vdf(old,delete):
    root=parse(old);kind,items=get(root,b'shortcuts')
    check(kind==0,'异常 Steam 配置')
    target='"'+str(BASE/'Desktop.sh')+'"'
    keep=[];found=False
    for k,(kind,e) in items.items():
        check(kind==0 and k.isdigit(),'未知快捷方式格式')
        exe=text(e,b'Exe').strip().strip('"')
        # Update only the dedicated R2/R3/R4/R5/R6.6 paths. Leave arbitrary Google Chrome entries intact.
        if exe in (str(BASE/'Desktop.sh'),str(OLD/'Chrome.sh'),str(PREV/'Chrome.sh'),str(LAST/'Chrome.sh'),str(FIFTH/'Chrome.sh')):
            if found and not delete: raise ValueError('存在多个 LG 专用快捷方式，请先整理重复项')
            found=True
            if delete: continue
            setkey(e,b'Exe',string(target))
            setkey(e,b'StartDir',string('"'+str(BASE)+'"'))
            setkey(e,b'AppName',string(TITLE))
            setkey(e,b'LaunchOptions',string(''))
        keep.append(e)
    if not found and delete: return old
    if not found:
        appid=zlib.crc32((target+TITLE).encode())|0x80000000
        check(all(get(e,b'appid')!=num(appid) for e in keep),'快捷方式编号冲突')
        e={b'appid':num(appid),b'AppName':string(TITLE),b'Exe':string(target),b'StartDir':string('"'+str(BASE)+'"'),b'tags':(0,{})}
        for key in (b'icon',b'ShortcutPath',b'LaunchOptions',b'DevkitGameID',b'FlatpakAppID'):e[key]=string('')
        for key in (b'IsHidden',b'AllowDesktopConfig',b'AllowOverlay',b'OpenVR',b'Devkit',b'DevkitOverrideAppID',b'LastPlayTime'):e[key]=num(int(key==b'AllowDesktopConfig'))
        keep.append(e)
    setkey(root,b'shortcuts',(0,{str(i).encode():(0,e) for i,e in enumerate(keep)}))
    data=encode(root);check(parse(data)==root,'VDF 校验失败')
    return data

def shortcut(delete=False):
    closed();cfg=account();path=cfg/'shortcuts.vdf'
    check(not path.is_symlink(),'快捷方式文件路径异常')
    old=path.read_bytes() if path.exists() else b''
    data=update_vdf(old,delete)
    if old==data: return None
    closed();check(old==(path.read_bytes() if path.exists() else b''),'快捷方式文件已变化')
    if old:atomic(cfg/'shortcuts.vdf.LG.bak',old,0o600)
    atomic(path,data)
    return path,old,data

def reload():
    check(run('systemctl','--user','daemon-reload',timeout=20).returncode==0,'用户服务未能重载')

def owned():
    for path,prefix in ((OLDDROP,'# PV-LG-R2\n'),(PREVDROP,'# PV-LG-R3\n'),(LASTDROP,'# PV-LG-R4\n'),(FIFTHDROP,'# PV-LG-R5\n'),(DROP,'# PV-LG-R6\n')):
        check(not path.is_symlink() and (not path.exists() or path.read_text().startswith(prefix)),'已存在其他用户启动配置，未覆盖')
    check(not FIFTH.is_symlink() and not LAST.is_symlink() and not PREV.is_symlink() and not OLD.is_symlink(),'旧安装路径异常')

def cancel():
    owned()
    for f in (FLAG,BASE/icons.PLAN,OLD/'armed',OLDDROP,PREV/'armed',PREVDROP,LAST/'armed',LASTDROP,FIFTH/'armed',FIFTHDROP,DROP): f.unlink(missing_ok=True)
    reload()

def service_prop(name):
    q=run('systemctl','--user','show',UNIT,'-p',name,'--value')
    require(q.returncode==0,'无法查询游戏模式服务')
    return q.stdout.strip()

def has_stock(execstart):
    return bool(re.search(r'\bpath='+re.escape(str(STOCK))+r'\s*;',execstart) and
                re.search(r'argv\[\]='+re.escape(str(STOCK))+r'\s*;',execstart) and
                execstart.count('argv[]=')==1)

def service_check():
    owned()
    state=service_prop('ActiveState')
    require(state in ('inactive','failed'),'游戏模式仍在运行，请回到 KDE 桌面')
    path=service_prop('ExecStart')
    # A consumed trial removes its drop-in, but the user manager may still
    # cache the previous command until a reload or reboot.
    if not DROP.exists() and str(BASE/'session.py') in path and str(BASE/'trial-session') in path:
        reload()
        path=service_prop('ExecStart')
    known=(str(BASE/'session.py') in path and DROP.is_file() and DROP.read_text()==session.drop_text())
    prior=(PREVDROP.is_file() and PREVDROP.read_text().startswith('# PV-LG-R3\n')
           and str(PREV/'session.py') in path and str(PREV/'trial-session') in path)
    prior=prior or (LASTDROP.is_file() and LASTDROP.read_text().startswith('# PV-LG-R4\n')
           and str(LAST/'session.py') in path and str(LAST/'trial-session') in path)
    prior=prior or (FIFTHDROP.is_file() and FIFTHDROP.read_text().startswith('# PV-LG-R5\n')
           and str(FIFTH/'session.py') in path and str(FIFTH/'trial-session') in path)
    require(has_stock(path) or known or prior,'游戏模式实际的启动项与上次记录不同，未覆盖其他启动器')
    report('已核对 gamescope-session.service 的实际启动命令')

def manifest():
    listing=(HERE/'SHA256SUMS').read_text().splitlines()
    sums={}
    for line in listing:
        sha,name=line.split('  ',1)
        check(re.fullmatch('[0-9a-f]{64}',sha) and name not in sums and not P(name).is_absolute()
                and '..' not in P(name).parts,'校验表异常')
        sums[name]=sha
    for name in RUNTIME+['Install.sh','setup.py']:
        f=HERE/name
        check(not f.is_symlink() and f.is_file() and sums.get(name)==session.digest(f),'文件校验失败，请重新解压 '+name)

def desktop():
    require(not any(k in os.environ for k in ('PV6_INNER','PV6_OUTER','PV6_NORMAL_CONFIG')) and
            not os.getenv('WAYLAND_DISPLAY','').startswith('wayland-pv-lg6-') and
            not P(os.getenv('XDG_CONFIG_HOME') or home/'.config').resolve().is_relative_to(BASE.resolve()),
            '请先从主屏 Steam 菜单返回普通 KDE 桌面，再安装或修复图标')
    desk=' '.join(os.getenv(k,'') for k in ('XDG_CURRENT_DESKTOP','XDG_SESSION_DESKTOP','DESKTOP_SESSION')).lower()
    require('kde' in desk or 'plasma' in desk,'请在 SteamOS 的 KDE 桌面模式下运行')
    require(re.fullmatch('/home/[a-zA-Z0-9_-]+',str(home)),'本版需要标准的 SteamOS 用户主目录')
    require(GS.is_file() and STOCK.is_file(),'系统启动文件未找到')
    version=run(GS,'--version')
    vers=re.search(r'gamescope(?: version)?\s+v?([0-9.]+)',version.stdout+version.stderr)
    report('Gamescope '+(vers[1] if vers else '版本无法识别'))
    require(vers and vers[1]=='3.17.2','Gamescope 与双屏报告的版本不同，请保留日志')
    require(session.digest(GS)=='4830a74f470e9589f4918731169401927e371ed9142a53c5d8f6fc59e3675984' and
            session.digest(STOCK)=='e1499b725efd8afcf5693b5dc240d7311d2bbc389b92df1bb9eea8dd5688d23e',
            '系统构建与 3.10.3 实测版本不符，保留系统会话。')
    for port in ('DP-1','HDMI-A-1'):
        p=P('/sys/class/drm')/(s.CARD+'-'+port)
        require((p/'status').read_text().strip()=='connected',port+' 未连接')
        if port=='HDMI-A-1': require('2560x1080' in (p/'modes').read_text(),'副屏未提供 2560×1080 模式')
    require((P('/sys/class/drm')/s.CARD/'device/device').read_text().strip()=='0x73a5','显卡与双屏报告不一致')
    require((P('/sys/class/drm')/s.CARD/'device/vendor').read_text().strip()=='0x1002','未识别到预期的 AMD 显卡')
    for tool in ('kwin_wayland','plasmashell','dbus-run-session','dolphin','Xwayland'):
        require(shutil.which(tool),'SteamOS 缺少 '+tool)
    try:
        q=run('/usr/bin/plasmashell','--version',timeout=3)
        match=re.search(r'plasmashell\s+([0-9.]+)',q.stdout+q.stderr,re.I)
        if match:log('Host Plasma version='+match[1])
    except (OSError,subprocess.TimeoutExpired):pass
    secondary.kwin_args(':1','wayland-pv-check',secondary.kwin_help())
    helpresult=run(GS,'--help')
    flags=helpresult.stdout+helpresult.stderr
    for flag in ('--ready-fd','--backend','--mouse-sensitivity','--xwayland-count','--force-windows-fullscreen','--prefer-output','--disable-layers','--force-composition','--expose-wayland'):
        require(flag in flags,'Gamescope 缺少参数 '+flag)
    service_check()
    report('已检查 AMD 双屏、Gamescope、KWin 和 Plasma，未启动用户应用')

def stage_files(d):
    for sub in ('lib','bin'): s.private(d/sub)
    for n in RUNTIME:
        atomic(d/n,(HERE/n).read_bytes(),0o700 if n in ('check','controls','desk-check','Desktop.sh') else 0o600)
    atomic(d/'trial-session',session.make_trial(STOCK.read_text()),0o700)
    require(run('/usr/bin/bash','-n',d/'trial-session').returncode==0,'游戏模式启动脚本语法检查失败')
    copy=d/'bin/gamescope'
    atomic(copy,GS.read_bytes(),0o700)
    require(session.digest(copy)==session.digest(GS) and 'security.capability' not in os.listxattr(copy),'用户副本校验失败')
    env=session.graphics_env(os.environ,d)
    env.pop('PV_LG_HELPER',None)
    result=run('ldd',copy,env=env)
    require(result.returncode==0 and 'not found' not in result.stdout and
          str(d/'lib/libseat.so.1') in result.stdout,'Gamescope 无法使用本地显示库')
    result=run(copy,'--version',env=env)
    require('3.17.2' in result.stdout+result.stderr,'用户目录内的 Gamescope 运行检查失败')
    report('独立的普通用户 Gamescope 副本和显示库检查通过')
    for n in ('check','controls'):
        deps=run('ldd',d/n)
        missing=re.findall(r'([\w.\-]+) => not found',deps.stdout)
        require(deps.returncode==0 and 'not found' not in deps.stdout,n+' 缺少组件 '+' '.join(missing))
    for n in ('check','controls'): require(run(d/n,'--test').returncode==0,n+' 测试失败')
    report('独立 HDMI 租约和键鼠程序已就绪，实际显示在进入游戏模式后启动')

def install(d,persistent=False,restore=False,mouse=None):
    cfg=account()
    path=cfg/'shortcuts.vdf'
    check(not path.is_symlink(),'快捷方式文件路径异常')
    original=path.read_bytes() if path.exists() else b''
    needs_change=update_vdf(original,False)!=original
    if needs_change:closed()
    cancel()
    require(has_stock(service_prop('ExecStart')),'原始服务启动命令与记录不一致，双屏启动已取消')
    s.private(BASE)
    for sub in ('lib','bin'): s.private(BASE/sub)
    for n in RUNTIME+['trial-session','bin/gamescope']:
        f=d/n
        atomic(BASE/n,f.read_bytes(),f.stat().st_mode&0o700)
    appearance.save_source(BASE,os.environ)
    if mouse is not None:
        check(10<=mouse<=100,'鼠标百分比范围为 10 至 100')
        atomic(BASE/'game-mouse-percent',(str(mouse)+'\n').encode())
    (RUN/'starting').unlink(missing_ok=True)
    changed=None
    try:
        DROP.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
        atomic(DROP,session.drop_text().encode())
        reload()
        cmd=service_prop('ExecStart')
        require(str(BASE/'session.py') in cmd and '--prepare' in cmd and str(BASE/'trial-session') in cmd and
                str(DROP) in service_prop('DropInPaths'),'用户服务未实际采用 R6.6 启动项，双屏启动已取消')
        report('已在用户服务中回读到 R6.6 完整启动路径')
        report('游戏模式鼠标速度为原来的 '+str(session.mouse_percent())+'%。普通桌面鼠标速度保持不变。')
        report('短按 Scroll Lock 切换键鼠。主屏上方绿条表示正在操作 LG。')
        if needs_change:changed=shortcut()
        else:
            check(not path.is_symlink() and path.is_file(),'Steam 快捷方式文件已变化，已取消启动')
            now=path.read_bytes()
            check(update_vdf(now,False)==now,'LG 库入口已变化，请退出 Steam 后重新运行')
            report('已识别现有 LG 库入口，未改写 Steam 快捷方式。')
        atomic(FLAG,json.dumps(dict(session.stamp(),persistent=persistent)).encode())
    except BaseException:
        try: cancel()
        finally:
            if changed:
                path,old,data=changed
                if path.is_file() and path.read_bytes()==data:
                    if old:atomic(path,old)
                    else:path.unlink()
        raise
    normal,_=appearance.source(BASE,os.environ)
    profile=appearance.reported_mouse_profile(normal)
    log('Host pointer profile for -0.85='+profile)
    if mouse==15 and profile!='flat':
        report('未确认桌面使用平坦加速曲线。游戏模式固定 15% 为近似值。')
    try:
        folder=appearance.restore_lg(BASE,normal,s.private(BASE/'desktop-config'))
        if folder:report('LG 已设置为 KDE 原生桌面位置，使用原有的桌面文件和应用名称。')
        else:report('未找到普通桌面目录，LG 将使用 KDE 桌面位置。')
    except Exception as e:report('LG 桌面配置未能更新 '+s.reason(e))
    if restore:
        icons.audit(BASE,'before',live=False)
        try:
            report(icons.request(BASE,'repair' if restore is True else restore))
            report('原配置备份位于 '+str(BASE/'icon-backups'))
            if restore is True or restore=='repair':
                viewfix.deploy(persistent)
                report('检查普通桌面 DP-1 的图标视图，通常需要 1 至 12 秒。')
                if persistent:report('返回普通 KDE 时也会进行一次检查。可用 --stop-view-check 关闭。')
                report(viewfix.check())
            else:viewfix.remove()
        except Exception as e:report('普通桌面恢复未完成 '+s.reason(e))
    elif not persistent:
        try:viewfix.remove()
        except Exception as e:report('保留现有登录项 '+s.reason(e))
    report('安装完成。请从普通桌面或 Dolphin 的桌面目录进入游戏模式。')
    report('每次进入游戏模式均会启动双屏，重启后继续生效。' if persistent else '本次开机可多次进出游戏模式，重启后恢复系统启动方式。')
    report('在 LG 上只需按 Scroll Lock 切回主屏。请勿在 LG 点击“返回游戏模式”。')
    report('副屏桌面会自动启动。F6 打开应用列表，Steam 库的“LG 副屏桌面”提供备用控制。')

def handoff():
    dest=s.export(HERE)
    print('双屏日志',dest or LOG,flush=True)
    return dest

def main():
    os.umask(0o077)
    check(not LOG.is_symlink() and not BASE.is_symlink() and os.getuid()!=0,'请用普通用户运行并检查主目录')
    if sys.argv[1:]==['--stop-view-check']:
        check(viewfix.ordinary(),'请在普通 KDE 桌面执行')
        viewfix.remove()
        report('已停用本版的普通桌面图标检查。双屏与鼠标设置不变。')
        return
    mouse=None
    opt=[v for v in sys.argv[1:] if v.startswith('--mouse=')]
    if opt:
        check(len(opt)==1,'请只给一个鼠标倍率')
        value=opt[0].partition('=')[2]
        check(re.fullmatch(r'[1-9][0-9]|100',value),'请用 10 至 100 的整数百分比，例如 bash Install.sh --mouse=55')
        mouse=int(value)
        sys.argv.remove(opt[0])
    if mouse is not None and len(sys.argv)==1:
        manifest()
        check(FLAG.is_file() and (BASE/'session.py').is_file() and
              session.digest(BASE/'session.py')==session.digest(HERE/'session.py'),'请先安装并启用 R6.6')
        s.private(BASE)
        atomic(BASE/'game-mouse-percent',(value+'\n').encode('ascii'))
        check(session.mouse_percent()==int(value),'游戏模式鼠标速度保存失败')
        report('下次进入游戏模式时鼠标速度为原来的 '+value+'%。普通桌面不变。')
        return
    opts={'--restore-icons':'repair','--mirror-icons':'mirror','--unmirror-icons':'unmirror'}
    flags=[x for x in sys.argv[1:] if x in opts]
    check(len(flags)<2,'请仅选择一种图标恢复模式')
    restore=opts.get(flags[0]) if flags else False
    if flags:sys.argv.remove(flags[0])
    action=sys.argv.pop(1) if len(sys.argv)>1 and sys.argv[1].startswith('--') else 'install'
    check(action in ('install','--persist','--check','--export','--reset','--remove'),'不支持此参数')
    check(not restore or action in ('install','--persist'),'图标恢复只与安装或更新同时使用')
    check(mouse is None or action in ('install','--persist'),'该操作不能同时修改鼠标倍率')
    if action=='--export':
        check(LOG.is_file(),'尚未生成 R6.6 日志')
        if 'PV6_INNER' not in os.environ and 'PV6_OUTER' not in os.environ:
            icons.audit(BASE,'export',live=True)
        if not handoff(): sys.exit(1)
        return
    if action in ('--reset','--remove'):
        if action=='--remove': closed()
        cancel()
        viewfix.remove()
        if action=='--remove': shortcut(True)
        report('已停用双屏自动启动。'+('已移除 LG 专用快捷方式。' if action=='--remove' else '')+'保留安装文件、日志和用户应用数据。')
        handoff();return
    if not LOG.exists(): atomic(LOG,b'PV-LG-R6.6\n')
    log('--- R6.6 '+time.strftime('%Y-%m-%d')+' '+action+' ---')
    manifest()
    report('R6.6 执行文件校验通过')
    s.status()
    desktop()
    s.private(RUN)
    parent=BASE.parent
    parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=parent,prefix='.lg-stage-') as td:
        d=P(td)
        stage_files(d)
        if action in ('install','--persist'):install(d,persistent=action=='--persist',restore=restore,mouse=mouse)
        else:report('预检通过，未更改启动方式。')
    handoff()

if __name__=='__main__':
    try: main()
    except Exception as e:
        if not LOG.is_symlink() and os.getuid()!=0:
            report('停止 '+s.reason(e))
            handoff()
        else: print('停止，请勿使用 sudo。')
        sys.exit(1)
