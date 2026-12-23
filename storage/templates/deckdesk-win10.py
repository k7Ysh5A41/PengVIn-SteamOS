# DeckDesk Windows10 v1
# Runs in a private mount namespace. No formatting, repair, force, or hibernation removal.
import os,sys,subprocess as sp,stat
from pathlib import Path as P
dev=P(sys.argv[1])
if not dev.is_block_device():sys.exit("Windows10 设备不可用")
if P("/usr/bin/ntfs-3g.probe").exists():
    rc=sp.run(["/usr/bin/ntfs-3g.probe","--readwrite",str(dev)]).returncode
    if rc:sys.exit("NTFS 安全检查未通过，代码 "+str(rc)+"。请在 Windows 完整关机后重试。")
import tempfile
with tempfile.TemporaryDirectory(prefix="deck-win-ro-",dir="/run") as d:
    sp.run(["/usr/bin/mount","-t","ntfs3","-o","ro,nosuid,nodev,noexec,noatime",str(dev),d],check=True)
    try:
        root=P(d)
        if not os.statvfs(d).f_flag & os.ST_RDONLY:sys.exit("无法确认只读状态")
        if not any(item.name.lower()=="pa" and stat.S_ISDIR(item.lstat().st_mode) for item in root.iterdir()):
            sys.exit("此卷没有 PA 目录，已拒绝挂载。")
        for f in root.iterdir():
            if f.name.lower()=="hiberfil.sys":
                if not stat.S_ISREG(f.lstat().st_mode):sys.exit("异常的休眠文件")
                with f.open("rb") as s:
                    if any(s.read(4)):sys.exit("休眠文件仍活跃，请在 Windows 完整关机。")
    finally:
        sp.run(["/usr/bin/umount",d],check=True)
print("Windows10 只读检查通过")
