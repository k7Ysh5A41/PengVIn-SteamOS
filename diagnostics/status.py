"""Read only, no system service calls, do not trigger the Windows automount."""
import json, hashlib, shutil
from collections import Counter
from pathlib import Path
home=Path.home()
base=home/'.local/share'
m=json.loads((Path(__file__).resolve().parents[1]/'manifest.json').read_text())
print('对照基线',m['date'],m['platform'])
for tool in ('distrobox','podman','gamescope','flatpak','pactl'):
    print(tool,shutil.which(tool) or '未找到')
vol='未发现已挂载的 NTFS'
for line in Path('/proc/self/mountinfo').read_text().splitlines():
    fields=line.split()
    if fields[4]=='/run/media/deck/Windows10' and fields[fields.index('-')+1]!='autofs':
        vol='只读' if 'ro' in fields[5].split(',') else '警告，当前可写'
print('Windows10',vol)
print('PV 当前目录',(base/'PengVIn/current').resolve().name)
stats=Counter()
for rel,digest in m['checksums'].items():
    p=base/rel
    try:
        if not p.resolve().is_relative_to(home) or not p.is_file():state='缺少或外部路径'
        else:
            with p.open('rb') as f:state='相符' if hashlib.file_digest(f,'sha256').hexdigest()==digest else '不同'
    except OSError:state='不可读'
    stats[state]+=1
    if state!='相符':print(state,rel)
print(dict(stats))
print('包含可选组件。版本变化也会导致差异，勿盲目覆盖。参阅 INSTALL_ORDER.md。')
