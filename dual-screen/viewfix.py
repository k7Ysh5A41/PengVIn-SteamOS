"""Temporary primary-only Plasma Folder View repair. No screen capture or input access."""
import os, sys, re, time, json, subprocess, fcntl, tempfile
from pathlib import Path as P
sys.path.insert(0,str(P(__file__).resolve().parent))
import support as s
import appearance as a
import icons as i

ID='org.pvlg.foldercheck66'
FILES={'primary.json':'metadata.json','primary.qml':'contents/ui/main.qml','primary.xml':'contents/config/main.xml'}
MARKER='PV-LG 6.6\n'
AUTO='pv-lg-primary-view66.desktop'
RESULT=r'(visible|empty|different|unavailable|unsupported),([0-9]{1,2})'+r',([0-9]{1,7})'*8

def roots():
    data=P(os.getenv('XDG_DATA_HOME') or s.HOME/'.local/share')
    cfg=P(os.getenv('XDG_CONFIG_HOME') or s.HOME/'.config')
    return data/'plasma/plasmoids'/ID,cfg/'autostart'/AUTO

def ordinary():
    return (not any(k in os.environ for k in ('PV6_OUTER','PV6_INNER','PV6_NORMAL_CONFIG','PV_LG_CHILD')) and
            not os.getenv('WAYLAND_DISPLAY','').startswith('wayland-pv-lg6-') and
            not roots()[1].resolve().is_relative_to(s.BASE.resolve()) and
            'gamescope' not in os.getenv('XDG_CURRENT_DESKTOP','').lower())

def local(p):
    s.require(p.is_absolute() and not p.is_symlink() and s.HOME.resolve() in p.resolve().parents,
              '本地桌面组件路径不在用户目录内或是链接')
    return p

def auto_data():
    return ('[Desktop Entry]\nType=Application\nName=PV LG 主屏文件夹视图检查\nOnlyShowIn=KDE;\n'
            'NoDisplay=true\nTerminal=false\nStartupNotify=false\n'
            'Exec=/usr/bin/python3 -I -B "'+str(s.BASE/'viewfix.py')+'" --login\n').encode()

def owned(p):
    mark=p/'.pv-lg-owner'
    return p.is_dir() and not p.is_symlink() and mark.is_file() and not mark.is_symlink() and mark.read_text()==MARKER

def deploy(persistent):
    s.require(ordinary(),'请回到普通 KDE 桌面再修复图标')
    p,entry=map(local,roots())
    s.require(not p.exists() or owned(p),'已有其他同名的 Plasma 组件，保留原件')
    s.require(not entry.exists() or entry.read_bytes()==auto_data(),'已有其他同名登录项，保留原件')
    p.parent.mkdir(parents=True,exist_ok=True)
    if not p.exists():
        with tempfile.TemporaryDirectory(dir=p.parent) as td:
            folder=P(td)/ID
            folder.mkdir()
            for src,rel in FILES.items():
                dst=folder/rel
                dst.parent.mkdir(parents=True,exist_ok=True)
                s.atomic(dst,(s.BASE/src).read_bytes())
            s.atomic(folder/'.pv-lg-owner',MARKER.encode())
            folder.rename(p)
    for src,rel in FILES.items():
        dst=local(p/rel)
        s.require(p.resolve() in dst.resolve().parents,'主屏组件目录已改变')
        data=(s.BASE/src).read_bytes()
        if not dst.is_file() or dst.read_bytes()!=data:s.atomic(dst,data)
    if persistent:
        entry.parent.mkdir(parents=True,exist_ok=True)
        s.atomic(entry,auto_data())
    elif entry.exists():entry.unlink()

def remove():
    p,entry=map(local,roots())
    if entry.is_file() and entry.read_bytes()==auto_data():entry.unlink()
    if not owned(p):return
    for src,rel in FILES.items():
        dst=p/rel
        if dst.is_symlink() or p.resolve() not in dst.resolve().parents:return
        if dst.is_file() and (not (s.BASE/src).is_file() or dst.read_bytes()!=(s.BASE/src).read_bytes()):return
    for rel in FILES.values():(p/rel).unlink(missing_ok=True)
    (p/'.pv-lg-owner').unlink(missing_ok=True)
    for rel in ('contents/ui','contents/config','contents','.'):
        try:(p/rel).rmdir()
        except OSError:pass

def script(current,action,wid=0):
    cid,screen,which=current
    s.require(re.fullmatch('[1-9][0-9]{0,9}',cid) and type(screen)==int and 0<=screen<=99 and which=='DP','无法识别 DP-1')
    s.require(type(wid)==int and 0<=wid<=4294967295,'临时组件标识无效')
    # All values passed to the script are fixed constants or bounded integers.
    start="""(function(){
var plugin="%s", sid=%d, cid=%s, wid=%d;
function ok(v){ print("PV66|view|"+v); }
var n=screenForConnector("DP-1"), d=desktopForScreen(sid);
"""%(ID,screen,cid,wid)
    if action=='remove':
        body="""var list=(d && Number(d.id)===cid)?[d]:desktops();
for(var h=0; h<list.length; h++){
    if(Number(list[h].id)!==cid)continue;
    var a=list[h].widgets(plugin);
    for(var b=0;b<a.length;b++)if(!wid||Number(a[b].id)===wid)a[b].remove();
}
ok("removed");"""
    else:
        body="""if(Number(n)!==sid || !d || Number(d.id)!==cid || String(d.type)!=="org.kde.plasma.folder"){
    ok("different");return;
}
var a=d.widgets(plugin);
"""
        if action=='start':
            body+="""d.currentConfigGroup=["General"];
if(String(d.readConfig("url","desktop:/"))!=="desktop:/" || Number(d.readConfig("filterMode",0))!==0){
    ok("different");return;
}
for(var b=0;b<a.length;b++)a[b].remove();
var w=d.addWidget(plugin);
if(w && Number(w.id)>0)ok(String(w.id));else ok("unavailable");"""
        else:
            s.require(action=='read','未知检查操作')
            body+="""for(var b=0;b<a.length;b++)if(Number(a[b].id)===wid){
    a[b].currentConfigGroup=["General"];
    ok(String(a[b].readConfig("report","waiting")));return;
}
ok("gone");"""
    return start+body+'\n})();'

def call(current,action,wid=0):
    raw=i.shell(script(current,action,wid))
    m=re.search(r'PV66\|view\|([a-z0-9,]{1,128})(?:\s|$)',raw)
    return m[1] if m else ''

def describe(value):
    m=re.fullmatch(RESULT,value)
    if not m:return None
    name,bits,*numbers=m.groups()
    before,after=numbers[:4],numbers[4:]
    s.log('Host live grid status='+name+' steps='+bits+' ready/rows/grid/onscreen='+
          '/'.join(before)+' -> '+'/'.join(after))
    if name=='visible' and int(after[-1])>0:
        return '主屏图标视图报告有 '+after[-1]+' 个可见图标项。'
    return '主屏没有确认到可见图标项，诊断结果已写入日志。'

def run_view(current):
    # Keep additions inside exactly one current DP-1 containment. Always remove
    # our own temporary instance, even on unsupported Plasma or a timeout.
    wid=0
    started=int(time.time())
    try:
        result=call(current,'start')
        if not re.fullmatch('[1-9][0-9]{0,9}',result):
            s.log('Host view component unavailable')
            return '主屏未能加载临时检查组件。'
        wid=int(result)
        for _ in range(23):
            time.sleep(.5)
            value=call(current,'read',wid)
            if value in ('different','gone',''):break
            status=describe(value)
            if status:return status
        # Some KConfig versions delay writes. Read only our own numeric result.
        try:
            q=s.run('/usr/bin/journalctl','--user','-b','--since=@'+str(started),'_COMM=plasmashell',
                    '--grep=PVLG66VIEW '+current[0]+' ','--no-pager','-o','cat','-n','2',timeout=2)
            for line in reversed(q.stdout.splitlines()):
                prefix='PVLG66VIEW '+current[0]+' '
                if prefix in line:
                    status=describe(line.partition(prefix)[2].strip())
                    if status:return status
        except (OSError,subprocess.TimeoutExpired):pass
        s.log('Host live grid timed out or unavailable')
        return '主屏图标检查没有返回结果，已记录到日志。'
    finally:
        s.log('Host temporary widget cleanup request='+str(call(current,'remove',wid)=='removed'))

def check(login=False):
    s.require(ordinary(),'仅在普通 KDE 桌面检查')
    with (s.BASE/'view-check.lock').open('a') as f:
        fcntl.flock(f,fcntl.LOCK_EX | fcntl.LOCK_NB)
        if login:
            time.sleep(5)
            for _ in range(8):
                if i.probe():break
                time.sleep(1)
        current=i.probe()
        s.require(current and current[2]=='DP','未确认 DP-1 当前桌面，跳过临时组件')
        path,folder,raw,_=i.load(s.BASE)
        parts=i.sections(raw.decode())
        picked=i.target(parts,current)
        s.require(picked[2]==i.FOLDER and i.item(i.body(parts,i.root(current[0])),'immutability','1') in ('0','1'),
                  '主屏未启用文件夹视图或布局已锁定')
        s.require(a.check_desktop(s.BASE,folder,'Host login' if login else 'Host live',os.environ,'--counts')==0,
                  'KDE 桌面目录尚未就绪')
        s.require(owned(roots()[0]),'主屏视图组件未安装')
        return run_view(current)

if __name__=='__main__' and sys.argv[1:]==['--login']:
    os.umask(0o077)
    if (os.getuid()!=0 and ordinary() and s.FLAG.is_file() and roots()[1].is_file()
            and roots()[1].read_bytes()==auto_data()):
        try:
            if json.loads(s.FLAG.read_bytes()).get('persistent') is True:
                s.log('Host normal desktop login check')
                check(True)
        except Exception as exc:s.log('Host login check skipped '+s.reason(exc))
        finally:s.export()
