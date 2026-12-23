import os,sys,tempfile,unittest,subprocess,shlex,copy,ctypes as C
from pathlib import Path as P
root=P(os.environ.get('PVK_TEST',P(__file__).resolve().parent)).resolve()
sys.path.insert(0,str(root/'app'))
from model import *
from ui import Editor,Screen,NAMES
import steam
class Tests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory()
  self.home=P(self.tmp.name)/'名字 test';self.conf=self.home/'.config/PengVIn/config.toml'
  self.conf.parent.mkdir(parents=True);self.conf.write_text('game = "/data/game"\n[display]\nhdr=true\nray_regeneration=true\n')
 def tearDown(self):self.tmp.cleanup()
 def setup_native(self,prof=None):
  launch=self.home/'.local/share/PengVIn/native-r3/launch.sh';launch.parent.mkdir(parents=True)
  args=[str(launch.parent.parent/'rr-manager/builds/core-xyz/pengvin'),'run','--config',str(self.conf)]
  if prof is not None:args+=['--profile',prof]
  args+=['--set','display.ray_regeneration=true']
  launch.write_text('#!/usr/bin/bash\n# PV-K7-START aaaa\n'+shlex.join(args)+'\n# PV-K7-END\n')
  return launch
 def test_baked(self):
  s=Store(self.home);r=parse(s.active)
  self.assertEqual(len(NAMES),290);self.assertEqual(len(r),329)
  self.assertEqual(set(NAMES),{x.action for x in r})
  self.assertEqual(98,len(set(KEYS)))
  for row in r:self.assertEqual(s.active[row.start:row.end],row.key)
  # All 329 original action slots with conditions unchanged, not just the first one.
  t=replace(s.active,r,{i:KEYS[(i+1)%len(KEYS)] for i in range(len(r))})
  self.assertEqual(replace(t,parse(t),{i:v.key for i,v in enumerate(r)}),s.active)
 def test_toml_variants(self):
  for src,parts in [
   ('game="a"\r\n[input]\r\nmouse_sensitivity=6\r\n',('input','key_binds')),
   ('[input]\nkey_binds  = "/test#x"   # hello\n',('input','key_binds')),
   ("input.key_binds = 'built-in' # hello\n",('input','key_binds')),
   ('[profile."A.A"]\ninput.key_binds = "built-in" # hello\n',('profile','A.A','input','key_binds')),
   ('[profile."当前档案".display]\nvsync=true\n',('profile','当前档案','input','key_binds')),
   ('[input]\nkey_binds={keys="A=JUMP"} # hello\n',('input','key_binds')),
   ('# header\n[input]',('input','key_binds')),
   ('[input]\nmouse_tune="hi"\n[profile.test]\ninput.keyboard_mouse = true\n',('profile','test','input','key_binds'))]:
   p=patch(src,parts,'/a/b c.txt')
   self.assertEqual(lookup(tomllib.loads(p),parts),'/a/b c.txt')
   if '# hello' in src:self.assertIn('# hello',p)
 def test_profile(self):
  profile='RX 6950.测试'
  self.conf.write_text('[input]\nkey_binds="built-in"\n[profile."RX 6950.测试".display]\nray_regeneration=true\n[profile.other.input]\nkey_binds="old"\n')
  launch=self.setup_native(profile);old=launch.read_bytes();before=self.conf.read_bytes()
  st=Store(self.home);self.assertEqual(st.profile,profile)
  st.commit(st.active.replace('INPUT_DROP_WEAPON = F9','INPUT_DROP_WEAPON = F8'))
  st=Store(self.home);self.assertEqual(st.obj['input']['key_binds'],'built-in')
  self.assertEqual(st.obj['profile']['other']['input']['key_binds'],'old')
  self.assertTrue(st.obj['profile'][profile]['display']['ray_regeneration'])
  self.assertIn('INPUT_DROP_WEAPON = F8',st.active)
  self.assertEqual(launch.read_bytes(),old)
  self.assertEqual(next(st.root.glob('config-*.toml.bak')).read_bytes(),before)
  st.commit(st.active,'restore');self.assertEqual(Store(self.home).original,'built-in')
 def test_custom_and_races(self):
  p=self.home/'自定按键.txt'
  text='INPUT_PHONE = B^ # 保留\r\nINPUT_JUMP = Space!, F if INPUT_FOO unless INPUT_B\r\nINPUT_ENTER = J@\r\n'
  p.write_bytes(text.encode());self.conf.write_text('[input]\nkey_binds = '+quoted(str(p))+' # user\n')
  st=Store(self.home);rows=parse(st.active)
  self.assertEqual(rows[2].cond,'if INPUT_FOO unless INPUT_B')
  new=replace(st.active,rows,changes(rows,0,'MiddleClick'))
  st.commit(new);self.assertEqual(p.read_bytes(),text.encode());self.assertTrue(Store(self.home).active.startswith('INPUT_PHONE = MiddleClick^ # 保留\r\n'))
  self.assertIn('# user',self.conf.read_text())
  with self.assertRaises(ValueError):st.commit(new)
  st=Store(self.home);st.commit('','restore');self.assertTrue(Store(self.home).active.startswith(text))
  st=Store(self.home);self.conf.write_text(self.conf.read_text()+'\n# newer\n')
  with self.assertRaises(ValueError):st.commit('','default')
  self.assertIn('# newer',self.conf.read_text())
 def test_inline(self):
  self.conf.write_text('[input]\nkey_binds = { keys = "Space=INPUT_JUMP,INPUT_VEH_HANDBRAKE;F=ENTER" }\n')
  x=Store(self.home);self.assertTrue(x.inline)
  x.commit(x.active.replace('INPUT_JUMP = Space','INPUT_JUMP = Mouse4'))
  x=Store(self.home);self.assertTrue(x.inline);self.assertIn('Mouse4=INPUT_JUMP',x.original['keys'])
  self.assertIn('Space=INPUT_VEH_HANDBRAKE',x.original['keys'])
 def test_movement(self):
  st=Store(self.home);rows=parse(st.active)
  idx=next(i for i,x in enumerate(rows) if x.action=='INPUT_JUMP')
  with self.assertRaises(ValueError):changes(rows,idx,'W')
  edits=changes(rows,0,'Space')
  self.assertGreater(len(edits),3)
  result=parse(replace(st.active,rows,edits));self.assertEqual(result[idx].key,'W')
  self.assertEqual(len([a for a in result if a.key=='Space']),1)
 def test_real_rr_defaults(self):
  self.setup_native()
  src=self.home/'.local/share/PengVIn/rr-manager/source/config/key-binds.rdr2.txt'
  src.parent.mkdir(parents=True);src.write_text((HERE/'defaults.txt').read_text().replace('INPUT_DROP_WEAPON = F9','INPUT_DROP_WEAPON = F8'))
  st=Store(self.home);self.assertIn('INPUT_DROP_WEAPON = F8',st.active)
 def test_launch_refuse(self):
  script=self.setup_native();script.write_text(script.read_text()+'\n'+script.read_text())
  with self.assertRaises(ValueError):Store(self.home)
 def test_bad_config(self):
  before='[input]\nkey_binds = "/definitely/missing"\n'
  self.conf.write_text(before)
  with self.assertRaises(ValueError):Store(self.home)
  self.assertEqual(self.conf.read_text(),before)
 def test_controls(self):
  self.setup_native();ui=Editor(Store(self.home))
  def k(t):ui.event(('key',t,False,0))
  k('F3');k('F9');self.assertEqual(len(ui.list),1)
  self.assertEqual(ui.rows[ui.list[0]].action,'INPUT_DROP_WEAPON')
  k('Enter');ui.event(('mouse',455,321,4));self.assertTrue(ui.dirty)
  k('F5');self.assertEqual(ui.mode,'confirm');k('Enter')
  self.assertIn('INPUT_DROP_WEAPON = Mouse4',Store(self.home).active)
  k('F4');ui.event(('text','丢弃武器'));k('Enter')
  self.assertEqual(len(ui.list),1);k('Enter');ui.event(('wheel',1))
  self.assertEqual(ui.mode,'confirm');k('Enter');self.assertTrue(ui.dirty)
  k('Backspace');self.assertFalse(ui.dirty)
  ui.event(('cmd','ok'));self.assertEqual(ui.mode,'grid')
  ui.event(('cmd','right'));ui.event(('cmd','ok'))
  if ui.mode=='confirm':ui.event(('cmd','ok'))
  self.assertTrue(ui.dirty)
  ui.event(('cmd','save'));ui.event(('cmd','ok'));self.assertFalse(ui.dirty)
  ui.event(('cmd','menu'));ui.event(('cmd','down'));ui.event(('cmd','down'));ui.event(('cmd','ok'));ui.event(('cmd','ok'))
  self.assertIn('INPUT_DROP_WEAPON = Mouse4',Store(self.home).active)
 def test_steam_install(self):
  cfg=self.home/'.local/share/Steam/userdata/1234/config';cfg.mkdir(parents=True)
  vdf=cfg/'shortcuts.vdf';game={b'AppName':steam.string('PV HDR'),b'appid':steam.num(123),b'Exe':steam.string('"/usr/bin/bash"'),b'LaunchOptions':steam.string('"/original/launch.sh"'),b'tags':(0,{})}
  orig=steam.encode({b'shortcuts':(0,{b'0':(0,game)})});vdf.write_bytes(orig)
  env=dict(os.environ,HOME=str(self.home));env.pop('PV_STEAM_USER',None)
  def call(name):
   x=subprocess.run(['bash',root/name],env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True)
   self.assertEqual(x.returncode,0,x.stdout)
  call('Install.sh');call('Install.sh')
  actual=steam.get(steam.parse(vdf.read_bytes()),b'shortcuts')[1]
  self.assertEqual(len(actual),2);self.assertEqual(actual[b'0'][1],game)
  new=actual[b'1'][1];self.assertEqual(steam.text(new,b'AppName'),'PV 键位编辑器')
  run=P(shlex.split(steam.text(new,b'LaunchOptions'))[0]);self.assertTrue(run.exists())
  self.assertEqual(next(cfg.glob('shortcuts.vdf.pvkeys.*.bak')).read_bytes(),orig)
  call('Uninstall.sh');self.assertEqual(vdf.read_bytes(),orig);self.assertFalse(run.exists())
 def test_sdl(self):
  os.environ.update(SDL_VIDEODRIVER='dummy',SDL_AUDIODRIVER='dummy',SDL_RENDER_DRIVER='software')
  s=Screen();a=Editor(Store(self.home));a.draw(s)
  dll=C.CDLL('libSDL2-2.0.so.0');push=dll.SDL_PushEvent;push.argtypes=[C.c_void_p]
  def send(data):
   event=(C.c_int*24)(*data);assert push(event)==1
   for e in s.events():a.event(e)
   a.draw(s)
  send([0x300,0,0,1,60]);send([0x300,0,0,1,66])
  self.assertEqual(a.rows[a.list[a.pos]].action,'INPUT_DROP_WEAPON')
  send([0x651,0,0,0]);self.assertEqual(a.mode,'grid')
  send([0x651,0,0,1]);self.assertEqual(a.mode,'main')
  send([0x300,0,0,1,40]);send([0x401,0,0,0,5,32,32]);self.assertTrue(a.dirty)
  send([0x100]);self.assertEqual(a.mode,'confirm')
  s.quit()
if __name__=='__main__':unittest.main(verbosity=2)
