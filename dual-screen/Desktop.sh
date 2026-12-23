#!/usr/bin/bash
set -eu
cd "$HOME/.local/share/PV-LG-R6"
umask 077
export PATH=/usr/bin:/bin
unset LD_PRELOAD LD_LIBRARY_PATH PYTHONHOME PYTHONPATH
exec /usr/bin/python3 -I -B -u ./secondary.py --manual
