from pathlib import Path
import hashlib,lzma,base64
here=Path(__file__).resolve().parent
out=here/'PV-Capture.sh'
p='''#!/usr/bin/env bash
# PV Capture 1.1  ·  SteamOS KDE / LG R6.6 / X71QN R13.4 and R13.5
# Offline, per user. --check for preflight, --remove to revert, --source for embedded code.
set -eu
export PATH=/usr/bin:/bin
unset LD_PRELOAD LD_LIBRARY_PATH LD_AUDIT PYTHONHOME PYTHONPATH
if [[ ! -t 0 && -x /usr/bin/konsole && -n "${WAYLAND_DISPLAY:-}" && -z "${PV_CAPTURE_TERM:-}" && $# -eq 0 ]]; then
  export PV_CAPTURE_TERM=1
  exec /usr/bin/konsole --hold -e /usr/bin/bash "$(readlink -f -- "$0")"
fi
exec /usr/bin/python3 -I -B -u - "$@" <<'PV_CAPTURE_OFFLINE'
'''
data='PAYLOAD={\n'
for name in ['screen.so','capture.png','waiting.z','screen.c','window.py','local.py','launch.py','audio.py','relay']:
    b=(here/name).read_bytes()
    data+=repr(name)+': ('+repr(hashlib.sha256(b).hexdigest())+',\n'
    z=base64.b64encode(lzma.compress(b)).decode()
    data+=''.join(repr(z[i:i+100])+'\n' for i in range(0,len(z),100))+'),\n'
p+= (here/'install.py').read_text().replace("if __name__=='__main__':",data+"}\nif __name__=='__main__':")+'PV_CAPTURE_OFFLINE\n'
out.write_text(p)
out.chmod(0o755)
print(len(p.encode()),hashlib.sha256(out.read_bytes()).hexdigest())
