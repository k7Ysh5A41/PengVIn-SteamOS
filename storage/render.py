"""Render a private copy only. Never touch /etc or the disk."""
import argparse, os, re
from pathlib import Path
def render(uuid, dest):
    if not re.fullmatch('[A-Fa-f0-9]{16}',uuid):
        raise ValueError('需要 NTFS 卷的 16 位 UUID')
    dest.mkdir(mode=0o700)
    for src in sorted(Path(__file__).with_name('templates').iterdir()):
        if src.name.endswith(('.in','.automount','.py')):
            with (dest/src.name.removesuffix('.in')).open('x') as f:
                f.write(src.read_text().replace('VOLUME_ID',uuid))
if __name__=='__main__':
    os.umask(0o077)
    parser=argparse.ArgumentParser()
    parser.add_argument('--uuid',required=True)
    parser.add_argument('dest',type=Path)
    a=parser.parse_args()
    render(a.uuid,a.dest)
    print('仅生成模板副本，未改动挂载。不要上传生成的文件。')
