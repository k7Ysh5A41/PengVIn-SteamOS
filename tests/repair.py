"""User workflows with no real container or service changes."""
import runpy, unittest, tempfile, subprocess, hashlib
from pathlib import Path as P
from unittest.mock import Mock

class Manager(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.d=P(tmp.name)
        self.api=runpy.run_path(str(P(__file__).resolve().parents[1]/'installer/PV-Manager.py'))['change'].__globals__
        self.api.update(H=self.d, LOG=self.d, MENU=self.d/'x.desktop', APP=self.d/'x/manager.py',
                        ROOT=self.d/'root', LEGACY=self.d/'old', ETC=self.d/'etc',WANTS=self.d/'wants')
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
    def fake(self):
        a=self.api
        self.ops=[]
        for name in ('idle','deps','desktop','authorize'):
            a[name]=lambda *args, n=name:self.ops.append((n,*args))
        a.update(active=lambda u:False,status=lambda:'ok')
        return a['change']
    def test_fix(self):
        self.fake()('fix')
        self.assertEqual(self.ops,[('idle',),('deps',False),('desktop',),('authorize','enable')])
    def test_check(self):
        self.fake()('check')
        self.assertEqual(self.ops,[('deps',True)])
    def test_legacy_blocks_fix(self):
        f=self.fake()
        self.api['LEGACY'].mkdir()
        with self.assertRaises(ValueError):f('fix')
        self.assertEqual(self.ops,[('idle',)])
    def test_failure_keeps_host(self):
        f=self.fake()
        self.api['deps']=Mock(side_effect=ValueError('failed'))
        with self.assertRaises(ValueError):f('fix')
        self.assertEqual(self.ops,[('idle',)])
    def test_old_menu(self):
        a=self.api
        a['MENU'].write_text(a['OLD_DESKTOP'])
        a['desktop']()
        self.assertEqual(a['MENU'].read_text(),a['DESKTOP'])
        a['desktop']()
        a['desktop'](True)
        self.assertFalse(a['APP'].exists() or a['MENU'].exists())
    def test_keep_unknown_service(self):
        a=self.api
        a['LEGACY'].mkdir()
        (a['LEGACY']/'unknown').touch()
        a['secure']=Mock()
        a['ctl']=Mock()
        with self.assertRaises(ValueError):a['remove_legacy']()
        a['ctl'].assert_not_called()
    def test_verified_removal(self):
        a=self.api
        a['LEGACY'].mkdir()
        a['ETC'].mkdir()
        (a['LEGACY']/a['HELPER']).write_bytes(b'fake')
        (a['LEGACY']/'sha256').write_text(hashlib.sha256(b'fake').hexdigest())
        a['LEGACY_HASHES']={k:hashlib.sha256(k.encode()).hexdigest() for k in a['LEGACY_HASHES']}
        for k in a['LEGACY_HASHES']:(a['ETC']/k).write_text(k)
        a['secure']=Mock()
        a['ctl']=Mock()
        a['remove_legacy']()
        self.assertFalse(a['LEGACY'].exists())
        self.assertEqual(a['ctl'].call_count,3)

if __name__=='__main__':unittest.main()
