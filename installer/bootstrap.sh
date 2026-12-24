#!/usr/bin/env bash
set -Eeuo pipefail
die(){ printf '\n%s\n' "$*" >&2; exit 1; }
trap 'echo "停止于第 $LINENO 行。可修复后重跑本脚本。" >&2' ERR
box=pengvin-steamos
rid=rad:z2K8fticzSEZb5PF9YDFk2GHY3V3b
work="$HOME/.local/share/PengVIn-bootstrap"
mkdir -p "$work"
valid(){ [[ -r "$1/game_scarlett_master.exe" && -r "$1/shaders.rpf" ]]; }
if [[ ${1:-} != --inside ]]; then
  (( EUID != 0 )) || die "请用普通用户运行，不加 sudo。"
  command -v distrobox >/dev/null || die "未检测到 Distrobox，请在 SteamOS 桌面模式的 Konsole 运行。"
  game=${1:-}
  if [[ -z $game ]]; then
    dirs=()
    while IFS= read -r m; do
      if valid "${m%/}/PA"; then dirs+=("${m%/}/PA"); fi
    done < <(findmnt -rn -o TARGET | sed 's/\\x20/ /g')
    if (( ${#dirs[@]} == 1 )); then game=${dirs[0]}; else
      echo "请在 Dolphin 中挂载 Windows 盘，选择包含 game_scarlett_master.exe 和 shaders.rpf 的 PA 文件夹。"
      if command -v kdialog >/dev/null; then game=$(kdialog --getexistingdirectory /run/media --title "PengVIn - PA") || exit 1
      else read -r -p "PA 目录的 Linux 完整路径: " game; fi
    fi
  fi
  valid "$game" || die "读不到游戏文件。请挂载 Windows 分区并选择 PA。"
  printf '游戏路径 %s\n' "$game"
  dest="$work/install-steamos.sh"
  if [[ ! "$0" -ef "$dest" ]]; then install -m 700 "$0" "$dest"; fi
  cd "$HOME"
  if ! distrobox list --no-color | awk -F'|' -v b="$box" '{gsub(/ /,"",$2);if($2==b) found=1}END{exit !found}'; then
    distrobox create --yes --name "$box" --image docker.io/library/archlinux:latest
  fi
  exec distrobox enter -n "$box" -- bash "$dest" --inside "$game"
fi
[[ ${CONTAINER_ID:-} == "$box" && -f /etc/arch-release && ( -e /run/.containerenv || -e /.dockerenv ) ]] || die "容器检查失败，未操作系统软件包。"
game=$2
valid "$game" || die "容器看不到 PA，请重新挂载后重启容器。"
cd "$work"
pkgs=(base-devel git openssh curl ca-certificates python python-pip python-numpy rustup glslang ninja cmake unzip 7zip vulkan-headers vulkan-icd-loader libxcb libx11 libxshmfence libxrandr wayland libpipewire libxcursor libxi libxss libxkbcommon-x11 fontconfig alsa-lib libpulse libdrm wayland-protocols)
if ! pacman -T "${pkgs[@]}" >/dev/null; then sudo pacman -Syu --needed --noconfirm "${pkgs[@]}"; fi
export PATH="$HOME/.radicle/bin:$HOME/.cargo/bin:$PATH"
if ! command -v rad >/dev/null || ! command -v git-remote-rad >/dev/null; then
  die "请先在 pengvin-steamos 容器中安装 Radicle CLI 与 git-remote-rad，再运行此脚本。"
fi
if ! rad self --nid >/dev/null 2>&1; then rad auth; fi
if ! rad node status >/dev/null 2>&1; then rad node start; fi
if [[ ! -d PengVIn/.git ]]; then
  rad clone --scope followed --timeout 90s --signed-refs-feature-level parent "$rid" PengVIn
fi
cd PengVIn
remote=$(git remote get-url rad)
case "$remote" in
  "$rid"|"rad://${rid#rad:}"|"rad://${rid#rad:}/"*) ;;
  *) die "仓库 ID 不匹配，请检查 git remote -v。" ;;
esac
git ls-files --error-unmatch install.sh >/dev/null && git diff --quiet HEAD -- install.sh || die "install.sh 存在本地改动，已停止。"
echo "正在执行 PengVIn 官方稳定版安装器。"
env -u DISPLAY -u WAYLAND_DISPLAY bash ./install.sh
exe="${XDG_DATA_HOME:-$HOME/.local/share}/PengVIn/current/pengvin"
[[ -x "$exe" ]] || die "未找到 PengVIn 安装结果。"
cfg="${XDG_CONFIG_HOME:-$HOME/.config}/PengVIn/config.toml"
python3 - "$cfg" "$game" <<'PY'
import json, pathlib, sys
cfg=pathlib.Path(sys.argv[1])
cfg.parent.mkdir(parents=True,exist_ok=True)
try:
    with cfg.open("x",encoding="utf-8") as f:
        f.write("game = "+json.dumps(sys.argv[2],ensure_ascii=False)+"\n")
except FileExistsError:
    print("保留已有配置。如有需要请在 Title folder 中选择",sys.argv[2])
PY
echo "准备 PengVIn 专用 RADV，不替换 SteamOS 驱动。"
"$exe" setup mesa
exec "$exe" gui
