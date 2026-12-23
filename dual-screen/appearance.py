"""Import the user's visual choices only. Never edit the ordinary desktop."""
import json,os,re,stat,subprocess
from pathlib import Path as P
import support as s

def save_source(base,env):
    config=P(env.get('XDG_CONFIG_HOME') or s.HOME/'.config')
    if not config.is_absolute():config=s.HOME/'.config'
    # Desktop mode may have different KDE defaults from Gamescope.
    roots=[d for d in env.get('XDG_CONFIG_DIRS','/etc/xdg').split(':') if d.startswith('/')]
    data={'config':str(config),'dirs':':'.join(roots) or '/etc/xdg'}
    data['pointer']=desktop_pointer(config,data['dirs'],env)
    s.atomic(base/'kde-source.json',json.dumps(data,ensure_ascii=False).encode('utf-8'))

def source(base,env):
    path=base/'kde-source.json'
    try:
        if path.is_symlink() or path.stat().st_size>16384:raise ValueError()
        data=json.loads(path.read_bytes())
        if not P(data['config']).is_absolute() or not isinstance(data['dirs'],str):raise ValueError()
        return P(data['config']),data['dirs']
    except (OSError,KeyError,ValueError,TypeError):
        p=P(env.get('XDG_CONFIG_HOME') or s.HOME/'.config')
        return (p if p.is_absolute() else s.HOME/'.config'),'/etc/xdg'

def contents(f):
    try:
        st=f.stat()
        if not stat.S_ISREG(st.st_mode) or st.st_size>4*1024*1024:return ''
        return f.read_text(encoding='utf-8-sig',errors='replace')
    except OSError:return ''

def visual(file,group,key):
    if file=='kdeglobals':
        if re.fullmatch(r'Colors:[A-Za-z]+|ColorEffects(?::|\]\[)(?:Disabled|Inactive)|WM',group):
            return bool(re.fullmatch(r'[A-Za-z0-9]+',key))
        return key in {
            'General':('ColorScheme','ColorSchemeHash','AccentColor','font','fixed','menuFont','smallestReadableFont',
                       'toolBarFont','XftAntialias','XftHintStyle','XftSubPixel','shadeSortColumn'),
            'KDE':('LookAndFeelPackage','widgetStyle','contrast','colorScheme','ShowIconsInMenuItems',
                   'SingleClick','AnimationDurationFactor'),
            'Icons':('Theme',),'Toolbar style':('ToolButtonStyle','ToolButtonStyleOtherToolbars')
        }.get(group,())
    if file=='plasmarc':
        return (group=='Theme' and key in ('name','useNativeWidgetStyle')) or (
            group=='Theme-plasma' and key=='name') or (group=='General' and key in ('accentColorFromWallpaper','accentColor'))
    return file=='kcminputrc' and group=='Mouse' and key in ('cursorTheme','cursorSize')

def settings(name,text):
    group='';result={}
    for line in text.splitlines():
        if line.startswith('[') and line.endswith(']'):
            group=line[1:-1]
            continue
        key,sep,value=line.partition('=')
        if sep and visual(name,group,key) and len(value)<16384 and '\0' not in value:
            result.setdefault(group,{})[key]=value
    return result

def desktop_pointer(normal,dirs,env):
    # Read only the two user preferences while the real KDE desktop is running.
    # Gamescope often exports a different theme and search path to its clients.
    info=settings('kcminputrc',contents(normal/'kcminputrc')).get('Mouse',{})
    defaults={}
    for root in reversed([P(d) for d in dirs.split(':') if d.startswith('/')]):
        defaults.update(settings('kcminputrc',contents(root/'kcminputrc')).get('Mouse',{}))
    theme=info.get('cursorTheme') or env.get('XCURSOR_THEME') or defaults.get('cursorTheme','')
    size=info.get('cursorSize') or env.get('XCURSOR_SIZE') or defaults.get('cursorSize','')
    return checked_pointer(theme,size)

def reported_mouse_profile(normal):
    # Identify only the speed reported for this setup. Never log device names.
    profiles=set()
    for block in re.split(r'(?m)(?=^\[)',contents(normal/'kcminputrc')):
        if not block.startswith('[Libinput]['):continue
        speed=re.search(r'(?m)^PointerAcceleration=(-?[0-9]+(?:\.[0-9]+)?)\s*$',block)
        if not speed or abs(float(speed[1])+.85)>.00001:continue
        profile=re.search(r'(?m)^PointerAccelerationProfile=([0-9]+)\s*$',block)
        profiles.add({'1':'flat','2':'adaptive','4':'custom'}.get(profile[1] if profile else '','unknown'))
    return next(iter(profiles)) if len(profiles)==1 else 'unknown'

def checked_pointer(theme,size):
    if (not isinstance(theme,str) or not re.fullmatch(r'[\w+.-][\w .+-]{0,95}',theme)
            or theme.startswith('.') or theme.lower() in ('default','steam','steamos','breeze_light')):
        theme='breeze_cursors'
    if not re.fullmatch(r'[0-9]{1,3}',str(size)) or not 8<=int(size)<=128:
        size=24
    return {'XCURSOR_THEME':theme,'XCURSOR_SIZE':str(int(size))}

def pointer_env(base):
    # Shared by outer Xwayland, nested KWin, Plasma and all application children.
    normal,dirs=source(base,{})
    f=base/'kde-source.json'
    try:
        if f.is_symlink() or f.stat().st_size>16384:raise ValueError()
        pref=json.loads(f.read_bytes()).get('pointer',{})
        if not isinstance(pref,dict):raise ValueError()
    except (OSError,ValueError,TypeError,AttributeError):pref={}
    return desktop_pointer(normal,dirs,pref)

def render(values):
    return ''.join('['+g+']\n'+''.join(k+'='+v+'\n' for k,v in props.items())+'\n'
                   for g,props in values.items() if props)

def sync_style(source,dirs,cfg):
    # Use effective desktop-mode defaults where a key is not set by the user.
    # Only visual fields are read, no autostart, KWin rules or monitor layouts.
    selected={}
    for name in ('kdeglobals','plasmarc','kcminputrc'):
        merged={}
        for d in [*reversed([P(v) for v in dirs.split(':') if v.startswith('/')]),source]:
            for group,items in settings(name,contents(d/name)).items():
                merged.setdefault(group,{}).update(items)
        selected[name]=merged
    # KDE distributors sometimes supply defaults via the Look & Feel package.
    tool=P('/usr/bin/kreadconfig6')
    if tool.is_file():
        env=dict(os.environ,XDG_CONFIG_HOME=str(source),XDG_CONFIG_DIRS=dirs)
        for name,g,k in (('kdeglobals','General','ColorScheme'),('kdeglobals','KDE','LookAndFeelPackage'),
                         ('kdeglobals','Icons','Theme'),('plasmarc','Theme','name')):
            if k in selected[name].get(g,{}):continue
            try:
                q=s.run(tool,'--file',name,'--group',g,'--key',k,env=env,timeout=.6)
                value=q.stdout.strip()
                if not q.returncode and value and len(value)<256 and not any(ord(x)<32 for x in value):
                    selected[name].setdefault(g,{})[k]=value
            except (OSError,subprocess.TimeoutExpired):pass
    pointer=pointer_env(cfg.parent)
    selected['kcminputrc'].setdefault('Mouse',{}).update(cursorTheme=pointer['XCURSOR_THEME'],cursorSize=pointer['XCURSOR_SIZE'])
    # Use the named scheme's palette when kdeglobals does not store RGB groups.
    glob=selected['kdeglobals']
    scheme=glob.get('General',{}).get('ColorScheme','')
    if scheme and re.fullmatch(r'[\w .+-]{1,128}',scheme):
        for root in (s.HOME/'.local/share',P('/usr/local/share'),P('/usr/share')):
            palette=settings('kdeglobals',contents(root/'color-schemes'/(scheme+'.colors')))
            if palette:
                for g,items in palette.items():
                    if g.startswith(('Colors:','ColorEffects')) or g=='WM':
                        glob[g]={**items,**glob.get(g,{})}
                break
    for name,data in selected.items():
        dest=cfg/name
        s.require(not dest.is_symlink(),'LG 外观配置指向其他位置')
        # Only update the selected fields in the private copy. Preserve any
        # local settings of the panel, KDE apps and KWin that live alongside.
        existing=contents(dest)
        group='';lines=[];used=set()
        for line in existing.splitlines():
            if line.startswith('[') and line.endswith(']'):
                group=line[1:-1]
                if group in data and group not in used:
                    lines.append(line)
                    lines.extend(k+'='+v for k,v in data[group].items())
                    used.add(group)
                    continue
            key,sep,_=line.partition('=')
            if sep and visual(name,group,key):continue
            lines.append(line)
        updated=('\n'.join(lines).rstrip()+'\n' if lines else '')+render({g:x for g,x in data.items() if g not in used})
        if updated:updated=updated.rstrip('\n')+'\n'
        if updated!=existing:s.atomic(dest,updated.encode('utf-8'))
    s.log('LG visual settings palette='+str(bool(scheme or any(k.startswith('Colors:') for k in glob)))+
          ' plasmaTheme='+str(bool(selected['plasmarc'].get('Theme',{}).get('name')))+
          ' icons='+str(bool(glob.get('Icons'))))

def desktop_path(normal,base):
    """Resolve the user's actual Desktop without sourcing a shell file."""
    choices=[]
    for line in contents(normal/'user-dirs.dirs').splitlines():
        m=re.fullmatch(r'\s*XDG_DESKTOP_DIR="([^"\n]+)"\s*',line)
        if not m:continue
        raw=m[1].replace(r'\ ', ' ')
        if raw.startswith('$HOME/'):choices.append(s.HOME/raw[6:])
        elif raw.startswith('$'+'{HOME}/'):choices.append(s.HOME/raw[8:])
        elif raw.startswith('/'):choices.append(P(raw))
    choices.extend([s.HOME/'Desktop',s.HOME/'桌面'])
    seen=set();available=[]
    for opt in choices:
        try:
            root=opt.resolve(strict=True)
            if root in seen or root==s.HOME.resolve() or root==P('/') or not root.is_dir():continue
            seen.add(root)
            if root==base.resolve() or base.resolve() in root.parents or root in base.resolve().parents:continue
            if root==normal.resolve() or normal.resolve() in root.parents:continue
            available.append(root)
            if any(not p.name.startswith('.') for p in root.iterdir()):return root
        except (OSError,RuntimeError,ValueError):continue
    return available[0] if available else None

def check_desktop(base,folder,label,env,mode='--counts'):
    """Use the actual KDE search path. No launcher names or contents are logged."""
    helper=base/'desk-check'
    if not folder or not helper.is_file() or helper.is_symlink():return None
    try:
        q=s.run(str(helper),mode,str(folder),env=env,timeout=6)
        values=q.stdout.strip().split()
        summary=label+' desktop '+mode+' rc='+str(q.returncode)
        if len(values)==7 and all(re.fullmatch(r'[0-9]{1,9}',v) for v in values):
            keys=('files','shortcuts','named','kio_visible','kio_labels','hidden','kio_error')
            summary+=' '+' '.join(k+'='+v for k,v in zip(keys,values))
        s.log(summary)
        return q.returncode
    except (OSError,subprocess.TimeoutExpired) as e:
        s.log(label+' desktop probe unavailable '+type(e).__name__)
    return None

def folder_view(cfg,folder):
    # Only LG's private Plasma profile is opened here. Unbind R6.2's
    # directory, retain all panels and use the original desktop files.
    f=cfg/'plasma-org.kde.plasma.desktop-appletsrc'
    s.require(not f.is_symlink(),'LG 面板配置指向其他位置')
    text=contents(f)
    if not text:return
    blocks=re.split(r'(?m)(?=^\[)',text)
    ids=set()
    for b in blocks:
        match=re.match(r'\[Containments\]\[(\d+)\]\s*\n',b)
        if match and re.search(r'(?m)^plugin=org\.kde\.plasma\.folder\s*$',b):
            ids.add(match[1])
    if not ids:return
    # KDE's desktop worker resolves translated names from launcher metadata.
    url='url=desktop:/\n'
    for i,b in enumerate(blocks):
        match=re.match(r'\[Containments\]\[(\d+)\]\[General\]\s*\n',b)
        if match and match[1] in ids:
            ids.remove(match[1])
            body=re.sub(r'(?m)^url(?:\[\$e\])?=.*(?:\n|$)','',b[match.end():])
            if '/lg-desktop' in b or re.search(r'(?m)^url(?:\[\$e\])?=file:',b):
                body=re.sub(r'(?m)^(?:positions|changedPositions|filterMode)=.*(?:\n|$)','',body)
            blocks[i]=b[:match.end()]+url+body
    updated=''.join(blocks)
    for i in sorted(ids):updated+=f'\n[Containments][{i}][General]\n'+url
    if updated!=text:s.atomic(f,updated.encode('utf-8'))

def restore_lg(base,normal,cfg):
    s.require(cfg.resolve()!=normal.resolve() and cfg.parent==base and not cfg.is_symlink(),'LG 配置与普通桌面冲突')
    folder=desktop_path(normal,base)
    # Do not create, move, replace or link any Desktop entries, including
    # SteamOS Return.desktop. Only change LG's local user-dirs file.
    lines=[v for v in contents(normal/'user-dirs.dirs').splitlines() if re.fullmatch(
        r'XDG_(?:DOCUMENTS|DOWNLOAD|MUSIC|PICTURES|PUBLICSHARE|TEMPLATES|VIDEOS)_DIR="[^"\r\n]*"',v)]
    if folder and not any(ch in str(folder) for ch in '"\r\n'):
        lines.append('XDG_DESKTOP_DIR="'+str(folder)+'"')
    target=cfg/'user-dirs.dirs'
    s.require(not target.is_symlink(),'LG 桌面路径文件异常')
    data='\n'.join(lines)+'\n'
    if data!=contents(target):s.atomic(target,data.encode())
    folder_view(cfg,folder)
    count=-1
    if folder:
        try:count=sum(not f.name.startswith('.') for f in folder.iterdir())
        except OSError:pass
    s.log('LG original Desktop view, visible candidate count='+str(count))
    return folder

def prepare(base,normal,dirs):
    cfg=s.private(base/'desktop-config')
    restore_lg(base,normal,cfg)
    sync_style(normal,dirs,cfg)
    return cfg
