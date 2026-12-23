#!/usr/bin/env python3
"""Run with python3 -B audio_test.py. No connections to real devices."""
from pathlib import Path
from unittest import TestCase,main
from unittest.mock import patch
import os, subprocess as sp, shutil, signal, tempfile, threading, time, json
import audio as a

def elem(i,t,pr=None,**kw):
    return {'id':i,'type':'PipeWire:Interface:'+t,'info':dict(kw,props=pr or {})}

def client(i,pid):
    return elem(i,'Client',{'application.process.id':str(pid)})

def node(i,kind,name,client):
    return elem(i,'Node',{'client.id':client,'media.class':kind,'node.name':name,'node.autoconnect':False})

def port(i,n,d,ch,**over):
    return elem(i,'Port',dict({'port.direction':d,'node.id':n,'audio.channel':ch,'port.name':f'{d}_{ch}'},**over))

def edge(oid,op,iid,ip):
    return elem(op+ip+900,'Link',**{'output-node-id':oid,'output-port-id':op,'input-node-id':iid,'input-port-id':ip})

def game(n=10,pid=23456):
    return [client(n+3,pid),node(n,'Stream/Output/Audio','PengVIn',n+3),
            port(n+1,n,'out','FL'),port(n+2,n,'out','FR')]

def demo(pid=12345):
    return [client(80,pid),node(81,'Stream/Input/Audio',a.TAP,80),
            node(82,'Audio/Source',a.SOURCE,80),port(83,81,'in','FL'),
            port(84,81,'in','FR'),port(85,82,'out','FL'),port(86,82,'out','FR'),
            client(60,778),node(61,'Audio/Sink','speakers',60),
            port(62,61,'in','FL'),port(63,61,'in','FR'),
            port(64,61,'out','FL',**{'port.monitor':True}),port(65,61,'out','FR'),
            node(71,'Audio/Source','mic',60),port(72,71,'out','MONO'),
            node(51,'Stream/Output/Audio','Chrome',60),port(52,51,'out','FL'),port(53,51,'out','FR'),
            edge(51,52,61,62),edge(51,53,61,63),edge(82,85,123,131)]

Wanted={(10,11,81,83),(10,12,81,84)}

class Graph(TestCase):
    def setUp(self):
        pg=patch.object(a,'is_game',lambda p:p in {23456,7799})
        pg.start()
        self.addCleanup(pg.stop)
    def testNormal(self):
        g=game()+demo()+[edge(10,11,61,62),edge(10,12,61,63)]
        self.assertEqual(a.plan(g,12345),(23456,1,Wanted,set()))
        g.extend(edge(*e) for e in Wanted)
        self.assertEqual(a.plan(g,12345),(23456,1,Wanted,Wanted))
    def testPulseNative(self):
        g=game()+demo()
        g[0]['info']['props']['application.process.id']=4323
        g[1]['info']['props']['application.process.id']=23456
        self.assertEqual(a.plan(g,12345)[2],Wanted)
        g[0]['info']['props']={'pipewire.sec.pid':23456}
        del g[1]['info']['props']['application.process.id']
        self.assertEqual(a.plan(g,12345)[2],Wanted)
    def testNoForeign(self):
        for graph in [demo(),game(pid=876)+demo(),game()+game(20,7799)+demo()]:
            self.assertEqual(a.plan(graph,12345)[2],set())
        self.assertEqual(a.plan(game()+game(20,7799)+demo(),12345,23456)[2],Wanted)
        self.assertEqual(a.plan(game()+demo(),12345,0)[2],set())
    def testStreams(self):
        g=game()+demo()+game(20)
        self.assertEqual(a.plan(g,12345)[2],Wanted|{(20,21,81,83),(20,22,81,84)})
    def testInjectedLink(self):
        for n,p in ((71,72),(51,52),(61,64)):
            with self.assertRaises(a.Unsafe):
                a.plan(game()+demo()+[edge(n,p,81,83)],12345)
    def testUnsafe(self):
        g=demo()
        g[1]['info']['props']['node.autoconnect']=True
        with self.assertRaises(a.Unsafe):a.plan(game()+g,12345)
        with self.assertRaises(a.Unsafe):a.plan(game()+demo(54321),12345)
        with self.assertRaises(a.Unsafe):a.plan(game()+demo()+[node(31,'Audio/Source',a.SOURCE,33)],12345)
    def testChannels(self):
        extra=[port(34,10,'out','MONO',**{'port.monitor':True}),port(35,10,'out','FR',**{'port.physical':True})]
        self.assertEqual(a.plan(game()+demo()+extra,12345)[2],Wanted)
        self.assertEqual(a.plan(game()[:2]+[port(99,10,'out','MONO')]+demo(),12345)[2],{(10,99,81,83),(10,99,81,84)})
        self.assertEqual(a.plan(game()[:3]+demo(),12345)[2],set())
    def testSafety(self):
        args=a.cmd_capture()
        cap=json.loads(args[args.index('-i')+1])
        out=json.loads(args[args.index('-o')+1])
        self.assertEqual(out['media.class'],'Audio/Source')
        self.assertEqual(cap['media.class'],'Stream/Input/Audio')
        self.assertTrue(all(not x['node.autoconnect'] and x['node.dont-fallback'] and x['priority.session']<0 for x in (cap,out)))
        self.assertEqual(a.env_for_tools()['PIPEWIRE_AUTOCONNECT'],'false')
        self.assertNotIn('PIPEWIRE_NODE',a.env_for_tools())

class RealProcess(TestCase):
    def testControl(self):
        r,w=os.pipe()
        c=a.Controller(r)
        try:
            for message,expected in ((b'2',0),(b'3456\n',23456),(b'0\n',0),(b'111\n222\n',222),
                                     (b'not_a_pid\n',0),(b'1\n',0),(b'123456789012345678900\n',0)):
                os.write(w,message)
                c.wait(.1,os.getppid())
                self.assertEqual(c.pid,expected)
            os.close(w)
            w=None
            c.wait(.1,os.getppid())
            self.assertTrue(a.STOP)
        finally:
            a.STOP=False
            os.close(r)
            if w is not None:os.close(w)

    def testLiveMute(self):
        with tempfile.TemporaryDirectory() as s:
            p=Path(s)
            for name in ('pw-loopback','pw-link'):
                f=p/name
                f.write_text('#!/bin/sh\necho $$ >> "'+str(p/(name+'.pids'))+'"\nexec /bin/sleep 10\n')
                f.chmod(0o700)
            r,w=os.pipe()
            control=a.Controller(r)
            n=0
            def snap(env):
                nonlocal n,w
                n+=1
                ids=(p/'pw-loopback.pids').read_text().splitlines()
                self.assertEqual(len(ids),1)
                os.kill(int(ids[0]),0)
                graph=demo(int(ids[0]))+game()
                if n==1:
                    self.assertEqual(control.pid,0)
                    os.write(w,b'23456\n')
                elif n==2:
                    self.assertFalse((p/'pw-link.pids').exists())
                elif n==3:
                    ids=(p/'pw-link.pids').read_text().splitlines()
                    self.assertEqual(len(ids),2)
                    for i in ids:os.kill(int(i),0)
                    os.write(w,b'0\n')
                elif n==4:
                    self.assertEqual(control.pid,0)
                    for i in (p/'pw-link.pids').read_text().splitlines():
                        with self.assertRaises(ProcessLookupError):os.kill(int(i),0)
                    raise sp.TimeoutExpired('pw-dump',3)
                elif n==5:
                    os.close(w)
                    w=None
                else:self.fail('unhandled EOF')
                return graph
            try:
                original=control.wait
                def wait(sec,parent):
                    if sec:time.sleep(.05)
                    original(0,parent)
                with patch.object(a,'snapshot',snap),patch.object(a,'is_game',lambda pid:pid==23456),patch.object(control,'wait',wait):
                    a.relay({'PATH':str(p)},os.getppid(),None,[],control)
                self.assertEqual(n,5)
                with self.assertRaises(ProcessLookupError):os.kill(int((p/'pw-loopback.pids').read_text()),0)
            finally:
                a.STOP=False
                os.close(r)
                if w is not None:os.close(w)

    def testProc(self):
        with tempfile.TemporaryDirectory() as s:
            p=Path(s)/'pengvin'
            shutil.copy('/bin/sleep',p)
            s=sp.Popen([str(p),'4'])
            try:
                self.assertTrue(a.is_game(s.pid))
                self.assertFalse(a.is_game(os.getpid()))
                self.assertFalse(a.is_game(1))
            finally:
                s.terminate();s.wait()
            self.assertFalse(a.is_game(s.pid))

    def testLifecycle(self):
        with tempfile.TemporaryDirectory() as s:
            p=Path(s)
            executable=p/'pengvin'
            shutil.copy('/bin/sleep',executable)
            gameproc=sp.Popen([str(executable),'10'])
            f=p/'calls'
            f.touch()
            for name,body in [('pw-dump',''),('pw-loopback','echo $$ >"'+str(p/'id')+'"\nexec /bin/sleep 10'),('pw-link','echo "$@" >>"'+str(f)+'"\nexec /bin/sleep 10')]:
                script=p/name
                script.write_text('#!/bin/sh\n'+body+'\n')
                script.chmod(0o700)
            routes=[]
            def snap(env):
                pid=int((p/'id').read_text())
                if len(routes)==0:
                    routes.append(1)
                    return demo(pid)
                if len(routes)==1:
                    routes.append(2)
                    return game(pid=gameproc.pid)+demo(pid)
                if len(routes)==2:
                    routes.append(3)
                    return game(pid=gameproc.pid)+demo(pid)+[edge(*e) for e in Wanted]
                if len(routes)==3:
                    routes.append(4)
                    return demo(pid)
                if len(routes)==4:
                    routes.append(5)
                    return game(20,gameproc.pid)+demo(pid)
                a.STOP=True
                return demo(pid)
            def pause(sec,parent):
                time.sleep(.03)
                for i in range(20):
                    if (p/'id').exists() and (p/'id').read_text().strip(): break
                    time.sleep(.01)
            try:
                with patch.object(a,'snapshot',snap),patch.object(a,'nap',pause):
                    a.relay({'PATH':str(p)},os.getppid(),None,[])
                lines=sorted(f.read_text().splitlines())
                self.assertEqual(len(lines),4)
                for line, pair in zip(lines, ('11 83','12 84','21 83','22 84')):
                    self.assertTrue(line.startswith('-m -P -p '));self.assertTrue(line.endswith(pair))
                with self.assertRaises(ProcessLookupError):os.kill(int((p/'id').read_text()),0)
            finally:
                a.STOP=False
                gameproc.terminate();gameproc.wait()

if __name__=='__main__':main()
