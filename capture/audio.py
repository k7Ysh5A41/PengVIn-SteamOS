#!/usr/bin/env python3
"""Virtual microphone for local PV presentation. No recording or playback."""
import argparse
import ctypes
import json
import os
from pathlib import Path
import select
import shutil
import signal
import subprocess as sp
import sys
import time

SOURCE = 'pv.game.audio'
LABEL = 'PV Game Audio'
TAP = 'pv.game.tap.' + str(os.getpid())
BINS = ('pw-dump', 'pw-loopback', 'pw-link')
STOP = False
_last = None


def log(message):
    global _last
    if message != _last:
        print('[PV audio]', message, flush=True)
        _last = message


def val(x):
    return int(x) if isinstance(x, (str, int)) and str(x).isdigit() else -1


def on(x):
    return str(x).lower() in ('yes','true','1','on')


def env_for_tools():
    env = dict(os.environ)
    for key in ('LD_PRELOAD','LD_LIBRARY_PATH','LD_AUDIT','PIPEWIRE_NODE','PIPEWIRE_PROPS',
                'PIPEWIRE_MODULE_DIR','PIPEWIRE_CONFIG_DIR','PIPEWIRE_CONFIG_NAME',
                'PIPEWIRE_CONFIG_PREFIX','SPA_PLUGIN_DIR','PIPEWIRE_LATENCY','PIPEWIRE_QUANTUM'):
        env.pop(key,None)
    env.update(PATH='/usr/bin:/bin', LC_ALL='C.UTF-8', PIPEWIRE_AUTOCONNECT='false')
    return env


def cmd_capture():
    # These are the two halves of a *single* loopback. Neither connects to
    # a default source/sink. Only the playback half is a selectable device.
    common = {'node.autoconnect':False, 'node.virtual':True, 'node.dont-move':True,
              'node.dont-fallback':True, 'stream.dont-remix':True, 'audio.rate':48000,
              'node.link-group': TAP, 'priority.session':-10000}
    capture = {**common, 'media.class':'Stream/Input/Audio', 'node.name':TAP,
               'node.description':'PV game tap', 'node.passive':True,
               'node.linger':True, 'state.restore-target':False, 'state.restore-props':False,
               'adapter.auto-port-config':{'mode':'dsp','monitor':False,'position':'preserve'}}
    source = {**common, 'media.class':'Audio/Source', 'node.name':SOURCE,
              'node.description':LABEL, 'node.nick':LABEL, 'media.name':LABEL}
    return ['pw-loopback','-n','PVGameAudio','-c','2','-m','[ FL FR ]',
            '-i',json.dumps(capture),'-o',json.dumps(source)]


def is_game(pid):
    """Match the real same-uid executable, never a display name or title."""
    if pid <= 1:
        return False
    p = Path('/proc') / str(pid)
    try:
        return p.stat().st_uid == os.getuid() and os.path.basename(os.readlink(p/'exe')).lower() == 'pengvin'
    except OSError:
        return False


def parts(data):
    nodes, clients, ports, links = {}, {}, {}, []
    for obj in data:
        if not isinstance(obj,dict):
            continue
        kind = obj.get('type','').rsplit(':',1)[-1]
        n = val(obj.get('id'))
        if n < 0:
            continue
        info = obj.get('info') or {}
        props = info.get('props') or {}
        if kind == 'Node':
            nodes[n] = props
        elif kind == 'Client':
            clients[n] = props
        elif kind == 'Port':
            ports[n] = props
        elif kind == 'Link':
            links.append((val(info.get('output-node-id')),val(info.get('output-port-id')),
                          val(info.get('input-node-id')),val(info.get('input-port-id'))))
    return nodes,clients,ports,links


def owner(node, clients):
    client = clients.get(val(node.get('client.id')), {})
    # Pulse clients may have a different native peer PID (pipewire-pulse).
    for v in (node.get('application.process.id'), client.get('application.process.id'),
              client.get('pipewire.sec.pid')):
        p = val(v)
        if p > 1:
            return p
    return -1


def channels(ports,node_id,direction):
    ch = {}
    for p,attrs in ports.items():
        if val(attrs.get('node.id')) != node_id or attrs.get('port.direction') != direction:
            continue
        if on(attrs.get('port.monitor')) or on(attrs.get('port.control')) or on(attrs.get('port.physical')):
            continue
        channel = attrs.get('audio.channel')
        if not channel:
            channel = str(attrs.get('port.name','')).rsplit('_',1)[-1]
        if channel in ('FL','FR','MONO'):
            if channel in ch:
                return {}
            ch[channel] = p
    if 'FL' in ch and 'FR' in ch:
        return {side:ch[side] for side in ('FL','FR')}
    if direction == 'out' and set(ch)=={'MONO'}:
        return {'FL':ch['MONO'],'FR':ch['MONO']}
    return {}


class Unsafe(Exception):
    pass


def targets(nodes, clients, pid_hint):
    by_pid = {}
    for n,attrs in nodes.items():
        if attrs.get('media.class') != 'Stream/Output/Audio':
            continue
        pid = owner(attrs,clients)
        if pid_hint is not None and pid != pid_hint:
            continue
        if not is_game(pid):
            continue
        by_pid.setdefault(pid,[]).append(n)
    if len(by_pid) != 1:
        return -1,[]
    return next(iter(by_pid.items()))


def plan(data, child, pid_hint=None, owned=()):
    nodes,clients,ports,links = parts(data)
    own = [n for n,p in nodes.items() if p.get('node.name')==TAP]
    published = [n for n,p in nodes.items() if p.get('node.name')==SOURCE]
    if len(own)>1 or len(published)>1:
        raise Unsafe('duplicate endpoint')
    if not own or not published:
        return None
    tap,device = own[0],published[0]
    for n,kind in ((tap,'Stream/Input/Audio'),(device,'Audio/Source')):
        props = nodes[n]
        media = props.get('media.class')
        if media == 'Audio/Source/Virtual':
            media = 'Audio/Source'
        if media!=kind or owner(props,clients)!=child or on(props.get('node.autoconnect')):
            raise Unsafe('endpoint ownership or autoconnect changed')
    ins = channels(ports,tap,'in')
    pid, streams = targets(nodes,clients,pid_hint)
    wanted=set()
    for node in streams:
        outs = channels(ports,node,'out')
        if ins and outs:
            wanted.update((node,outs[k],tap,ins[k]) for k in ins)
    existing={edge for edge in links if edge[2]==tap}
    if existing - wanted - set(owned):
        # Tear down our own loopback rather than manipulate any foreign edges.
        raise Unsafe('unexpected input or ambiguous game process')
    if not ins:
        return None
    return pid,len(streams),wanted,existing


def snapshot(env):
    p=sp.run(['pw-dump','-N'],env=env,stdin=sp.DEVNULL,capture_output=True,
             timeout=3,check=True)
    result=json.loads(p.stdout.decode('utf-8','replace'))
    if not isinstance(result,list):
        raise ValueError('invalid graph')
    return result


def link(edge,env,child_start):
    onode,op,inode,ip=edge
    # Supply both node and port IDs so a reused port from a different
    # live node cannot match. A passive link does not start the game.
    # -m stays connected. The link is owned by that client, so closing
    # the client removes only our own link and leaves the source intact.
    props=json.dumps({'link.output.node':onode,'link.input.node':inode,'object.linger':False})
    return sp.Popen(['pw-link','-m','-P','-p',props,str(op),str(ip)],env=env,
                    stdin=sp.DEVNULL,stdout=sp.DEVNULL,stderr=sp.DEVNULL,preexec_fn=child_start)


def sigstop(*args):
    global STOP
    STOP=True


def alive(parent):
    return not STOP and os.getppid()==parent


def nap(seconds,parent):
    until=time.monotonic()+seconds
    while alive(parent):
        rem=until-time.monotonic()
        if rem<=0:
            break
        time.sleep(min(rem,0.12))


def terminate(child):
    if child.poll() is None:
        child.terminate()
        try:child.wait(timeout=.8)
        except sp.TimeoutExpired:
            child.kill()
            child.wait()


class Controller:
    """Anonymous pipe from the wrapper. No PID means muted in this mode."""
    def __init__(self,fd):
        os.set_blocking(fd,False)
        self.fd=fd
        self.pending=b''
        self.pid=0
        self.seq=0

    def wait(self,seconds,parent):
        until=time.monotonic()+seconds
        while alive(parent):
            delay=min(.12,max(0,until-time.monotonic()))
            if select.select([self.fd],[],[],delay)[0]:
                try:
                    chunk=os.read(self.fd,4096)
                except BlockingIOError:
                    return
                if not chunk:
                    self.pid=0
                    sigstop()
                    return
                *lines,self.pending=(self.pending+chunk).split(b'\n')
                if len(self.pending)>16:
                    self.pending=b'!'
                    lines.append(b'0')
                for line in lines:
                    pid=int(line) if len(line)<=10 and line.isdigit() else 0
                    pid=pid if 1<pid<2**31 else 0
                    if self.pid!=pid:
                        self.seq+=1
                        self.pid=pid
                return
            if time.monotonic()>=until:
                return


def clear_links(owned,edges):
    procs=[owned.pop(e)[0] for e in list(edges)]
    for p in procs:
        if p.poll() is None:
            p.terminate()
    for p in procs:
        terminate(p)


def relay(env,parent,hint,initial,control=None):
    nodes,_,_,_=parts(initial)
    if any(x.get('node.name') in (SOURCE,TAP) for x in nodes.values()):
        log('virtual device already exists, no modification')
        return False
    # Isolated single-threaded child. Avoid a leftover virtual microphone
    # if the helper is killed before its finally block can run.
    ours=os.getpid()
    libc=ctypes.CDLL(None)
    def child_start():
        if libc.prctl(1,signal.SIGTERM,0,0,0)!=0 or os.getppid()!=ours:
            os._exit(125)
    child=sp.Popen(cmd_capture(),env=env,stdin=sp.DEVNULL,stdout=sp.DEVNULL,
                   stderr=sp.STDOUT,preexec_fn=child_start)
    owned={}
    seq=-1
    wait=control.wait if control else nap
    try:
        deadline=time.monotonic()+5
        nap(.15,parent)
        while alive(parent):
            if child.poll() is not None:
                log('pw-loopback exited, code='+str(child.returncode))
                break
            if control:
                control.wait(0,parent)
                if seq!=control.seq:
                    seq,hint=control.seq,control.pid
                    if owned:
                        clear_links(owned,owned)
                        nap(.04,parent)
                if not alive(parent):
                    break
            try:
                data=snapshot(env)
            except (OSError,ValueError,sp.SubprocessError):
                # A timed out graph probe is not proof the source is gone.
                # Mute, retain its identity for attached readers, and retry.
                clear_links(owned,owned)
                log(f'{LABEL}: graph unavailable, muted')
                wait(.8,parent)
                continue
            if control:
                control.wait(0,parent)
                if seq!=control.seq or not alive(parent):
                    continue
            q=plan(data,child.pid,hint,owned)
            if q is None:
                clear_links(owned,owned)
                if time.monotonic()>deadline:
                    log('PipeWire did not expose two virtual input ports')
                    break
                wait(.25,parent)
                continue
            pid,count,wanted,connected=q
            now=time.monotonic()
            expired={e for e,(p,t) in owned.items() if p.poll() is not None or
                     (e not in connected and now>t+1.0)}
            clear_links(owned,expired|(set(owned)-wanted))
            if expired:
                log('game link lost, retrying if still needed')
            if not wanted:
                # Keep a silent endpoint available until the parent closes it.
                # Removing it on a PV device change may make a browser select
                # another microphone as a fallback.
                log(f'{LABEL}: muted' if hint==0 else
                    f'{LABEL}: waiting for verified game channels, no desktop fallback')
            else:
                for edge in sorted(wanted-connected-set(owned)):
                    if child.poll() is not None or not alive(parent) or not is_game(pid):
                        break
                    owned[edge]=(link(edge,env,child_start),now)
                if wanted==connected:
                    log(f'ready: {LABEL}, game PID {pid}, streams={count}, links={len(connected)}')
            wait(.18 if wanted-connected and not expired else .85,parent)
    finally:
        clear_links(owned,owned)
        terminate(child)
    return True


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    mode=parser.add_mutually_exclusive_group()
    mode.add_argument('--pid',type=int,help='optional exact game PID')
    mode.add_argument('--control-fd',type=int,help='pipe with ASCII PID lines, 0 mutes, EOF stops')
    args=parser.parse_args()
    if args.pid is not None and args.pid<=1:
        parser.error('invalid game PID')
    control=Controller(args.control_fd) if args.control_fd is not None else None
    env=env_for_tools()
    missing=[b for b in BINS if not shutil.which(b,path=env['PATH'])]
    if missing:
        log('missing '+', '.join(missing)+'; game sound unavailable')
        return 2
    parent=os.getppid()
    for sig in (signal.SIGTERM,signal.SIGINT,signal.SIGHUP):
        signal.signal(sig,sigstop)
    while alive(parent):
        try:
            if not relay(env,parent,args.pid,snapshot(env),control):
                break
        except Unsafe as e:
            log('capture disabled: '+str(e))
        except (OSError,ValueError,sp.SubprocessError) as e:
            log('PipeWire temporarily unavailable: '+type(e).__name__)
        (control.wait if control else nap)(1.3,parent)
    log('stopped')
    return 0


if __name__=='__main__':
    sys.exit(main())
