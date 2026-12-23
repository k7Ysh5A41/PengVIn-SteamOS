#!/usr/bin/env bash
# SteamOS 游戏模式  ·  主屏鼠标 + Decky Loader  ·  1.1
# SteamOS-GameMouse-Launcher-v1
# 首次用 bash 运行会创建桌面图标。之后点“游戏模式鼠标灵敏度”即可直接调整。
#
# 想直接改脚本，只需要改下面这一行。留空时，每次运行都显示当前值并询问。
# 例如 MOUSE_PERCENT="50" 表示原速的 50%。可填 10～100 的整数。
# R6.6 未单独设置时为 65%，100 表示原速。实际设置以运行时读到的值为准。
MOUSE_PERCENT=""

# 用普通用户运行。只在选择安装 Decky 时，由官方安装流程申请管理员权限。
# bash SteamOS-Setup.sh             交互设置
# bash SteamOS-Setup.sh --status    只查看
# bash SteamOS-Setup.sh --desktop   只安装或修复桌面图标
# bash SteamOS-Setup.sh --mouse 50  仅修改倍率，离线可用
# bash SteamOS-Setup.sh --decky     仅安装 Decky 稳定版
set -u
if [[ ! -t 0 && ! -t 1 && $# -eq 0 && -n ${DISPLAY:-}${WAYLAND_DISPLAY:-} &&
      -x /usr/bin/konsole && -z ${STEAMOS_SETUP_TERMINAL:-} ]]; then
    export STEAMOS_SETUP_TERMINAL=1
    exec /usr/bin/konsole --hold -e /usr/bin/bash "$(realpath -- "$0")"
fi
if [[ ! -x /usr/bin/python3 ]]; then
    echo '未找到系统 Python 3，请在 SteamOS 普通桌面运行。' >&2
    exit 1
fi

# 使用独立描述符加载内嵌代码，终端输入留给用户和 sudo。
exec /usr/bin/python3 -I -B -X utf8 /dev/fd/3 "$MOUSE_PERCENT" "$0" "$@" 3<<'PY'
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess as sp
import sys
import tempfile
import time

home = Path.home()
base = home / ".local/share/PV-LG-R6"
setting = base / "game-mouse-percent"
drop = home / ".config/systemd/user/gamescope-session.service.d/85-pv-lg-r6.conf"
binary = home / "homebrew/services/PluginLoader"
unit = "plugin_loader.service"
url = "https://github.com/SteamDeckHomebrew/decky-installer/releases/latest/download/install_release.sh"
metadata = "https://api.github.com/repos/SteamDeckHomebrew/decky-installer/releases/latest"
# 本版核对过的官方 cli/install_release.sh。上游更新后改用 GitHub 发布资产的摘要。
known = "14b06cdcf23b4bc95a3004da474e0b82dbb043524e9a9bf80b7b251c84696500"
default = 65
preset, source, args = sys.argv[1], Path(sys.argv[2]).resolve(), sys.argv[3:]
title = "游戏模式鼠标灵敏度"
installed = home / ".local/share/SteamOS-GameMouse/SteamOS-Setup.sh"

def say(message=""):
    print(message, flush=True)

def query(*command):
    try:
        return sp.run(command, stdin=sp.DEVNULL, stdout=sp.PIPE, stderr=sp.DEVNULL,
                      text=True, errors="replace", timeout=4).stdout.strip()
    except (OSError, sp.TimeoutExpired):
        return ""

def read_percent(raw):
    value = raw.strip()
    if not re.fullmatch(r"[1-9][0-9]|100", value):
        raise ValueError("请输入 10～100 的整数，例如 50。")
    return int(value)

def mouse_config():
    # 不执行旧安装包内的代码。与 R6.6 session.py 的读取规则保持一致。
    if not base.is_dir():
        raise ValueError("未找到 R6.6。无法通过 R6.6 调速，仍可安装 Decky。")
    if base.is_symlink() or base.stat().st_uid != os.getuid():
        raise ValueError("R6.6 目录所有者或类型异常，已停止读写。")
    launcher = base / "session.py"
    if (not launcher.is_file() or launcher.is_symlink() or
            b"game-mouse-percent" not in launcher.read_bytes()):
        raise ValueError("未找到支持倍率设置的 R6.6 启动脚本，未改动设置。")
    if setting.is_symlink() or (setting.exists() and not setting.is_file()):
        raise ValueError("鼠标配置路径异常，已停止读写。")
    if not setting.exists():
        return default, "R6.6 默认值"
    with setting.open("rb") as stream:
        data = stream.read(6)
    if len(data) <= 5:
        try:
            return read_percent(data.decode("ascii")), "已保存"
        except ValueError:
            pass
    return default, "原配置无效，R6.6 回退值"

def activation():
    try:
        marker = base / "armed"
        if (not drop.is_file() or drop.is_symlink() or marker.is_symlink() or
                str(base / "session.py") not in drop.read_text()):
            return ""
        info = json.loads(marker.read_bytes())
        if info.get("persistent") is True:
            return "已配置为持续启用"
        if info.get("boot") == Path("/proc/sys/kernel/random/boot_id").read_text().strip():
            return "仅本次开机启用"
    except (OSError, ValueError, AttributeError):
        pass
    return ""

def live_multiplier():
    # 只查看当前用户主会话的 Gamescope。遇到 -- 就停止，避免把游戏参数当成鼠标倍率。
    pid = query("systemctl", "--user", "show", "gamescope-session.service", "-p", "MainPID", "--value")
    if not pid.isdecimal() or pid == "0":
        return None
    try:
        proc = Path("/proc") / pid
        exe = (proc / "exe").resolve(strict=True)
        if exe not in (Path("/usr/bin/gamescope").resolve(), (base / "bin/gamescope").resolve()):
            return None
        values = (proc / "cmdline").read_bytes().decode(errors="replace").rstrip("\0").split("\0")[1:]
        gain = 1.0
        for i, word in enumerate(values):
            if word == "--":
                break
            if word in ("-s", "--mouse-sensitivity"):
                gain = float(values[i + 1])
            elif word.startswith("--mouse-sensitivity="):
                gain = float(word.partition("=")[2])
            elif re.fullmatch(r"-s[+0-9.eE-]+", word):
                gain = float(word[2:])
        if math.isfinite(gain) and gain > 0:
            return f"{gain:.6g}×"
    except (OSError, ValueError, IndexError, RuntimeError):
        pass
    return None

def save_mouse(number, old):
    if mouse_config() != old:
        raise ValueError("设置在操作期间发生变化，请重新运行。")
    target = (str(number) + "\n").encode("ascii")
    with tempfile.NamedTemporaryFile(dir=base, prefix=".mouse-", delete=False) as stream:
        tmp = Path(stream.name)
        try:
            stream.write(target)
            stream.flush()
            os.fsync(stream.fileno())
            os.replace(tmp, setting)
        finally:
            tmp.unlink(missing_ok=True)
    if mouse_config() != (number, "已保存"):
        raise ValueError("保存后读回的倍率不一致，请重新检查设置。")
    say(f"已保存主屏鼠标倍率  {old[0]}% → {number}%")
    if activation():
        say("下次进入游戏模式时读取新值。无需重启电脑。")
    else:
        say("当前未检测到有效的 R6.6 启动配置。再次启用 R6.6 后才会读取新值。")

def desktop_directory():
    # 只使用桌面目录，绝不改动 Plasma 的图标布局、配置或用户目录映射。
    result = query("xdg-user-dir", "DESKTOP")
    if not result:
        config = Path(os.environ.get("XDG_CONFIG_HOME") or home / ".config") / "user-dirs.dirs"
        if config.is_file():
            match = re.search(r'(?m)^XDG_DESKTOP_DIR="([^"\n]+)"', config.read_text())
            if match:
                result = match[1].replace("$HOME", str(home), 1)
    if result:
        folder = Path(result)
    else:
        folder = next((home / d for d in ("Desktop", "桌面") if (home / d).is_dir()), home / "Desktop")
    if not folder.is_absolute() or folder.resolve() == home.resolve():
        raise ValueError("当前账户没有独立的桌面目录。请在普通 KDE 桌面运行。")
    folder.mkdir(parents=True, exist_ok=True)
    return folder

def put_owned(path, data, marker):
    if path.is_symlink():
        raise ValueError(f"目标是符号链接，未覆盖 {path}")
    if path.exists():
        if not path.is_file() or path.stat().st_uid != os.getuid() or path.stat().st_size > 1048576:
            raise ValueError(f"目标文件异常，未覆盖 {path}")
        before = path.read_bytes()
        if marker not in before.splitlines():
            raise ValueError(f"同名文件不属于本工具，未覆盖 {path}")
        if before == data:
            path.chmod(0o700)
            return
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".gamemouse-", delete=False) as out:
        tmp = Path(out.name)
        try:
            out.write(data)
            out.flush()
            os.fchmod(out.fileno(), 0o700)
            os.fsync(out.fileno())
            os.replace(tmp, path)
        finally:
            tmp.unlink(missing_ok=True)

def install_icon():
    folder = desktop_directory()
    dest = folder / "SteamOS-GameMouse.desktop"
    data = source.read_bytes()
    marker = b"# SteamOS-GameMouse-Launcher-v1"
    if marker not in data.splitlines():
        raise ValueError("请先把完整脚本保存到文件，再安装桌面图标。")
    if installed.parent.is_symlink():
        raise ValueError("安装目录不能是符号链接。")
    installed.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if installed.parent.stat().st_uid != os.getuid() or installed.parent.stat().st_mode & 0o022:
        raise ValueError("请检查鼠标工具目录的所有者和写入权限。")
    path = str(installed)
    if any(c in path for c in '\n\r\t'):
        raise ValueError("用户目录包含不支持的控制字符。")
    # Exec 的双引号先按 Desktop Entry 的键值规则解码，再按命令行规则解码。
    quoted = "".join(("\\" if c in '\\"$`' else "") + c for c in path)
    quoted = quoted.replace("\\", "\\\\").replace("%", "%%")
    key = "X-SteamOS-GameMouse=1"
    entry = ("[Desktop Entry]\nType=Application\nVersion=1.0\n"
             f"Name={title}\nComment=调整主屏鼠标速度，下次进入游戏模式生效\n"
             f'Exec=/usr/bin/bash "{quoted}" --edit-mouse\n'
             f"Icon=input-mouse\nTerminal=false\nStartupNotify=false\n{key}\n")
    put_owned(installed, data, marker)
    put_owned(dest, entry.encode("utf-8"), key.encode("ascii"))
    say(f"桌面图标已就绪  {title}")
    say("可删除下载的脚本。以后打开图标直接调速，不会安装 Decky。")

def show_error(message):
    if shutil.which("kdialog"):
        sp.run(["kdialog", "--title", title, "--error", message])
    elif shutil.which("zenity"):
        sp.run(["zenity", "--error", "--title", title, "--text", message])
    elif shutil.which("notify-send"):
        sp.run(["notify-send", title, message])
    else:
        say(message)

def edit_mouse():
    # 桌面图标直接进入编辑。此路径不访问网络，不检查 Decky，不要求 sudo。
    try:
        old = mouse_config()
        live = live_multiplier()
        hint = ("下次进入游戏模式生效。" if activation() else
                "未检测到有效的 R6.6 启动配置，启用后才会读取新值。")
        label = (f"当前设置    {old[0]}%（{old[1]}）\n" +
                 (f"本次 Gamescope 启动倍率    {live}\n" if live else "") +
                 "主屏鼠标    10% ～ 100%     默认 65%     原速 100%\n" + hint)
        if args == ["--mouse-prompt"]:
            say(label)
            answer = input("输入整数百分比，回车取消  ").strip()
            if answer:
                save_mouse(read_percent(answer), old)
            return 0
        tools = []
        if shutil.which("zenity"):
            tools.append(["zenity", "--scale", "--title", title, "--text", label,
                          "--width=460", "--min-value=10", "--max-value=100", "--step=1",
                          f"--value={old[0]}", "--ok-label=保存", "--cancel-label=取消"])
        if shutil.which("kdialog"):
            tools.append(["kdialog", "--title", title, "--inputbox",
                          label + "\n\n输入百分比，只填数字", str(old[0])])
        while tools:
            result = sp.run(tools[0], stdout=sp.PIPE, text=True)
            if result.returncode in (1, 5):
                return 0
            if result.returncode:
                tools.pop(0)
                continue
            try:
                number = read_percent(result.stdout)
            except ValueError as exc:
                show_error(str(exc))
                continue
            if number != old[0] or old[1].startswith("原配置"):
                save_mouse(number, old)
            if shutil.which("notify-send"):
                sp.run(["notify-send", "-t", "2600", title, f"主屏鼠标 {number}%。{hint}"])
            return 0
        if shutil.which("konsole"):
            return sp.call(["konsole", "--hold", "-e", "/usr/bin/bash", str(source), "--mouse-prompt"])
        raise ValueError("未找到 Zenity、KDialog 或 Konsole，请在 KDE 桌面模式运行。")
    except (OSError, ValueError) as exc:
        show_error(str(exc))
        return 1

def decky_status():
    active = query("systemctl", "is-active", unit) == "active"
    enabled = query("systemctl", "is-enabled", unit) in ("enabled", "linked")
    version = ""
    try:
        v = binary.with_name(".loader.version").read_text().strip()
        if re.fullmatch(r"[A-Za-z0-9.+_-]{1,64}", v):
            version = " " + v
    except OSError:
        pass
    if active:
        return ("运行中" + version + ("，已设自启" if enabled else "，未确认自启"), True)
    if binary.is_file() or enabled:
        return ("检测到安装记录" + version + "，服务未确认运行", False)
    return ("未检测到安装", False)

def fetch(link, dest):
    sp.run(["curl", "-q", "--fail", "--show-error", "--location", "--progress-bar",
            "--proto", "=https", "--proto-redir", "=https", "--connect-timeout", "12",
            "--max-time", "70", "--retry", "2", "--max-filesize", "2097152",
            "--output", str(dest), link], check=True)

def verify_installer(file):
    blob = file.read_bytes()
    digest = hashlib.sha256(blob).hexdigest()
    if digest != known:
        release = file.parent / "release.json"
        fetch(metadata, release)
        info = json.loads(release.read_bytes())
        if not isinstance(info, dict) or info.get("prerelease") or info.get("draft"):
            raise ValueError("无法确认 Decky 官方稳定版安装器。")
        matches = [item for item in info.get("assets", []) if isinstance(item, dict)
                   and item.get("name") == "install_release.sh"]
        if len(matches) != 1 or matches[0].get("size") != len(blob) or matches[0].get("digest") != "sha256:" + digest:
            raise ValueError("Decky 官方安装器校验失败，未运行下载文件。")
    sp.run(["/usr/bin/bash", "-n", str(file)], check=True)

def install_decky():
    if decky_status()[1]:
        say("Decky 已在运行，跳过安装。")
        return
    missing = [cmd for cmd in ("curl", "jq", "sudo", "systemctl") if not shutil.which(cmd)]
    if missing:
        raise ValueError("安装 Decky 缺少命令  " + ", ".join(missing))
    say("1/3  正在下载 Decky 官方稳定版安装脚本…")
    with tempfile.TemporaryDirectory(prefix="steam-decky-") as folder:
        file = Path(folder) / "install_release.sh"
        fetch(url, file)
        say("2/3  正在校验安装脚本…")
        verify_installer(file)
        say("3/3  运行官方安装程序。请按 sudo 提示输入本机密码，输入时不会显示字符。")
        result = sp.run(["sudo", "--", "/usr/bin/bash", str(file)], cwd=folder)
    if result.returncode:
        raise ValueError(f"官方安装程序未成功完成，退出码 {result.returncode}。请检查上方提示。")
    for _ in range(5):
        status, running = decky_status()
        if running:
            say("Decky Loader  " + status)
            say("返回游戏模式后，在快捷菜单中打开 Decky。")
            return
        time.sleep(1)
    raise ValueError("尚未确认 Decky 服务已启动。请用 systemctl status plugin_loader.service 查看。")

def main():
    if args in (["-h"], ["--help"]):
        say("用法  bash SteamOS-Setup.sh [--status | --desktop | --mouse 10~100 | --decky]")
        say("不带参数时按提示操作。只调鼠标无需联网和管理员权限。")
        return 0
    if os.geteuid() == 0:
        raise ValueError("请用当前 SteamOS 普通用户运行，不要给整个脚本加 sudo。")
    if args in (["--edit-mouse"], ["--mouse-prompt"]):
        return edit_mouse()
    mode = "menu" if not args else args[0].split("=")[0]
    raw = ""
    if mode == "--mouse" and len(args) == 2 and args[0] == "--mouse":
        raw = args[1]
    elif mode == "--mouse" and len(args) == 1 and args[0].startswith("--mouse="):
        raw = args[0].partition("=")[2]
    elif args and args not in (["--status"], ["--decky"], ["--desktop"]):
        raise ValueError("参数无效。用 --status 查看，用 --mouse 50 调速，用 --decky 安装。")

    say("\n  SteamOS 游戏模式   /   主屏鼠标与 Decky Loader\n")
    old = None
    try:
        old = mouse_config()
    except (OSError, ValueError) as exc:
        say("鼠标设置  " + str(exc))
    if old:
        say(f"当前设置  {old[0]}%（{old[1]}）    允许 10%～100%    默认 65%    原速 100%")
        say("R6.6      " + (activation() or "未检测到有效启动配置，启用后才会读取倍率"))
    live = live_multiplier()
    if live:
        say("主屏 Gamescope 本次启动的实际倍率  " + live + "（含系统原有倍率）")
    status, running = decky_status()
    say("Decky     " + status)
    say()
    if mode == "--status":
        return 0
    failed = False
    if mode in ("menu", "--desktop"):
        if old:
            try:
                install_icon()
            except (OSError, ValueError) as exc:
                say("桌面图标安装未完成  " + str(exc))
                failed = True
        else:
            say("暂未创建桌面图标。确认 R6.6 安装后可用 --desktop 重试。")
            failed = True
        if mode == "--desktop":
            return int(failed)
    if mode in ("menu", "--mouse") and old:
        try:
            if mode == "menu":
                raw = preset.strip()
                if not raw:
                    while True:
                        raw = input("输入主屏鼠标百分比，直接回车保持不变，Q 退出  ").strip()
                        if raw.lower() == "q":
                            return 0
                        if not raw or re.fullmatch(r"[1-9][0-9]|100", raw):
                            break
                        say("请填 10 到 100 之间的整数，不带百分号。")
            if raw or mode == "--mouse":
                save_mouse(read_percent(raw), old)
            else:
                say("鼠标设置保持不变。")
        except (ValueError, OSError) as exc:
            say("调速未完成  " + str(exc))
            failed = True
    elif mode == "--mouse" or (mode == "menu" and preset.strip()):
        failed = True
    if mode == "--mouse":
        return int(failed)
    if mode == "menu" and running:
        say("Decky 已在运行，无需重复安装。")
        return int(failed)
    if mode == "menu":
        action = "重新安装" if binary.is_file() else "安装"
        answer = input(f"是否{action} Decky 稳定版？需要联网和 sudo。输入 Y 确认，回车跳过  ")
        if answer.strip().lower() not in ("y", "yes", "是"):
            say("已跳过 Decky。")
            return int(failed)
    try:
        install_decky()
    except (OSError, ValueError, sp.CalledProcessError) as exc:
        say("Decky 安装未完成  " + str(exc))
        say("鼠标设置不受影响。确认有 sudo 密码且可访问 GitHub 后，可用 --decky 单独重试。")
        return 1
    return int(failed)

try:
    sys.exit(main())
except (KeyboardInterrupt, EOFError):
    say("\n已停止，已保存的设置保留。")
    sys.exit(130)
except (OSError, ValueError) as exc:
    say("操作未完成  " + str(exc))
    sys.exit(1)
PY
