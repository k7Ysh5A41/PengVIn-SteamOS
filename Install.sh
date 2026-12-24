#!/usr/bin/env bash
set -euo pipefail
root=$(cd -- "$(dirname -- "$0")" && pwd -P)
export PATH=/usr/bin:/bin
unset PYTHONHOME PYTHONPATH
action=${1:---check}
if (($#)); then shift; fi
case "$action" in
  --check) exec python3 -IB "$root/diagnostics/status.py" ;;
  --verify) exec python3 -IB "$root/tests/test.py" ;;
  --map) exec python3 -IB "$root/installer/PV-Map.py" "$@" ;;
  --repair) exec python3 -IB "$root/installer/PV-Repair.py" "$@" ;;
  --bootstrap) exec bash "$root/installer/bootstrap.sh" "$@" ;;
  --native) exec python3 -IB "$root/native/setup.py" "$@" ;;
  --steam) exec python3 -IB "$root/steam/shortcut.py" "$@" ;;
  --dual) exec bash "$root/dual-screen/Install.sh" "$@" ;;
  --capture) exec bash "$root/capture/PV-Capture.sh" "$@" ;;
  --keyboard) exec bash "$root/keyboard/Install.sh" "$@" ;;
  --storage) exec python3 -IB "$root/storage/render.py" "$@" ;;
  --input-base) exec python3 -IB "$root/input-method/bootstrap.py" "$@" ;;
  --pinyin) exec bash "$root/input-method/Deck-Pinyin.sh" "$@" ;;
  --input-setup) exec python3 -IB "$root/input-method/apply.py" ;;
  --desktop) exec bash "$root/desktop/SteamOS-Setup.sh" "$@" ;;
  --export) exec bash "$root/diagnostics/PV-Export.sh" "$@" ;;
  *) echo '可用 --check --verify --map --repair --bootstrap --native --steam --dual --capture --keyboard --storage --input-base --pinyin --input-setup --desktop --export。请先阅读 INSTALL_ORDER.md。' >&2; exit 2 ;;
esac
