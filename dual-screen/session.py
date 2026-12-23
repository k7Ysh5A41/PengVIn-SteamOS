"""Verify each game-mode entry. Reboot resets the default install."""
import sys, os, time, re, json, hashlib, subprocess as sp
from pathlib import Path as P
sys.path.insert(0,str(P(__file__).resolve().parent))
import support as s
from support import BASE, DROP, FLAG, STOCK, GS, RUN, BOOT, require, log

def digest(f): return hashlib.sha256(f.read_bytes()).hexdigest()

def drop_text():
    # Keep a stock path even if the package has subsequently been moved or deleted.
    return ('# PV-LG-R6\n[Service]\nExecStart=\n'
            "ExecStart=/usr/bin/bash -c 'if test -f "+str(FLAG)+" && /usr/bin/python3 -I -B "+
            str(BASE/"session.py")+" --prepare && test -x "+str(BASE/"trial-session")+
            " ; then exec "+str(BASE/"trial-session")+" ; fi ; exec "+str(STOCK)+"'\n")

def make_trial(text):
    require(text.startswith('#!'),'游戏模式启动脚本格式已变化')
    command='exec /usr/bin/python3 -I -B '+str(BASE/'session.py')+' --gamescope'
    data,n=re.subn(r'(?m)^([ \t]*)exec[ \t]+(?:/usr/bin/)?gamescope(?=[ \t])',lambda m:m[1]+command,text)
    require(n==1,'未找到唯一的 Gamescope 启动行，保留原启动方式')
    return data.encode()

def stamp():
    return {'icons':digest(BASE/'icons.py'),'profile':digest(BASE/'appearance.py'),'support':digest(BASE/'support.py'),'session':digest(BASE/'session.py'),'boot':BOOT.read_text().strip(),'stock':digest(STOCK),'gs':digest(GS),
            'trial':digest(BASE/'trial-session'),'seat':digest(BASE/'lib/libseat.so.1'),
            'helper':digest(BASE/'secondary.py'),'controls':digest(BASE/'controls'),'probe':digest(BASE/'check'),
            'desktop_probe':digest(BASE/'desk-check')}

def verify():
    log('R6.6 session entry reached')
    owned=DROP.is_file() and not DROP.is_symlink() and DROP.read_text()==drop_text()
    try:
        require(owned,'启动配置已更改，恢复系统启动方式')
        require(FLAG.is_file() and not FLAG.is_symlink(),'双屏标记异常')
        data=json.loads(FLAG.read_bytes())
        persistent=data.pop('persistent',False) is True
        boot=BOOT.read_text().strip()
        require(persistent or data.get('boot')==boot,'本次开机的双屏设置已到期，恢复系统启动方式')
        data['boot']=boot
        require(data==stamp() and digest(BASE/'bin/gamescope')==data['gs'],'文件已变化，恢复系统启动方式')
        require(not (BASE/'bin/gamescope').is_symlink() and not (BASE/'bin/gamescope').stat().st_mode&0o6000 and
                'security.capability' not in os.listxattr(BASE/'bin/gamescope'),'副本权限异常')
        s.private(RUN)
        # A crashing session must not trap the user in a rapid restart loop.
        if persistent:
            require(not s.fresh('starting',10),'连续启动失败，已停用常驻双屏')
            s.atomic(RUN/'starting',b'1')
        for name in ('ready','right','displays','secondary','desktop','manual','menu','parent-screen','lg-screen',
                     'hint','stage','manual-wait','back','retry','mark-error'):
            (RUN/name).unlink(missing_ok=True)
        log('Dual display entry verified, lifetime='+('persistent' if persistent else 'current boot'))
    except Exception:
        if owned:
            DROP.unlink(missing_ok=True)
            FLAG.unlink(missing_ok=True)
        raise

def monitor():
    last=time.monotonic()
    for mark in (3,12,30,60,110):
        time.sleep(max(0,last+mark-time.monotonic()))
        value=s.ready()
        log('Home check +'+str(mark)+'s HDMI='+((value+' Hz') if value else 'not ready')+' stage='+(s.fresh('stage',300) or 'starting'))
        if mark in (12,30): s.status()
        s.export()

def prepare():
    verify()
    try:
        import icons
        icons.apply_once(BASE)
    except Exception as exc:log('Host desktop restore skipped '+s.reason(exc))
    try:
        sp.Popen(['/usr/bin/python3','-I','-B',BASE/'session.py','--monitor'],
            stdin=sp.DEVNULL,stdout=sp.DEVNULL,stderr=sp.DEVNULL,close_fds=True)
    except OSError: log('Home monitor unavailable')
    return 0

def graphics_env(original,root):
    env=original.copy()
    old=env.get('LD_LIBRARY_PATH','')
    env.update(PV_LG_RUN=str(RUN),PV_LG_HELPER=str(root/'secondary.py'),PV_LG_CARD='/dev/dri/'+s.CARD,
               PV_LG_OLD_LIBPATH=old,LD_LIBRARY_PATH=str(root/'lib')+(':'+old if old else ''))
    return env

def split_args(args):
    # Preserve the Steam command and the original Gamescope options. Request an
    # independent game Xwayland when the stock command has only one server.
    args=list(args)
    # Some SteamOS session scripts put Steam directly after their options.
    for j,token in enumerate(args):
        if token=='--':break
        if P(token).name in ('steam','steam.sh','steam-session','steam-session-client','gamescope-session-client') and not token.startswith('-'):
            args.insert(j,'--')
            break
    if '--' not in args or args.index('--')==len(args)-1: return args
    i=args.index('--')
    opt=args[:i]
    for j,item in enumerate(opt):
        if item=='--xwayland-count':
            if j+1<len(opt) and opt[j+1]=='1': opt[j+1]='2'
            break
        if item.startswith('--xwayland-count='):
            if item.endswith('=1'): opt[j]='--xwayland-count=2'
            break
    else: opt.extend(['--xwayland-count','2'])
    return opt+['--','/usr/bin/python3','-I','-B',str(BASE/'session.py'),'--client']+args[i+1:]

def client(args):
    # Save only the two local X11 display numbers supplied by this Gamescope.
    # exec in place so Steam retains its PID and arguments.
    try:
        pair=[os.environ.get(k,'').split('.')[0] for k in ('DISPLAY','STEAM_GAME_DISPLAY_0')]
        if all(re.fullmatch(r':[0-9]{1,3}',v) for v in pair) and pair[0]!=pair[1]:
            s.atomic(RUN/'displays',(' '.join(pair)+'\n').encode())
            log('Primary Xwayland UI/game pair '+ ' '.join(pair))
    except Exception: pass
    os.execvp(args[0],args)

def mouse_percent():
    path=BASE/'game-mouse-percent'
    try:
        if not path.is_symlink() and path.is_file() and path.stat().st_size<=5:
            value=path.read_text('ascii').strip()
            if re.fullmatch(r'[1-9][0-9]|100',value):return int(value)
    except (OSError,UnicodeError):pass
    return 65

def mouse_args(args,percent):
    # The primary Gamescope scales both cursor motion and relative events.
    # Preserve the client's arguments, including its own -s, after "--".
    if percent==100:return list(args)
    end=args.index('--') if '--' in args else len(args)
    options=list(args[:end])
    gain=1.0
    at=None
    for i,opt in enumerate(options):
        if opt in ('-s','--mouse-sensitivity') and i+1<end:
            at=(i,i+2);raw=options[i+1]
        elif opt.startswith('--mouse-sensitivity='):
            at=(i,i+1);raw=opt.partition('=')[2]
        elif re.fullmatch(r'-s[+\-0-9.eE]+',opt):
            at=(i,i+1);raw=opt[2:]
        else:continue
        try:gain=float(raw)
        except ValueError:return list(args)
        if not 0<gain<=100:return list(args)
    first,last=at if at else (0,0)
    options[first:last]=['--mouse-sensitivity',format(gain*percent/100,'.8g')]
    return options+list(args[end:])

def gamescope(args):
    log('R6.6 dual Gamescope launcher reached')
    try:
        app=BASE/'bin/gamescope'
        session_args=split_args(args)
        if session_args==args:
            if not any(x.startswith(('-R','--ready-fd')) for x in args):
                s.atomic(RUN/'parent-screen',b'')
                session_args=['--ready-fd',str(RUN/'parent-screen'),*args]
                log('Independent Steam entry, using primary compositor ready notification')
            else:
                log('Independent Steam entry, original ready notification preserved; LG launch decoupled')
        else:log('R6.6 Xwayland handoff scheduled')
        percent=mouse_percent()
        tuned=mouse_args(session_args,percent)
        log('Primary Gamescope mouse request='+str(percent)+'% adjusted='+str(tuned!=session_args))
        os.execve(app,['gamescope',*tuned],graphics_env(os.environ,BASE))
    except Exception as e: log('Failed to start local Gamescope, stock fallback '+s.reason(e))
    os.execv(GS,['gamescope',*args])

if __name__=='__main__':
    try:
        if sys.argv[1:] == ['--prepare']: sys.exit(prepare())
        elif sys.argv[1:] == ['--monitor']: monitor()
        elif sys.argv[1:2] == ['--client'] and len(sys.argv)>2: client(sys.argv[2:])
        elif sys.argv[1:2] == ['--gamescope']: gamescope(sys.argv[2:])
        else: sys.exit(2)
    except Exception as e:
        log('Session stopped '+s.reason(e))
        sys.exit(1)
