import json,os,sys,struct,shlex,shutil,tempfile,fcntl,zlib,re,time,subprocess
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
    if len(sys.argv)>1:
        check(len(sys.argv)==2 and sys.argv[1] in configs,'请指定有效的 Steam userdata 账号编号')
        return configs[sys.argv[1]]
    if len(configs)==1:return next(iter(configs.values()))
    login=root/'config/loginusers.vdf'
    if login.exists():
        recent=[str(int(k)&0xffffffff) for k,v in re.findall(r'"(\d{17})"\s*\{([^{}]*)\}',login.read_text(errors='ignore')) if re.search(r'"MostRecent"\s*"1"',v,re.I)]
        if len(recent)==1 and recent[0] in configs:return configs[recent[0]]
    raise ValueError('无法确定当前账号。请在命令最后加空格和账号编号，可选 '+', '.join(configs))

def edit(before,wrapper,remove=False):
    root=parse(before)
    kind,entries=get(root,b'shortcuts')
    check(kind==0 and all(k.isdigit() and t==0 for k,(t,v) in entries.items()),'异常快捷方式表')
    name='Grand Theft Auto VI'
    target='"/usr/bin/bash"'
    args='"'+str(wrapper)+'"'
    matches=[]
    for k,(_,entry) in entries.items():
        exe=text(entry,b'Exe').strip('" ')
        args0=text(entry,b'LaunchOptions')
        if exe==str(wrapper) or (exe in ('/usr/bin/bash','/bin/bash') and args0.strip('" ')==str(wrapper)):
            matches.append(k)
    check(len(matches)<2,'发现多个原生入口，请先确认')
    if matches:
        if not remove:return before
        del entries[matches[0]]
    elif remove:return before
    else:
        check(not any(text(e,b'AppName')==name for _,e in entries.values()),'同名条目已存在，未修改')
        appid=zlib.crc32((target+name).encode())|0x80000000
        check(all(get(e,b'appid')!=num(appid) for _,e in entries.values()),'AppID 冲突')
        e={b'appid':num(appid),b'AppName':string(name),b'Exe':string(target),b'StartDir':string('"'+str(wrapper.parents[4])+'"'),b'LaunchOptions':string(args),b'tags':(0,{})}
        for k in ('icon','ShortcutPath','DevkitGameID','FlatpakAppID'):e[k.encode()]=string('')
        for k in ('IsHidden','AllowDesktopConfig','AllowOverlay','OpenVR','Devkit','DevkitOverrideAppID','LastPlayTime'):e[k.encode()]=num(int(k in ('AllowDesktopConfig','AllowOverlay')))
        entries[str(max(map(int,entries),default=-1)+1).encode()]=(0,e)
    setkey(root,b'shortcuts',(0,{str(i).encode():v for i,v in enumerate(entries.values())}))
    out=encode(root)
    check(parse(out)==root,'写入前回读失败')
    return out

def main():
    os.umask(0o077)
    check(os.getuid()!=0,'不要用 sudo')
    remove=sys.argv[1:2]==['--remove']
    if remove:sys.argv.pop(1)
    wrapper=home/'.local/share/PengVIn/native-r3/launch-r4.sh'
    check(remove or wrapper.is_file(),'需要先安装 native')
    closed()
    cfg=account()
    check(cfg.resolve()==cfg and cfg.is_relative_to(home) and cfg.stat().st_uid==os.getuid(),'账号路径异常')
    f=os.open(cfg,os.O_DIRECTORY|os.O_RDONLY|os.O_NOFOLLOW)
    fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
    p=cfg/'shortcuts.vdf'
    def current():
        check(not p.is_symlink() and (not p.exists() or p.is_file() and p.stat().st_uid==os.getuid()),'文件异常')
        return p.read_bytes() if p.exists() else b''
    old=current()
    new=edit(old,wrapper,remove)
    if old==new:return print('无需操作')
    closed();check(old==current(),'Steam 正在更新快捷方式')
    if old:atomic(cfg/'shortcuts.vdf.PV.bak',old,0o600)
    atomic(p,new,0o600)
    print('已移除原生入口' if remove else '已登记 Grand Theft Auto VI，保持 Proton 关闭')
if __name__=='__main__':
    try:main()
    except (ValueError,OSError) as e:sys.exit(str(e))
