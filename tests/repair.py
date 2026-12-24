"""Sandbox tests. Never calls sudo, pacman, distrobox, mount or a live systemd manager."""
import runpy, stat, types, subprocess, tempfile, unittest, shutil, os, socket
from pathlib import Path as P
from unittest.mock import patch
root=P(__file__).resolve().parents[1]
class Repair(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        d=P(self.tmp.name)
        self.d=d
        self.api=runpy.run_path(str(root/'installer/PV-Repair.py'))['install'].__globals__
        a=self.api
        a.update(BASE=d/'data',EXE=d/'data/pengvin-priority',UNITS=d/'units',
                 SOCK=d/'priority.sock',OFFICIAL=d/'usr-helper',HOME=d,PV=d/'pv',LOG=d/'logs',SCX=d/'kernel')
        for p in ('units','pv','logs','kernel'): (d/p).mkdir()
        self.enabled=self.active=self.fail=False
        self.ops=[]
        def ctl(*args,strict=True):
            self.ops.append(args)
            if args[0]=='enable':
                self.enabled=True
                if '--now' in args:
                    if self.fail:
                        self.fail=False
                        raise ValueError('simulated failure')
                    self.active=True
            if args[0]=='disable':self.enabled=self.active=False
            if args[0]=='start':self.active=True
            if args[0]=='stop':self.active=False
            if args[0]=='is-enabled':return self.enabled
            return True
        a.update(ctl=ctl,ready=lambda:self.active)
        self.data=b'\x7fELFstub'
    def test_install_repeat_remove(self):
        a=self.api
        a['install'](self.data)
        self.assertTrue(self.enabled and self.active)
        self.assertEqual(a['EXE'].read_bytes(),self.data)
        self.assertEqual(a['EXE'].stat().st_mode&0o777,0o755)
        self.ops.clear()
        a['install'](self.data)
        self.assertEqual(len(self.ops),1)
        a['remove']();a['remove']()
        self.assertFalse(any(p.exists() for p in a['files']()))
    def test_rollback_new(self):
        self.fail=True
        with self.assertRaises(ValueError):self.api['install'](self.data)
        self.assertFalse(self.api['BASE'].exists())
        self.assertFalse(self.enabled)
    def test_rollback_update(self):
        a=self.api
        a['install'](self.data)
        self.fail=True
        with self.assertRaises(ValueError):a['install'](self.data+b'2')
        self.assertEqual(a['EXE'].read_bytes(),self.data)
        self.assertTrue(self.enabled and self.active)
    def test_refuse_foreign(self):
        for p in (self.api['OFFICIAL'],self.api['SOCK'],self.api['UNITS']/'pengvin-priority@.socket'):
            p.write_text('external')
            with self.assertRaises(ValueError):self.api['install'](self.data)
            self.assertEqual(p.read_text(),'external')
            p.unlink()
    def test_refuse_unsafe_service_dir(self):
        self.api['BASE'].symlink_to(self.d/'units')
        with self.assertRaises(ValueError):self.api['verify_owner']()
    def test_stale_run(self):
        a=self.api
        run=self.d/'.local/state/PengVIn/runs'
        run.mkdir(parents=True)
        key='20261224-171717-101'
        (run/(key+'.log')).write_text('CPU priority: on\nCPU priority: off\n')
        self.assertNotEqual(a['evidence']()[1],'on')
        (a['LOG']/'PV-Native.log').write_text('run '+key+', log file')
        self.assertEqual(a['evidence'](),(key,'off'))
        (run/(key+'.log')).write_text('CPU priority: on')
        self.assertEqual(a['evidence'](),(key,'on'))
    def test_unit_files(self):
        a=self.api
        self.assertIn('ListenSequentialPacket=/run/pengvin-priority/1000.sock',a['SOCKET'])
        self.assertIn('SocketMode=0600',a['SOCKET'])
        self.assertIn('NoNewPrivileges=yes',a['DAEMON'])
        if not shutil.which('systemd-analyze'):self.skipTest('systemd-analyze not installed')
        (self.d/a['SERVICE']).write_text(a['DAEMON'].replace('/var/lib/pv-steamos-priority/pengvin-priority','/usr/bin/true'))
        (self.d/a['UNIT']).write_text(a['SOCKET'])
        subprocess.run(['systemd-analyze','verify',self.d/a['SERVICE'],self.d/a['UNIT']],check=True)
    def test_deps_guard(self):
        code=self.api['PACKAGES']
        subprocess.run(['bash','-n','-c',code],check=True)
        r=subprocess.run(['bash','-c',code,'pv-check','apply'],env={'PATH':'/usr/bin:/bin','CONTAINER_ID':'wrong'},capture_output=True)
        self.assertEqual(r.returncode,2)
        self.assertIn('python-numpy',code)
        self.assertNotIn('--noconfirm',code)
    def test_container_install_and_recheck(self):
        # Isolate the post-guard shell fragment, substitute all external commands.
        part=self.api['PACKAGES'].split('needs=()',1)[1].replace('/usr/bin/pacman','pacman')
        part=part.replace('test -f /usr/include/vulkan/vulkan.h','true').replace('test -e /usr/lib/libvulkan.so','true')
        stub="""
set -eu
needs=()
command() { return 0; }
python3() { [[ -f ready ]]; }
rustc() { return 0; }
sudo() {
  [[ "$*" == "pacman -S --needed python-numpy" ]] || exit 9
  touch ready
}
"""
        def run(mode):
            return subprocess.run(['bash','-c',stub+part,'test',mode],cwd=self.d, capture_output=True,stdin=subprocess.DEVNULL).returncode
        self.assertEqual(run('check'),3)
        self.assertFalse((self.d/'ready').exists())
        self.assertEqual(run('apply'),0)
        self.assertTrue((self.d/'ready').exists())
        self.assertEqual(run('check'),0)
    def test_foreign_scheduler(self):
        root=self.api['SCX']
        (root/'state').write_text('enabled')
        (root/'root').mkdir()
        (root/'root/ops').write_text('other')
        with patch.object(P,'is_file',return_value=True):
            with self.assertRaisesRegex(ValueError,'调度器'):self.api['kernel']()
    def test_socket_permissions(self):
        for mode,uid,expected in [(stat.S_IFSOCK|0o600,1000,True),(stat.S_IFSOCK|0o666,1000,False),(stat.S_IFREG|0o600,1000,False),(stat.S_IFSOCK|0o600,0,False)]:
            mock=types.SimpleNamespace(st_uid=uid,st_mode=mode)
            with patch.object(P,'lstat',return_value=mock):
                self.assertEqual(self.api['socket_ok'](),expected)
    def test_socket(self):
        if os.getuid()!=1000:self.skipTest('test requires UID 1000')
        try:sock=socket.socket(socket.AF_UNIX,socket.SOCK_SEQPACKET)
        except PermissionError:self.skipTest('sandbox blocks local sockets')
        with sock:
            p=self.api['SOCK']
            sock.bind(str(p))
            p.chmod(0o600)
            self.assertTrue(self.api['socket_ok']())
            p.chmod(0o666)
            self.assertFalse(self.api['socket_ok']())
    def test_incompatible_version(self):
        a=self.api
        if os.getuid()!=1000:self.skipTest('test requires UID 1000')
        v=a['PV']/'versions/111111111111-22222222'
        v.mkdir(parents=True)
        (a['PV']/'current').symlink_to(v)
        t=v/'pengvin-priority'
        t.write_bytes(b'\x7fELF\x02\x01'+bytes(12)+b'>\0')
        t.chmod(0o700)
        with patch.object(subprocess,'check_output',return_value='new-version'):
            with self.assertRaisesRegex(ValueError,'助手版本'):a['bundle']()
if __name__=='__main__':unittest.main()
