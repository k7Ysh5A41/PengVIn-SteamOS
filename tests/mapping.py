"""No host filesystem changes, real mounts, sudo or systemctl."""
import errno, runpy, tempfile, unittest, shutil, os, subprocess
from unittest.mock import patch
from types import SimpleNamespace
from pathlib import Path as P

class TestMap(unittest.TestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.d=P(d.name)
        self.a=runpy.run_path(str(P(__file__).resolve().parents[1]/'installer/PV-Manager.py'))['plan'].__globals__
        self.local=self.d/'local'
        self.local.mkdir()
        self.t=self.local/'libexec'
    def plan(self):return self.a['plan'](self.local,self.t,{})
    def test_missing(self):self.assertEqual('overlay',self.plan())
    def test_empty(self):
        self.t.mkdir()
        self.assertEqual('bind',self.plan())
    def test_keep_files(self):
        self.t.mkdir()
        (self.t/'system').write_text('keep')
        with self.assertRaises(ValueError):self.plan()
        self.assertEqual('keep',(self.t/'system').read_text())
    def test_symlink(self):
        self.t.symlink_to(self.d)
        with self.assertRaises(ValueError):self.plan()
    def test_nested(self):
        with self.assertRaises(ValueError):self.a['plan'](self.local,self.t,{self.local/'bin':1})
    def test_changed_mount(self):
        self.a.update(secure=lambda *a,**k:None,STAMP=self.d/'stamp',identity=lambda:'new')
        self.a['STAMP'].write_text('old')
        with self.assertRaises(ValueError):self.a['down']()
    def test_foreign_menu(self):
        m=self.d/'menu'
        m.write_text('not ours')
        self.a.update(APP=self.d/'app',MENU=m)
        with self.assertRaises(ValueError):self.a['desktop'](True)
        self.assertEqual('not ours',m.read_text())
    def stage(self,fail=False):
        calls=[]
        def run(*args,**kw):
            calls.append(args)
            if args[0].endswith('/mount') and 'overlay' in args:self.t.mkdir()
            if fail and '--bind' in args:raise ValueError('simulated failure')
        runpath=self.d/'run'
        self.a.update(LOCAL=self.local,TARGET=self.t,RUN=runpath,STUB=runpath/'stub',STAMP=runpath/'stamp',
                      DATA=self.d/'data',run=run,secure=lambda *a,**k:None,validate_data=lambda:None,
                      mounts=lambda: {} if not calls else {self.local:None,self.t:('1','x',{'rw','nosuid','nodev'})},
                      identity=lambda:'1 2')
        return calls
    def test_failure_unwinds(self):
        calls=self.stage(True)
        with patch.object(os,'statvfs',return_value=SimpleNamespace(f_flag=os.ST_RDONLY)):
            with self.assertRaisesRegex(ValueError,'simulated'):self.a['up']()
        self.assertEqual(calls[-1],('/usr/bin/umount',self.local))
        self.assertFalse(self.a['STAMP'].exists())
    def test_mapping_order(self):
        calls=self.stage()
        with patch.object(os,'statvfs',return_value=SimpleNamespace(f_flag=os.ST_RDONLY)):
            self.a['up']()
            self.a['up']()
            self.a['down']()
        self.assertEqual(len(calls),5)
        self.assertIn('ro,nosuid,nodev,lowerdir=',calls[0][4])
        self.assertEqual(calls[-2:], [('/usr/bin/umount',self.t),('/usr/bin/umount',self.local)])
    def test_ro_subvolume_on_rw_mount(self):
        calls=self.stage()
        self.a['subvolume_state']=lambda p:(True,'Btrfs / ro=true')
        with patch.object(os,'statvfs',return_value=SimpleNamespace(f_flag=0)):
            self.a['up']()
        self.assertIn('overlay',calls[0])
    def test_btrfs_property(self):
        def info(p):
            return SimpleNamespace(st_dev=5,st_ino=256 if p==self.d else 123)
        with patch.object(P,'stat',info),patch.object(subprocess,'run',
                return_value=subprocess.CompletedProcess([],0,'ro=true\n','')) as run:
            self.assertTrue(self.a['subvolume_state'](self.local)[0])
            self.assertEqual(run.call_args.args[0][-2:],[str(self.d),'ro'])
    def test_unrelated_parent(self):
        def info(p):
            return SimpleNamespace(st_dev=5 if p==self.local else 6,st_ino=256 if p==self.d else 123)
        with patch.object(P,'stat',info),patch.object(subprocess,'run') as run:
            self.assertIsNone(self.a['subvolume_state'](self.local)[0])
            run.assert_not_called()
    def test_anonymous_probe(self):
        self.a['subvolume_state']=lambda p:(None,'unknown')
        with patch.object(os,'statvfs',return_value=SimpleNamespace(f_flag=0)):
            with patch.object(os,'open',side_effect=OSError(errno.EROFS,'read-only')) as probe:
                self.assertIn('EROFS',self.a['readonly_reason'](self.local))
                self.assertEqual(probe.call_args.args[0],self.local)
                flags=probe.call_args.args[1]
                self.assertEqual(flags & os.O_TMPFILE,os.O_TMPFILE)
                self.assertTrue(flags & os.O_EXCL)
            for number in (errno.EACCES,errno.EPERM,errno.EOPNOTSUPP,errno.ENOSPC):
                with patch.object(os,'open',side_effect=OSError(number,'error')):
                    with self.assertRaisesRegex(ValueError,'未确认'):
                        self.a['readonly_reason'](self.local)
    def test_writable_refused(self):
        calls=self.stage()
        self.a['subvolume_state']=lambda p:(False,'ro=false')
        with patch.object(os,'statvfs',return_value=SimpleNamespace(f_flag=0)), \
             patch.object(os,'open',return_value=82),patch.object(os,'close') as close:
            with self.assertRaisesRegex(ValueError,'未覆盖'):self.a['up']()
            close.assert_called_once_with(82)
        self.assertFalse(calls)
    def test_existing_target_checked_directly(self):
        calls=self.stage()
        self.t.mkdir()
        seen=[]
        self.a['readonly_reason']=lambda p:seen.append(p) or 'ro'
        self.a['up']()
        self.assertEqual(seen,[self.t])
        self.assertIn('--bind',calls[0])
    def test_service_evidence(self):
        a=self.a
        last=self.d/'reason'
        last.write_text('stale')
        def fail(*args):
            self.assertFalse(last.exists())
            last.write_text('bind failure')
            raise subprocess.CalledProcessError(1,args)
        a.update(LAST=last,ctl=fail,service_log=lambda:'unit status')
        import io
        with patch('sys.stderr',new_callable=io.StringIO) as err:
            with self.assertRaises(subprocess.CalledProcessError):a['start_map']()
            self.assertIn('unit status',err.getvalue())
            self.assertIn('bind failure',err.getvalue())
    def test_failure_retained(self):
        a=self.a
        a.update(H=self.d,secure=lambda *a:None)
        with patch.object(subprocess,'run',return_value=subprocess.CompletedProcess([],1,'','mount failed')):
            with self.assertRaisesRegex(ValueError,'PV-Map-Failure'):a['authorize']('enable')
        a['report']('status')
        self.assertIn('mount failed',(self.d/'pv_logs/PV-Map-Failure.log').read_text())
    def test_mount_error(self):
        with patch.object(subprocess,'run',return_value=subprocess.CompletedProcess([],32,'','test error')):
            with self.assertRaisesRegex(ValueError,'--bind.*32.*test error'):
                self.a['run']('/usr/bin/mount','--bind',self.d,self.t)
    def test_systemd(self):
        if not shutil.which('systemd-analyze'):self.skipTest('no systemd-analyze')
        p=self.d/self.a['NAME']
        p.write_text(self.a['UNIT'])
        sock=self.d/'example.socket'
        sock.write_text(self.a['GUARD']+'\n[Socket]\nListenStream=/run/example.sock\n')
        svc=self.d/'example.service'
        svc.write_text(self.a['GUARD']+'\n[Service]\nExecStart=/bin/true\n')
        r=subprocess.run(['systemd-analyze','verify',p,sock,svc],capture_output=True,text=True)
        self.assertEqual(r.returncode,0,r.stderr)
        self.assertNotIn('Unknown',r.stderr)
if __name__=='__main__':unittest.main()
