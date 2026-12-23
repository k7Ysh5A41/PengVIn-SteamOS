# SPDX-License-Identifier: GPL-3.0-or-later
import sys,os,time,traceback
from pathlib import Path as P
sys.path.insert(0,str(P(__file__).resolve().parent))
from model import HERE,KEYS,SPECIAL,Store,parse,changes,replace,require
from screen import Screen
import collections

NAMES={a:(g,n) for a,g,n in [l.split('\t') for l in (HERE/'actions.tsv').read_text().splitlines()]}
TABS='常用 步行 战斗 载具 镜头 轮盘 菜单 映射 其他 全部 已改'.split()
TOP='MOVE_FORWARD MOVE_BACK MOVE_LEFT MOVE_RIGHT SPRINT JUMP DUCK COVER PHONE NEXT_CAMERA SWITCH_CAMERA MAP ENTER VEH_EXIT VEH_CAR_BOOST VEH_HANDBRAKE VEH_HORN VEH_HEADLIGHT VEH_RADIO_WHEEL LOOK_BEHIND ATTACK RELOAD MELEE_ATTACK MELEE_BLOCK PICKUP LOOT DROP_WEAPON DROP_AMMO OPEN_WHEEL_MENU SWITCH_CHARACTER SPECIAL_ABILITY REVEAL_HUD SKIP_CUTSCENE FRONTEND_PAUSE'.split()
TOP=[k if k.startswith('MOVE_') else 'INPUT_'+k for k in TOP]
DISPLAY=dict(LeftClick='鼠标左键',RightClick='鼠标右键',MiddleClick='鼠标中键',Mouse4='侧键 4',Mouse5='侧键 5',WheelUp='滚轮上',WheelDown='滚轮下',ArrowLeft='←',ArrowRight='→',ArrowUp='↑',ArrowDown='↓',Comma=',',Period='.',Minus='-',Equals='=',LeftBracket='[',RightBracket=']',Semicolon='分号',Quote='引号',Slash='/',Backslash='反斜杠',Backquote='反引号',Space='空格',Backspace='退格',RightShift='右 Shift',RightAlt='右 Alt',RightCtrl='右 Ctrl',CapsLock='大写锁定')
def show(k):return DISPLAY.get(k,k.replace('Numpad','小键盘 '))
def info(row):return NAMES.get(row.action,('其他',row.action.removeprefix('INPUT_').replace('_',' ')))
def label(r):return info(r)[1]
def note(r):
    if r.action in SPECIAL:return '独占按键，改键时会交换占用的动作'
    if r.action.startswith('PAD_'):return '映射到键盘，供未单独绑定的动作使用'
    if r.action=='INPUT_PHONE':return '保留手机短按与长按规则'
    if r.cond=='!':return '独立输入，保留原有的触发方式'
    if r.cond=='@':return '保留原有的飞行操控规则'
    if r.cond:
        s=r.cond
        for a,b in [('unless ','排除 '),('if ','需要 '),('exclusive ','独占 '),('shown ','显示 '),('prompt ','提示 '),('RICO_IN_VEHICLE','车内'),('RICO_AIMING','瞄准'),('RICO_RADIO_WHEEL_OPEN','电台轮盘'),('RICO_WEAPON_WHEEL_OPEN','武器轮盘'),('RICO_LEGEND_OPEN','地图图例')]:
            s=s.replace(a,b)
        return s
    return '跟随游戏场景自动切换'
MOUSE={1:'LeftClick',3:'RightClick',2:'MiddleClick',4:'Mouse4',5:'Mouse5'}
NAV=dict(ArrowUp='up',ArrowDown='down',ArrowLeft='left',ArrowRight='right',Tab='right',Enter='ok',Space='ok',Esc='back',PageUp='pgup',PageDown='pgdown',F1='menu',F2='grid',F3='filter',F4='search',F5='save',Delete='reset',Backspace='undo',Home='home',End='end')
BG=0x0D131C; PANEL=0x161F2C; TILE=0x202D3D; MUTED=0x9DAFC2; WHITE=0xF3F7FF; TEAL=0x6BE5BD; INK=0x0C2928; LINE=0x2C3A4B; AMBER=0xFFC879; BLUE=0xA4CAFF
class Editor:
    def __init__(self,store=None):
        self.done=False;self.mode='main';self.buttons=[];self.toast='';self.expire=0;self.dirty=False
        self.tab=0;self.query='';self.filter='';self.pos=0;self.first=0;self.undo=[];self.extra=''
        try:self.load(store or Store())
        except Exception as e:
            self.mode='error';self.message=str(e);self.log_error()
    def log_error(self):
        try:
            p=P.home()/'.local/state/PengVIn/PV-Keys.log';p.parent.mkdir(parents=True,exist_ok=True)
            p.write_text(traceback.format_exc())
        except OSError:pass
    def load(self,store):
        self.toast='';self.store=store;self.text=store.active;self.base=parse(self.text);self.undo=[];self.mode='main'
        self.refresh()
        if not self.list:self.tab=9;self.query=self.filter='';self.reset_view()
    def say(self,msg):
        self.toast=msg;self.expire=time.monotonic()+3.7
    def refresh(self):
        self.rows=parse(self.text)
        self.delta={i for i,r in enumerate(self.rows) if r.key!=self.base[i].key}
        self.dirty=bool(self.delta)
        self.counts=collections.Counter(r.action for r in self.rows)
        group=TABS[self.tab]
        if self.filter:self.list=[i for i,r in enumerate(self.rows) if r.key==self.filter]
        elif self.query:
            def matches(r):
                s=' '.join([r.action,r.action.replace('_',' '),label(r),info(r)[0],show(r.key),r.key]).lower()
                return all(term in s for term in self.query.lower().split())
            self.list=[i for i,r in enumerate(self.rows) if matches(r)]
        elif self.tab==0:
            self.list=sorted((i for i,r in enumerate(self.rows) if r.action in TOP and not r.slot),key=lambda n:TOP.index(self.rows[n].action))
        elif group=='已改':self.list=sorted(self.delta)
        elif group=='全部':self.list=list(range(len(self.rows)))
        else:self.list=[i for i,r in enumerate(self.rows) if info(r)[0]==group]
        self.move(0)
    def move(self,n):
        self.pos=max(0,min(len(self.list)-1,self.pos+n))
        self.first=max(0,min(self.first,self.pos,max(len(self.list)-8,0)))
        self.first=max(self.first,self.pos-7)
    def reset_view(self):
        self.first=self.pos=0;self.refresh()
    def options(self):
        self.opts=[('undo','撤销上一步'),('reset','还原所选键位'),('restore','恢复上次保存前的键位'),('default','使用 PV 内置默认键位'),('reload','重新读取当前配置'),('exit','退出编辑器')]
        self.chosen=0;self.mode='menu'
    def confirm(self,kind,title,lines,callback):
        self.mode='confirm';self.kind=kind;self.title=title;self.lines=lines;self.callback=callback
    def save(self,kind='edit'):
        try:
            self.store.commit(self.text,kind)
            self.load(Store(self.store.home,self.store.xdg))
            self.say('已保存。下次启动 PV 生效。' if self.store.enabled else '已保存。请先在 PV 里开启键鼠输入。')
        except Exception as e:self.mode='main';self.log_error();self.dialog(str(e))
    def dialog(self,why):
        self.confirm('close','操作未完成',[why[:38],why[38:76],why[76:114]],lambda:None)
    def select(self,key):
        self.mode='main';self.toast=''
        if self.purpose=='filter':
            self.filter=key;self.query='';self.reset_view();return
        idx=self.pick;row=self.rows[idx]
        try:ed=changes(self.rows,idx,key)
        except ValueError as e:self.say(str(e));return
        if not ed:self.say('按键没有变化');return
        others=[r for j,r in enumerate(self.rows) if j!=idx and r.key==key]
        def apply():
            updated=replace(self.text,self.rows,ed)
            self.undo=(self.undo+[self.text])[-60:];self.text=updated;self.refresh()
            self.say(f'{label(row)}   {show(row.key)} → {show(key)}    ·    尚未保存')
        warn=[]
        if others:
            warn.append(('与以下动作交换' if row.action in SPECIAL else '将与这些动作共用此键')+f'（{len(others)} 项）')
            warn.append('、'.join(dict.fromkeys(label(r) for r in others))[:34])
        if key=='0':warn.append('主键盘 0 也可能被 RR 面板截获。')
        if key=='Backslash':warn.append('反斜杠也可能被监控面板截获。')
        if warn:self.confirm('rebind',label(row)+'    '+show(row.key)+' → '+show(key),warn,apply)
        else:apply()
    def pick_key(self,purpose,grid):
        if purpose=='edit' and not self.list:return
        self.purpose=purpose;self.pick=self.list[self.pos] if self.list else None
        self.grid=KEYS.index(self.rows[self.pick].key) if self.pick is not None else 0
        self.mode='grid' if grid else 'capture'
    def command(self,cmd):
        if self.mode=='error':
            if cmd in ('ok','exit','back'):self.done=True
            return
        if cmd=='exit':
            if not self.dirty:self.done=True;return
            self.mode='main'
            self.confirm('exit','放弃未保存的更改？',[f'有 {len(self.delta)} 个按键尚未保存。','返回编辑器后可以按 F5 或手柄菜单键保存。'],lambda:setattr(self,'done',True));return
        if self.mode=='confirm':
            if cmd=='back':self.mode='main'
            elif cmd=='ok':
                self.mode='main';self.callback()
            return
        if self.mode=='menu':
            if cmd in ('up','down'):self.chosen=(self.chosen+(1 if cmd=='down' else -1))%len(self.opts)
            elif cmd=='back':self.mode='main'
            elif cmd=='ok':
                self.mode='main';self.command(self.opts[self.chosen][0])
            return
        if self.mode=='search':
            if cmd=='back':self.query=self.oldquery;self.filter=self.oldfilter;self.mode='main';self.reset_view()
            elif cmd=='ok':self.mode='main'
            return
        if self.mode=='capture':
            if cmd=='back':self.mode='main'
            elif cmd in ('ok','grid'):self.mode='grid'
            return
        if self.mode=='grid':
            if cmd=='back':self.mode='main'
            elif cmd=='ok':self.select(KEYS[self.grid])
            elif cmd in ('left','right','up','down'):
                self.grid=max(0,min(len(KEYS)-1,self.grid+dict(left=-1,right=1,up=-10,down=10)[cmd]))
            return
        if cmd in ('up','down','pgup','pgdown','home','end'):
            self.move(dict(up=-1,down=1,pgup=-8,pgdown=8,home=-100000,end=100000)[cmd])
        elif cmd in ('right','left') or cmd.startswith('tab:'):
            self.query=self.filter=''
            self.tab=int(cmd[4:]) if cmd.startswith('tab:') else (self.tab+(1 if cmd=='right' else -1))%len(TABS)
            self.reset_view()
        elif cmd=='ok':self.pick_key('edit',False)
        elif cmd=='grid':self.pick_key('edit',True)
        elif cmd in ('filter','filtergrid'):self.pick_key('filter',cmd=='filtergrid')
        elif cmd=='search':
            self.mode='search';self.oldfilter=self.filter;self.oldquery=self.query
            self.filter='';self.query='';self.reset_view()
        elif cmd=='clear' or (cmd=='back' and (self.filter or self.query)):
            self.filter=self.query='';self.reset_view()
        elif cmd=='back':self.command('exit')
        elif cmd=='menu':self.options()
        elif cmd=='undo':
            if self.undo:self.text=self.undo.pop();self.refresh();self.say('已撤销上一步')
            else:self.say('没有可撤销的操作')
        elif cmd=='reset' and self.list:
            r=self.rows[self.list[self.pos]]
            key=self.store.default_keys.get(r.uid)
            if key:self.pick_key('edit',False);self.select(key)
            else:self.say('这项没有对应的默认按键')
        elif cmd=='save':
            if not self.dirty:self.say('没有待保存的更改');return
            self.confirm('save','保存键位？',[f'将修改 {len(self.delta)} 个按键，先自动备份当前配置。','仅应用到当前配置档。重新启动 PV 后生效。'],lambda:self.save())
        elif cmd=='default':
            self.confirm(cmd,'恢复 PV 内置键位？',['当前键位会先备份，尚未保存的更改将丢弃。','不修改其他游戏设置。'],lambda:self.save(cmd))
        elif cmd=='restore':
            if not self.store.snapshot:self.say('还没有这个配置档的保存记录');return
            self.confirm(cmd,'恢复上一次的键位？',['撤销上次保存，保留当前的其他 PV 设置。','尚未保存的更改将丢弃。'],lambda:self.save(cmd))
        elif cmd=='reload':
            self.confirm(cmd,'重新读取配置？',['放弃未保存的更改，并读取当前启动配置。'],lambda:self.load(Store(self.store.home,self.store.xdg)))
    def event(self,e):
        typ=e[0]
        if typ=='cmd':
            c=e[1]
            if self.mode=='main' and c=='filter':c='filtergrid'
            if self.mode=='main' and c=='ok':c='grid'
            self.command(c)
        elif typ=='key':
            k,repeat,mod=e[1:]
            if repeat and k not in ('ArrowUp','ArrowDown','ArrowLeft','ArrowRight','Backspace','PageDown','PageUp'):return
            if self.mode=='capture':
                if not repeat:
                    if k=='Esc':self.mode='main'
                    else:self.select(k)
            elif self.mode=='search':
                if k=='Backspace':self.query=self.query[:-1];self.reset_view()
                if k in ('Enter','Esc'):self.command(NAV[k])
            elif self.mode=='main' and mod&0xc0 and k in ('S','F','Z'):self.command(dict(S='save',F='search',Z='undo')[k])
            else:self.command(NAV.get(k,''))
        elif typ=='text' and self.mode=='search':
            self.query=(self.query+e[1])[:50];self.reset_view()
        elif typ=='wheel':
            if self.mode=='capture':self.select('WheelUp' if e[1]>0 else 'WheelDown')
            elif self.mode=='main':self.move(-3*e[1])
            elif self.mode in ('grid','menu'):self.command('up' if e[1]>0 else 'down')
        elif typ=='mouse':
            x,y,key=e[1:]
            if self.mode=='capture' and key in MOUSE:self.select(MOUSE[key]);return
            if key==3:self.command('back');return
            if key!=1:return
            for a,b,w,h,action in reversed(self.buttons):
                if a<=x<a+w and b<=y<b+h:
                    if callable(action):action()
                    else:self.command(action)
                    return
    def draw(self,d):
        t,r,c=d.text,d.rect,d.center
        self.buttons=[]
        def hot(x,y,w,h,act):self.buttons.append((x,y,w,h,act))
        def button(x,y,w,h,s,act,fill=TILE,fg=WHITE,size=18):
            r(x,y,w,h,fill,9);c(x,y+(h-size*1.48)/2,w,s,size,fg,True);hot(x,y,w,h,act)
        def line(x,y,w):r(x,y,w,1,LINE)
        def rowclick(index):
            if self.pos==index:self.pick_key('edit',False)
            else:self.pos=index
        def menuclick(index):
            self.chosen=index;self.command('ok')
        r(0,0,1280,720,BG)
        r(32,24,51,44,TEAL,12)
        for x,h in [(42,13),(53,22),(64,30)]:r(x,60-h,7,h,INK,3)
        t(98,21,'PV 键位编辑器',29,WHITE,260,True)
        if self.mode=='error':
            r(210,210,860,293,PANEL,18)
            t(245,234,'没有加载键位',30,AMBER,735,True)
            for i in range(3):t(245,295+32*i,self.message[i*38:(i+1)*38],19,WHITE,777)
            t(245,405,'请确认已安装并启动过 PengVIn，且当前用户可以读取启动配置。',18,MUTED,770)
            button(815,443,211,43,'退出','exit',TEAL,INK);d.output();return
        st=self.store
        t(329,34,'配置档   '+(st.profile or '默认')+'    /    '+st.origin,17,MUTED,418)
        button(786,23,135,46,'更多   F1','menu')
        button(932,23,146,46,'按键查找  F3','filter')
        button(1089,23,158,46,('保存 '+str(len(self.delta))+' 项' if self.dirty else '保存')+'  F5','save',TEAL if self.dirty else 0x29443F,INK if self.dirty else TEAL)
        line(32,88,1216)
        for i,tab in enumerate(TABS):
            x=32+i*82
            chosen=i==self.tab and not (self.query or self.filter or self.mode=='search')
            if chosen:r(x,104,74,40,0x25473F,9)
            c(x,109,74,tab,19,TEAL if chosen else MUTED,chosen)
            hot(x,98,78,52,'tab:'+str(i))
        r(965,102,282,44,TILE,10)
        hint=('输入动作名…' if not self.query else self.query)+' ▏' if self.mode=='search' else ('按键  '+show(self.filter) if self.filter else self.query or '搜索动作或键名    F4')
        t(983,111,hint,17,WHITE if self.mode=='search' or self.query or self.filter else MUTED,210)
        hot(966,102,231,44,'search')
        if self.filter or self.query or self.mode=='search':
            t(1211,104,'×',23,TEAL,30);hot(1198,100,50,49,'back' if self.mode=='search' else 'clear')
        r(32,163,755,460,PANEL,16)
        t(57,177,'游戏动作',16,MUTED,170,True)
        t(199,177,str(self.pos+1 if self.list else 0)+'  /  '+str(len(self.list)),16,BLUE,120)
        t(437,177,'默认键',16,MUTED,144)
        t(623,177,'当前按键',16,MUTED,140)
        line(51,211,716)
        for index in range(self.first,min(len(self.list),self.first+8)):
            j=self.list[index];row=self.rows[j]
            y=218+49*(index-self.first);selected=index==self.pos
            if selected:r(43,y,721,45,TEAL,8)
            col=INK if selected else WHITE
            name=label(row)
            if self.counts[row.action]>1:name+=f'  ·  {row.slot+1}'
            t(57,y+7,name,20,col,330,selected)
            if j in self.delta:r(405,y+18,8,8,INK if selected else AMBER,4)
            t(438,y+8,show(st.default_keys.get(row.uid,'—')),18,0x25574C if selected else MUTED,145)
            r(596,y+6,145,33,0xACF1D7 if selected else TILE,7)
            c(596,y+8,145,show(row.key),18,INK if selected else (TEAL if j in self.delta else WHITE))
            hot(44,y,721,47,lambda i=index:rowclick(i))
        if len(self.list)>8:
            r(773,222,4,384,LINE,2);hh=max(19,384*8/len(self.list))
            r(773,222+(384-hh)*self.first/(len(self.list)-8),4,hh,TEAL,2)
        r(802,163,445,460,PANEL,16)
        if self.list:
            j=self.list[self.pos];q=self.rows[j]
            t(828,184,info(q)[0]+'    /    '+('已修改' if j in self.delta else '动作详情'),16,TEAL,389,True)
            t(827,218,label(q),28,WHITE,394,True)
            t(828,263,q.action,15,BLUE,393,True)
            t(828,298,note(q),16,MUTED,390)
            line(828,344,392)
            same=list(dict.fromkeys(label(m) for m in self.rows if m.key==q.key and m.action!=q.action))
            t(828,362,show(q.key)+'   ·   另有 '+str(len(same))+' 个同键动作',18,WHITE,390,True)
            if same:
                t(828,401,'、'.join(same[:3]),17,MUTED,383)
                t(828,431,'、'.join(same[3:6])+(' 等' if len(same)>6 else ''),17,MUTED,383)
                button(827,462,390,38,'查看全部同键动作',lambda:self.by_key(q.key),0x233649,BLUE,16)
            else:t(828,404,'没有其他动作占用此键。',17,MUTED,382)
            button(827,516,189,44,'直接改键   ↵','ok',TEAL,INK,18)
            button(1028,516,190,44,'按键表   F2','grid',TILE,WHITE,18)
            button(827,571,391,36,'还原所选按键   Delete','reset',TILE,MUTED,16)
        else:
            c(52,362,709,'没有匹配的键位' if self.filter or self.query else '这里暂时没有按键',23,WHITE)
            c(52,411,709,'可用左右键切换分类，或清除搜索条件。',17,MUTED)
            button(832,352,382,53,'返回全部动作','tab:9',TEAL,INK)
        if self.mode=='search':self.buttons=[(966,102,229,44,'ok'),(1198,100,50,49,'back'),(32,165,1215,455,'ok')]
        if self.toast and time.monotonic()>self.expire:self.toast=''
        foot=self.toast or ('PV 键鼠输入已关闭，请在启动器开启 Keyboard and mouse。' if not st.enabled else '← →  切换分类      ↑ ↓  选择      A  按键表      Y  查找键位      ☰  保存      View  更多      B  返回')
        if self.mode=='search':foot='输入中文、英文动作名或键名。按 Enter 应用搜索，Esc 取消。'
        t(33,639,foot,17,AMBER if self.toast or not st.enabled else MUTED,1026,True)
        t(33,671,'键鼠可直接录入    /    手柄可选键    /    修改在下次启动 PV 时生效',15,0x8498AF,984)
        button(1091,643,156,44,'返回   Esc','back')
        if self.mode in ('main','search'):d.output();return
        self.buttons=[];d.colour(0x020610,.83);d.paint(d.c)
        if self.mode=='grid':
            r(68,36,1144,648,PANEL,20)
            heading='按键查找' if self.purpose=='filter' else '选择新按键    /    '+label(self.rows[self.pick])
            t(100,56,heading,27,WHITE,735,True)
            button(1034,53,145,44,'取消    B','back')
            t(101,103,'十字键移动，A 确认。鼠标可直接点击键帽。',17,MUTED,1060)
            for i,k in enumerate(KEYS):
                y=151+i//10*50;x=99+(i%10)*108;selected=i==self.grid
                button(x,y,101,42,show(k),lambda v=k:self.select(v),TEAL if selected else TILE,INK if selected else WHITE,17)
        elif self.mode=='menu':
            r(301,93,678,537,PANEL,20);t(343,123,'更多操作',28,WHITE,300,True)
            button(797,122,139,40,'返回    B','back')
            t(344,176,str(self.store.cfg),16,MUTED,580)
            for i,(cmd,word) in enumerate(self.opts):
                on=i==self.chosen
                button(342,221+63*i,595,53,word,lambda n=i:menuclick(n),TEAL if on else TILE,INK if on else WHITE,19)
        elif self.mode=='capture':
            r(230,200,820,320,PANEL,20)
            c(244,239,792,'按下要查找的按键' if self.purpose=='filter' else '请为「'+label(self.rows[self.pick])+'」按下新键',28,WHITE)
            c(244,315,792,'支持键盘、鼠标左右键、中键、侧键和滚轮',20,TEAL)
            c(244,379,792,'Esc 或手柄 B 取消。用手柄 A 打开按键表。',18,MUTED)
            c(244,417,792,'如需绑定 Esc，请使用按键表。',17,MUTED)
        elif self.mode=='confirm':
            r(230,167,820,383,PANEL,20)
            t(273,202,self.title,27,WHITE,735,True)
            for i,word in enumerate(self.lines[:3]):
                t(275,273+i*42,word,19,MUTED if i!=2 else AMBER,736)
            button(274,458,351,55,'取消   B / Esc','back')
            button(650,458,354,55,'确定   A / Enter','ok',TEAL,INK)
        d.output()
    def by_key(self,key):
        self.purpose='filter';self.select(key)

def run():
    screen=Screen()
    ui=Editor()
    dirty=True
    try:
        while not ui.done:
            screen.typing(ui.mode=='search')
            for ev in screen.events():
                if ui.done:break
                try:ui.event(ev)
                except Exception as err:
                    ui.log_error()
                    if hasattr(ui,'store'):ui.dialog(str(err))
                    else:ui.message=str(err);ui.mode='error'
                dirty=True
            if dirty or (ui.toast and time.monotonic()>ui.expire):
                ui.draw(screen);dirty=False
            time.sleep(.014)
    finally:screen.quit()
if __name__=='__main__':
    try:run()
    except Exception as e:
        import subprocess
        traceback.print_exc()
        try:subprocess.run(['kdialog','--error','PV 键位编辑器启动失败\n'+str(e)],check=False)
        except OSError:pass
        raise SystemExit(1)
