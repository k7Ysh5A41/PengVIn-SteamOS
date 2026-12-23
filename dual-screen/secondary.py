"""Single-user Gamescope companion. Descriptor 3 is the HDMI-only lease."""
import os,sys,time,stat,signal,ctypes,subprocess as sp,re,contextlib,threading
from pathlib import Path as P
sys.path.insert(0,str(P(__file__).resolve().parent))
import support as s
import appearance
from support import BASE,RUN,log,require,atomic
PY=['/usr/bin/python3','-I','-B']
MON=time.monotonic
stop=False
def finish(*_):
    global stop
    stop=True

def attached(pid):
    c=ctypes.CDLL(None)
    if c.prctl(1,signal.SIGTERM,0,0,0) or os.getppid()!=pid:raise SystemExit(1)

def stages(stream):
    # Log only a finite set of diagnostic labels. Never persist child output.
    labels=[(b'failed to create session','seat-init'),(b'failed to list gpus','gpu-list'),
            (b'failed to open kms','kms-open'),(b'could not open kms','kms-open'),
            (b'no connected outputs','no-output'),(b'no connected connector','no-connector'),
            (b'failed to initialize backend','backend-init'),(b'failed to initialize drm','drm-init'),
            (b'atomic commit failed','atomic-commit'),(b'failed to commit','modeset'),
            (b'failed to create drm','drm-create'),(b'failed to initialize egl','egl-init'),
            (b'failed to open a display','x-display'),(b'failed to connect to x','x11-connect'),
            (b'opening drm node','drm-open'),(b'accepting client connections','kwin-socket'),
            (b'failed to open device','device-denied'),(b'failed to create wayland','wayland-init'),
            (b'failed to load','load-error'),(b'failed to start x server','x-start'),
            (b'unrecognized option','unknown-option'),(b'unknown options','unknown-option'),
            (b'no such file or directory','missing-file'),(b'failed to find a primary plane','plane-selection'),
            (b'no input devices','no-devices'),(b'failed to start backend','wlr-backend'),
            (b'failed to initialize vulkan','vulkan'),(b'failed to initialize wlserver','wlserver'),
            (b'failed to connect to wayland','wayland-connect'),(b'unknown option','unknown-option'),
            (b'failed to create opengl','kwin-gl'),(b'failed to create x11','kwin-x11'),
            (b'failed to initialize compositing','kwin-composition'),
            (b'failed to launch the session process','kwin-session'),
            (b'failed to start xwayland','xwayland'),(b'found device:','vulkan-device'),
            (b'failed to start gamescopereaper','reaper'),(b'permission denied','denied')]
    seen=set()
    try:
        with stream:
            while True:
                line=stream.readline(2048)
                if not line:break
                line=line.lower()
                for token,label in labels:
                    if label not in seen and token in line:
                        seen.add(label);log('LG backend '+label)
    except (OSError,ValueError):pass

def run_child(cmd,env=None,**kw):
    monitor=cmd[0]=='gamescope' or '--inner' in cmd
    p=sp.Popen(cmd,env=env,stdin=sp.DEVNULL,stdout=sp.DEVNULL,stderr=sp.PIPE if monitor else sp.DEVNULL,**kw)
    if monitor:threading.Thread(target=stages,args=(p.stderr,),daemon=True).start()
    return p

def terminate(p):
    if p and p.poll() is None:
        with contextlib.suppress(ProcessLookupError):p.terminate()
        try:p.wait(timeout=4)
        except sp.TimeoutExpired:
            with contextlib.suppress(ProcessLookupError):p.kill()
            with contextlib.suppress(sp.TimeoutExpired):p.wait(timeout=2)

def clear(*names):
    for name in names:(RUN/name).unlink(missing_ok=True)

def read(name):
    try:return (RUN/name).read_text().strip()
    except OSError:return ''

def endpoint(v):return bool(re.fullmatch(r':[0-9]{1,3}',v))
def number(v):return v.split('.')[0]

def inspect(prepare=False):
    r=sp.run([BASE/'check','--sdr' if prepare else '--hdmi'],pass_fds=(3,),
             timeout=5 if prepare else 2,capture_output=True,text=True)
    require(r.returncode==0,'HDMI lease status code '+str(r.returncode))
    if prepare:
        change=r.stderr.strip().split()
        if len(change)==4 and all(re.fullmatch(r'-?\d+',v) for v in change):
            log('LG HDMI-only SDR preflight EOTF='+change[0]+' -> '+change[1]+
                 ' changes='+change[2]+' errno='+change[3])
    a=list(map(int,r.stdout.split()))
    require(len(a)>=2,'No KMS status')
    return a[0],a[1],a[2:]

def rates(modes):
    return [x for x in [75,60,50] if any(abs(v-1000*x)<900 for v in modes)]

def clean(src):
    # The systemd unit, Steam and its HDR settings belong to the primary.
    drop=('KWIN_FORCE_SW_CURSOR','XCURSOR_THEME','XCURSOR_SIZE','XCURSOR_PATH','XCURSOR_CORE','XCURSOR_THEME_CORE','DISPLAY','WAYLAND_SOCKET','WAYLAND_DISPLAY','LIBEI_SOCKET','XAUTHORITY',
          'LD_PRELOAD','LD_LIBRARY_PATH','LIBSEAT_BACKEND','WLR_BACKENDS','WLR_DRM_DEVICES',
          'ENABLE_HDR_WSI','ENABLE_GAMESCOPE_WSI','DXVK_HDR','MANGOHUD','VK_INSTANCE_LAYERS','VK_LAYER_PATH',
          'VK_DRIVER_FILES','VK_ICD_FILENAMES','QT_QPA_PLATFORM','SDL_VIDEODRIVER','SDL_VIDEO_DRIVER',
          'GDK_BACKEND','QT_SCALE_FACTOR','GDK_SCALE','GDK_DPI_SCALE',
          'XDG_SESSION_DESKTOP','DESKTOP_SESSION','STEAM_MULTIPLE_XWAYLANDS',
          'NOTIFY_SOCKET','LISTEN_PID','LISTEN_FDS','LISTEN_FDNAMES','WATCHDOG_PID','WATCHDOG_USEC',
          'DRI_PRIME','KWIN_COMPOSE','LIBGL_ALWAYS_SOFTWARE','WLR_LIBINPUT_NO_DEVICES','KDEWM',
          'PLASMA_USE_QT_SCALING','QT_SCREEN_SCALE_FACTORS','QT_DEVICE_PIXEL_RATIO','KWIN_DRM_DEVICES')
    return {k:v for k,v in src.items() if k not in drop and not k.startswith(
         ('PV_LG_','GAMESCOPE_','STEAM_GAME_DISPLAY_','STEAM_GAMESCOPE_','WINE_','MANGOAPP_'))}

def output_args(rate):
    # This -R belongs exclusively to the second instance. Keep the system's
    # original -R FIFO/reader unmodified. Launch the desktop once LG is ready.
    return ['gamescope','--backend','drm','--prefer-output','HDMI-A-1',
            '-W','2560','-H','1080','-w','2560','-h','1080','-r',str(rate),
            '--xwayland-count','1','--expose-wayland','--force-windows-fullscreen',
            '--disable-layers','--force-composition','--hide-cursor-delay','30000',
            '--ready-fd',str(RUN/'lg-screen')]

def right_env(source):
    env=clean(source)
    env.update(appearance.pointer_env(BASE))
    env.update(LD_LIBRARY_PATH=str(BASE/'lib'),PV_LG_CHILD='1',PV_LG_CARD='/dev/dri/'+s.CARD,
               WLR_LIBINPUT_NO_DEVICES='1',XDG_SESSION_TYPE='wayland',XDG_CURRENT_DESKTOP='gamescope')
    return env

def stage(name):
    atomic(RUN/'stage',(name+'\n').encode())

def announced(name):
    values=read(name).split()
    if len(values)==2 and endpoint(values[0]) and re.fullmatch(r'gamescope-[0-9]{1,3}',values[1]):
        return values
    return []

def locked_displays(pid,root=P('/tmp')):
    # wlroots creates one X lock with its compositor PID per Xwayland.
    # Only use the current user's regular lock files matching this parent.
    result=[]
    for f in root.glob('.X[0-9]*-lock'):
        m=re.fullmatch(r'\.X([0-9]{1,3})-lock',f.name)
        if not m:continue
        try:
            st=f.lstat()
            if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.getuid() or not 1<=st.st_size<=32:continue
            fd=os.open(f,os.O_RDONLY|os.O_NOFOLLOW|os.O_CLOEXEC|os.O_NONBLOCK)
            try:
                if os.path.samestat(st,os.fstat(fd)) and os.read(fd,33).strip(b'\0 \t\r\n')==str(pid).encode():
                    result.append(':'+m[1])
            finally:os.close(fd)
        except OSError:continue
    return sorted(result,key=lambda d:int(d[1:]))

def control_env(primary):
    env=clean(os.environ);env['DISPLAY']=primary
    if 'XAUTHORITY' in os.environ:env['XAUTHORITY']=os.environ['XAUTHORITY']
    return env

def primary_pair():
    pair=read('displays').split()
    if len(pair)==2 and all(map(endpoint,pair)):return pair
    return []

def server_id(name):
    try:
        p=s.run(BASE/'controls','--server',name,timeout=.65,env=control_env(name))
        if p.returncode==0 and p.stdout.strip() in ('0','1'):return int(p.stdout)
    except (OSError,sp.TimeoutExpired):pass
    return None

def find_primary(parent,exclude):
    # No guesses like :0/:1, no reading Steam's notification pipe. Commands
    # from the dedicated Steam shortcut are hints, never input destinations.
    candidates=locked_displays(parent)+announced('parent-screen')[:1]+primary_pair()
    candidates+=read('hint').split()[:2]
    byid={}
    for name in dict.fromkeys(candidates):
        if not endpoint(name) or name in exclude:continue
        n=server_id(name)
        if n is not None:byid.setdefault(n,name)
        if len(byid)==2:break
    if 0 not in byid:return []
    return [byid[0],byid.get(1,byid[0])]

def primary_headstart(parent):
    # Give Steam first choice of X and Wayland names. A missing display pair
    # can only delay input routing, never suppress the HDMI compositor.
    until=MON()+3
    while not stop and os.getppid()==parent and MON()<until:
        if primary_pair() or announced('parent-screen'):return
        if locked_displays(parent):
            time.sleep(.32)
            return
        time.sleep(.1)

_num_source="# XkbLockModifiers affects only the Num Lock bit of one Xwayland keyboard.\n# Never send key events or try to force keyboard LED state.\nimport ctypes as c,sys\nX=c.CDLL('libX11.so.6')\nP=c.c_void_p\nU=c.c_uint\ndef func(name,ret,*args):\n    f=getattr(X,name)\n    f.argtypes=args\n    f.restype=ret\n    return f\nclass State(c.Structure):\n    _fields_=[('group',c.c_ubyte),('locked_group',c.c_ubyte),('base_group',c.c_ushort),\n              ('latched_group',c.c_ushort),('mods',c.c_ubyte),('base_mods',c.c_ubyte),\n              ('latched_mods',c.c_ubyte),('locked_mods',c.c_ubyte),('rest',c.c_ubyte*32)]\nd=func('XOpenDisplay',P,c.c_char_p)(sys.argv[1].encode('ascii'))\nif not d:sys.exit(1)\ntry:\n    mask=func('XkbKeysymToModifiers',U,P,c.c_ulong)(d,0xff7f)\n    if not mask or mask & (mask-1) or mask & ~0xf8:sys.exit(2)\n    get=func('XkbGetState',c.c_int,P,U,P)\n    state=State()\n    if get(d,0x100,c.byref(state)):sys.exit(3)\n    if not state.locked_mods&mask:\n        if not func('XkbLockModifiers',c.c_int,P,U,U,U)(d,0x100,mask,mask):sys.exit(4)\n        func('XSync',c.c_int,P,c.c_int)(d,0)\n        if get(d,0x100,c.byref(state)) or not state.locked_mods&mask:sys.exit(5)\nfinally:\n    func('XCloseDisplay',c.c_int,P)(d)\n"
# Configure each verified primary Xwayland once per routing session.
_num_seen=set()
def num_start(pair):
    for display in pair:
        if display in _num_seen:continue
        _num_seen.add(display)
        def work(name=display):
            try:
                if server_id(name) not in (0,1):return
                r=s.run(*PY,'-c',_num_source,name,timeout=2,env=control_env(name))
                log('Primary XKB NumLock '+name+(' enabled' if not r.returncode else ' not confirmed code='+str(r.returncode)))
            except Exception:log('Primary XKB NumLock unavailable')
        threading.Thread(target=work,daemon=True).start()

def run_controller(pair,screen,ei):
    num_start(pair)
    fd=os.open(s.LOG,os.O_WRONLY|os.O_APPEND|os.O_CLOEXEC|os.O_NOFOLLOW|os.O_CREAT,0o600)
    try:
        return sp.Popen([BASE/'controls','--switch',*pair,screen,ei],cwd=RUN,
                env=control_env(pair[0]),stdin=sp.DEVNULL,stdout=sp.DEVNULL,stderr=fd)
    finally:os.close(fd)

def verify_endpoint(pair):
    state=read('secondary').split()
    if len(state)!=3:return None
    screen,way,ei=state
    if not endpoint(screen) or screen in pair or not re.fullmatch('gamescope-[0-9]+',way):return None
    if ei not in ('-',way+'-ei') or announced('lg-screen')!=[screen,way]:return None
    return screen,ei

def mark_right(screen,way):
    try:
        p=s.run(BASE/'controls','--mark',screen,timeout=2,env=clean(os.environ))
    except (OSError,sp.TimeoutExpired):
        return False
    if p.returncode!=0:
        if not (RUN/'mark-error').exists():
            log('LG Xwayland validation code='+str(p.returncode)+' (1=open 2=size 3=server)')
            atomic(RUN/'mark-error',b'1')
        return False
    ei=way+'-ei'
    if not (P(os.getenv('XDG_RUNTIME_DIR','/nonexistent'))/ei).is_socket():ei='-'
    atomic(RUN/'secondary',f'{screen} {way} {ei}\n'.encode())
    log('LG Gamescope endpoint '+screen+' '+way+' EI='+str(ei!='-'))
    return True

def window_ready(screen):
    try:
        return s.run(BASE/'controls','--visible',screen,timeout=1,env=clean(os.environ)).returncode==0
    except (OSError,sp.TimeoutExpired):return False

def start_desktop(screen,mode):
    env=clean(os.environ)
    env['DISPLAY']=screen
    return run_child([*PY,BASE/'secondary.py','--inner',mode],env=env,start_new_session=True)

def end_desktop(p):
    if p and p.poll() is None:
        # The process is a private dbus-run-session leader (start_new_session).
        with contextlib.suppress(ProcessLookupError):os.killpg(p.pid,signal.SIGTERM)
    terminate(p)

def supervise(parent):
    attached(parent)
    require(s.is_copy(P('/proc')/str(parent)),'Unexpected session owner')
    require(stat.S_ISCHR(os.fstat(3).st_mode) and os.fstat(3).st_rdev==os.stat('/dev/dri/'+s.CARD).st_rdev,'Invalid HDMI lease')
    os.set_inheritable(3,False)
    log('LG lease accepted, primary Xwayland pair optional')
    stage('lease')
    primary_headstart(parent)
    if stop or os.getppid()!=parent:return
    # Keep fd 3 for as long as the main Gamescope owns the display pair.
    # Never restart a user desktop once that owner is going away.
    unexpected=[]
    while not stop and os.getppid()==parent:
        try:
            crashed=run_output(parent)
        except (OSError,ValueError,sp.TimeoutExpired) as exc:
            log('LG launch ended '+s.reason(exc))
            crashed=False
        if stop or os.getppid()!=parent:break
        unexpected=[v for v in unexpected if MON()-v<60]
        if crashed and not unexpected:
            unexpected.append(MON())
            stage('recover')
            log('LG compositor stopped, retrying on retained HDMI lease')
            time.sleep(1.0)
            continue
        clear('retry')
        stage('standby')
        log('LG lease retained, library shortcut can retry')
        s.export()
        while not stop and os.getppid()==parent and not (RUN/'retry').is_file():
            time.sleep(.35)
        clear('retry')
        unexpected=[]
    stage('closed')
    s.export()

def layout_stamp():
    # Metadata only. Detect if an independent LG session coincides with a
    # modification of the ordinary shell configuration, without logging it.
    try:
        normal,_=appearance.source(BASE,os.environ)
        file=normal/'plasma-org.kde.plasma.desktop-appletsrc'
        meta=file.lstat()
        if stat.S_ISREG(meta.st_mode):return meta.st_ino,meta.st_size,meta.st_mtime_ns
    except (OSError,ValueError,TypeError):pass
    return None

def run_output(parent):
    original_layout=layout_stamp()
    layout_changed=False
    try:
        h0,e0,modes=inspect(True)
    except (ValueError,OSError,sp.TimeoutExpired) as exc:
        log('LG SDR preflight deferred '+s.reason(exc))
        h0,e0,modes=inspect()
    if stop or os.getppid()!=parent:return
    options=rates(modes)
    # The lease was created only if the connector offered 2560x1080.
    if not modes:options=[60,75]
    log('LG initial mHz='+str(h0)+' EOTF='+str(e0)+' modes='+str(modes))
    require(options,'LG 2560x1080 mode unavailable')
    for rate in options:
        if stop or os.getppid()!=parent:break
        clear('ready','desktop','secondary','right','manual','menu','mark-error')
        recoveries=[]
        had_output=False
        atomic(RUN/'lg-screen',b'')
        started=MON();active=False;ctl=game=desk=None;last=0;bad=0
        next_input=0;retry=0;pair=[];right=None;mode='plasma';since=0
        stage('gamescope')
        log('LG starting Gamescope on HDMI-A-1 2560x1080 @'+str(rate)+' SDR')
        try:
            game=run_child(output_args(rate),env=right_env(os.environ),
                    executable=BASE/'bin/gamescope',pass_fds=(3,),start_new_session=True)
            log('LG child pid='+str(game.pid))
            s.export()
            while not stop and os.getppid()==parent and game.poll() is None:
                now=MON()
                if right is None:
                    ready=announced('lg-screen')
                    if ready:
                        require(ready[0] not in primary_pair() and ready[0] not in locked_displays(parent),
                                'LG and Steam display collision')
                        if mark_right(*ready):
                            right=verify_endpoint(primary_pair())
                            require(right,'LG display verification failed')
                            stage(mode);since=MON()
                            desk=start_desktop(right[0],mode)
                    if not right and now-started>16:
                        log('LG ready timeout '+('Xwayland' if ready else 'compositor'));break
                if right:
                    alive=desk.poll() is None
                    heartbeat=alive and bool(s.fresh('desktop',5))
                    visible=heartbeat and (active or window_ready(right[0]))
                    if not active and (not alive or (not visible and now-since>(22 if mode=='plasma' else 12))):
                        log('LG '+mode+' startup failed exit='+str(desk.poll())+' heartbeat='+str(heartbeat))
                        if mode=='apps':break
                        end_desktop(desk);clear('desktop','menu')
                        mode='apps';stage(mode);since=MON()
                        log('LG fallback to generic applications on same Gamescope')
                        desk=start_desktop(right[0],mode)
                    elif active and not alive:
                        # The old code broke out of this loop, dropping HDMI
                        # when a nested logout merely ended the guest desktop.
                        log('LG nested session ended code='+str(desk.poll())+'; keeping Gamescope pid='+str(game.pid))
                        active=False
                        clear('ready','desktop','menu')
                        terminate(ctl);ctl=None
                        clear('right','manual')
                        next_input=0;retry=0;bad=0
                        recoveries=[t for t in recoveries if now-t<60]
                        if len(recoveries)>=2:break
                        recoveries.append(now)
                        stage('recover')
                        time.sleep(.8)
                        if stop or os.getppid()!=parent or game.poll() is not None:break
                        mode='plasma' if len(recoveries)==1 else 'apps'
                        stage(mode);since=MON()
                        log('LG restoring '+mode+' on existing display '+right[0])
                        desk=start_desktop(right[0],mode)
                        continue
                    elif visible:
                        try:hz,eotf,_=inspect()
                        except (OSError,ValueError,sp.TimeoutExpired) as exc:
                            log('LG KMS read '+s.reason(exc));hz,eotf=0,-1
                        if 47000<hz<78000 and eotf in (-1,0) and s.is_copy(P('/proc')/str(game.pid)):
                            bad=0
                            if not active:
                                active=True;had_output=True;last=0;stage('ready');clear('starting')
                                log('Two Gamescopes active primary='+str(parent)+' secondary='+str(game.pid)+
                                    ' display='+right[0]+' Hz='+str(hz/1000)+' EOTF='+str(eotf)+' mode='+mode)
                                s.status()
                            label=str(game.pid)+' '+str(hz/1000)+' '+right[0]
                            if read('ready')==label:(RUN/'ready').touch(mode=0o600)
                            else:atomic(RUN/'ready',(label+'\n').encode())
                            if ctl and ctl.poll() is not None:
                                log('Switch controller stopped code='+str(ctl.returncode))
                                clear('right');ctl=None
                                next_input=MON()+min(15,1+retry*2)
                            if now>=next_input and (ctl is None or pair[0]==pair[1]):
                                next_input=now+(8 if ctl is not None else 2)
                                if not s.fresh('manual-wait') and not s.fresh('manual') and not (RUN/'right').exists():
                                    try:
                                        got=find_primary(parent,{right[0]})
                                        if got and (not ctl or (got[0]==pair[0] and got[0]!=got[1])):
                                            if ctl:terminate(ctl);ctl=None
                                            if got!=pair:
                                                pair=got
                                                atomic(RUN/'displays',(' '.join(pair)+'\n').encode())
                                                log('Primary Xwayland UI/game '+ ' '.join(pair))
                                            ctl=run_controller(pair,*right);retry+=1
                                        elif not got and retry==0:
                                            log('LG output ready, primary input discovery pending; Steam shortcut available')
                                            retry=1
                                    except (OSError,ValueError,sp.TimeoutExpired) as exc:
                                        log('LG input deferred '+s.reason(exc))
                        else:
                            bad+=1
                            if bad==2:log('LG mode mismatch mHz='+str(hz)+' EOTF='+str(eotf))
                            if bad>=6:
                                clear('ready')
                                if not active:break
                    elif active:
                        clear('ready')
                if not last or now-last>15:
                    if original_layout and not layout_changed and layout_stamp()!=original_layout:
                        layout_changed=True
                        log('Host desktop layout metadata changed while LG was open')
                    last=now;s.export()
                time.sleep(.85 if active else .30)
            log('LG companion ended, active='+str(active)+' exit='+str(game.poll())+' stage='+read('stage'))
        finally:
            clear('ready','right','manual')
            terminate(ctl)
            end_desktop(desk)
            terminate(game)
            if original_layout:
                log('Host desktop layout metadata changed during LG='+str(layout_changed or layout_stamp()!=original_layout))
            clear('secondary','desktop','lg-screen')
        if had_output:return game.poll() is not None and active
        if stop:break
        time.sleep(.65)
    return False

def locale_env(env):
    env=env.copy();env.pop('LC_ALL',None)
    env.update(LANGUAGE='zh_CN:zh',LANG='zh_CN.UTF-8',LC_MESSAGES='zh_CN.UTF-8',
               XDG_CURRENT_DESKTOP='KDE',XDG_SESSION_DESKTOP='KDE',KDE_FULL_SESSION='true',
               KDE_SESSION_VERSION='6',XDG_SESSION_TYPE='wayland')
    env.update(appearance.pointer_env(BASE))
    return env

def kwin_args(display,way,helptext):
    require(all(flag in helptext for flag in ('--x11-display','--socket','--xwayland','--exit-with-session','--width','--height')),
            'KWin lacks required nested X11/Wayland backend')
    cmd=['/usr/bin/kwin_wayland','--x11-display',display,'--socket',way,'--xwayland',
         '--width','2560','--height','1080']
    for flag in ('--no-lockscreen','--no-kactivities'):
        if flag in helptext:cmd.append(flag)
    if '--scale' in helptext:cmd.extend(['--scale','1'])
    cmd+=['--exit-with-session',' '.join([*PY,str(BASE/'secondary.py'),'--desktop'])]
    return cmd

def kwin_help():
    p=s.run('/usr/bin/kwin_wayland','--help',env=dict(os.environ,LC_ALL='C',QT_QPA_PLATFORM='offscreen'))
    return p.stdout+p.stderr

def lg_input_filter(env):
    # In KWin 6.8.2 the X11-windowed keyboard has an empty device name.
    # Keep explicit exclusions exactly as given, never create an empty entry.
    key='KWIN_DEVICE_SKIPS_INPUT_METHOD'
    raw=env.get(key,'')
    items=raw.split(',')
    before='unset' if key not in env else ('empty-item' if '' in items else 'named-only')
    env[key]=','.join(v for v in items if v.strip()) or '__PV_LG_NO_DEVICE__'
    log('LG IME 1.2 X11 nested skip-list before='+before+' empty-after='+str('' in env[key].split(',')))

def lg_input_sample():
    # Only the private bus from dbus-run-session. No input events or window details.
    import json
    from urllib.parse import unquote
    addr=os.getenv('DBUS_SESSION_BUS_ADDRESS','')
    if not addr.startswith(('unix:path=','unix:abstract=')) or ';' in addr:return
    if addr.startswith('unix:path='):
        path=P(unquote(addr[10:].split(',',1)[0])).resolve()
        if path in ((P(os.environ['XDG_RUNTIME_DIR'])/'bus').resolve(),P('/run/user')/str(os.getuid())/'bus'):return
    if not os.getenv('WAYLAND_DISPLAY','').startswith('wayland-pv-lg6-'):return
    if not (RUN/'right').is_file():return
    def query(*args):
        try:
            reply=s.run('/usr/bin/busctl','--address='+addr,'--auto-start=no','--timeout=1s','--json=short','call',*args,timeout=1.6)
            if not reply.returncode:return json.loads(reply.stdout)['data'][0]
        except Exception:pass
        return None
    state=query('org.kde.KWin','/VirtualKeyboard','org.freedesktop.DBus.Properties','GetAll','s','org.kde.kwin.VirtualKeyboard')
    def flag(name):
        v=state.get(name) if isinstance(state,dict) else None
        if isinstance(v,dict):v=v.get('data')
        return str(int(v)) if isinstance(v,bool) else '?'
    method=query('org.fcitx.Fcitx5','/controller','org.fcitx.Fcitx.Controller1','CurrentInputMethod')
    mode=query('org.fcitx.Fcitx5','/deckpinyin','org.fcitx.Fcitx.DeckPinyin1','Status')
    if (RUN/'right').is_file():
        log('LG IME 1.2 KWin available='+flag('available')+' text='+flag('activeClientSupportsTextInput')+
            ' active='+flag('active')+' engine='+(method if method in ('pinyin','keyboard-us') else '?')+
            ' mode='+(mode if mode in ('CN','EN','US') else '?'))

def inner(mode):
    screen=number(os.getenv('DISPLAY',''))
    tag=verify_endpoint(primary_pair())
    require(mode in ('plasma','apps') and tag and tag[0]==screen,'Invalid second Gamescope display')
    env=locale_env(clean(os.environ))
    normal,dirs=appearance.source(BASE,os.environ)
    env.update(DISPLAY=screen,PV6_OUTER=screen,XDG_CONFIG_HOME=str(normal),
               PV6_NORMAL_CONFIG=str(normal),XDG_CONFIG_DIRS=dirs)
    if mode=='plasma':
        # Deck: select the native input path only inside Plasma on LG.
        for k in ('GTK_IM_MODULE','QT_IM_MODULE','SDL_IM_MODULE','IBUS_ADDRESS','IBUS_ADDRESS_FILE'):
            env.pop(k,None)
        env.update(QT_IM_MODULES='wayland;fcitx;ibus',XMODIFIERS='@im=fcitx')
        lg_input_filter(env)
        nested='wayland-pv-lg6-'+str(os.getpid())
        args=kwin_args(screen,nested,kwin_help())
        # Keep the nested compositor and panel settings away from the main desktop.
        cfg=appearance.prepare(BASE,normal,dirs)
        # Keep KDE's per-display state private to this nested session.
        env['PV6_USER_STATE']=env.get('XDG_STATE_HOME','')
        env['XDG_STATE_HOME']=str(s.private(BASE/'lg-state'))
        # Allow X11WindowedCursor to send KWin's current ARGB cursor and
        # hotspot to the LG Xwayland. The outer Gamescope listens via XFixes.
        env.update(PV6_INNER=nested,XDG_CONFIG_HOME=str(cfg),KWIN_FORCE_SW_CURSOR='0')
        log('LG cursor KWin X11 native requested; theme='+
            ('Breeze' if env['XCURSOR_THEME']=='breeze_cursors' else 'desktop')+
            ' size='+env['XCURSOR_SIZE'])
    else:
        args=[*PY,str(BASE/'secondary.py'),'--apps']
        env.update(XDG_SESSION_TYPE='x11',QT_QPA_PLATFORM='xcb',GDK_BACKEND='x11')
    for name in ('DBUS_SESSION_BUS_ADDRESS','DBUS_STARTER_ADDRESS','DBUS_STARTER_BUS_TYPE',
                 'SESSION_MANAGER','DESKTOP_STARTUP_ID','XDG_ACTIVATION_TOKEN'):
        env.pop(name,None)
    log('LG starting private '+mode+' session on '+screen)
    command=['/usr/bin/dbus-run-session','--',*args]
    os.execve(command[0],command,env)

def normal_env(env):
    env=env.copy()
    if 'PV6_USER_STATE' in env:
        state=env.pop('PV6_USER_STATE')
        if state:env['XDG_STATE_HOME']=state
        else:env.pop('XDG_STATE_HOME',None)
    normal=env.pop('PV6_NORMAL_CONFIG',str(s.HOME/'.config'))
    env['XDG_CONFIG_HOME']=normal
    for k in ('PV6_INNER','PV6_OUTER','KWIN_FORCE_SW_CURSOR','QT_QPA_PLATFORM'):env.pop(k,None)
    return env

def apps(env):
    # Use the installed desktop entry parser, not a shell. Programs keep their
    # normal user data and any Flatpak sandboxing. No window contents are read.
    import configparser,shutil
    dirs=[P(env.get('XDG_DATA_HOME',s.HOME/'.local/share'))]
    dirs+=list(map(P,filter(None,env.get('XDG_DATA_DIRS','/usr/local/share:/usr/share').split(':'))))
    dirs.extend([s.HOME/'.local/share/flatpak/exports/share',P('/var/lib/flatpak/exports/share')])
    found={};seen=set()
    for d in dirs:
        if not d.is_absolute():continue
        for entry in sorted((d/'applications').glob('*.desktop')):
            if entry.name in seen:continue
            seen.add(entry.name)
            try:
                if entry.stat().st_size>1_000_000:continue
                ini=configparser.ConfigParser(interpolation=None,strict=False,delimiters=('=',))
                ini.read(entry,encoding='utf-8')
                x=ini['Desktop Entry']
                if x.get('Type')!='Application' or x.getboolean('Hidden',False) or x.getboolean('NoDisplay',False):continue
                if not x.get('Exec') and not x.getboolean('DBusActivatable',False):continue
                if 'steamos-session-select' in x.get('Exec','') or x.get('Name','').casefold() in (
                      'return to gaming mode','return to game mode','返回游戏模式'):continue
                if x.get('TryExec') and not shutil.which(x.get('TryExec')):continue
                if x.get('OnlyShowIn') and 'KDE' not in x.get('OnlyShowIn').split(';'):continue
                if 'KDE' in x.get('NotShowIn','').split(';'):continue
                name=(x.get('Name[zh_CN]') or x.get('Name[zh]') or x.get('Name') or '').strip()
                if name and name[0]!='-' and len(name)<140 and not any(ord(c)<32 for c in name):
                    found[str(len(found)+1)]=(name,entry)
            except (KeyError,UnicodeError,configparser.Error,OSError,ValueError):pass
    return found

def picker():
    env=normal_env(os.environ)
    entries=apps(env)
    if P('/usr/bin/kdialog').is_file() and P('/usr/bin/gio').is_file() and entries:
        cmd=['/usr/bin/kdialog','--title','LG 副屏桌面','--menu','在右屏打开应用']
        for k,(name,_) in sorted(entries.items(),key=lambda item:item[1][0].casefold()):
            cmd.extend([k,name])
        p=sp.run(cmd,env=env,stdin=sp.DEVNULL,capture_output=True,text=True)
        answer=p.stdout.strip()
        if p.returncode==0 and answer in entries:
            os.execve('/usr/bin/gio',['gio','launch',str(entries[answer][1])],env)
    else:
        os.execve('/usr/bin/dolphin',['dolphin','--new-window','applications:/'],env)

def desktop():
    way=os.getenv('WAYLAND_DISPLAY','')
    display=number(os.getenv('DISPLAY',''))
    require(way and way==os.getenv('PV6_INNER') and endpoint(display) and
           display not in [os.getenv('PV6_OUTER'),*read('displays').split()],
           'KWin did not provide independent application displays')
    require((P(os.environ['XDG_RUNTIME_DIR'])/way).is_socket(),'KWin socket unavailable')
    # This bus belongs solely to the nested desktop. Never update systemd's user environment.
    if P('/usr/bin/dbus-update-activation-environment').exists():
        with contextlib.suppress(Exception):
            s.run('/usr/bin/dbus-update-activation-environment','DISPLAY','WAYLAND_DISPLAY',
                  'XAUTHORITY','XDG_SESSION_TYPE','XDG_CURRENT_DESKTOP','XDG_CONFIG_HOME',
                  'XDG_STATE_HOME','XCURSOR_THEME','XCURSOR_SIZE',timeout=3)
    env=locale_env(os.environ)
    for key in ('GTK_IM_MODULE','QT_IM_MODULE','SDL_IM_MODULE','IBUS_ADDRESS','IBUS_ADDRESS_FILE'):
        env.pop(key,None)
    env['QT_QPA_PLATFORM']='wayland'
    log('LG KWin nested Wayland and Xwayland ready '+display)
    if P('/usr/bin/glxinfo').is_file():
        def renderer():
            with contextlib.suppress(Exception):
                r=s.run('/usr/bin/glxinfo','-B',env=dict(os.environ,LC_ALL='C'),timeout=6)
                line=next((v.lower() for v in r.stdout.splitlines() if 'OpenGL renderer string:' in v),'')
                mode='software' if 'llvmpipe' in line or 'softpipe' in line else 'AMD' if 'amd' in line or 'radeon' in line else 'unknown'
                log('Nested Xwayland GL renderer class '+mode)
        threading.Thread(target=renderer,daemon=True).start()
    # Only the nested shell uses this cache. Do not change normal application
    # cache paths or invalidate any cache used by the real desktop.
    shell_env=env.copy()
    with contextlib.suppress(OSError,ValueError):
        shell_env['QML_DISK_CACHE_PATH']=str(s.private(BASE/'lg-qml-cache'))
    plasma=run_child(['/usr/bin/plasmashell'],env=shell_env)
    def desktop_counts():
        with contextlib.suppress(Exception):
            time.sleep(2)
            normal,_=appearance.source(BASE,env)
            folder=appearance.desktop_path(normal,BASE)
            if not stop:appearance.check_desktop(BASE,folder,'LG',env)
    threading.Thread(target=desktop_counts,daemon=True).start()
    launcher=None;fallback=None;parent=os.getppid()
    # Four bounded samples during the first visits to the LG desktop.
    sample_count=0;sample_at=0
    try:
        while not stop and os.getppid()==parent:
            if plasma and plasma.poll() is not None:
                log('LG Plasma exited '+str(plasma.returncode)+', using Dolphin applications view')
                plasma=None
                fallback=run_child(['/usr/bin/dolphin','--new-window','applications:/'],env=normal_env(env))
            if sample_count<4 and MON()>=sample_at and (RUN/'right').is_file():
                sample_at=MON()+(4,10,20,30)[sample_count]
                sample_count+=1
                with contextlib.suppress(Exception):
                    threading.Thread(target=lg_input_sample,daemon=True).start()
            if (RUN/'menu').exists():
                clear('menu')
                if not launcher or launcher.poll() is not None:
                    launcher=run_child([*PY,BASE/'secondary.py','--picker'],env=env)
            if not (RUN/'desktop').exists():atomic(RUN/'desktop',b'active\n')
            else:(RUN/'desktop').touch(mode=0o600)
            time.sleep(.35)
    finally:
        clear('desktop')
        terminate(plasma)
        terminate(launcher)
        terminate(fallback)

def basic_apps():
    # If nested KWin cannot open, the dedicated Gamescope remains the window
    # manager. Do not open applications in the primary Steam environment.
    screen=number(os.getenv('DISPLAY',''))
    tag=verify_endpoint(primary_pair())
    require(tag and tag[0]==screen and os.getenv('PV6_OUTER')==screen,'Invalid LG applications display')
    env=normal_env(os.environ)
    env.update(XDG_SESSION_TYPE='x11',QT_QPA_PLATFORM='xcb',GDK_BACKEND='x11')
    parent=os.getppid()
    dolphin=launcher=None
    try:
        dolphin=run_child(['/usr/bin/dolphin','--new-window','applications:/'],env=env)
        log('LG direct application mode on '+screen)
        idle=MON()+3
        while not stop and os.getppid()==parent:
            now=MON()
            open_menu=(RUN/'menu').exists()
            if open_menu:clear('menu')
            if not launcher or launcher.poll() is not None:
                if open_menu or (now>=idle and not window_ready(screen)):
                    launcher=run_child([*PY,BASE/'secondary.py','--picker'],env=env)
                if now>=idle:idle=now+4
            if not (RUN/'desktop').exists():atomic(RUN/'desktop',b'apps\n')
            else:(RUN/'desktop').touch(mode=0o600)
            time.sleep(.35)
    finally:
        clear('desktop');terminate(launcher);terminate(dolphin)

def manual():
    s.private(RUN)
    names=list(dict.fromkeys(v for v in (number(os.getenv('DISPLAY','')),
              number(os.getenv('STEAM_GAME_DISPLAY_0',''))) if endpoint(v)))
    # A game shortcut often sees only the game display, sometimes twice.
    # Its own mapping cannot affect HDMI startup.
    if names:atomic(RUN/'hint',(' '.join(names)+'\n').encode())
    state=read('stage')
    if state=='standby' and names:
        atomic(RUN/'retry',b'1')
        log('LG library shortcut requested compositor restart')
    log('LG backup control stage='+(state if state in ('lease','gamescope','plasma','apps','ready','failed','closed','standby','recover') else 'idle')+
        ' displays='+str(len(names)))
    if not names or names[0] in announced('lg-screen')[:1]:return
    os.chdir(RUN)
    fd=os.open(s.LOG,os.O_WRONLY|os.O_APPEND|os.O_CLOEXEC|os.O_NOFOLLOW|os.O_CREAT,0o600)
    os.dup2(fd,2)
    if fd!=2:os.close(fd)
    os.execv(BASE/'controls',['controls','--manual'])

if __name__=='__main__':
    try:
        os.umask(0o077)
        signal.signal(signal.SIGTERM,finish);signal.signal(signal.SIGINT,finish)
        if sys.argv[1:2]==['--supervise'] and len(sys.argv)==3:supervise(int(sys.argv[2]))
        elif sys.argv[1:2]==['--inner'] and len(sys.argv)==3:inner(sys.argv[2])
        elif sys.argv[1:]==['--apps']:basic_apps()
        elif sys.argv[1:]==['--desktop']:desktop()
        elif sys.argv[1:]==['--picker']:picker()
        elif sys.argv[1:]==['--manual']:manual()
        else:sys.exit(2)
    except Exception as exc:
        log('R6.6 companion '+str(sys.argv[1:2])+' stopped '+s.reason(exc))
        if sys.argv[1:2]==['--supervise']:
            with contextlib.suppress(Exception):
                stage('failed')
                s.export()
        sys.exit(1)
