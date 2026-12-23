#!/usr/bin/bash
set -eu
umask 077
export PATH=/usr/local/bin:/usr/bin:/bin
unset LD_PRELOAD LD_LIBRARY_PATH PYTHONHOME PYTHONPATH
cd "$(dirname -- "$0")"
export PYTHONUTF8=1
exec /usr/bin/python3 -I -B -u -X utf8 app/ui.py
