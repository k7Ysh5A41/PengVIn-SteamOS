#!/usr/bin/bash
set -eu
cd "$(dirname "$0")"
cc -O2 -fPIC -shared -Werror -Wall -Wextra -fstack-protector-strong -D_FORTIFY_SOURCE=2 -Wl,-z,defs,-z,relro,-z,now,-z,noexecstack screen.c -lxcb -lxcb-shm -o screen.so
python3 graphics.py
python3 build.py
