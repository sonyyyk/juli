import math, random
random.seed(4)
C30=math.cos(math.pi/6); S30=0.5
def P(x,y,z,ox,oy,s=1): return (ox+(x-y)*C30*s, oy+(x+y)*S30*s - z*s)
def pts(L,ox,oy,s=1): return " ".join(f"{a:.1f},{b:.1f}" for a,b in (P(*p,ox,oy,s) for p in L))
LINE="#D7D9B1"; GOLD="#CACF85"; SAGE="#89977A"
def box(x,y,z,w,d,h,ox,oy,s,stroke=LINE,op=.55,fill="none",cls=""):
    top=[(x,y,z+h),(x+w,y,z+h),(x+w,y+d,z+h),(x,y+d,z+h)]
    left=[(x,y+d,z),(x+w,y+d,z),(x+w,y+d,z+h),(x,y+d,z+h)]
    right=[(x+w,y,z),(x+w,y+d,z),(x+w,y+d,z+h),(x+w,y,z+h)]
    out=""
    for f,fo in ((left,.06),(right,.1),(top,.0)):
        out+=f'<polygon class="{cls}" points="{pts(f,ox,oy,s)}" fill="{fill}" fill-opacity="{fo if fill!="none" else 0}" stroke="{stroke}" stroke-opacity="{op}" stroke-width="1.2"/>'
    return out
def grid_floor(n,step,ox,oy,s):
    o=""
    for i in range(n+1):
        a=P(i*step,0,0,ox,oy,s); b=P(i*step,n*step,0,ox,oy,s); c=P(0,i*step,0,ox,oy,s); d=P(n*step,i*step,0,ox,oy,s)
        o+=f'<line x1="{a[0]:.1f}" y1="{a[1]:.1f}" x2="{b[0]:.1f}" y2="{b[1]:.1f}" stroke="{LINE}" stroke-opacity=".12" stroke-dasharray="3 5"/>'
        o+=f'<line x1="{c[0]:.1f}" y1="{c[1]:.1f}" x2="{d[0]:.1f}" y2="{d[1]:.1f}" stroke="{LINE}" stroke-opacity=".12" stroke-dasharray="3 5"/>'
    return o
# CPU chip: slab + 4x4 cells that light up
def cpu(ox,oy):
    s=1; o=grid_floor(6,30,ox-0,oy-0,s)
    o+=box(15,15,0,150,150,14,ox,oy,s)
    for i in range(4):
        for j in range(4):
            x=27+i*34; y=27+j*34
            cell=[(x,y,14),(x+28,y,14),(x+28,y+28,14),(x,y+28,14)]
            d=random.choice([0,.3,.6,.9,1.2,1.5]); hot= (i+j)%3!=0
            o+=f'<polygon points="{pts(cell,ox,oy,s)}" fill="{GOLD}" stroke="{LINE}" stroke-opacity=".35" class="{"cell" if hot else "cellq"}" style="animation-delay:{d}s"/>'
    # pins
    for k in range(5):
        a=P(15+k*33+10,165,0,ox,oy,s); o+=f'<line x1="{a[0]:.1f}" y1="{a[1]:.1f}" x2="{a[0]-8:.1f}" y2="{a[1]+5:.1f}" stroke="{LINE}" stroke-opacity=".4"/>'
    return o
# Disk cylinder with fill level
def ell(cx,cy,rx,ry,**k): return f'<ellipse cx="{cx}" cy="{cy}" rx="{rx}" ry="{ry}" '+" ".join(f'{a.replace("_","-")}="{b}"' for a,b in k.items())+'/>'
def disk(ox,oy):
    rx,ry,H=78,40,150; top=oy-H; o=""
    o+=ell(ox,oy+20,rx+40,ry+20,fill="none",stroke=LINE,stroke_opacity=".12",stroke_dasharray="3 5")
    o+=f'<g class="level"><rect x="{ox-rx}" y="{oy-H*.56}" width="{2*rx}" height="{H*.56}" fill="{GOLD}" fill-opacity=".18"/>'+ell(ox,oy,rx,ry,fill=GOLD,fill_opacity=".18")+ell(ox,oy-H*.56,rx,ry,fill=GOLD,fill_opacity=".55",stroke=GOLD,stroke_width="1.5")+'</g>'
    o+=ell(ox,top,rx,ry,fill="none",stroke=LINE,stroke_opacity=".6")
    o+=f'<path d="M{ox-rx} {top} V{oy} A{rx} {ry} 0 0 0 {ox+rx} {oy} V{top}" fill="none" stroke="{LINE}" stroke-opacity=".6"/>'
    o+=f'<path d="M{ox-rx} {oy} A{rx} {ry} 0 0 1 {ox+rx} {oy}" fill="none" stroke="{LINE}" stroke-opacity=".2" stroke-dasharray="3 4"/>'
    o+=f'<text x="{ox+rx+14}" y="{oy-H*.56+4}" class="tag">56%</text>'
    return o
# RAM: stacked plates that breathe apart
def ram(ox,oy):
    o=grid_floor(6,30,ox,oy,1)
    for k,(used,cls) in enumerate([(1,"p0"),(1,"p1"),(.4,"p2"),(0,"p3")]):
        z=10+k*26
        g=f'<g class="{cls}">'+box(20,40,z,150,70,8,ox,oy,1,op=.5)
        if used:
            t=[(20,40,z+8),(20+150*used,40,z+8),(20+150*used,110,z+8),(20,110,z+8)]
            g+=f'<polygon points="{pts(t,ox,oy,1)}" fill="{GOLD}" fill-opacity=".55" stroke="{GOLD}" stroke-width="1.2"/>'
        o+=g+'</g>'
    return o
# Knowledge cube: 3x3x3 small cubes, some highlighted, one floats out
def know(ox,oy):
    o=grid_floor(6,30,ox,oy,1); n=3; c=36; g=4
    order=[(i,j,k) for k in range(n) for j in range(n) for i in range(n)]
    order.sort(key=lambda t:(t[2],-(t[0]+t[1])))
    for (i,j,k) in sorted(order,key=lambda t:(t[2],t[0]+t[1])):
        x,y,z=30+i*(c+g),30+j*(c+g),k*(c+g)
        hi=(i,j,k) in [(2,0,2),(0,2,1),(2,2,0)]
        fl=(i,j,k)==(2,0,2)
        o+=f'<g class="{"float" if fl else ""}">'+box(x,y,z,c,c,c,ox,oy,1,stroke=GOLD if hi else LINE,op=.9 if hi else .4,fill=GOLD if hi else "none")+'</g>'
    return o
def horizon():
    return ''
html=f'''<!DOCTYPE html><html lang="uk"><head><meta charset="utf-8"><style>
@font-face{{font-family:"Unbounded";src:url("node_modules/@fontsource-variable/unbounded/files/unbounded-cyrillic-wght-normal.woff2");font-weight:200 900;unicode-range:U+0400-045F,U+0490-0491}}
@font-face{{font-family:"Unbounded";src:url("node_modules/@fontsource-variable/unbounded/files/unbounded-latin-wght-normal.woff2");font-weight:200 900;unicode-range:U+0000-00FF}}
@font-face{{font-family:"Plex";src:url("node_modules/@fontsource/ibm-plex-sans/files/ibm-plex-sans-cyrillic-400-normal.woff2");unicode-range:U+0400-045F,U+0490-0491}}
@font-face{{font-family:"Plex";src:url("node_modules/@fontsource/ibm-plex-sans/files/ibm-plex-sans-latin-400-normal.woff2");unicode-range:U+0000-00FF}}
*{{margin:0;box-sizing:border-box}}body{{background:#000;font-family:Plex}}
.scr{{position:relative;width:1440px;height:900px;overflow:hidden;background:#070303}}
.glow{{position:absolute;left:-10%;right:-10%;top:-520px;height:820px;border-radius:50%;
background:radial-gradient(closest-side,#F1F0DC 0%,#D7D9B1 22%,#CACF85 40%,#3B5443 66%,#280003 82%,transparent 100%);filter:blur(14px);opacity:.95}}
.noise{{position:absolute;inset:0;background-image:radial-gradient(#ffffff08 1px,transparent 1px);background-size:3px 3px;mix-blend-mode:overlay}}
.top{{position:absolute;left:44px;top:34px;right:44px;display:flex;justify-content:space-between;color:#ECEAD6;font-size:14.5px;text-shadow:0 1px 12px #000}}
.top b{{font-family:Unbounded;font-weight:600;font-size:18px;color:#ECEAD6}}
.hero{{position:absolute;left:56px;top:300px;color:#ECEAD6}}
.hero h1{{font-family:Unbounded;font-weight:500;font-size:50px;line-height:1.05;letter-spacing:-.01em}}
.hero p{{font-size:17px;color:#a9a48f;margin-top:14px;max-width:440px;line-height:1.5}}
.grid{{position:absolute;left:0;right:0;top:470px;display:grid;grid-template-columns:repeat(4,1fr);padding:0 30px}}
.it{{text-align:center;color:#cfc9b2;font-size:14px}}.it b{{display:block;font-family:Unbounded;font-weight:500;color:#ECEAD6;font-size:18px;margin-top:6px}}
.tag{{font-family:Unbounded;font-size:15px;fill:{GOLD}}}
.cell{{fill-opacity:.08;animation:cell 1.8s ease-in-out infinite}}
.cellq{{fill-opacity:.05}}
@keyframes cell{{0%,100%{{fill-opacity:.08}}50%{{fill-opacity:.85}}}}
.level{{animation:lev 4s ease-in-out infinite;transform-origin:center}}
@keyframes lev{{0%,100%{{opacity:.85}}50%{{opacity:1}}}}
.p0,.p1,.p2,.p3{{animation:br 3s ease-in-out infinite}}.p1{{animation-delay:.15s}}.p2{{animation-delay:.3s}}.p3{{animation-delay:.45s}}
@keyframes br{{0%,100%{{transform:translateY(0)}}50%{{transform:translateY(-6px)}}}}
.float{{animation:fl 3.2s ease-in-out infinite}}
@keyframes fl{{0%,100%{{transform:translate(0,0)}}50%{{transform:translate(26px,-34px)}}}}
</style></head><body><div class="scr"><div class="glow"></div><div class="noise"></div>
<div class="top"><b>JULI</b><span>Головна&nbsp;&nbsp;&nbsp;Справи&nbsp;&nbsp;&nbsp;Пам'ять&nbsp;&nbsp;&nbsp;Моніторинг</span></div>
<div class="hero"><h1>Система під наглядом</h1><p>Процесор завантажений, решта спокійна. Кожен об'єкт нижче — живий компонент вашого комп'ютера.</p></div>
<div class="grid">
<div class="it"><svg width="320" height="300" viewBox="0 0 320 300">{cpu(160,90)}</svg>Процесор<b>98%</b></div>
<div class="it"><svg width="320" height="300" viewBox="0 0 320 300">{ram(170,90)}</svg>Пам'ять<b>41%</b></div>
<div class="it"><svg width="320" height="300" viewBox="0 0 320 300">{disk(150,240)}</svg>Диск<b>56%</b></div>
<div class="it"><svg width="320" height="300" viewBox="0 0 320 300">{know(160,110)}</svg>Пам'ять JULI<b>3 справи</b></div>
</div></div></body></html>'''
open("iso.html","w").write(html)
