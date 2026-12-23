#!/usr/bin/env bash
# PV-Export 1.0 — local, offline SteamOS inventory for PengVIn
set -eu
umask 077
export PATH=/usr/bin:/bin
unset LD_PRELOAD LD_LIBRARY_PATH LD_AUDIT PYTHONHOME PYTHONPATH
if [[ ! -t 0 && -x /usr/bin/konsole && -n "${WAYLAND_DISPLAY:-}" && -z "${PV_EXPORT_TERM:-}" ]]; then
  export PV_EXPORT_TERM=1
  exec /usr/bin/konsole --hold -e /usr/bin/bash "$(readlink -f -- "$0")"
fi
exec /usr/bin/python3 -I -B -u - <<'PV_EXPORT_PY'
import os,sys,stat,zipfile,hashlib,json,re,subprocess as sp,tempfile,datetime,struct,configparser
from pathlib import Path as P
try:import tomllib
except ImportError:sys.exit('需要 SteamOS 自带的 Python 3.11 或更高版本。')
H=P.home()
U=os.getuid()
if U==0 or U!=os.geteuid() or H.resolve()!=H or H.stat().st_uid!=U or not str(H).startswith('/home/'):
    sys.exit('请在 SteamOS 中用普通用户运行，不用 sudo。')
S=H/'.local/share'; C=H/'.config';PV=S/'PengVIn';N=PV/'native-r3';LG=S/'PV-LG-R6';CP=S/'PV-Capture';IM=S/'DeckPinyin';O=H/'pv_logs'
if not any((d.is_dir() and d.resolve()==d) for d in (LG,N,CP)):
    sys.exit('当前用户未检测到 PV Native、双屏或采集组件，请确认在 SteamOS 主机执行。')
O.mkdir(mode=0o700,exist_ok=True)
if O.resolve()!=O or O.stat().st_uid!=U or O.stat().st_dev!=H.stat().st_dev or O.is_mount() or O.stat().st_mode&0o077:
    sys.exit('pv_logs 应为主目录内权限 700 的本地目录。已停止，没有修改权限。')
T=O/'PV-Export.zip'
if os.path.lexists(T):
    st=T.lstat()
    if not stat.S_ISREG(st.st_mode) or st.st_uid!=U or st.st_nlink!=1 or not zipfile.is_zipfile(T):
        sys.exit('同名文件异常，未覆盖。')
    with zipfile.ZipFile(T) as z:
        if z.comment!=b'PV-Export-v1':sys.exit('同名 ZIP 并非本工具生成，请先移走。')
M={'format':'PV-Export-v1','time':datetime.datetime.now().astimezone().isoformat(timespec='seconds'),'kernel':os.uname().release,'arch':os.uname().machine,'files':{},'skipped':{},'missing':[]}
F=M['files'];skip=M['skipped'];total=0
def rel(p):return 'home/'+str(p.relative_to(H)) if p.is_relative_to(H) else 'system/'+str(p).lstrip('/')
def digest(b):return hashlib.sha256(b).hexdigest()
def raw(p,limit=2097152):
    try:
        # Never follow directory symlinks or open devices, mounted Windows data or pipes.
        base=H if p.is_relative_to(H) else P('/usr/lib') if p==P('/usr/lib/os-release') else P('/etc')
        if not p.is_relative_to(base) or '..' in p.parts:return None
        d=base
        for name in p.relative_to(base).parts[:-1]:
            d=d/name
            if d.is_symlink() or d.stat().st_dev!=base.stat().st_dev or d.is_mount():return None
        s=p.lstat()
        if not stat.S_ISREG(s.st_mode) or s.st_uid not in (0,U) or s.st_dev!=base.stat().st_dev or s.st_size>limit:return None
        with os.fdopen(os.open(p,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK),'rb') as h:
            old=os.fstat(h.fileno())
            if not os.path.samestat(old,s):return None
            b=h.read(limit+1)
            if len(b)!=s.st_size or os.fstat(h.fileno()).st_mtime_ns!=s.st_mtime_ns:return None
            return b
    except (OSError,ValueError,RuntimeError):return None
def children(d,pattern='*'):
    try:
        if d.resolve()!=d or not d.is_relative_to(H) or d.stat().st_dev!=H.stat().st_dev or d.is_mount():return []
        return sorted(p for p in d.glob(pattern) if not p.is_symlink() and re.fullmatch(r'[a-zA-Z0-9._+@ -]{1,110}',p.name))
    except (OSError,RuntimeError):return []
def emit(name,b):
    global total
    if name in F:return
    if total+len(b)>100*1024**2:
        skip[name]='archive size limit';return
    Z.writestr(name,b);total+=len(b)
def js(n,o):emit(n,json.dumps(o,ensure_ascii=False,indent=2,sort_keys=True).encode())
secret=re.compile(r"""(?im)(?:-----BEGIN [^\n]*PRIVATE KEY-----|(?:github_pat_|gh[pousr]_|sk-)[\w-]{16,}|(?:https?|ssh)://[^/\s]+:[^/\s]+@|(?:authorization\s*[:=]\s*['"]?bearer\s+|(?:password|passwd|token|api[_-]?key|secret|cookie|access[_-]?key|refresh[_-]?token)\s*['"]?\s*[:=]\s*['"]?)[A-Za-z0-9_+./=-]{8,})""")
verified_source=['21db4ad39aaf5f372097d9a8819f4a1f93db62799a6c428e5b2b2ef57ad374d3', '083b46c0091fdd162a47221574bd2e532f0952dffeb5138cdcfc72b55d12c441', 'd6ad3140facc009438d55118c15a3c362570871dd83271f5cf5af8dcd75065ba']
verified_source.append("803802a14abbf451292cb9a8d541dc62c971322fa51e8d9c2dbdde2532c52d69")
def collect(p,kind='text',required=False):
    name=rel(p)
    if name in F:return
    if not os.path.lexists(p):
        if required:M['missing'].append(name)
        return
    b=raw(p,33554432 if kind in ('bin','hash') else 3145728)
    if b is None:skip[name]='unsafe path, changed, unreadable or too large';return
    info={'sha256':digest(b),'size':len(b),'mode':oct(p.lstat().st_mode&0o777),'payload':'hash only'}
    if kind=='bin' and not b.startswith(b'\x7fELF'):kind='text'
    if kind=='text':
        try:s=b.decode('utf8')
        except UnicodeError:s=None
        if s is None or '\x00' in s or (secret.search(s) and info['sha256'] not in verified_source):
            skip[name]='binary or potential private value';kind='hash'
        else:
            s=re.sub(r'(?i)(/userdata/)\d+/',r'\1ACCOUNT/',s)
            s=re.sub(r'(?i)(/dev/disk/by-uuid/|\bUUID=)[a-f0-9-]+',r'\1VOLUME_ID',s)
            if p.name.endswith(('.mount','.automount','.service','.conf')):
                s=re.sub(r'(?i)(by(?:\\x2d|-)uuid-)[a-f0-9-]+',lambda m:m[1]+'VOLUME_ID',s)
                s=re.sub(r'(?im)^Environment=.*$', '# Environment omitted',s)
            if p.suffix=='.desktop':
                s='\n'.join(l for l in s.splitlines() if l.startswith(('[Desktop Entry]','Type=','Name=','Exec=','TryExec=','Terminal=','Categories=','Icon=','X-KDE-Wayland-VirtualKeyboard=')))+'\n'
            b=s.encode()
    if kind!='hash':
        emit(name,b)
        if name not in skip:info.update(payload='file' if digest(b)==info['sha256'] else 'filtered',stored_sha256=digest(b))
    F[name]=info
def files(d,names,kind='text',required=False):
    for n in names.split():collect(d/n,kind,required)
def parse(p,fmt='json'):
    try:
        b=raw(p)
        if not b:return {}
        v=(json.loads(b) if fmt=='json' else tomllib.loads(b.decode()))
        return v if isinstance(v,dict) else {}
    except Exception:return {}
def compact(v):
    return isinstance(v,(bool,int,float)) or (isinstance(v,str) and bool(re.fullmatch(r'[\w .,:+()@%-]{1,72}',v)))
def subset(d,keys):
    return {k:v for k,v in d.items() if k in keys and compact(v)} if isinstance(d,dict) else {}
def run(args):
    try:
        q=sp.run(args,cwd=H,stdin=sp.DEVNULL,stdout=sp.PIPE,stderr=sp.DEVNULL,env={'PATH':'/usr/bin:/bin','HOME':str(H),'LC_ALL':'C'},timeout=6)
        return q.stdout.decode('utf8','replace').splitlines()[:100]
    except (OSError,sp.TimeoutExpired):return []
def steam():
    result=[]
    for user in children(S/'Steam/userdata'):
        if not user.name.isdigit():continue
        b=raw(user/'config/shortcuts.vdf',16777216)
        if not b:continue
        i=0
        def string():
            nonlocal i
            j=b.index(0,i);v=b[i:j].decode('utf8','replace');i=j+1;return v
        def obj(depth=0):
            nonlocal i
            if depth>10:raise ValueError()
            o={}
            while i<len(b):
                t=b[i];i+=1
                if t in (8,11):return o
                key=string().lower()
                if t==0:o[key]=obj(depth+1)
                elif t==1:o[key]=string()
                elif t in (2,3,4,6,7,10):i+=8 if t in (7,10) else 4
                else:raise ValueError()
            raise ValueError()
        try:
            for v in obj().get('shortcuts',{}).values():
                if not isinstance(v,dict):continue
                exe=str(v.get('exe','')).strip('" ')
                opts=str(v.get('launchoptions',''))
                nm=str(v.get('appname',''))
                if not re.search(r'PengVIn|PV-LG-R6|PV-Capture|/native-r3/|Grand Theft Auto VI|^PV[ -]',exe+' '+opts,re.I) and not re.match('Grand Theft Auto VI$|^PV[ -]|^PengVIn',nm,re.I):continue
                row={'name':nm if re.fullmatch(r'Grand Theft Auto VI|(?:PV|PengVIn)[\w .()\-·]{0,65}',nm,re.I) else 'PV'}
                for key in ('exe','startdir','launchoptions'):
                    val=str(v.get(key,'')).replace(str(H),'~')
                    if re.fullmatch(r"""["' ~/A-Za-z0-9._%-]*""",val) and not secret.search(val) and (' ' not in val.strip('" ') or key!='launchoptions' or len(val)<240) and not re.search(r'(?i)password|user(data|name)|secret|token|cookie|auth|key=|login|[0-9]{12,}',val):
                        if key!='launchoptions' or not val.strip() or re.fullmatch(r"""(?:["' ]*(?:%command%|(?:~|/home/deck)/\.local/share/(?:PengVIn/native-r3|PV-LG-R6)/[\w.\-/]+|--(?:run|native|standalone))["' ]*)*""",val):row[key]=val;continue
                    row[key]='[omitted]'
                result.append(row)
        except (ValueError,IndexError,AttributeError,RecursionError):M['steam_parse_error']=True
    return result
def export():
    print('[1/6] 核对 SteamOS、软件包、官方 PV 与容器')
    sysinfo=raw(P('/etc/os-release')) or raw(P('/usr/lib/os-release'))
    if sysinfo:M['os']=[l for l in sysinfo.decode(errors='replace').splitlines() if l.startswith(('NAME=','VERSION_ID=','BUILD_ID='))]
    packages='gamescope linux-neptune-611 steam steamdeck-kde-presets plasma-workspace kwin xorg-xwayland pipewire pipewire-pulse wireplumber flatpak podman distrobox libxcb mesa vulkan-radeon lib32-vulkan-radeon python obs-studio google-chrome chromium fcitx5 xdg-desktop-portal xdg-desktop-portal-kde'.split()
    M['packages']=run(['/usr/bin/pacman','-Q',*packages])
    M['flatpak']=[l for l in run(['/usr/bin/flatpak','list','--app','--columns=application,version']) if l.split('\t')[0] in ('com.google.Chrome','org.chromium.Chromium','com.obsproject.Studio','org.fcitx.Fcitx5')]
    M['tools']={x:(P('/usr/bin')/x).is_file() for x in ('pw-dump','pw-loopback','pw-link','kdialog','distrobox','podman','flatpak')}
    M['current']='unresolved'
    try:
        d=(PV/'current').resolve(strict=True)
        if d.parent==PV/'versions' and re.fullmatch('[a-zA-Z0-9._-]{1,80}',d.name):
            M['current']=d.name;M['core_present']=(d/'pengvin').is_file()
    except (OSError,RuntimeError):pass
    M['container']={'name':'pengvin-steamos','status':'no matching local metadata'}
    try:
        rows=json.loads(raw(S/'containers/storage/overlay-containers/containers.json',8388608) or b'[]')
        for row in rows:
            if isinstance(row,dict) and 'pengvin-steamos' in (row.get('names') or []):
                M['container']['status']='present'
                meta=json.loads(row.get('metadata','{}'))
                image=meta.get('image-name','')
                if re.fullmatch(r'[a-zA-Z0-9._:/-]{1,160}',image):M['container']['image']=image
    except Exception:pass
    print('[2/6] 提取原生启动入口、Steam 快捷方式与 HDR')
    files(N,'launch.sh launch-r4.sh pv-r4.py',required=True)
    files(N,'check.sh launch-r3.sh')
    src=raw(N/'pv-r4.py') or b''
    m=re.search(rb"(?m)^layer_dir\s*=\s*base\s*/\s*['\"](x71qn-r[0-9.]+)['\"]",src)
    if m:
        D=N/m[1].decode();M['hdr_layer']=D.name
        files(D,'X71QN.json recorder.py scene_probe.py')
        files(D,'pv-preview libX71QN.so pv-shot','bin',True)
        files(D,'libjpegxr.so.0 libjxrglue.so.0','hash')
    else:M['missing'].append('active HDR layer')
    M['steam_shortcuts']=steam()
    for d in (S/'applications',C/'autostart',H/'Desktop'):
        for p in children(d,'*.desktop'):
            if re.match(r'(?i)^(?:pv[-_ .]|pengvin|deckdesk|gamesub|deckpinyin|steamos-game-mouse)',p.name):
                collect(p)
    for d in (H/'.local/bin',S/'PengVIn-bootstrap'):
        for p in children(d):
            if re.fullmatch(r'(?i)(?:pv-|pengvin|deckdesk-|deckpinyin|steamos-game-mouse)[\w.-]*',p.name) and p.suffix in ('','.sh','.py'):collect(p)
    print('[3/6] 提取双屏、键鼠切换与采集')
    files(LG,'session.py secondary.py support.py Desktop.sh',required=True)
    files(LG,'appearance.py viewfix.py icons.py primary.json primary.xml primary.qml game-mouse-percent src/controls.c src/lease.c src/switch.h src/relative.h')
    files(LG,'controls check desk-check lib/libseat.so.1','bin')
    for key in ('session-start','trial-session','bin/gamescope'):collect(LG/key,'hash' if key=='bin/gamescope' else 'text')
    M['LG_checksums']={k:v for k,v in parse(LG/'armed').items() if re.fullmatch(r'[a-z_]{1,32}',k) and isinstance(v,str) and re.fullmatch('[a-f0-9]{64}',v)}
    collect(C/'systemd/user/gamescope-session.service.d/85-pv-lg-r6.conf',required=True)
    files(CP,'launch.py local.py window.py audio.py',required=True)
    files(CP,'screen.so wayland-preview','bin',True)
    files(CP,'screen.c relay')
    for file in ('capture.png','waiting.z'):collect(CP/file,'hash')
    M['capture_profile']='isolated' if b'--user-data-dir=' in (raw(CP/'launch.py') or b'') else ('default' if raw(CP/'launch.py') else 'unknown')
    print('[4/6] 提取 GameSub、模组与筛选后的画面设置')
    for name in ('GameSubPV','HardwareMonitor','XboxTriggers','PVKeys','PV-Keys'):
        d=PV/'mods'/name
        if not d.is_dir() or d.resolve()!=d:continue
        files(d,'mod.toml')
        for p in children(d):
            if p.suffix=='.so':collect(p,'bin')
            elif p.suffix in ('.py','.c','.h','.rs','.sh'):collect(p)
    gs=PV/'GameSub/program'
    for d in (gs,gs/'tools',gs/'src/gamesub_overlay',gs/'src',gs/'native'):
        for p in children(d):
            if p.suffix in ('.py','.sh','.c','.h','.cpp','.rs') and p.is_file():collect(p)
    files(gs,'.pv-gamesub pyproject.toml')
    settings=parse(C/'PengVIn/GameSub/settings.json')
    M['gamesub']=subset(settings,'enabled mix police_fast_scan police_in_process media_stereo_filter police_display_mode render_height offset_ms notice hud_opacity record display_mode subtitle_locale font_size language'.split())
    cfg=parse(C/'PengVIn/config.toml','toml')
    M['pv_settings']={}
    for key in ('display','audio','title','graphics','run'):
        v=cfg.get(key,{})
        if isinstance(v,dict):M['pv_settings'][key]={k:x for k,x in v.items() if re.fullmatch('[a-z_0-9]{1,55}',k) and compact(x) and not re.search(r'user|password|auth|login|token|secret|key|path|dir|game|cookie|server|account|client|session|proxy|url',k)}
    enabled=parse(PV/'mods/.pengvin/state.toml','toml').get('enabled',{})
    M['mod_enabled']={k:v for k,v in enabled.items() if k in ('GameSubPV','HardwareMonitor','XboxTriggers','PVKeys') and isinstance(v,bool)} if isinstance(enabled,dict) else {}
    print('[5/6] 提取输入法、Num Lock、系统服务和只读挂载规则')
    files(C,'plasma-workspace/env/91-deckdesk-pinyin.sh autostart/deckdesk-pinyin-fallback.desktop')
    for d in (IM,IM/'bin',IM/'tools',IM/'app/bin'):
        for p in children(d):
            if p.name in ('session-start','fcitx5-configtool','fcitx5-config-qt','tray-config','start','configure') or p.suffix in ('.sh','.py','.c','.cpp','.h'):collect(p)
            elif p.name in ('fcitx5','fcitx5-remote'):collect(p,'hash')
    for d in (C/'fcitx5',IM/'config/fcitx5',IM/'config',IM/'app/etc/xdg/fcitx5'):
        files(d,'config profile conf/pinyin.conf conf/keyboard.conf conf/quickphrase.conf conf/classicui.conf conf/waylandim.conf')
    for d in (C,LG/'desktop-config'):
        for fname in ('kwinrc','kcminputrc','kxkbrc'):
            b=raw(d/fname)
            if not b:continue
            lines=[];section=''
            for line in b.decode(errors='replace').splitlines():
                if line.startswith('['):section=line
                if re.fullmatch(r'\[(?:Keyboard|Wayland|Layout|Mouse|InputMethod)\]',section) and re.match(r'^(NumLock|InputMethod|VirtualKeyboardEnabled|ShowVirtualKeyboard|LayoutList|Options|XkbOptions|XkbLayout|Acceleration|MouseAcceleration)=',line) and not secret.search(line):
                    lines.append([section,line.replace(str(H),'~')[:240]])
            if lines:M.setdefault('desktop_settings',{})[rel(d/fname)]=lines
    files(P('/etc'),'deckdesk-win10.py systemd/system/deckdesk-win10-check.service systemd/system/run-media-deck-Windows10.mount systemd/system/run-media-deck-Windows10.automount')
    M['windows_mount']='not mounted'
    try:
        for l in P('/proc/self/mountinfo').read_text().splitlines():
            a=l.split()
            if a[4]=='/run/media/deck/Windows10':M['windows_mount']='ro' if 'ro' in a[5].split(',') else 'rw'
    except Exception:pass
    for priority in ('GameSubPV','HardwareMonitor'):
        if not (PV/'mods'/priority/'mod.toml').is_file():M['missing'].append(priority+'/mod.toml')
    if not M['steam_shortcuts']:M['missing'].append('Steam shortcut')
    print('[6/6] 写入清单并校验压缩包')
    js('manifest.json',M)
    emit('README.txt',('PV-Export 1.0 | private local snapshot, not for public upload.\nhome/ = ~/  system/etc/ = /etc/\nOnly allowlisted files. Missing or filtered items appear in manifest.json.\nNo game content, profile databases, raw logs, full Steam shortcuts, full containers or browser data.\nNot a restore image. Review and redact before distribution.\n').encode())
print('PV-Export 1.0  |  仅本机导出，无网络上传')
fd,tmp=tempfile.mkstemp(dir=O,prefix='.pv-export-',suffix='.tmp')
try:
    with os.fdopen(fd,'wb') as fp:
        with zipfile.ZipFile(fp,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=4) as Z:
            Z.comment=b'PV-Export-v1'
            export()
        fp.flush();os.fsync(fp.fileno())
    with zipfile.ZipFile(tmp) as z:
        if z.testzip() or 'manifest.json' not in z.namelist():raise ValueError('ZIP 校验失败')
        for n,i in F.items():
            if i.get('stored_sha256') and digest(z.read(n))!=i['stored_sha256']:raise ValueError('文件校验失败')
    os.replace(tmp,T)
    print('导出成功，校验通过。',T)
    print('已打包',sum('stored_sha256' in v for v in F.values()),'个文件，',round(T.stat().st_size/1048576,2),'MiB。')
    print('Windows10 挂载状态',M['windows_mount'],' | 采集浏览器配置',M['capture_profile'])
    print('未找到的重点项目',len(M['missing']),'，跳过',len(skip),'，Steam 快捷方式',len(M['steam_shortcuts']))
    if M['missing']:print('缺项已写入清单，仍可发送 ZIP。')
finally:
    P(tmp).unlink(missing_ok=True)
PV_EXPORT_PY
