"""Offline checks. Never launch the desktop, installers or hardware helpers."""
from pathlib import Path as P
import hashlib, json, runpy, subprocess, tempfile, sys, re, ast, lzma, base64
root=P(__file__).resolve().parents[1]
def require(v,label):
    if not v:raise RuntimeError(label)
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
for p in [*root.rglob('*.py'),root/'capture/relay',root/'input-method/session-start']:
    compile(p.read_bytes(),str(p),'exec')
for p in root.rglob('*.sh'):
    subprocess.run(['bash','-n',p],check=True)
    for tag,source in re.findall(r"python3 [^\n]*?<<\s*'([\w]+)'\n(.*?)\n\1\s*$",p.read_text(),re.M|re.S):
        compile(source,str(p)+' '+tag,'exec')
for line in (root/'dual-screen/SHA256SUMS').read_text().splitlines():
    digest,path=line.split('  ')
    require(sha(root/'dual-screen'/path)==digest,path)
for k,v in json.loads((root/'keyboard/manifest.json').read_text()).items():
    require(sha(root/'keyboard'/k)==v,k)
m=json.loads((root/'manifest.json').read_text())['checksums']
for k in ['launch.sh','launch-r4.sh','pv-r4.py']:
    require(sha(root/'native'/k)==m['PengVIn/native-r3/'+k],k)
require(sha(root/'capture/relay')==m['PengVIn/native-r3/x71qn-r13.4/pv-preview'],'relay')
src=(root/'capture/PV-Capture.sh').read_text().split("<<'PV_CAPTURE_OFFLINE'\n")[1].split('\nPV_CAPTURE_OFFLINE')[0]
payload=ast.literal_eval(next(a.value for a in ast.parse(src).body if isinstance(a,ast.Assign) and getattr(a.targets[0],"id","")=="PAYLOAD"))
for key,(digest,b) in payload.items():
    data=lzma.decompress(base64.b64decode(b))
    require(hashlib.sha256(data).hexdigest()==digest,key)
    if (root/'capture'/key).exists():require((root/'capture'/key).read_bytes()==data,key)
    elif 'PV-Capture/'+key in m:require(m['PV-Capture/'+key]==digest,key)
s=runpy.run_path(str(root/'steam/shortcut.py'))
edit=s['edit']
wrapper=P('/home/deck/.local/share/PengVIn/native-r3/launch-r4.sh')
before=s['encode']({b'shortcuts':(0,{b'0':(0,{b'AppName':(1,b'Other')})})})
new=edit(before,wrapper)
require(new!=before and edit(new,wrapper)==new and edit(new,wrapper,True)==before,'Steam round trip')
for invalid in [new[:-1],b'\x99',before.replace(b'Other',b'Grand Theft Auto VI')]:
    try:edit(invalid,wrapper)
    except ValueError:continue
    raise RuntimeError('unexpected Steam edit')
with tempfile.TemporaryDirectory() as t:
    target=P(t)/'new'
    render=runpy.run_path(str(root/'storage/render.py'))['render']
    render('0000000000000001',target)
    mount=next(target.glob('*.mount')).read_text()
    require('Options=ro,' in mount and 'VOLUME_ID' not in mount and 'force' not in mount,'read only mount')
    try:render('../abc',P(t)/'bad')
    except ValueError:pass
    else:raise RuntimeError('invalid uuid')
    n=runpy.run_path(str(root/'native/setup.py'))
    apply=n['apply']
    apply.__globals__['pv']=P(t)
    files={P(t)/'first':(b'a',0o700),P(t)/'second':(b'b',0o600)}
    require(apply(files)==2 and apply(files)==0,'native replay')
    try:apply({P(t)/'third':(b'c',0o600),P(t)/'second':(b'x',0o600)})
    except ValueError:pass
    else:raise RuntimeError('native conflict')
    require(not (P(t)/'third').exists() and (P(t)/'second').read_bytes()==b'b','native preflight')
print('Offline checks passed')
