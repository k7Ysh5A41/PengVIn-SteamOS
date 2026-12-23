#!/usr/bin/bash
set -eu
cd "$(dirname "$0")"
umask 077
exec /usr/bin/python3 -I -B setup.py "$@"
