# PV-R13.4 native | Gamescope 3.17.2 compatibility
import ctypes as C, os, subprocess, signal, time, fcntl, sys, re, tempfile, shutil
from pathlib import Path
home=Path.home()
if (home/".config/PengVIn/preview-shm").is_file():os.environ["PV_MIRROR_SHM"]="1"
base=home/'.local/share/PengVIn/native-r3'
standalone=sys.argv[1:2]==['--standalone']
native=base/'launch.sh'
layer_dir=base/'x71qn-r13.4'
if standalone:
    base=home/'.local/share/PengVIn/hdr-r13'
    layer_dir=Path(__file__).resolve().parent
logbase=home/'pv_logs'
def logbase_ok():
    import stat
    try:
        logbase.mkdir(mode=0o700,exist_ok=True)
        st=logbase.lstat()
        return (logbase.resolve()==logbase and stat.S_ISDIR(st.st_mode) and st.st_uid==os.getuid()
                and not st.st_mode&0o077 and st.st_dev==home.stat().st_dev and not logbase.is_mount())
    except (OSError,RuntimeError):return False
def usable_log(p):
    import stat
    if not logbase_ok() or p.parent!=logbase:return False
    try:
        st=p.lstat()
        return stat.S_ISREG(st.st_mode) and st.st_uid==os.getuid() and st.st_nlink==1
    except FileNotFoundError:return True
    except OSError:return False
out=logbase/'PV-R13.log'
def value(p):
    try:return p.read_text().strip()
    except OSError:return '?'
def sync_log(out=out):
    # The active log is already local. No second destination.
    return False
def note(msg):
    print(time.strftime('%H:%M:%S'),msg,file=log,flush=True)
class Display:
    key='GAMESCOPE_COMPOSITE_FORCE'
    def __init__(self,screen_name=None):
        x=C.CDLL('libX11.so.6')
        ptr=C.c_void_p; u=C.c_ulong; i=C.c_int; by=C.POINTER(C.c_ubyte)
        def fn(name,res,*args):
            f=getattr(x,name);f.restype=res;f.argtypes=args;return f
        self.d=fn('XOpenDisplay',ptr,C.c_char_p)(screen_name)
        if not self.d:raise ValueError('XOpenDisplay failed')
        self.w=fn('XDefaultRootWindow',u,ptr)(self.d)
        self.atom=fn('XInternAtom',u,ptr,C.c_char_p,i)
        self.read=fn('XGetWindowProperty',i,ptr,u,u,C.c_long,C.c_long,i,u,C.POINTER(u),C.POINTER(i),C.POINTER(u),C.POINTER(u),C.POINTER(by))
        self.free=fn('XFree',i,ptr)
        self.close=fn('XCloseDisplay',i,ptr)
    def available(self,key):
        return bool(self.atom(self.d,key.encode(),1))
    def get(self,key=key):
        a=self.atom(self.d,key.encode(),1)
        if not a:return None
        kind,num,left=C.c_ulong(),C.c_ulong(),C.c_ulong()
        fmt=C.c_int();data=C.POINTER(C.c_ubyte)()
        status=self.read(self.d,self.w,a,0,1,0,0,C.byref(kind),C.byref(fmt),C.byref(num),C.byref(left),C.byref(data))
        try:
            if status:raise ValueError('XGetWindowProperty failed')
            if not kind.value:return None
            if kind.value!=6 or fmt.value!=32 or num.value!=1 or left.value:
                if key not in (self.key,'GAMESCOPE_COLOR_MANAGEMENT_DISABLE'):return 'non-scalar'
                raise ValueError('unexpected Gamescope property type')
            return C.cast(data,C.POINTER(C.c_ulong))[0]
        finally:
            if data:self.free(data)
class Reader:
    def __init__(self,status):
        self.folder=Path(os.getenv('XDG_STATE_HOME') or home/'.local/state')/'PengVIn/runs'
        self.status=status/'pv-output'
        self.paths={}
        self.old={p for p in self.folder.glob('*.log')}
        self.last={}
        self.source=None
        self.report(-1)
    def report(self,mode):
        f=self.status.with_suffix('.tmp')
        f.write_text(str(mode))
        f.replace(self.status)
    def feed(self,line):
        line=re.sub(r'\x1b\[[0-9;]*m','',line)
        event=None
        if 'title swapchain recreated' in line:
            event='title swapchain recreated'
            match=re.search(r'\bcolor_space=(\d+)',line)
            cs=int(match[1]) if match else None
        elif 'HDR10 swapchain metadata set' in line:
            # PengVIn only sets this on a successfully created HDR10 chain.
            # A display probe, menu preference or DRM signal is insufficient.
            event='HDR10 swapchain metadata set'
            cs=1000104008
        if event:
            mode={1000104008:1,0:0}.get(cs,-1)
            if self.last.get('cs')!=cs or 'cs' not in self.last:
                self.report(mode)
                self.last['cs']=cs
                note('PV output='+{1:'HDR10',0:'SDR',-1:'unknown'}[mode]+' '+line[line.index(event):][:200])
        for tag in ('HDR mode:','HDR10 probe:','HDR: display luminance','HDR10 swapchain metadata','HardwareMonitor 1.'):
            if tag in line:
                msg=line[line.index(tag):][:4096]
                if msg!=self.last.get(tag):note(msg);self.last[tag]=msg
    def poll(self):
        if standalone and not self.source:
            choices=[p for p in self.folder.glob('*.log') if p not in self.old and not p.name.endswith('.kernel.log') and not p.is_symlink()]
            if choices:
                self.source=max(choices,key=lambda p:p.stat().st_mtime_ns)
                note('reading new PV run log: '+self.source.name)
        self.scan(logbase/'PV-Native.log',bool(self.source and self.source.is_file() and not self.source.is_symlink()))
        if self.source:self.scan(self.source,False)
    def scan(self,p,wsi_only):
        if not p.is_file() or p.is_symlink():return
        if p.name=='PV-Native.log' and p.stat().st_mtime_ns==getattr(self,'oldtime',-1):return
        with p.open('rb') as f:
            pos=self.paths.get(p,0)
            if f.seek(0,2)<pos:pos=0
            f.seek(pos)
            data=f.read(4<<20)
            end=data.rfind(b'\n')+1
            if not end and len(data)==4<<20:end=len(data)
            self.paths[p]=pos+end
            for l in data[:end].splitlines():
                if not standalone and p==logbase/'PV-Native.log' and l.startswith(b'run '):
                    # Follow this launch, never an unrelated run or a path supplied by a log.
                    m=re.fullmatch(rb'run (\d{8}-\d{6}-\d+), log (.+)',l)
                    if m:
                        self.source=None;wsi_only=False
                        src=self.folder/(m[1].decode()+'.log')
                        if os.fsencode(src)==m[2] and src not in self.old and src.is_file() and not src.is_symlink():
                            self.source=src;wsi_only=True
                            note('reading current PV run log: '+src.name)
                if any(t in l for t in (b'server hdr output enabled:',b'hdr formats exposed to client:',b'layer client flags:',b'canBypassXWayland:',b'Creating swapchain for',b'colorSpace:',b'colorspace:')):
                    line=l.decode(errors='replace').strip()[:280]
                    if line not in self.last and len(self.last)<80:
                        note('WSI '+line);self.last[line]=True
                if wsi_only:continue
                if b'HDR' in l or b'title swapchain recreated' in l or b'HardwareMonitor' in l:
                    self.feed(l.decode(errors='replace'))
import struct, math, hashlib
def decode_pq(x):
    v=(x/65535.0)**(32/2523)
    return 10000*(max(0,v-3424/4096)/(2413/128-2392/128*v))**(16384/2610)
def xy(rgb):
    r,g,b=map(decode_pq,rgb)
    X=.6369580483*r+.1446169036*g+.1688809752*b
    Y=.262700212*r+.677998072*g+.059301716*b
    Z=.028072693*g+1.060985058*b
    total=X+Y+Z
    if total<0.05:return None
    return [round(X/total,6),round(Y/total,6)]

def describe(buf,cube):
    # DRM color_lut is 3 x u16 + reserved. Gamescope indexes red fastest.
    info=dict(size=len(buf),sha=hashlib.sha256(buf).hexdigest()[:16])
    count=len(buf)//8
    if len(buf)%8 or count<2:return info
    n=round(count**(1/3)) if cube else count
    if cube and (n**3!=count or not 5<=n<=33):return info
    if not cube and n>16384:return info
    vals=list(struct.iter_unpack('<4H',buf))
    if any(row[3] for row in vals):return info
    info['n']=n
    scale=[round(j*65535/(n-1)) for j in range(n)]
    if not cube:
        info['maxErr16']=max(abs(row[k]-scale[i]) for i,row in enumerate(vals) for k in range(3))
        info['mid']=vals[n//2][:3]
        return info
    info['maxErr16']=max(max(abs(r-scale[i%n]),abs(g-scale[i//n%n]),abs(b-scale[i//(n*n)]))
                         for i,(r,g,b,_) in enumerate(vals))
    info['black']=vals[0][:3];info['white']=vals[-1][:3]
    probes=[]
    for f in (.375,.5,1):
        j=round(f*(n-1))
        colors=[vals[j*step][:3] for step in (1,n,n*n)]
        probes.append(dict(i=j,rgb=colors,xy=[xy(v) for v in colors]))
    info['axes']=probes
    return info

def reference(s):
    # Only use startup DP-1 metadata as a candidate reference, never game mastering primaries.
    m=re.search(r'xy50000=([0-9,]+)',meta(s))
    if not m:return None
    a=[int(v)/50000 for v in m[1].split(',') if v]
    if len(a)!=8:return None
    if (.65<a[0]<.703 and .26<a[1]<.32 and .20<a[2]<.34 and .60<a[3]<.77
        and .11<a[4]<.19 and .03<a[5]<.1 and .29<a[6]<.34 and .30<a[7]<.36):return a[:4]

def width(cube,ref):
    if not ref or not cube.get('axes'):return None
    base=(.64,.33,.30,.60)
    delta=[a-b for a,b in zip(ref,base)]
    norm=sum(v*v for v in delta)
    if norm<.0004:return None
    widths=[]
    for item in cube['axes']:
        red,green,blue=item['xy']
        if not (red and green and blue and abs(blue[0]-.15)<.03 and abs(blue[1]-.06)<.035):return None
        diff=[a-b for a,b in zip(red+green,base)]
        w=sum(a*b for a,b in zip(diff,delta))/norm
        residual=math.sqrt(sum((a-w*b)**2 for a,b in zip(diff,delta)))
        if residual>.012 or not -.15<=w<=1.15:return None
        widths.append(w)
    if max(widths)-min(widths)>.1:return None
    return round(sum(widths)/len(widths),3)

def plane_tables(fd,gb,fb,fields):
    data={}
    for key,prop in [('cube','AMD_PLANE_LUT3D'),('shaper','AMD_PLANE_SHAPER_LUT')]:
        bid=fields.get(prop,'0')
        if not bid.isdigit() or not int(bid):continue
        b=gb(fd,int(bid))
        if b:
            try:
                if 0<b.contents.length<=2**21 and b.contents.data:
                    data[key]=describe(C.string_at(b.contents.data,b.contents.length),key=='cube')
            finally:fb(b)
    return data

def drm_status():
    # Optional read-only connector query, executed in a short-lived child.
    import struct
    L=C.CDLL('libdrm.so.2');U=C.c_uint32;Q=C.c_uint64;I=C.c_int;ptr=C.POINTER
    class Props(C.Structure):
        _fields_=[('n',U),('keys',ptr(U)),('values',ptr(Q))]
    class Enum(C.Structure):
        _fields_=[('value',Q),('name',C.c_char*32)]
    class Prop(C.Structure):
        _fields_=[('id',U),('flags',U),('name',C.c_char*32),('nv',I),('v',ptr(Q)),('ne',I),('e',ptr(Enum))]
    class Blob(C.Structure):
        _fields_=[('id',U),('length',U),('data',C.c_void_p)]
    def fn(name,rv,*args):
        f=getattr(L,'drmMode'+name);f.argtypes=args;f.restype=rv;return f
    get=fn('ObjectGetProperties',ptr(Props),I,U,U);free=fn('FreeObjectProperties',None,ptr(Props))
    prop=fn('GetProperty',ptr(Prop),I,U);fp=fn('FreeProperty',None,ptr(Prop))
    gb=fn('GetPropertyBlob',ptr(Blob),I,U);fb=fn('FreePropertyBlob',None,ptr(Blob))

    class Planes(C.Structure):
        _fields_=[('count',U),('ids',ptr(U))]
    planes=fn('GetPlaneResources',ptr(Planes),I)
    freeplanes=fn('FreePlaneResources',None,ptr(Planes))
    cap=L.drmSetClientCap
    cap.argtypes=[I,Q,Q];cap.restype=I
    def props(fd,oid,kind):
        obj=get(fd,oid,kind)
        if not obj:return {}
        found={}
        for i in range(min(obj.contents.n,512)):
            item=prop(fd,obj.contents.keys[i])
            if not item:continue
            name=item.contents.name.decode(errors='replace');v=obj.contents.values[i]
            if name in ('MODE_ID','VRR_ENABLED','vrr_capable','Colorspace','max bpc','HDR_OUTPUT_METADATA','Broadcast RGB','link-status','CRTC_ID','AMD_CRTC_REGAMMA_TF','GAMMA_LUT','DEGAMMA_LUT','CTM','AMD_PLANE_BLEND_TF','AMD_PLANE_DEGAMMA_TF','AMD_PLANE_SHAPER_TF','AMD_PLANE_LUT3D','COLOR_PIPELINE','type','AMD_PLANE_SHAPER_LUT','AMD_PLANE_CTM','AMD_PLANE_DEGAMMA_LUT','AMD_PLANE_HDR_MULT'):
                label=str(v)
                if item.contents.flags&8 and item.contents.e:
                    for j in range(min(item.contents.ne,256)):
                        e=item.contents.e[j]
                        if e.value==v:label=e.name.decode(errors='replace');break
                if name=='HDR_OUTPUT_METADATA' and v:
                    b=gb(fd,v)
                    if b:
                        if b.contents.length>=6 and b.contents.data:
                            buf=C.string_at(b.contents.data,min(32,b.contents.length))
                            label+=' EOTF='+str(buf[4])+(' (PQ)' if buf[4]==2 else '')
                            if len(buf)>=30 and buf[4]==2:
                                label+=' '+details(buf)
                        fb(b)
                if name=='MODE_ID' and v:
                    b=gb(fd,v)
                    if b:
                        if b.contents.length>=32 and b.contents.data:
                            label+=' '+rate(C.string_at(b.contents.data,32))
                        fb(b)
                found[name]=label
            fp(item)

        free(obj)
        return found
    def info(d):return ' '.join(k+'='+v for k,v in d.items())
    for p in Path('/sys/class/drm').glob('card[0-9]*-*'):
        if not re.fullmatch(r'card[0-9]+-(?:DP|HDMI-A)-[0-9]+(?:-[0-9]+)*',p.name):continue
        card=p.name.split('-',1)[0]
        if not card[4:].isdigit() or value(p.parent/card/'device/vendor')!='0x1002':continue
        connstate=value(p/'status')
        enabled=value(p/'enabled')
        if connstate!='connected' or enabled!='enabled':
            print(p.name,connstate,enabled)
            continue
        cid=value(p/'connector_id')
        if not cid.isdigit():continue
        fd=os.open('/dev/dri/'+card,os.O_RDONLY|os.O_CLOEXEC)

        # Per-fd property visibility only. No modesets or atomic commits.
        cap(fd,3,1)
        conn=props(fd,int(cid),0xc0c0c0c0)
        print(p.name,connstate,enabled,info(conn))
        crtc=int(conn.get('CRTC_ID','0'))
        if crtc:
            print('crtc',crtc,info(props(fd,crtc,0xcccccccc)))
            ps=planes(fd)
            if ps:
                for j in range(min(ps.contents.count,64)):
                    plane=ps.contents.ids[j]
                    fields=props(fd,plane,0xeeeeeeee)
                    if fields.get('CRTC_ID')==str(crtc):
                        print('plane',plane,info(fields))
                        if p.name==card+'-DP-1':
                            try:
                                t=plane_tables(fd,gb,fb,fields)
                                t.update(plane=plane,type=fields.get('type'),input=fields.get('AMD_PLANE_DEGAMMA_TF'),blend=fields.get('AMD_PLANE_BLEND_TF'))
                                print('table '+json.dumps(t,separators=(',',':')))
                            except Exception as e:print('probe error',type(e).__name__)
                freeplanes(ps)
        os.close(fd)

import json
def replace(path,v):
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as f:
        temp=Path(f.name)
        f.write(str(v).encode())
    try:temp.replace(path)
    finally:temp.unlink(missing_ok=True)

def xinfo(action,expected=0):
    app=Display()
    idx=app.get('GAMESCOPE_XWAYLAND_SERVER_ID')
    pid=app.get('GAMESCOPE_PID')
    root=app if idx==0 else Display(b':0')
    if not (isinstance(pid,int) and pid>0 and root.get('GAMESCOPE_PID')==pid and
            root.get('GAMESCOPE_XWAYLAND_SERVER_ID')==0 and type(idx)==int):
        raise ValueError('mismatched Gamescope server')
    def read():
        r={k:root.get('GAMESCOPE_'+k) for k in ('DISPLAY_HDR_ENABLED','DISPLAY_SUPPORTS_HDR','HDR_OUTPUT_FEEDBACK','COLOR_MANAGEMENT_DISABLE','COMPOSITE_FORCE','VRR_ENABLED','VRR_CAPABLE','VRR_FEEDBACK')}
        r['HDR_ITM_ENABLE']=root.get('GAMESCOPE_HDR_ITM_ENABLE')
        for k in ('COLOR_SDR_GAMUT_WIDENESS','HDR_INPUT_GAIN','SDR_INPUT_GAIN','SDR_ON_HDR_CONTENT_BRIGHTNESS'):
            raw=root.get('GAMESCOPE_'+k)
            if type(raw)==int:
                f=struct.unpack('=f',struct.pack('=I',raw&0xffffffff))[0]
                r[k]=[raw,f if math.isfinite(f) else None]
            else:r[k]=raw
        r.update(pid=pid,app_id=idx,app_hdr=app.get('GAMESCOPE_HDR_OUTPUT_FEEDBACK'))
        return r
    r=read()
    if action=='wait':
        stable=0
        for _ in range(24):
            if r['DISPLAY_HDR_ENABLED']==0:break
            stable=(stable+1 if r['app_hdr']==1 else 0)
            if stable>=3:break
            time.sleep(.2);r=read()
    print(json.dumps(r),flush=True)
    if root is not app:root.close(root.d)
    app.close(app.d)

def helper(*args,timeout=2):
    try:
        p=subprocess.run(['/usr/bin/python3','-I',__file__,*args],capture_output=True,text=True,timeout=timeout)
        if p.returncode==0:return p.stdout.strip()
        note(args[0]+' failed '+p.stderr.strip()[-180:])
    except (OSError,subprocess.TimeoutExpired) as e:note(str(e))
    return ''
def snapshot(action='read',pid=0):
    if not (os.getenv('GAMESCOPE_WAYLAND_DISPLAY') or 'gamescope' in os.getenv('XDG_CURRENT_DESKTOP','').lower()):return {}
    try:return json.loads(helper('--x',action,str(pid),timeout=7 if action=='wait' else 2) or '{}')
    except ValueError:return {}

def signal_code(s):
    rows=[l for l in s.splitlines() if re.match(r'^card[0-9]+-DP-[0-9]+(?:-[0-9]+)* connected enabled ',l)]
    dp=[l for l in rows if '-DP-1 ' in l]
    if len(dp)==1:rows=dp
    if len(rows)!=1:return -1
    row=rows[0]
    if 'EOTF=2 (PQ)' in row:return 1 if 'Colorspace=BT2020_RGB' in row else 2
    if re.search(r'\b(?:EOTF=0|HDR_OUTPUT_METADATA=0)\b',row):return 0
    return -1


def details(buf):
    # Linux hdr_output_metadata -> hdr_metadata_infoframe, native little-endian
    import struct
    nums=struct.unpack_from('<12H',buf,6)
    return 'xy50000='+','.join(str(v) for v in nums[:8])+' maxMinCLLFALL='+','.join(str(v) for v in nums[8:])

def meta(s):
    for line in s.splitlines():
        if re.match(r'^card[0-9]+-DP-1 connected enabled ',line):
            match=re.search(r'xy50000=[0-9,]+ maxMinCLLFALL=[0-9,]+',line)
            if match:return match.group()
    return ''

def rate(buf):
    import struct
    m=struct.unpack_from('<I10HII',buf)
    if not (m[4] and m[9]):return ''
    hz=m[0]*1000/(m[4]*m[9])
    if m[12]&16:hz*=2
    if m[12]&32:hz/=2
    return 'mode=%dx%d@%.3f'%(m[1],m[6],hz/max(m[10],1))

def vrr_status(s):
    # Read only the CRTC assigned to the active DP-1 connector.
    row=next((l for l in s.splitlines() if re.match(r'^card\d+-DP-1 connected enabled ',l)),'')
    cid=re.search(r'\bCRTC_ID=(\d+)\b',row)
    if not cid:return -1,-1
    l=next((l for l in s.splitlines() if l.startswith('crtc '+cid[1]+' ')),'')
    flag=re.search(r'\bVRR_ENABLED=([01])\b',l)
    mode=re.search(r'\bmode=\d+x\d+@([\d.]+)',l)
    return int(flag[1]) if flag else -1,round(float(mode[1])*10) if mode else -1

def evaluate(s,ref,hdr):
    sdr=[];pq=[];summary=[]
    if signal_code(s)!=1:return -1,-1,'no DP PQ BT2020'
    for line in s.splitlines():
        if not line.startswith('table '):continue
        row=json.loads(line[6:])
        cube=row.get('cube',{})
        if row['blend']!='PQ EOTF':continue
        if row['input']=='sRGB EOTF':
            w=width(cube,ref)
            summary.append('SDR plane %d fit=%s'%(row['plane'],w))
            if w is not None:sdr.append(0 if w<=.15 else 2 if w>=.85 else 1)
            else:sdr.append(-1)
        elif hdr and row['input']=='PQ EOTF' and row['type']=='Primary':
            err=cube.get('maxErr16')
            summary.append('PQ primary %d maxErr16=%s'%(row['plane'],err))
            if err is not None:pq.append(int(err>3))
    def one(a):return a[0] if a and len(set(a))==1 else -1
    return one(sdr),one(pq),'; '.join(summary) or 'no matching table'

def is_panel(s):
    if signal_code(s)!=1:return False
    # The boot metadata records native primaries on this DP-1 setup.
    m=re.search(r'xy50000=([0-9,]+)',meta(s))
    a=[int(v)/50000 for v in m[1].split(',') if v] if m else []
    target=(.68555,.30859,.26465,.66797,.15039,.05762)
    return len(a)==8 and all(abs(v-w)<.0005 for v,w in zip(a,target))

def pq_connector(s):
    rows=re.findall(r'^(card\d+-DP-1) connected enabled (.*)$',s,re.M)
    if len(rows)!=1:return None
    name,properties=rows[0]
    return name if 'Colorspace=BT2020_RGB' in properties.split() and 'EOTF=2 (PQ)' in properties else None

def layer_path(env):
    # Vulkan ignores ADD when a nonempty override is present. Keep all
    # inherited directories (including Gamescope WSI) and system defaults.
    var='VK_IMPLICIT_LAYER_PATH'
    if not env.get(var):
        env.pop(var,None)
        var='VK_ADD_IMPLICIT_LAYER_PATH'
    folder=str(layer_dir)
    paths=[p for p in env.get(var,'').split(os.pathsep) if p and p!=folder]
    env[var]=os.pathsep.join([folder,*paths])
    return var

def scene_probe(status):
    probe=layer_dir/'scene_probe.py'
    core=home/'.local/share/PengVIn/current/pengvin'
    if standalone or probe.is_symlink() or not probe.is_file():return
    try:
        proc=subprocess.run(['/usr/bin/python3','-I','-B',str(probe),str(core)],
            stdin=subprocess.DEVNULL,capture_output=True,text=True,timeout=2.5)
        lines=proc.stdout.splitlines()
        for line in lines:
            if line.startswith('R13 '):note(line[:300])
        if proc.returncode or not lines or len(lines)>10 or not re.fullmatch(r'X71SCENE1 \d+ \d+ [2-8]',lines[1]):
            note('R13 static signatures incomplete; Vulkan runtime scene verification enabled');return
        table=lines[1:]
        if len(table)-1!=int(table[0].split()[-1]) or not all(re.fullmatch(r'(?:-2|10[1-7]) \d{3,5} [0-9a-f]{16}',row) for row in table[1:]):return
        replace(status/'scene-map','\n'.join(table)+'\n')
    except (OSError,ValueError,IndexError,subprocess.TimeoutExpired) as e:
        note('R13 optional scene probe skipped '+type(e).__name__)

class Control:
    def __init__(self,status,x):
        self.status=status
        self.layer_pos=0;self.state=-1;self.matches=False;self.connector=None
        self.layer_deadline=None
        self.steps=status/'steps';self.steps.touch()
        self.scene_status=-1
        self.ui_status=-1
        self.pos=0;self.next_check=0;self.prev='';self.ref=None;self.before=-1
        self.env=dict(os.environ,PV_R4_STATUS=str(status),PV_R4_SWITCH='1',PV_HDR_PROFILE=str(base/'hdr-r13.profile'))
        self.env.update(PV_REC_PROFILE=str(base/'record-r13.profile'),PV_HDR_PREVIOUS=str(base/'hdr-r12.profile'))
        self.env.pop('PV_R7_GS_METADATA',None)
        replace(status/'pv-mode',2)
        try:self.record('startup',x,False)
        except (OSError,ValueError,KeyError,TypeError) as e:note('startup probe skipped '+str(e))
    def read_layer(self,final=False):
        path=self.status/'matrix.log'
        if path.is_symlink() or not path.is_file():return
        with path.open('rb') as f:
            f.seek(self.layer_pos)
            raw=f.read(65536)
            if not final:raw=raw[:raw.rfind(b'\n')+1]
            self.layer_pos+=len(raw)
        if not raw:return
        for line in raw.decode('utf8','replace').splitlines():
            note('R13 '+line[:300])
            m=re.match(r'^scene status=(-1|[0-4]) ',line)
            if m:self.scene_status=int(m[1])
            m=re.match(r'^ui white=(-?[0-9]+)',line)
            if m:self.ui_status=int(m[1])
            if line.startswith(('swapchain ','submit error','present error')):self.scene_status=-1
            if line.startswith('matrix ON'):self.state=1
            elif line.startswith('matrix OFF'):self.state=0
            elif line.startswith(('swapchain ','setup ','submit error','present error')):self.state=2
        replace(self.status/'pv-matrix',self.state)
        replace(self.status/'pv-scene',self.scene_status)
        replace(self.status/'pv-ui',self.ui_status)
        sync_log()
    def launch(self,stop):
        if stop():return None
        note('route=direct native');sync_log()
        cmd=sys.argv[2:] if standalone else ['/usr/bin/bash',str(native)]
        return subprocess.Popen(cmd,start_new_session=True,env=self.env)
    def record(self,phase,x,hdr):
        s=helper('--drm-status',timeout=3)
        if phase=='startup':
            game=bool(os.environ.get('GAMESCOPE_WAYLAND_DISPLAY') or 'gamescope' in os.environ.get('XDG_CURRENT_DESKTOP','').lower())
            if game and x.get('DISPLAY_HDR_ENABLED')!=0 and not (pq_connector(s) and is_panel(s)):
                # On a modeset Gamescope's root-window feedback can precede DRM.
                deadline=time.monotonic()+1.5
                for attempt in range(3):
                    time.sleep(.2)
                    left=deadline-time.monotonic()
                    if left<.15:break
                    retry=helper('--drm-status',timeout=left)
                    if retry:s=retry
                    if pq_connector(s) and is_panel(s):
                        note('R13 DP-1 matched on retry '+str(attempt+1))
                        break
            self.ref=reference(s)
            self.connector=pq_connector(s)
            self.matches=bool(game and self.connector and is_panel(s))
            if self.matches:
                scene_probe(self.status)
                var=layer_path(self.env)
                self.env.update(PV_X71_SESSION=str(self.status),PV_X71QN_HDR='1')
                note('R13 matching X71QN startup metadata on DP-1, native layer requested via '+var+
                     ' manifest='+str((layer_dir/'X71QN.json').is_file())+
                     ' library='+str((layer_dir/'libX71QN.so').is_file())+
                     ' skip_set='+str('PV_X71QN_SKIP' in self.env))
            else:
                note('R13 no matching DP-1 HDR game session, using original')
                replace(self.status/'pv-matrix',2)
        ok=self.status/'panel-ok'
        if self.matches and self.connector==pq_connector(s):
            if not ok.exists():ok.touch()
        else:ok.unlink(missing_ok=True)

        gamut,pq,summary=evaluate(s,self.ref,hdr)
        if phase=='startup':self.before=gamut
        v,hz=vrr_status(s)
        # Keep the pre-launch classification separate from subsequent overlay samples.
        for name,val in [('link',signal_code(s)),('vrr',v),('hz',hz),('gamut',self.before),('pq',pq)]:
            p=self.status/('pv-'+name)
            if value(p)!=str(val):replace(p,val)
        report='PV_HDR='+str(hdr)+' X='+str(x)+' ref='+str(self.ref)+' '+summary+' DRM='+s.replace('\n',' | ')
        if report!=self.prev or phase!='periodic':
            note(phase+' '+report);self.prev=report
            copied=sync_log()
            if phase!='startup':replace(self.status/'pv-mode',0 if copied else 1)
    def tick(self,hdr):
        self.read_layer()
        if self.matches and self.state==-1 and value(self.status/'pv-output') in ('0','1'):
            if self.layer_deadline is None:self.layer_deadline=time.monotonic()+3
            if self.layer_deadline and time.monotonic()>=self.layer_deadline:
                self.layer_deadline=0
                note('R13 title chain active, '+('layer loaded but no swapchain reported' if self.layer_pos else 'no Vulkan layer session seen yet'))
                sync_log()
        count=self.steps.stat().st_size
        key=(count!=self.pos);self.pos=count
        if not key and time.monotonic()<self.next_check:return
        phase='manual' if key else 'transition' if self.next_check==0 else 'periodic'
        self.next_check=time.monotonic()+(3 if phase=='transition' else 12)
        self.record(phase,snapshot(),hdr)

# R6.6 owns a separate KWin socket; never fall back to the Steam display.
def lg_socket(runtime):
    root=runtime/'pv-lg-r6'
    try:
        for p in (root/'desktop',root/'ready'):
            st=p.stat()
            if p.is_symlink() or st.st_uid!=os.getuid() or not -1<time.time()-st.st_mtime<5:return None
        if value(root/'desktop')!='active':return None
        pid,hz,disp=value(root/'ready').split()
        if not pid.isdigit() or not re.fullmatch(r':[0-9]{1,3}',disp) or not 47<float(hz)<78:return None
        endpoints=[p for p in runtime.glob('wayland-pv-lg6-*')
                   if re.fullmatch(r'wayland-pv-lg6-[1-9][0-9]*',p.name)
                   and not p.is_symlink() and p.is_socket() and p.stat().st_uid==os.getuid()]
        if len(endpoints)!=1:return None
        if Path(os.getenv('WAYLAND_DISPLAY','')).name==endpoints[0].name:return None
        return endpoints[0].name,min(60,round(float(hz)))
    except (OSError,ValueError):return None

class Preview:
    def __init__(self,st):
        self.st=st
        self.root=Path('/run/user')/str(os.getuid())
        self.child=None
        self.session=0
        self.state=0
        self.request=None
        self.reset()
    def reset(self):
        self.force_shm=bool(os.getenv('PV_MIRROR_SHM'))
        self.failed=False
        self.retry=0
        self.tries=0
    def report(self,code):
        if self.state!=code:
            replace(self.st/'mirror-status',code)
            self.state=code
            label=('off','starting','DMA-BUF live','SHM live','waiting for LG desktop',
                   'waiting for primary HDR','failed','closed')[code]
            note('LG preview '+label)
    def stop(self):
        (self.st/'mirror-target').unlink(missing_ok=True)
        if self.child:
            if self.child.poll() is None:
                self.child.terminate()
                try:self.child.wait(.45)
                except subprocess.TimeoutExpired:
                    self.child.kill()
                    self.child.wait()
            self.child.stdout.close()
            self.child=None
        (self.st/'preview.sock').unlink(missing_ok=True)
    def start(self,screen,now):
        import socket
        env={'PATH':'/usr/bin:/bin','XDG_RUNTIME_DIR':str(self.root),'LANG':'C.UTF-8','HOME':str(home)}
        with socket.socket(socket.AF_UNIX,socket.SOCK_SEQPACKET) as listener:
            listener.bind(str(self.st/'preview.sock'))
            listener.listen(1)
            self.child=subprocess.Popen([str(layer_dir/'pv-preview'),screen[0],str(listener.fileno())],
                pass_fds=(listener.fileno(),),start_new_session=True,env=env,stdout=subprocess.PIPE,stderr=log)
        os.set_blocking(self.child.stdout.fileno(),False)
        self.session+=1
        self.screen=screen
        self.ready=self.live=self.dma=False
        self.start_time=now
        self.line=b''
        note('LG starting '+str(screen))
        self.report(1)
    def update(self):
        mode=value(self.st/'mirror-mode')
        if mode not in ('1','2'):
            if self.request:
                self.stop()
                self.report(0)
                self.request=None
                self.reset()
            return
        now=time.monotonic()
        if self.request!=mode:note('LG preview request mode='+mode+' target=1920x1080')
        self.request=mode
        if self.failed:return
        screen=lg_socket(self.root)
        if not screen or not (self.st/'panel-ok').is_file():
            if self.child:self.stop()
            self.report(4 if not screen else 5)
            return
        if self.child and self.screen!=screen:self.stop()
        if not self.child:
            if now<self.retry:return
            self.start(screen,now)
        try:self.line+=os.read(self.child.stdout.fileno(),2048)
        except BlockingIOError:pass
        while b'\n' in self.line:
            data,self.line=self.line.split(b'\n',1)
            line=data.decode('ascii','replace')[:100]
            note('LG '+line)
            if line.startswith('ready '):
                self.ready=True
                self.dma=line.startswith('ready dma ') and not self.force_shm
            if line.startswith('live '):
                self.live=True
                self.tries=0
                self.report(2 if line=='live dma' else 3)
        rc=self.child.poll()
        fallback=self.st/'mirror-shm'
        if rc is not None or (not self.live and now-self.start_time>12) or fallback.exists():
            note('LG viewer exit/timeout '+str(rc))
            self.stop()
            if rc==0:
                self.failed=True
                self.report(7)
                return
            if (self.dma or rc==42 or fallback.exists()) and not self.force_shm:
                self.force_shm=True
                note('LG retrying with shared memory')
            else:self.tries+=1
            fallback.unlink(missing_ok=True)
            if self.tries>=2:
                self.failed=True
                self.report(6)
                return
            self.retry=now+.65
            self.report(1)
            return
        if self.ready:
            text=f'{self.session} {mode} {int(self.dma)} {screen[1]}'
            if value(self.st/'mirror-target')!=text:replace(self.st/'mirror-target',text)
    def tick(self):
        try:self.update()
        except (OSError,ValueError,subprocess.SubprocessError) as e:
            note('LG unavailable '+str(e))
            self.failed=True
            try:self.stop();self.report(6)
            except OSError:pass


# Per-session A/V report. No raw PCM, screen captures, user databases or full config.
def av_collect(av_start, av_status=None, phase='manual', root=None):
    import zipfile,stat,tomllib,json,datetime,hashlib
    ph=Path.home()
    pv=ph/'.local/share/PengVIn'
    gs=pv/'GameSub'
    st=gs/'state'
    cfg=ph/'.config/PengVIn'
    runroot=ph/'.local/state/PengVIn/runs'
    where=logbase
    if not logbase_ok():return False
    saved=where/'PV-Session.zip'
    if os.path.lexists(saved):
        if saved.is_symlink() or not saved.is_file() or saved.stat().st_size>16<<20:return False
        with zipfile.ZipFile(saved) as org:
            if org.comment!=b'PengVIn AV diagnostics':return False
    notes={'generated':datetime.datetime.now().astimezone().isoformat(timespec='seconds'),'phase':phase,
           'start':av_start,'source_files':{},'missing':[],'no_audio_or_screenshots':True}
    parts={}
    def fetch(p,n=512*1024,fresh=False,head=False):
        try:
            stat1=p.lstat()
            if not stat.S_ISREG(stat1.st_mode) or p.resolve()!=p or stat1.st_uid!=os.getuid():return ''
            if fresh and av_start and stat1.st_mtime<av_start-.5:return ''
            with p.open('rb') as src:
                if stat1.st_size<=n:data=src.read(n)
                elif head:
                    data=src.read(n//2)+b'\n[... truncated ...]\n'
                    src.seek(-n//2,2)
                    data+=src.read(n//2)
                else:src.seek(-n,2);data=src.read(n)
            notes['source_files'][p.name]=[round(stat1.st_mtime,3),stat1.st_size]
            return data.decode(errors='replace')
        except (ValueError,OSError,RuntimeError):return ''
    def select(p,keys,toml=False):
        try:
            raw=fetch(p,2<<20)
            data=tomllib.loads(raw) if toml else json.loads(raw)
            return {k:data[k] for k in keys if k in data} if isinstance(data,dict) else {}
        except (TypeError,ValueError):return {}
    def scrub(s):
        s=re.sub(r'\x1b\[[;0-9]*m','',s.replace('\0','').replace(str(ph)+'/','~/'))
        s=re.sub(r'(?i)(https?|wss?)://[^\s]+','<url>',s)
        s=re.sub(r'(?im)^.*(?:cookie|authorization|bearer |access[_-]?token|password|secret[_-]?key).*$','[redacted]',s)
        return re.sub(r'/userdata/\d+/','/userdata/*/',s)
    def add(key,data):
        if data:parts[key]=scrub(data)
        else:notes['missing'].append(key)
    def as_json(d):return json.dumps(d,ensure_ascii=False,indent=2)
    def focus(s,pattern):
        hits=[line[:950] for line in s.splitlines() if pattern.search(line)]
        if len(hits)>1050:hits=hits[:550]+['[... filtered ...]']+hits[-500:]
        return '\n'.join(hits)+'\n' if hits else ''
    tags=re.compile(r'GameSub|HardwareMonitor|bind.*mod|loaded.*mods?|mod.*(fail|error|disabl)|(?:\bHDR|X71QN)|color_?space|swapchain recreated|pipewire|\bapu\b|audio(?: output| sink| backend| device| pw-native|: the title mixes)|\[Gamescope WSI\]|mesa: |PV exit=|^run |^PengVIn +version|PV official current|(?:error|fail|warn).*(?:audio|layer|vulkan|opus)',re.I)
    native=fetch(logbase/'PV-Native.log',4<<20,True,True)
    add('PV-Native.selected.log',focus(native,tags))
    r13=fetch(logbase/'PV-R13.log',384*1024,True,True)
    hit=re.search(r'(?m)^run (\d{8}-\d{6}-\d+), log ',native)
    if not hit:
        hit=re.search(r'reading (?:new|current) PV run log: (\d{8}-\d{6}-\d+)\.log',r13)
    if hit:
        notes['run']=hit[1]
        add('PV-run.selected.log',focus(fetch(runroot/(hit[1]+'.log'),8<<20,True,True),tags))
    else:notes['missing'].append('PV run ID')
    add('PV-R13.log',r13)
    add('LG.selected.log',focus(fetch(logbase/'PV-LG-R6.6.log',32768,True),re.compile('stage=|R6.6 dual|Two Gamescopes|DP-1 |HDMI-A-1 |LG companion|failed|error',re.I)))
    # Include only a report generated by this installer. No command lines, raw
    # game resources or audio. Keep the timestamp to distinguish between runs.
    for location in (where,ph):
        try:
            p=location/'PV-Finish.log'
            if not p.is_file() or p.resolve()!=p or p.stat().st_size>65536:continue
            with p.open('rb') as f:raw=f.read(65537)
            if not raw.startswith(b'PV-Finish 1.1  |  ') or len(raw)>65536:continue
            add('PV-Finish.log',raw.decode('utf-8','replace'))
            break
        except (OSError,RuntimeError,ValueError):pass
    if av_status:
        layer_log=fetch(av_status/'matrix.log',128*1024,True,True)
        add('matrix.log',layer_log)
        notes['scene_active_seen']=bool(re.search(r'(?m)^scene status=1(?: |$)',layer_log))
        notes['scene_variants']=layer_log.count('scene variants ready')
        notes['hdr']={}
        for key in ('pv-matrix','pv-output','pv-link','pv-scene','pv-gamut','pv-ui','pv-pq','pv-hz'):
            value=fetch(av_status/key,64).strip()
            if re.fullmatch('-?[0-9]{1,9}',value):notes['hdr'][key]=int(value)
        notes['hdr']['panel_ok']=(av_status/'panel-ok').is_file()
    bridge=fetch(st/'bridge.log',190000,True)
    if av_start:
        rows=bridge.splitlines()
        offsets=[i for i,row in enumerate(rows) if 'GameSub Linux started' in row]
        if offsets:bridge='\n'.join(rows[offsets[-1]:])
    add('GameSub/bridge.log',bridge)
    for name in ('last.json','live.json'):
        raw=fetch(st/name,131072,True)
        if raw:
            try:
                obj=json.loads(raw)
                if isinstance(obj,dict):add('GameSub/'+name,as_json(obj))
            except ValueError:pass
    if not any('GameSub/'+n in parts for n in ('last.json','live.json')):notes['missing'].append('GameSub runtime counters')
    sel=select(cfg/'GameSub/settings.json',('enabled','mix','libraries','police_fast_scan','police_in_process','media_stereo_filter','police_display_mode','render_height','offset_ms','notice','hud_opacity','record','data_dir'))
    data=sel.pop('data_dir','') or str(gs/'databases/2026.12.7')
    notes['gamesub_settings']=sel
    if isinstance(data,str) and data.startswith('/') and len(data)<1024:
        try:
            path=Path(data)
            rows=select(path/'resources.json',('resources',)).get('resources',[])
            db=[]
            for row in rows[:80]:
                if not isinstance(row,dict):continue
                file=path/str(row.get('database',''))
                if file.resolve()!=file or not file.is_relative_to(path) or '..' in file.parts:continue
                db.append([str(row.get('id',''))[:80],bool(row.get('enabled',True)),file.stat().st_size if file.is_file() else None])
            notes['database_inventory']=db
        except (ValueError,TypeError,OSError,RuntimeError):pass
    mods=pv/'mods'
    notes['mods']={}
    for name in ['GameSubPV','HardwareMonitor']:
        info=select(mods/name/'mod.toml',('version','abi','enabled','library'),True)
        override=select(mods/'.pengvin/state.toml',('enabled',),True).get('enabled',{})
        if isinstance(override,dict):info['override']=override.get(name)
        notes['mods'][name]=info
        add('mods/'+name+'.log',fetch(mods/'.pengvin/logs'/(name+'.log'),65536,True))
    try:notes['official']=str((pv/'current').resolve().name)
    except OSError:pass
    parts['session.json']=scrub(as_json(notes))
    if sum(len(v.encode()) for v in parts.values())>12<<20:return False
    tmp=None
    try:
        with tempfile.NamedTemporaryFile(dir=where,prefix='.pv-session-',delete=False) as target:
            tmp=Path(target.name)
            with zipfile.ZipFile(target,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=2) as z:
                z.comment=b'PengVIn AV diagnostics'
                for k,v in parts.items():z.writestr(k,v.encode())
            target.flush();os.fsync(target.fileno())
        tmp.replace(saved)
        return True
    finally:
        if tmp:tmp.unlink(missing_ok=True)
class AVReport:
    def __init__(self,folder):
        self.folder=folder
        self.next=time.monotonic()+10
        self.start=time.time()
        self.thread=None
        self.error=False
    def snapshot(self,stage):
        try:
            if not av_collect(self.start,self.folder,stage) and not self.error:
                self.error=True;note('AV report destination unavailable or not owned')
        except Exception as exc:
            if not self.error:
                self.error=True;note('AV report '+type(exc).__name__)
    def tick(self):
        if time.monotonic()<self.next:return
        self.next=time.monotonic()+40
        try:
            import threading
            if self.thread is None or not self.thread.is_alive():
                self.thread=threading.Thread(target=self.snapshot,args=('live',),daemon=True)
                self.thread.start()
        except Exception:pass
    def done(self):
        try:
            if self.thread and self.thread.is_alive():
                self.thread.join(timeout=2)
                if self.thread.is_alive():return
            # Give the worker a short window to finalize its counters.
            live=Path.home()/'.local/share/PengVIn/GameSub/state/live.json'
            for i in range(8):
                if not live.is_file():break
                time.sleep(.075)
            self.snapshot('exit')
        except Exception:pass


def run(status):
    av=AVReport(status)
    reader=Reader(status)
    oldlog=logbase/'PV-Native.log'
    if oldlog.exists():reader.oldtime=oldlog.stat().st_mtime_ns
    stopped=0
    def stop(sig,frame):
        nonlocal stopped
        stopped=sig
    for sig in (signal.SIGTERM,signal.SIGINT,signal.SIGHUP):signal.signal(sig,stop)
    note('Native R13 kernel '+os.uname().release+' display='+str(os.getenv('DISPLAY')))
    x=snapshot('wait')
    note('preflight '+str(x))
    modes=Control(status,x)
    rc=None
    preview=Preview(status)
    recorder=None
    try:
        if stopped:return 128+stopped
        try:
            record_log=logbase/'PV-Recording.log'
            if usable_log(record_log):
                with record_log.open('w') as rlog:
                    recorder=subprocess.Popen(['/usr/bin/python3','-I','-u',str(layer_dir/'recorder.py'),str(status)],
                        stdout=rlog,stderr=subprocess.STDOUT,start_new_session=True)
        except OSError as e:note('recorder unavailable '+str(e))
        child=modes.launch(lambda:stopped)
        if child is None:return 128+stopped if stopped else 1
        last=None
        while True:
            rc=child.poll()
            if stopped and rc is None:
                try:os.killpg(child.pid,stopped)
                except ProcessLookupError:pass
                try:child.wait(timeout=5)
                except subprocess.TimeoutExpired:pass
                return 128+stopped
            try:
                reader.poll()
                cs=reader.last.get('cs')
                if cs!=last:
                    modes.next_check=0;last=cs;sync_log()
                if rc is None:modes.tick(cs==1000104008)
            except (ValueError,OSError) as e:
                if str(e)!=getattr(reader,'error',None):note('diagnostic '+str(e));reader.error=str(e)
            if rc is not None:return rc
            preview.tick()
            av.tick()
            time.sleep(.25)
    finally:
        try:preview.stop()
        except OSError as e:note('LG cleanup '+str(e))
        if recorder:
            (status/'rec-quit').touch()
            try:recorder.wait(timeout=16)
            except subprocess.TimeoutExpired:
                recorder.terminate()
                try:recorder.wait(timeout=6)
                except subprocess.TimeoutExpired:recorder.kill();recorder.wait()
            note('recorder exit '+str(recorder.returncode))
        modes.read_layer(True)
        if not modes.layer_pos:note('R13 no Vulkan layer session seen')
        note('End rc='+str(rc)+' signal='+str(stopped));sync_log()
        av.done()

if __name__=='__main__':
    if sys.argv[1:2]==['--drm-status']:drm_status();sys.exit()
    if sys.argv[1:2]==['--x']:xinfo(sys.argv[2],int(sys.argv[3]));sys.exit()
    if standalone:base.mkdir(parents=True,exist_ok=True)
    if not usable_log(out):sys.exit('invalid log path')
    with out.open('a+') as log:
        fcntl.flock(log,fcntl.LOCK_EX|fcntl.LOCK_NB)
        log.truncate(0)
        runtime=Path('/run/user')/str(os.getuid())
        if not runtime.is_dir() or not os.access(runtime,os.W_OK):runtime=base
        with tempfile.TemporaryDirectory(dir=runtime,prefix='pv-status-') as tmp:
            sys.exit(run(Path(tmp)))
