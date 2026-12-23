from PIL import Image,ImageDraw,ImageFont
from pathlib import Path as P
import os,zlib
os.chdir(P(__file__).parent)
im=Image.new('RGB',(1920,1080),'#10141B')
d=ImageDraw.Draw(im)
def text(pos,t,size,fill,bold=False,latin=False,anchor='mm'):
    f=('/usr/share/fonts/truetype/dejavu/DejaVuSans'+('-Bold' if bold else '')+'.ttf' if latin else '/usr/share/fonts/opentype/noto/NotoSansCJK-'+('Bold' if bold else 'Regular')+'.ttc')
    d.text(pos,t,fill=fill,font=ImageFont.truetype(f,size,index=0 if latin else 2),anchor=anchor)
fg='#F0F4F8';sea='#5DE3C4';dim='#96A7B9';line='#293543'
def symbol(x,y,s,dr):
    c=lambda a,b:(round(x+s*a),round(y+s*b))
    dr.rounded_rectangle((*c(-58,-40),*c(58,40)),radius=round(15*s),outline=sea,width=round(7*s))
    dr.polygon((c(-9,-18),c(20,0),c(-9,18)),fill=sea)
    dr.rounded_rectangle((*c(-21,50),*c(21,56)),radius=round(3*s),fill=sea)
symbol(101,88,.54,d)
text((154,92),'PV  CAPTURE',26,fg,True,True,'lm')
text((1846,92),'1920 × 1080     /     SDR',24,dim,False,True,'rm')
d.line((72,158,1848,158),line,2)
for x,xi in [(72,1),(1848,-1)]:
    for y,yi in [(212,1),(984,-1)]:
        d.line([(x,y+yi*43),(x,y),(x+xi*43,y)],'#364554',4)
text((960,415),'等待游戏画面',58,fg,True)
text((960,511),'将键鼠切回主屏，在游戏中按下',32,dim)
for x,w,t in [(901,155,'Ctrl'),(1071,92,'8')]:
    d.rounded_rectangle((x-w//2,582,x+w//2,668),radius=15,fill='#192731',outline='#38565E',width=2)
    text((x,624),t,38,sea,True,True)
text((1002,624),'+',34,dim,False,True)
text((960,907),'选择窗口  PengVIn Game     ·     音频输入  PV Game Audio',27,dim)
im.resize((768,432)).save('wait-check.png')
P('waiting.z').write_bytes(zlib.compress(im.convert('RGBA').tobytes('raw','BGRA'),9))
icon=Image.new('RGBA',(512,512));d=ImageDraw.Draw(icon)
d.rounded_rectangle((12,12,500,500),radius=106,fill='#101A27')
symbol(256,234,3.14,d);icon.resize((128,128),Image.Resampling.LANCZOS).save('capture.png')
