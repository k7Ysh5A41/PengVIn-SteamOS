# SPDX-License-Identifier: GPL-3.0-or-later
"""PengVIn RICO key bindings. Keep the byte ranges outside key names intact."""
from pathlib import Path as P
from dataclasses import dataclass
import copy, json, os, re, shlex, tomllib, time, tempfile, stat, hashlib, fcntl

HERE=P(__file__).resolve().parent
KEYS=('LeftClick RightClick MiddleClick Mouse4 Mouse5 WheelUp WheelDown Space Enter Esc Tab Shift Ctrl Alt Backspace '
      'RightShift RightCtrl RightAlt CapsLock Insert Delete Home End PageUp PageDown ArrowUp ArrowDown ArrowLeft ArrowRight '
      'Comma Period Minus Equals LeftBracket RightBracket Semicolon Quote Slash Backslash Backquote').split()
KEYS=list('ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789')+['F'+str(n) for n in range(1,13)]+KEYS+['Numpad'+str(n) for n in range(10)]
KEYMAP={k.lower():k for k in KEYS}
SPECIAL=dict(MOVE_FORWARD='W',MOVE_BACK='S',MOVE_LEFT='A',MOVE_RIGHT='D',PARTIAL_PRESS='Insert')
PADS=set('TRIANGLE SQUARE CROSS CIRCLE L3 R3 R2 L2 DPAD_UP DPAD_RIGHT OPTIONS L1 R1 DPAD_DOWN DPAD_LEFT VIEW'.split())

def require(ok,why):
    if not ok:raise ValueError(why)
def safe_read(p,limit=1048576):
    require(p.is_file() and p.stat().st_size<=limit,'文件不存在或过大  '+str(p))
    return p.read_bytes()
def atom(p,data,mode=0o600):
    p.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=p.parent,delete=False) as f:
        tmp=P(f.name)
        try:
            os.fchmod(f.fileno(),mode)
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        except BaseException:
            tmp.unlink(missing_ok=True);raise
    try:os.replace(tmp,p)
    finally:tmp.unlink(missing_ok=True)
    d=os.open(p.parent,os.O_RDONLY|os.O_DIRECTORY)
    try:os.fsync(d)
    finally:os.close(d)

@dataclass(frozen=True)
class Row:
    action:str
    key:str
    cond:str
    start:int
    end:int
    slot:int
    line:int
    @property
    def uid(self):return (self.action,self.slot)

def parse(text):
    result=[];pos=0;slots={}
    for line_no,line in enumerate(text.splitlines(keepends=True),1):
        body=line.split('#',1)[0]
        if body.strip():
            name,eq,seq=body.partition('=')
            action=name.strip()
            why=f'第 {line_no} 行无法识别，未改动原文件'
            require(eq and re.fullmatch(r'(?:[A-Za-z_]\w*|0x[0-9a-fA-F]{1,8})',action),why)
            single=action in SPECIAL or action.startswith('PAD_')
            cursor=pos+len(name)+1
            cnt=0
            for item in seq.split(','):
                token=item.strip()
                if token:
                    m=re.fullmatch(r'([a-zA-Z0-9]+)([!@^]|\s+(?:if|unless)\s+.+)?',token)
                    require(m and m[1].lower() in KEYMAP,why+'  '+token[:24])
                    require(not single or (not cnt and not m[2]),why)
                    begin=cursor+len(item)-len(item.lstrip())
                    idx=slots.get(action,0);slots[action]=idx+1
                    result.append(Row(action,KEYMAP[m[1].lower()],(m[2] or '').strip(),begin,begin+len(m[1]),idx,line_no))
                    cnt+=1
                cursor+=1+len(item)
            require(cnt,why)
        pos+=len(line)
    require(result,'没有可编辑的键位')
    return result

def include_movement(text):
    actions={r.action for r in parse(text)}
    missing=[f'{k} = {v}' for k,v in SPECIAL.items() if k not in actions]
    if not missing:return text
    nl='\r\n' if '\r\n' in text else '\n'
    return text+('' if text.endswith('\n') else nl)+nl.join(missing)+nl

def changes(rows,index,key):
    require(key in KEYS,'这个键不受 PV 支持')
    row=rows[index]
    if key==row.key:return {}
    used=[i for i,r in enumerate(rows) if r.key==key and i!=index]
    edits={index:key}
    if row.action in SPECIAL:
        edits.update({i:row.key for i in used})
    else:
        require(not any(rows[i].action in SPECIAL for i in used),'这个键已用于移动或半按，请先改对应的独占键。')
        require(not any(rows[i].action==row.action and rows[i].cond==row.cond for i in used),'该动作已有相同的按键和条件。')
    return edits

def replace(text,rows,edits):
    for i,key in sorted(edits.items(),reverse=True):
        r=rows[i]
        require(text[r.start:r.end].lower()==r.key.lower() and key in KEYS,'键位表已变化，请重新打开')
        text=text[:r.start]+key+text[r.end:]
    checked=parse(text)
    require(len(rows)==len(checked) and all((o.uid,o.cond,edits.get(i,o.key))==(n.uid,n.cond,n.key) for i,(o,n) in enumerate(zip(rows,checked))),'校验失败，未写入')
    return text

def inline_text(spec):
    out=[]
    for entry in spec.split(';'):
        if not entry.strip():continue
        k,sep,actions=entry.partition('=')
        require(sep and k.strip().lower() in KEYMAP,'内联键位格式无法识别')
        for a in actions.split(','):
            a=a.strip()
            if a:
                if not (a.startswith(('INPUT_','0x')) or a in SPECIAL):a='INPUT_'+a
                out.append(f'{a} = {k.strip()}\n')
    return ''.join(out)
def inline_spec(text):
    groups={}
    for row in parse(text):
        require(not row.cond and not row.action.startswith('PAD_'),'内联键位不支持这条规则')
        groups.setdefault(row.key,[]).append(row.action)
    return {'keys':';'.join(k+'='+','.join(v) for k,v in groups.items())}

def lookup(root,parts,default=None):
    for part in parts:
        if not isinstance(root,dict) or part not in root:return default
        root=root[part]
    return root

def quoted(value):return json.dumps(value,ensure_ascii=False)
def as_toml(value):
    if isinstance(value,str):return quoted(value)
    require(isinstance(value,dict) and set(value)=={'keys'},'未知的键位类型')
    return '{ keys = '+quoted(value['keys'])+' }'
def field(k):return k if re.fullmatch('[A-Za-z0-9_-]+',k) else quoted(k)
def patch(text,parts,value):
    """Change only the target assignment. Reparse and compare all TOML values."""
    orig=tomllib.loads(text)
    expected=copy.deepcopy(orig)
    d=expected
    for part in parts[:-1]:
        d=d.setdefault(part,{})
        require(isinstance(d,dict),'无法识别 PV 配置结构')
    d[parts[-1]]=value
    nl='\r\n' if '\r\n' in text else '\n'
    lines=text.splitlines(keepends=True)
    headers=[((),0)]
    current=()
    candidates=[]
    for i,l in enumerate(lines):
        if l.lstrip().startswith('['):
            try:
                data=tomllib.loads(l)
                names=[]
                while isinstance(data,dict) and len(data)==1:
                    k,data=next(iter(data.items()));names.append(k)
                current=tuple(names) if isinstance(data,dict) and not data else None
                if current is not None:headers.append((current,i+1))
            except (ValueError,TypeError):current=None
        if current is None or '=' not in l or 'key_binds' not in l:continue
        if current!=parts[:len(current)] or len(current)>=len(parts):continue
        try: data=tomllib.loads(l)
        except ValueError:continue
        if lookup(data,parts[len(current):]) is None:continue
        # Accept a normal key, a dotted assignment and a one-line inline map.
        m=re.match(r"""^([ \t]*(?:(?:[a-zA-Z0-9_-]+|"[^"]*"|'[^']*')[ \t]*\.[ \t]*)*(?:key_binds|"key_binds"|'key_binds')[ \t]*=[ \t]*)(.*)$""",l.rstrip('\r\n'))
        if not m:continue
        tail=m[2]
        inquote=None;esc=False;stop=len(tail)
        for j,ch in enumerate(tail):
            if esc:esc=False;continue
            if inquote=='"' and ch=='\\':esc=True;continue
            if inquote:
                if ch==inquote:inquote=None
            elif ch in "'\"":inquote=ch
            elif ch=='#':stop=j;break
        suffix=tail[len(tail[:stop].rstrip()):]+l[len(l.rstrip('\r\n')):]
        candidates.append(''.join(lines[:i]+[m[1]+as_toml(value)+suffix]+lines[i+1:]))
    if lookup(orig,parts) is None:
        for section,at in sorted(headers,key=lambda x:len(x[0]),reverse=True):
            if section!=parts[:len(section)] or len(section)>=len(parts):continue
            ins='.'.join(field(p) for p in parts[len(section):])+' = '+as_toml(value)+nl
            lead=''.join(lines[:at])
            if lead and not lead.endswith('\n'):lead+=nl
            candidates.append(lead+ins+''.join(lines[at:]))
        candidates.append(text+nl+'['+'.'.join(field(p) for p in parts[:-1])+']'+nl+'key_binds = '+as_toml(value)+nl)
    for out in candidates:
        try:
            if tomllib.loads(out)==expected:return out
        except ValueError:pass
    raise ValueError('无法在保留其他设置的前提下改写该 TOML，请检查 input.key_binds 的写法。')

def identify(home,xdg):
    script=home/'.local/share/PengVIn/native-r3/launch.sh'
    if not script.exists():return (xdg/'PengVIn/config.toml').resolve(),None,None
    raw=safe_read(script)
    found=[]
    for line in raw.decode('utf-8-sig').splitlines():
        if 'pengvin' not in line or 'run' not in line:continue
        try: argv=shlex.split(line,comments=True)
        except ValueError:continue
        if argv[:1]==['exec']:argv=argv[1:]
        if len(argv)<4 or P(argv[0]).name!='pengvin' or argv[1:3]!=['run','--config']:continue
        cfg=P(argv[3]);profile=None
        require(cfg.is_absolute() and '$' not in argv[3],'启动配置路径不是绝对路径，无法定位')
        args=argv[4:]
        while args:
            if len(args)>=2 and args[0]=='--profile':profile=args[1]
            elif len(args)>=2 and args[0]=='--set':
                require(not args[1].startswith(('input.key_binds','input.keyboard_mouse')),'启动参数覆盖了输入设置，未写入')
            else:raise ValueError('Native R3 出现未知启动参数，未写入')
            args=args[2:]
        found.append((cfg.resolve(),profile,raw))
    require(len(found)==1,'无法唯一定位 Native R3 的 PV 启动配置')
    return found[0]

class Store:
    def __init__(self,home=None,xdg=None):
        self.home=P(home or P.home())
        self.xdg=P(xdg or (os.getenv('XDG_CONFIG_HOME') if home is None else '') or self.home/'.config')
        self.ident=identify(self.home,self.xdg)
        self.cfg,self.profile,_=self.ident
        require(self.cfg.is_file(),'未找到 PV 配置。请先从原入口启动一次游戏。  '+str(self.cfg))
        self.raw=safe_read(self.cfg,4194304)
        self.text=self.raw.decode('utf-8-sig'); self.obj=tomllib.loads(self.text)
        self.prefix=() if self.profile is None else ('profile',self.profile)
        require(not self.prefix or isinstance(lookup(self.obj,self.prefix),dict),'找不到启动器选择的配置档')
        self.fields=self.prefix+('input','key_binds')
        self.enabled=lookup(self.obj,self.prefix+('input','keyboard_mouse'),lookup(self.obj,('input','keyboard_mouse'),True))
        self.original=lookup(self.obj,self.fields,lookup(self.obj,('input','key_binds'),'built-in'))
        ident=hashlib.sha256(quoted([str(self.cfg),self.profile]).encode()).hexdigest()[:16]
        self.root=self.cfg.parent/'bindings'/'pv-keys'/ident
        self.source=None;self.source_raw=None
        baked=HERE/'defaults.txt'
        src=self.home/'.local/share/PengVIn/rr-manager/source/config/key-binds.rdr2.txt'
        same=False
        if self.ident[2] is not None and src.is_file() and b'/rr-manager/builds/' in self.ident[2]:
            try:
                candidate=safe_read(src).decode('utf-8-sig')
                if len(parse(candidate))>=50:same=True
            except (OSError,ValueError):pass
        self.defaults=include_movement(candidate if same else safe_read(baked).decode('utf-8-sig'))
        self.default_label='本机 RR 源码' if same else '随附默认表'
        self.inline=isinstance(self.original,dict)
        if self.original=='built-in':
            self.active=self.defaults;self.origin='内置 · '+self.default_label
        elif self.inline:
            self.active=include_movement(inline_text(self.original['keys']));self.origin='内联键位'
        else:
            require(isinstance(self.original,str),'无法识别当前键位来源')
            path=self.original
            if path.startswith('~/'):path=str(self.home/path[2:])
            p=P(path)
            if not p.is_absolute():
                options={f.resolve() for f in (self.home/p,self.cfg.parent/p) if f.is_file()}
                require(len(options)==1,'相对路径无法唯一确定，未写入')
                p=next(iter(options))
            self.source=p.resolve()
            self.source_raw=safe_read(self.source)
            self.active=include_movement(self.source_raw.decode('utf-8-sig'))
            self.origin='自定义文件'
        self.default_keys={r.uid:r.key for r in parse(self.defaults)}
        self.snapshot=self.history()
    def history(self):
        if not self.root.is_dir():return None
        files=sorted(self.root.glob('backup-*.json'))
        return files[-1] if files else None
    def previous(self):
        require(self.snapshot is not None,'还没有上一次保存记录')
        data=json.loads(safe_read(self.snapshot,4194304))
        require(data['config']==str(self.cfg) and data['profile']==self.profile,'备份不属于这个配置')
        parse(data['text'])
        return data
    def validate(self):
        require(self.ident==identify(self.home,self.xdg),'PV 启动项已改变，请重开编辑器')
        require(safe_read(self.cfg,4194304)==self.raw,'配置已被其他程序修改，请重开编辑器')
        if self.source:require(safe_read(self.source)==self.source_raw,'原键位文件已变化，请重开编辑器')
        require(self.snapshot==self.history(),'已有更新的备份，请重开编辑器')
    def commit(self,text,mode='edit'):
        require(mode in ('edit','default','restore'),'保存方式无效')
        self.root.mkdir(parents=True,exist_ok=True)
        with (self.root/'editor.lock').open('ab') as f:
            fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
            self.validate()
            inline=self.inline
            builtin=mode=='default'
            if mode=='restore':
                prior=self.previous();text=prior['text'];inline=prior['inline'];builtin=prior['builtin']
            if builtin:value='built-in'
            else:
                parse(text)
                require(len(text.encode())<=1048576,'键位文件超过 1 MB')
                if inline:value=inline_spec(text)
                else:
                    sig=hashlib.sha256(text.encode()).hexdigest()[:20]
                    target=self.root/('keys-'+sig+'.txt')
                    value=str(target)
            out=patch(self.text,self.fields,value)
            new=(b'\xef\xbb\xbf' if self.raw.startswith(b'\xef\xbb\xbf') else b'')+out.encode()
            if new==self.raw:return
            stamp=str(time.time_ns())
            before=dict(config=str(self.cfg),profile=self.profile,text=self.active,inline=self.inline,builtin=self.original=='built-in')
            if not builtin and not inline:
                if target.exists():require(safe_read(target)==text.encode(),'同名键位副本已被外部改动')
                else:atom(target,text.encode())
            backed=self.root/f'config-{stamp}.toml.bak'
            history=self.root/f'backup-{stamp}.json'
            atom(backed,self.raw)
            require(backed.read_bytes()==self.raw,'配置备份校验失败')
            self.validate()
            atom(history,json.dumps(before,ensure_ascii=False).encode())
            try:
                require(self.cfg.read_bytes()==self.raw,'配置发生变动，保存已取消')
                atom(self.cfg,new,stat.S_IMODE(self.cfg.stat().st_mode))
            except BaseException:
                if self.cfg.read_bytes()==self.raw:history.unlink(missing_ok=True)
                raise
            require(self.cfg.read_bytes()==new,'写入后文件发生变动，请检查配置')
