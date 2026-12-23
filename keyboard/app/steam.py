# SPDX-License-Identifier: GPL-3.0-or-later
# VDF parser and active account selection from PV-Native-R3.
import os,struct,sys,tempfile,re,zlib,shlex,fcntl,time
from pathlib import Path as P
home=P.home()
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
def atomic(path,data,mode):
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as f:
        tmp=P(f.name)
        try:
            f.write(data);f.flush();os.fchmod(f.fileno(),mode);os.fsync(f.fileno())
            os.replace(tmp,path)
        finally:tmp.unlink(missing_ok=True)
def account():
    root=next(((home/d).resolve() for d in ('.local/share/Steam','.steam/root','.steam/steam') if (home/d/'userdata').is_dir()),None)
    check(root,'未找到 SteamOS 原生 Steam 的 userdata 目录')
    configs={p.name:p/'config' for p in (root/'userdata').iterdir() if p.name.isdigit() and int(p.name)>0 and (p/'config').is_dir()}
    if os.environ.get('PV_STEAM_USER'):
        check(os.environ["PV_STEAM_USER"] in configs,'请指定有效的 Steam userdata 账号编号')
        return configs[os.environ["PV_STEAM_USER"]]
    if len(configs)==1:return next(iter(configs.values()))
    login=root/'config/loginusers.vdf'
    if login.exists():
        recent=[str(int(k)&0xffffffff) for k,v in re.findall(r'"(\d{17})"\s*\{([^{}]*)\}',login.read_text(errors='ignore')) if re.search(r'"MostRecent"\s*"1"',v,re.I)]
        if len(recent)==1 and recent[0] in configs:return configs[recent[0]]
    raise ValueError('无法确定当前账号。请用 PV_STEAM_USER 环境变量指定账号编号，可选 '+', '.join(configs))

def update(wrapper,title,remove=False):
    closed()
    cfg=account()
    with (cfg/'pengvin-shortcuts.lock').open('a+b') as fp:
        fcntl.flock(fp,fcntl.LOCK_EX|fcntl.LOCK_NB)
        path=cfg/'shortcuts.vdf'
        check(not path.is_symlink(),'Steam 配置是链接，停止修改')
        def current():return path.read_bytes() if path.exists() else b''
        old=current();root=parse(old)
        kind,entries=get(root,b'shortcuts')
        check(kind==0,'找不到快捷方式表')
        matches=[]
        for k,(t,e) in entries.items():
            check(k.isdigit() and t==0,'非标准 Steam 快捷方式结构')
            try:args=shlex.split(text(e,b'LaunchOptions'))
            except ValueError:args=[]
            if text(e,b'Exe').strip('"')=='/usr/bin/bash' and args==[str(wrapper)]:matches.append(k)
        check(len(matches)<=1,'有多个键位编辑器条目，请先移除多余条目')
        if remove:
            if not matches:return
            del entries[matches[0]]
            setkey(root,b'shortcuts',(0,{str(i).encode():item for i,item in enumerate(entries.values())}))
        elif not matches:
            exe='"/usr/bin/bash"'
            appid=zlib.crc32((exe+title).encode())|0x80000000
            check(not any(get(e,b'appid')==num(appid) or text(e,b'AppName')==title for _,e in entries.values()),'键位编辑器名称或 AppID 已被其他入口使用')
            e={b'appid':num(appid),b'AppName':string(title),b'Exe':string(exe),b'StartDir':string('"'+str(wrapper.parent)+'"'),b'LaunchOptions':string('"'+str(wrapper)+'"'),b'tags':(0,{})}
            for k in (b'icon',b'ShortcutPath',b'DevkitGameID',b'FlatpakAppID'):e[k]=string('')
            for k in (b'IsHidden',b'AllowDesktopConfig',b'AllowOverlay',b'OpenVR',b'Devkit',b'DevkitOverrideAppID',b'LastPlayTime'):e[k]=num(int(k==b'AllowDesktopConfig'))
            entries[str(max(map(int,entries),default=-1)+1).encode()]=(0,e)
        else:return
        data=encode(root)
        check(parse(data)==root,'VDF 结构校验失败')
        closed();check(current()==old,'Steam 快捷方式已变化')
        if old:atomic(cfg/('shortcuts.vdf.pvkeys.'+str(time.time_ns())+'.bak'),old,0o600)
        closed();check(current()==old,'Steam 快捷方式已变化')
        atomic(path,data,0o600)
