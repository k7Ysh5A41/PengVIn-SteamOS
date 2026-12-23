#!/usr/bin/bash
set -eu
umask 077
unset PYTHONHOME PYTHONPATH
cd "$(dirname -- "$0")"
exec /usr/bin/python3 -I -B -u -X utf8 app/install.py "$@"
