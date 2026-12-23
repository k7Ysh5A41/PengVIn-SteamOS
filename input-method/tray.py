"""DeckPinyin 1.3. Return changes only, never restart the session or modify /usr."""
import hashlib
import os
from pathlib import Path

_TRAY_HELPER = r'''#!/usr/bin/python3 -I
# DeckPinyin tray. Keep the originating session bus and display, never the IM fd.
import os, sys, json, re, subprocess as sp
from pathlib import Path as P
for key in ('LD_LIBRARY_PATH','LD_PRELOAD','WAYLAND_SOCKET','GTK_IM_MODULE',
            'QT_IM_MODULE','QT_IM_MODULES','IBUS_ADDRESS','IBUS_ADDRESS_FILE'):
    os.environ.pop(key, None)
BASE = P.home()/'.local/share/DeckPinyin'
DB = 'org.freedesktop.DBus'
CTRL = ('/controller','org.fcitx.Fcitx.Controller1')
URI = 'fcitx://config/addon/'
TITLE = '中文拼音设置'
class Problem(Exception): pass

def session_bus():
    address = os.environ.get('DBUS_SESSION_BUS_ADDRESS','')
    secondary = os.getenv('PV6_INNER') or os.getenv('WAYLAND_DISPLAY','').startswith('wayland-pv-lg6-')
    if secondary:
        # A nested session is created by dbus-run-session. Never substitute
        # systemd's normal user bus, even to display a failure dialog.
        if ';' in address or not address.startswith(('unix:path=','unix:abstract=')):
            raise SystemExit(1)
        if address.startswith('unix:path='):
            from urllib.parse import unquote
            path=P(unquote(address[10:].split(',',1)[0])).resolve()
            normal=P('/run/user')/str(os.getuid())/'bus'
            if path in (normal.resolve(),(P(os.getenv('XDG_RUNTIME_DIR','/run/user/'+str(os.getuid())))/'bus').resolve()):
                raise SystemExit(1)
    return '--address='+address if address else '--user'

def call(*args):
    cmd = ['/usr/bin/busctl',session_bus(),'--auto-start=no','--timeout=4s','--json=short','call',*args]
    r = sp.run(cmd, capture_output=True, stdin=sp.DEVNULL, timeout=6)
    if r.returncode:
        raise Problem('当前桌面的拼音进程没有响应。请重新登录桌面后再试。')
    return json.loads(r.stdout)['data'] if r.stdout.strip() else ()

def owner():
    args = (DB,'/org/freedesktop/DBus',DB)
    name = call(*args,'GetNameOwner','s','org.fcitx.Fcitx5')[0]
    pid = int(call(*args,'GetConnectionUnixProcessID','s',name)[0])
    if not re.fullmatch(r':\d+\.\d+',name) or pid <= 1 or not (P('/proc')/str(pid)/'exe').samefile(BASE/'app/bin/fcitx5'):
        raise Problem('当前输入法不属于本机这套桌面拼音，已保留原配置。')
    return name

def read(name, addon):
    v = call(name,*CTRL,'GetConfig','s',URI+addon)[0]
    if v.get('type') != 'a{sv}' or not isinstance(v.get('data'),dict):
        raise Problem('当前输入法的配置格式不兼容。')
    return {k:opt['data'] for k,opt in v['data'].items() if opt.get('type')=='s'}

def save(name, addon, key, old, new):
    if name!=owner() or read(name,addon).get(key)!=old:
        raise Problem('输入法或设置刚刚发生变化，请重新打开面板。')
    # Both bundled add-ons implement a partial configuration load and save.
    call(name,*CTRL,'SetConfig','sv',URI+addon,'a{sv}','1',key,'s',new)
    if read(name,addon).get(key)!=new:
        raise Problem('输入法未接受这项设置。其他选项未修改。')

def gtk_dialog(title, rows):
    # Minimal GTK3 fallback if KDE's dialog tool and Zenity are unavailable.
    import ctypes as C
    g = C.CDLL('libgtk-3.so.0')
    ptr, char, num = C.c_void_p, C.c_char_p, C.c_int
    def fn(label, result, *types):
        f=getattr(g,'gtk_'+label)
        f.restype, f.argtypes=result, types
        return f
    if not fn('init_check',num,ptr,ptr)(None,None):
        raise Problem('无法连接当前桌面。')
    window=fn('dialog_new',ptr)()
    fn('window_set_title',None,ptr,char)(window,TITLE.encode())
    fn('container_set_border_width',None,ptr,num)(window,16)
    area=fn('dialog_get_content_area',ptr,ptr)(window)
    pack=fn('box_pack_start',None,ptr,ptr,num,num,num)
    pack(area,fn('label_new',ptr,char)(title.encode()),0,0,10)
    if rows:
        combo=fn('combo_box_text_new',ptr)()
        for label in rows:
            fn('combo_box_text_append_text',None,ptr,char)(combo,label.encode())
        fn('combo_box_set_active',None,ptr,num)(combo,0)
        pack(area,combo,0,0,10)
        fn('dialog_add_button',ptr,ptr,char,num)(window,'取消'.encode(),-6)
    fn('dialog_add_button',ptr,ptr,char,num)(window,'确定'.encode(),-5)
    fn('widget_show_all',None,ptr)(window)
    result=fn('dialog_run',num,ptr)(window)
    index=fn('combo_box_get_active',num,ptr)(combo) if rows and result==-5 else -1
    fn('widget_destroy',None,ptr)(window)
    return index if 0<=index<len(rows) else None

def choose(title,rows=()):
    args = [x for i,label in enumerate(rows) for x in (str(i),label)]
    for exe in ('/usr/bin/kdialog','/usr/bin/zenity'):
        if not os.access(exe,os.X_OK): continue
        if exe.endswith('kdialog'):
            cmd=[exe,'--title',TITLE]+(['--menu',title,*args] if rows else ['--msgbox',title])
        else:
            cmd=[exe,'--title='+TITLE,'--text='+title,'--width=480']
            cmd+=['--list','--height=440','--column=ID','--column=选项','--hide-column=1','--print-column=1',*args] if rows else ['--info']
        try:
            p=sp.run(cmd,stdin=sp.DEVNULL,stdout=sp.PIPE,stderr=sp.DEVNULL)
        except OSError: continue
        if p.returncode==1: return None
        if p.returncode==0:
            if not rows: return None
            raw=p.stdout.strip()
            if not raw: return None
            if raw.isdigit() and int(raw)<len(rows): return int(raw)
    return gtk_dialog(title,rows)

def controls(name):
    pinyin=read(name,'pinyin')
    if 'PageSize' not in pinyin: raise Problem('拼音引擎没有提供配置选项。')
    try: classic=read(name,'classicui')
    except Problem: classic={}
    settings=[]
    def add(key,label,values,addon='pinyin',config=pinyin):
        old=config.get(key)
        if old is None: return
        if values is None:
            if old not in ('True','False'): return
            values={'True':'开启','False':'关闭'}
        if old not in values: return
        settings.append((label,addon,key,old,values))
    add('PageSize','每页候选词',{str(i):str(i)+' 个' for i in range(3,11)})
    add('Prediction','联想下一个词',None)
    add('UseKeypadAsSelection','数字小键盘选词',None)
    add('PinyinInPreedit','显示完整拼音',None)
    add('SymbolsEnabled','符号候选',None)
    add('EmojiEnabled','表情候选',None)
    add('Vertical Candidate List','候选词排列',{'False':'横排','True':'竖排'},'classicui',classic)
    font=re.fullmatch(r'(.{1,120} )([0-9]{1,2})',classic.get('Font',''))
    if font:
        sizes=sorted(set(range(9,25))|{int(font[2])})
        add('Font','候选字号',{font[1]+str(i):str(i)+' 磅' for i in sizes},'classicui',classic)
    add('UseDarkTheme','深色外观跟随桌面',None,'classicui',classic)
    if not settings: raise Problem('此版本未提供支持的拼音选项。')
    return settings

def main():
    name=owner()
    if '--check' in sys.argv:
        n=len(controls(name))
        print('拼音配置接口可用，读取到 '+str(n)+' 项。')
        return
    tip='选择要调整的项目，确定新值后立即生效。'
    while True:
        items=controls(name)
        idx=choose(tip,[label+'　　'+values[old] for label,_,_,old,values in items])
        if idx is None: return
        label,addon,key,old,values=items[idx]
        keys=[old]+[k for k in values if k!=old]
        opt=choose(label,[values[k]+('　· 当前' if k==old else '') for k in keys])
        tip='选择要调整的项目，确定新值后立即生效。'
        if opt is None or keys[opt]==old: continue
        save(name,addon,key,old,keys[opt])
        tip='已应用　'+label+'　'+values[keys[opt]]

if __name__=='__main__':
    try: main()
    except Exception as exc:
        if '--check' in sys.argv: sys.exit(1)
        msg=str(exc) if isinstance(exc,Problem) else '未能读取桌面拼音配置，请重新登录后再试。'
        try: choose(msg)
        except Exception:
            if os.access('/usr/bin/notify-send',os.X_OK):
                sp.run(['/usr/bin/notify-send',TITLE,msg],timeout=5)
        sys.exit(1)
'''

_ORIGINAL = '07ca72a3525fe323e88f126ba7c73b009b4f1a2d257c19bddc0fe04b426ad4d0'
_UTILS = '44292d85d5ba48b67af04ba88870b2d4cebc6407204f5e32ac62a2eb158be131'
_LOCAL = '14960152b7112c8f50b650794b8256ca583f7c5a9eab4148a49451649a7e6300'
_EXTRA = r'''# DeckPinyin tray • use only this build's relocated bindir, only under -D.
if lg:
    env.pop('GTK_IM_MODULE',None)
    env.pop('QT_IM_MODULE',None)
    env.pop('QT_IM_MODULES',None)
try:
    import hashlib
    ui=base/'trayui'
    util=ui/'lib/libFcitx5Utils.so.2'
    original=lib/util.name
    tool=ui/'fcitx5-configtool'
    def ui_ok(path):
        info=path.lstat()
        return not stat.S_ISLNK(info.st_mode) and info.st_uid==os.getuid() and not info.st_mode&0o022
    def ui_digest(path,value):
        return path.is_file() and path.stat().st_size<2000000 and hashlib.sha256(path.read_bytes()).hexdigest()==value
    if (base==P.home()/'.local/share/DeckPinyin' and
        all(ui_ok(p) for p in (base,ui,util.parent,util,tool)) and
        list(util.parent.iterdir())==[util] and os.access(tool,os.X_OK) and
        ui_digest(tool,'@HELPER@') and ui_digest(original,'@UTILS@') and
        ui_digest(util,'@LOCAL@')):
        os.chdir(base)
        env['LD_LIBRARY_PATH']=str(util.parent)+':'+str(lib)
except OSError:
    pass

'''

def _hash(data): return hashlib.sha256(data).hexdigest()

def prepare(home: Path) -> dict[Path,tuple[bytes,int]]:
    base=home/'.local/share/DeckPinyin'
    entry=base/'session-start'
    ui=base/'trayui'
    src=base/'app/lib/x86_64-linux-gnu/libFcitx5Utils.so.2'
    dest=ui/'lib'/src.name
    tool=ui/'fcitx5-configtool'
    if not home.is_absolute() or home!=home.resolve():
        raise ValueError('拼音主目录不符合预期。')
    for path in (base,entry,src,ui,dest.parent,dest,tool):
        if path.resolve()!=path or path.is_symlink():
            raise ValueError('拼音目录含重定向，已跳过。')
        if path.exists() and (path.stat().st_uid!=os.getuid() or path.stat().st_mode&0o022):
            raise ValueError('拼音目录或文件权限不适合加载私有组件。')
    if not entry.is_file() or not src.is_file() or src.stat().st_size>=2000000 or entry.stat().st_size>25000:
        raise ValueError('未找到匹配的拼音 1.3 文件。')
    if ui.exists() and any(f not in (tool,dest.parent) for f in ui.iterdir()):
        raise ValueError('拼音配置工具目录已有其他内容，已保留。')
    if dest.parent.exists() and any(f!=dest for f in dest.parent.iterdir()):
        raise ValueError('拼音专用库目录已有其他内容，已保留。')
    helper=_TRAY_HELPER.encode()
    code=_EXTRA.replace('@HELPER@',_hash(helper)).replace('@UTILS@',_UTILS).replace('@LOCAL@',_LOCAL).encode()
    original=entry.read_bytes()
    if original.count(code)==1: original=original.replace(code,b'',1)
    srcdata=src.read_bytes()
    marker=b"disable='spell,clipboard'"
    if _hash(original)!=_ORIGINAL or _hash(srcdata)!=_UTILS or original.count(marker)!=1:
        raise ValueError('当前拼音启动器或私有库与已核实的 1.3 不同，未替换。')
    # Fcitx 5.1.12 has a fixed /usr/bin bindir. Relocate that single constant
    # in a separate, hash-verified local copy only. The PATH fallback is unrelated.
    relocated=srcdata.replace(b'/usr/bin',b'./trayui',1)
    if _hash(relocated)!=_LOCAL:
        raise ValueError('拼音专用库校验失败。')
    for path,data in ((tool,helper),(dest,relocated)):
        if path.exists() and (not path.is_file() or path.stat().st_size!=len(data) or path.read_bytes()!=data):
            raise ValueError('拼音工具存在非本版文件，未覆盖。')
    return {dest:(relocated,0o600),tool:(helper,0o700),entry:(original.replace(marker,code+marker,1),0o700)}

def probe(home: Path) -> str:
    """Optional, read-only check of the *current* session. Does not start an IM."""
    import subprocess as sp
    if home==Path.home():
        try:
            r=sp.run(['/usr/bin/python3','-I','-c',_TRAY_HELPER,'--check'],stdin=sp.DEVNULL,
                     capture_output=True, timeout=15)
            if not r.returncode: return r.stdout.decode('utf-8','replace').strip()
        except (OSError,sp.SubprocessError): pass
    return '当前会话未能验证拼音设置接口，请在下次登录后从托盘打开配置。'


