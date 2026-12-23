#!/usr/bin/bash
# PV Native R3
umask 077
cd "$HOME" || exit 1
export PATH="/usr/local/bin:/usr/bin:/bin:$PATH"
logs="$HOME/pv_logs"
[[ -e "$logs" ]] || /usr/bin/mkdir -m 700 -- "$logs" || [[ -d "$logs" ]] || exit 1
[[ -d "$logs" && ! -L "$logs" && -O "$logs" && "$(/usr/bin/stat -c %a -- "$logs")" = 700 && "$(/usr/bin/stat -c %d -- "$logs")" = "$(/usr/bin/stat -c %d -- "$HOME")" ]] || exit 1
log="$logs/PV-Native.log"
[[ ! -e "$log" || ( -f "$log" && -O "$log" && "$(/usr/bin/stat -c %h -- "$log")" = 1 ) ]] || exit 1
[[ ! -L "$log" ]] || exit 1
exec >"$log" 2>&1
date
echo "Steam invoked PV Native R3"
if [[ -n ${GAMESCOPE_WAYLAND_DISPLAY:-} ]]; then echo gamescope=yes; fi
if [[ -n ${DISPLAY:-} ]]; then echo X11=yes; fi
if [[ -n ${WAYLAND_DISPLAY:-} ]]; then echo Wayland=yes; fi
# Keep Steam runtime paths out of the native game process.
unset LD_LIBRARY_PATH
unset LD_PRELOAD
# PV_ARGS ["run", "--config", "/home/deck/.config/PengVIn/config.toml"]
game=/run/media/deck/Windows10/PA

if [[ ! -r "$game/game_scarlett_master.exe" || ! -r "$game/shaders.rpf" ]]; then
 echo "游戏目录未挂载或缺少文件 $game"
 if command -v kdialog >/dev/null; then timeout 10 kdialog --error "请先在 Dolphin 打开 Windows10 分区，再启动 PV。"; fi
 exit 13
fi
echo PV mode=native
# PV official current | 20261222
unset PENGVIN_RR_MODE PENGVIN_RR_RDNA2 PV_K7_RR_DIR PV_K7_PANEL
echo "PV official current: $(readlink -f -- /home/deck/.local/share/PengVIn/current/pengvin)"
/home/deck/.local/share/PengVIn/current/pengvin run --config /home/deck/.config/PengVIn/config.toml
rc=$?
echo "PV exit=$rc"
exit "$rc"
