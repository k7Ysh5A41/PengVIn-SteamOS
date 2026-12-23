#!/usr/bin/bash
# PV-R4 native
umask 077
unset LD_LIBRARY_PATH LD_PRELOAD
cd "$HOME" || exit 1
base="$HOME/.local/share/PengVIn/native-r3"
if [[ -r "$base/pv-r4.py" && -x /usr/bin/python3 ]]; then
  exec /usr/bin/python3 -I "$base/pv-r4.py" "$@"
fi
exec /usr/bin/bash "$base/launch.sh"
