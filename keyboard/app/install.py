# SPDX-License-Identifier: GPL-3.0-or-later
from pathlib import Path as P
import sys,os,tempfile,shutil,hashlib,ctypes,fcntl,json
BASE=P(__file__).resolve().parent.parent
sys.path.insert(0,str(BASE/'app'))
import steam
from model import require,parse,HERE
ROOT=P.home()/'.local/share/PengVIn/pv-keys'
TITLE='PV 键位编辑器'
def verify():
    files=json.loads((BASE/'manifest.json').read_text())
    for rel,digest in files.items():
        p=BASE/rel
        require(p.is_file() and not p.is_symlink() and p.resolve().is_relative_to(BASE) and hashlib.sha256(p.read_bytes()).hexdigest()==digest,'文件校验失败  '+rel)
    require(len(parse((HERE/'defaults.txt').read_text()))==329,'内置键位文件不完整')
    for name in ('libSDL2-2.0.so.0','libcairo.so.2','libpango-1.0.so.0','libpangocairo-1.0.so.0'):
        ctypes.CDLL(name)
    return files
def install(action=''):
    require(action in ('','--verify','--remove','--files-only'),'可用参数 --verify / --remove / --files-only')
    if action=='--verify':
        verify();print('文件、默认键位和运行库检查通过。');return
    require(os.geteuid()!=0,'请使用桌面模式普通用户安装，无需 sudo。')
    if action!='--files-only':steam.closed()
    dest=ROOT/'program';wrapper=dest/'Start.sh'
    if action=='--remove' and not ROOT.exists():return
    ROOT.mkdir(parents=True,exist_ok=True)
    require(not ROOT.is_symlink() and ROOT.stat().st_uid==os.getuid(),'无法验证安装文件夹')
    with (ROOT/'setup.lock').open('a+b') as f:
        fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        require(not dest.is_symlink() and (not dest.exists() or (dest/'.pv-keys').is_file()),'目标文件夹已有其他内容，已停止')
        if action=='--remove':
            steam.update(wrapper,TITLE,True)
            if dest.exists():shutil.rmtree(dest)
            print('已移除编辑器和它的 Steam 入口。保留所用键位和备份。');return
        files=verify()
        with tempfile.TemporaryDirectory(dir=ROOT) as temp:
            new=P(temp)/'new';old=P(temp)/'old';new.mkdir()
            for name in list(files)+['manifest.json']:
                p=new/name;p.parent.mkdir(parents=True,exist_ok=True)
                shutil.copyfile(BASE/name,p);p.chmod(0o700 if name.endswith('.sh') else 0o600)
            (new/'.pv-keys').write_text('1.0\n')
            if dest.exists():os.replace(dest,old)
            try:
                os.replace(new,dest)
                if action!='--files-only':steam.update(wrapper,TITLE)
            except BaseException:
                if dest.exists():os.replace(dest,new)
                if old.exists():os.replace(old,dest)
                raise
    if action=='--files-only':
        print('已安装。可手动添加非 Steam 游戏，目标 /usr/bin/bash，启动选项为下行内容。')
        print('"'+str(wrapper)+'"')
    else:print('已添加「PV 键位编辑器」。回到游戏模式，在非 Steam 游戏中直接启动。请关闭强制兼容工具。')
    print('安装没有改动游戏配置。编辑器内确认保存后，下一次启动 PV 应用键位。')
if __name__=='__main__':
    try:
        if len(sys.argv)>2:raise ValueError('参数过多')
        install(*sys.argv[1:])
    except Exception as e:
        print('安装操作未完成。'+str(e),file=sys.stderr);sys.exit(1)
