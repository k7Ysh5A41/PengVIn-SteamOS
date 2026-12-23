#!/usr/bin/bash
set -eu
cd "$(dirname -- "$0")"
exec /usr/bin/bash Install.sh --remove
