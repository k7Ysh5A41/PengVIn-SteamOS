"""Restore the current ordinary Folder View and reconcile mappings once on logout."""
import json,os,re,stat,time,subprocess
from pathlib import Path as P
from urllib.parse import unquote,urlsplit,quote
import appearance as a
import support as s

NAME='plasma-org.kde.plasma.desktop-appletsrc'
FOLDER='org.kde.plasma.folder'
PLUGINS=(FOLDER,'org.kde.desktop')
PLAN='restore-icons-once.json'
MAP='[ScreenMapping]'
LIMIT=4096

def shell(script):
    # Read the containment of the *current* activity. A reported ID is
    # checked against the user's layout before it is ever used.
    for cmd in ('/usr/bin/busctl','/usr/bin/qdbus6','/usr/lib/qt6/bin/qdbus','/usr/bin/qdbus'):
        if not P(cmd).is_file():continue
        raw=cmd.endswith('busctl')
        args=[cmd,'--user','--json=short','call','org.kde.plasmashell','/PlasmaShell',
              'org.kde.PlasmaShell','evaluateScript','s',script] if raw else [
              cmd,'org.kde.plasmashell','/PlasmaShell','org.kde.PlasmaShell.evaluateScript',script]
        try:
            q=s.run(*args,timeout=3)
            if q.returncode:continue
            out=json.loads(q.stdout)['data'] if raw else q.stdout
            if isinstance(out,list):out=out[0]
            if isinstance(out,str) and 'PV66|' in out:return out.strip()
        except (OSError,subprocess.TimeoutExpired,ValueError,TypeError,IndexError,KeyError):
            continue
    return ''

PROBE="""(function(){
var n=-1;
if(typeof screenForConnector==="function")n=Number(screenForConnector("DP-1"));
var which=n>=0?"DP":"primary";
if(!(n>=0))n=0;
var d=desktopForScreen(n);
if(d && Number(d.id)>0)print("PV66|"+d.id+"|"+n+"|"+which);
})();"""

def probe():
    m=re.search(r'PV66\|([1-9][0-9]{0,9})\|([0-9]{1,2})\|(DP|primary)\b',shell(PROBE))
    return (m[1],int(m[2]),m[3]) if m else None

def live_rebind(picked):
    cid,screen,kind,activity=picked
    if kind!=FOLDER or not re.fullmatch(r'[1-9][0-9]{0,9}',cid) or type(screen)!=int or not 0<=screen<=99:return False
    script="""(function(){
var d=desktopForScreen(%d);
if(!d || Number(d.id)!==%s || String(d.type)!=="org.kde.plasma.folder" ||
   typeof d.writeConfig!=="function" || typeof d.readConfig!=="function"){
    print("PV66|skip");return;
}
d.currentConfigGroup=["General"];
d.writeConfig("filterMode",0);
d.writeConfig("url","desktop:/");
if(typeof d.reloadConfig==="function")d.reloadConfig();
var ok=String(d.readConfig("url","desktop:/"))==="desktop:/" && Number(d.readConfig("filterMode",0))===0;
print(ok?"PV66|native":"PV66|unchanged");
})();"""%(screen,cid)
    return 'PV66|native' in shell(script)

def load(base):
    normal,_=a.source(base,os.environ)
    f=normal/NAME
    folder=a.desktop_path(normal,base)
    s.require(folder and folder.is_dir() and any(not i.name.startswith('.') for i in folder.iterdir()),
              '未找到有内容的用户桌面目录')
    s.require(s.HOME.resolve() in f.resolve().parents and base.resolve() not in f.resolve().parents and
              not f.is_symlink() and f.is_file(),'未识别普通 KDE 配置文件')
    st=f.stat()
    s.require(st.st_uid==os.getuid() and st.st_nlink==1 and 0<st.st_size<=32*1024*1024,'KDE 配置文件状态异常')
    return f,folder,f.read_bytes(),stat.S_IMODE(st.st_mode)

def sections(text):
    return re.split(r'(?m)(?=^\[)',text)

def group(parts,name):
    found=[i for i,b in enumerate(parts) if b.partition('\n')[0].rstrip()==name]
    s.require(len(found)<=1,'桌面配置分组重复，保留原配置')
    return found[0] if found else None

def body(parts,name):
    j=group(parts,name)
    return parts[j].partition('\n')[2] if j is not None else ''

def item(block,key,default=''):
    matches=re.findall(r'(?m)^'+re.escape(key)+r'=([^\r\n]*)',block)
    s.require(len(matches)<=1,'桌面配置项重复，保留原配置')
    return matches[0] if matches else default

def change(parts,name,entries):
    # Only update named keys. Preserve every other line (including user widgets).
    j=group(parts,name)
    data=body(parts,name)
    for key,value in entries.items():
        expr=r'(?m)^'+re.escape(key)+r'=(?:[^\n]*)(?:\n|$)'
        old=item(data,key,None)
        if old==value:continue
        line='' if value is None else key+'='+value+'\n'
        if old is None:
            if value is not None:data=line+data
        else:data=re.sub(expr,lambda _:line,data)
    if j is not None:parts[j]=parts[j].partition('\n')[0]+'\n'+data
    elif data:parts.append('\n'+name+'\n'+data)

def root(cid):
    return '[Containments]['+cid+']'

def target(parts,current=None):
    targets=[]
    for block in parts:
        m=re.match(r'^\[Containments\]\[(\d+)\][ \t]*\r?\n',block)
        if not m:continue
        cid=m[1]
        plugin=item(block,'plugin')
        if plugin not in PLUGINS:continue
        if current:
            if cid!=current[0]:continue
            screen=current[1]
        else:
            if item(block,'lastScreen')!='0':continue
            screen=0
        activity=item(block,'activityId')
        s.require(bool(re.fullmatch(r'[a-zA-Z0-9_-]{0,128}',activity)),'活动标识异常')
        targets.append((cid,screen,plugin,activity))
    s.require(len(targets)==1,'无法唯一识别主屏桌面，未改动布局')
    return targets[0]

def backup(base,raw):
    p=s.private(base/'icon-backups')/('desktop-'+str(time.time_ns())+'.bak')
    s.atomic(p,raw)
    s.require(p.read_bytes()==raw,'桌面配置备份失败')
    return p

# KConfig stores a QStringList as a comma list escaped twice: once by the
# QStringList serializer and once by the INI writer. Keep each field's exact
# spelling when writing other activities, paths and screen numbers back.
def tokens(data):
    if not data:return []
    result=[];i=start=0;quoted=False
    while i<len(data):
        c=data[i];i+=1
        if c=='\\':
            s.require(i<len(data),'图标映射转义异常')
            d=data[i];i+=1
            if d=='x':
                s.require(bool(re.fullmatch('[0-9A-Fa-f]{2}',data[i:i+2])),'图标映射编码异常')
                c=chr(int(data[i:i+2],16));i+=2
            elif d==',':continue
            else:c=d
        if quoted:quoted=False
        elif c=='\\':quoted=True
        elif c==',':
            result.append(data[start:i-1]);start=i
    s.require(not quoted,'图标映射末尾异常')
    result.append(data[start:])
    return result

def file_key(value,folder,names):
    value=value.replace(r'\\,',',').replace(r'\,',',').replace(r'\s',' ')
    if '\\' in value:return None
    try:
        url=urlsplit(value)
        if url.query or url.fragment or url.netloc not in ('','localhost'):return None
        path=unquote(url.path,errors='strict')
        if url.scheme=='desktop' and not url.netloc and '/' not in path.lstrip('/'):
            name=path.lstrip('/')
        elif url.scheme in ('file','') and P(path).parent==folder:name=P(path).name
        else:return None
        return name if name in names else None
    except (ValueError,OSError):return None

def native_uri(name):
    return 'desktop:/'+quote(name,safe='')

def repair_map(block,folder,names,screen,activity):
    # Plasma checks item ownership *before* filterMode. Correct the records
    # of visible desktop files for this activity and leave all others alone.
    active=tokens(item(block,'screenMapping'))
    disabled=tokens(item(block,'itemsOnDisabledScreens'))
    s.require(len(active)%3==0 and len(active)<=LIMIT*3,'图标映射格式不支持')
    result=[];assigned=set();moved=stale=0
    for j in range(0,len(active),3):
        uri,number,act=active[j:j+3]
        s.require(re.fullmatch(r'-?\d{1,9}',number),'图标屏幕编号异常')
        key=file_key(uri,folder,names)
        if key and act==activity:
            if key in assigned:continue
            if number!=str(screen):moved+=1
            number=str(screen)
            uri=native_uri(key)
            assigned.add(key)
        result.extend((uri,number,act))
    # For URL syntax use percent-encoding for commas and other reserved bytes.
    # KDE converts each URI back into a QUrl for lookup.
    extra=sorted(names-assigned)
    s.require(len(result)//3+len(extra)<=LIMIT,'图标数量超过 Plasma 的映射上限')
    for name in extra:result.extend((native_uri(name),str(screen),activity))
    left=[];j=0
    while j<len(disabled):
        s.require(j+3<=len(disabled),'停用屏幕映射不完整')
        number,act,count=disabled[j:j+3];j+=3
        s.require(re.fullmatch(r'-?\d{1,9}',number) and re.fullmatch(r'\d{1,6}',count)
                  and 0<int(count)<=len(disabled)-j,'停用屏幕映射格式不支持')
        uris=disabled[j:j+int(count)];j+=int(count)
        keep=[u for u in uris if act!=activity or not file_key(u,folder,names)]
        stale+=len(uris)-len(keep)
        if keep:left.extend([number,act,str(len(keep)),*keep])
    edits={'screenMapping':','.join(result)}
    if stale:edits['itemsOnDisabledScreens']=','.join(left) if left else None
    return edits,dict(reassigned=moved,new=len(extra),disabled_removed=stale)

def visible(folder):
    names={f.name for f in folder.iterdir() if not f.name.startswith('.')}
    s.require(0<len(names)<=LIMIT,'普通桌面文件数量异常')
    return names

def audit(base,stage,live=False):
    try:
        f,folder,raw,_=load(base)
        parts=sections(raw.decode('utf-8'))
        current=probe() if live else None
        b=body(parts,MAP)
        s.log('Host icons '+stage+' files='+str(len(visible(folder)))+' live='+
              (current[2] if current else 'no')+' shared='+str(item(b,'sharedDesktops')=='true')+
              ' disabled='+str(bool(item(b,'itemsOnDisabledScreens'))))
        screens=[]
        for block in parts:
            m=re.match(r'^\[Containments\]\[(\d+)\]\s*\n',block)
            if not m or item(block,'plugin') not in PLUGINS:continue
            n=item(block,'lastScreen')
            if not re.fullmatch(r'-?\d{1,3}',n):continue
            gen=body(parts,root(m[1])+'[General]')
            url=item(gen,'url',item(gen,'url[$e]','desktop:/'))
            state='native' if url=='desktop:/' else 'file' if url==folder.as_uri() else 'other'
            mode='folder' if item(block,'plugin')==FOLDER else 'plain'
            label='*' if current and current[0]==m[1] else ''
            screens.append(n+label+'/'+mode+'/'+state+'/pos='+str(bool(item(gen,'positions'))))
        s.log('Host Folder Views '+','.join(screens[:12]))
        if stage in ('before','export'):a.check_desktop(base,folder,'Host '+stage,os.environ)
    except Exception as e:s.log('Host icons audit unavailable '+type(e).__name__)

def request(base,mode='repair'):
    s.require(mode in ('repair','mirror','unmirror'),'图标选项无效')
    f,folder,raw,_=load(base)
    parts=sections(raw.decode('utf-8'))
    current=probe() if mode=='repair' else None
    picked=target(parts,current) if mode=='repair' else ()
    if picked:
        rc=a.check_desktop(base,folder,'Host',os.environ,'--path')
        s.require(rc!=3,'KDE 实际桌面路径与文件夹不一致，保留原有布局')
    backup(base,raw)
    if picked and current and current[2]=='DP' and picked[2]==FOLDER:
        general=body(parts,root(picked[0])+'[General]')
        if (item(general,'url',item(general,'url[$e]','desktop:/'))=='desktop:/' and
            item(general,'filterMode','0')=='0'):
            # R6.5 already bound the native folder. Do not rewrite known-good
            # assignments or lose coordinates on every reinstall.
            (base/PLAN).unlink(missing_ok=True)
            s.log('Host native view already configured, retained mappings and positions')
            return '主屏已经使用原生文件夹视图，保留图标坐标和现有屏幕分配。'
    info=dict(target=picked,boot=s.BOOT.read_text().strip(),folder=str(folder),mode=mode,
              file=str(f),version=66)
    s.atomic(base/PLAN,json.dumps(info).encode())
    if picked:
        s.log('Host icons planned mode='+mode+' screen='+str(picked[1])+' source='+
              (current[2] if current else 'unique-lastScreen')+' type='+picked[2]+
              ' files='+str(len(visible(folder))))
        if current and picked[2]==FOLDER and f.read_bytes()==raw:
            try:
                # Check the full plan before making any change to a live view.
                changed_layout(raw.decode('utf-8'),picked,folder)
                ok=live_rebind(picked)
                s.log('Host live native Folder View readback='+str(ok))
            except Exception as exc:s.log('Host live refresh skipped '+type(exc).__name__)
    else:s.log('Host icons global sharing planned mode='+mode)
    if mode=='repair':return '已安排重建主屏图标位置及屏幕归属。进入游戏模式后再回到普通桌面生效。'
    return '已安排调整普通 KDE 的多屏图标共享设置。进入游戏模式后再回到普通桌面生效。'

def changed_layout(text,picked,folder,mode='repair'):
    if mode in ('mirror','unmirror'):
        parts=sections(text)
        change(parts,MAP,{'sharedDesktops':'true' if mode=='mirror' else 'false'})
        return ''.join(parts),{'shared':mode=='mirror'}
    cid,screen,kind,activity=picked
    s.require(kind in PLUGINS and re.fullmatch(r'\d+',cid) and type(screen)==int and 0<=screen<=99,
              '桌面标识无效')
    parts=sections(text)
    s.require(target(parts,picked)==tuple(picked),'待修复桌面或活动已改变，保留原设置')
    block=body(parts,root(cid))
    s.require(item(block,'immutability','1') in ('0','1'),'桌面锁定，保留原配置')
    last=item(block,'lastScreen')
    s.require(last in ('','-1',str(screen)),'桌面输出顺序已变更，跳过修复')
    s.require(mode=='repair','图标选项异常')
    names=visible(folder)
    general=root(cid)+'[General]'
    before=body(parts,general)
    old=body(parts,MAP)
    edits,stats=repair_map(old,folder,names,screen,activity)
    stats.update(files=len(names),positions_reset=bool(item(before,'positions') or item(before,'changedPositions')),
                 shared=item(old,'sharedDesktops')=='true')
    change(parts,root(cid),{'plugin':FOLDER})
    change(parts,general,{'url[$e]':None,'url':'desktop:/','filterMode':'0','positions':None,'changedPositions':None})
    change(parts,MAP,edits)
    return ''.join(parts),stats

def running():
    for comm in P('/proc').glob('[0-9]*/comm'):
        try:
            if comm.stat().st_uid==os.getuid() and comm.read_text().strip()=='plasmashell':return True
        except OSError:pass
    return False

def apply_once(base):
    plan=base/PLAN
    if not plan.exists() or plan.is_symlink():return
    try:
        info=json.loads(plan.read_bytes())
        s.require(info['version']==66 and info['boot']==s.BOOT.read_text().strip(),'图标修复已过期，跳过')
        # The SteamOS handoff can overlap with Plasma's last config sync.
        for _ in range(12):
            if not running():break
            time.sleep(.2)
        s.require(not running(),'普通桌面仍在运行，跳过离线更新')
        f,folder,raw,perms=load(base)
        s.require(str(f)==info['file'] and str(folder)==info['folder'],'桌面目录已变更，跳过修复')
        picked=tuple(info['target'])
        updated,stats=changed_layout(raw.decode('utf-8'),picked,folder,info['mode'])
        data=updated.encode('utf-8')
        if data!=raw:
            backup(base,raw)
            s.require(not running() and not f.is_symlink() and f.read_bytes()==raw,'桌面配置已变化，跳过更新')
            s.atomic(f,data,perms)
        s.require(f.read_bytes()==data,'桌面配置写入后回读不一致')
        s.log('Host icons file verified mode='+info['mode']+' screen='+(str(picked[1]) if picked else 'all')+' '+
              ' '.join(k+'='+str(v) for k,v in stats.items())+' changed='+str(data!=raw))
    finally:plan.unlink(missing_ok=True)
