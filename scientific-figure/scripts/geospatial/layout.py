"""Comparable native-resolution panels with one colour scale and two aligned profiles."""
import math
import numpy as np
from matplotlib.ticker import MaxNLocator
from pyproj import Geod
from .layers import build, viewport, MW, SIDE, TOP, GAP, LINE, BAND
from .canvas import Board, FRAME, INK, TEXT

GRID='#D9E2E4'


def num(v):
    return ('0' if v==0 else f'{v:.6g}').replace('-','−')


def ticks(a,b,count):
    values=MaxNLocator(nbins=count,steps=[1,2,2.5,5,10]).tick_values(a,b)
    return [float(v) for v in values if a<=v<=b]


def coord(v,direction):
    tail='' if v==0 else ' '+direction[int(v>0)]
    return num(abs(v))+'°'+tail


def scale_bar(b,x,y,extent):
    """Length along the central parallel in the local equirectangular display."""
    west,east,south,north=extent
    lat=(south+north)/2
    geod=Geod(ellps='WGS84')
    target=geod.inv(west,lat,west+(east-west)*.34,lat)[2]
    base=10.**math.floor(math.log10(target))
    dist=max(a*base for a in [1,2,5] if a*base<=target)
    a,z=0.,(east-west)*.34
    for _ in range(45):
        di=(a+z)*.5
        if geod.inv(west,lat,west+di,lat)[2] < dist:
            a=di
        else:
            z=di
    w=MW*(a+z)/2/(east-west)
    b.box(x,y-2,w/2,4,INK)
    b.box(x,y-2,w,4,c=INK,lw=.7)
    label=num(dist/1000)+' km' if dist>=1000 else num(dist)+' m'
    b.text(x+w+6,y,label,9,TEXT)
    x+=MW-18
    b.text(x-10,y,'N',9,INK,'right',True)
    b.path([[(x,y-8),(x+4,y+6),(x,y+3),(x-4,y+6),(x,y-8)]],INK,INK,.5,True)


def profile(b,style,layer,x,y,mh,xs,ys,unit,zh):
    r=x+MW
    side=r+GAP
    bottom=y+mh
    top=y-GAP-TOP
    a,d=style['profile_limits']
    vals=ticks(a,d,3)
    # Keep unit-bearing tick labels clear even with large numbers.
    if len(vals)>3 or max(map(lambda v:len(num(v)),vals),default=0)>4:
        vals=vals[::max(1,len(vals)-1)]
    for value in vals:
        q=(value-a)/(d-a)
        xx,yy=side+SIDE*q,top+TOP*(1-q)
        b.line(x,yy,r,yy,GRID,.5)
        b.text(x-6,yy,num(value),9.6,TEXT,'right',fit=43)
        b.line(xx,y,xx,bottom,GRID,.5)
        b.text(xx,y-9,num(value),9.4,TEXT,'center',fit=32 if len(vals)==2 else 26)
    for xx in xs:
        b.line(xx,top,xx,top+TOP,'#EBEFF0',.48)
    for yy in ys:
        b.line(side,yy,side+SIDE,yy,'#EBEFF0',.48)
    for edge in ['top','side']:
        curves,spreads=layer[edge]
        b.path(spreads,BAND,closed=True)
        for p in curves:
            if len(p)==1:
                px,py=p[0]
                b.box(px-1.3,py-1.3,2.6,2.6,LINE)
            else:
                b.path([p],stroke=LINE,lw=1.45)
    b.path([[(x,top),(x,top+TOP),(r,top+TOP)],[(side,y),(side+SIDE,y),(side+SIDE,bottom)]],
           stroke=FRAME,lw=.6)
    b.text(side+SIDE/2,top+16,'带内均值' if zh else 'Band mean',10,LINE,'center',True,fit=SIDE)
    b.text(side+SIDE/2,top+34,'('+unit+')',10,TEXT,'center',fit=SIDE)


def panel(b,x,y,mh,extent,style,cfg,item,i):
    layer=build(item,cfg['polygon'],style,extent,x,y,mh,b.s['width'],b.s['height'])
    zh=cfg['language']=='zh'
    top=y-(TOP+GAP if style['marginal'] else 0)-18
    r=x+MW
    right=r+(GAP+SIDE if style['marginal'] else 0)
    bottom=y+mh
    west,east,south,north=extent
    key=chr(97+i)
    b.g=key+' panel'
    det=item['detail']
    dx,dy=det['native_dx'],det['native_dy']
    step=f'{dx:.4g}°' if np.isclose(dx,dy) else f'{dx:.4g}° × {dy:.4g}°'
    name=f"({key})  {item['field'].name}   {step}"
    coverage=('有效覆盖 ' if zh else 'Valid area ')+f"{det['coverage_percent']:.2f}%"
    b.text(x-2,top,name,12.6,INK,bold=True,fit=right-x-108)
    b.text(right,top,coverage,9.8,TEXT,'right',fit=103)
    b.g=key+' colour classes'
    for color,paths in layer['land']:
        b.path(paths,color,color,.07,True)
    b.g=key+' boundary'
    b.path(layer['outline'],stroke=INK,lw=.8,closed=True)
    b.g=key+' coordinates'
    b.box(x,y,MW,mh,c=FRAME,lw=.65)
    xs,ys=[],[]
    lons=ticks(west,east,6)
    if any(len(coord(t,'WE'))>6 for t in lons):
        lons=ticks(west,east,3)
    for lon in lons:
        xx=x+(lon-west)*MW/(east-west)
        b.line(xx,bottom,xx,bottom+3,TEXT,.65)
        b.line(xx,y,xx,y+2.5,FRAME,.56)
        b.text(xx,bottom+11,coord(lon,'WE'),9.7,TEXT,'center',fit=MW/max(3,len(lons))*.96)
        xs.append(xx)
    for lat in ticks(south,north,max(3,round(mh/45))):
        yy=y+(north-lat)*mh/(north-south)
        b.line(x-3,yy,x,yy,TEXT,.65)
        b.line(r-2.5,yy,r,yy,FRAME,.56)
        b.text(x-5,yy,coord(lat,'SN'),9.7,TEXT,'right',fit=45)
        ys.append(yy)
    if cfg['map_key']:
        b.g=key+' reference scale'
        scale_bar(b,x,bottom+31,extent)
    if style['marginal']:
        b.g=key+' profiles'
        profile(b,style,layer,x,y,mh,xs,ys,cfg['unit'],zh)


def legend(b,y,cfg,style):
    w=b.s['width']
    zh=cfg['language']=='zh'
    compact=w<725
    x0=103
    span=w-x0-(24 if compact else 307)
    h=12
    b.g='Common colour scale'
    b.text(14,y+h/2,cfg['variable']+' ('+cfg['unit']+')',10.5,INK,bold=True,fit=x0-21)
    colors,levels=style['colors'],style['levels']
    step=span/len(colors)
    for i,color in enumerate(colors):
        b.box(x0+i*step,y,step,h,color)
    b.box(x0,y,span,h,c=FRAME,lw=.45)
    # Discrete colour classes have equal swatch widths; label every break on uneven scales.
    even=np.allclose(np.diff(levels),levels[1]-levels[0])
    need=max(len(num(v)) for v in levels)*5.9+6
    stride=max(1,math.ceil(need/step)) if even else 1
    ids=[i for i in range(len(colors)) if i%stride==0 and (len(colors)-i)*step>=need*.87]
    ids.append(len(colors))
    for i,v in enumerate(levels):
        xx=x0+i*step
        b.line(xx,y+h,xx,y+h+2.6,FRAME,.55)
        if i in ids:
            b.text(xx,y+h+11,num(v),9.7,TEXT,'center',abs(v)<1e-14)
    b.g='Profile legend'
    x,line_y=(16,y+48) if compact else (x0+span+30,y+6)
    b.box(x,line_y-5,14,10,style['missing'])
    b.text(x+20,line_y,'缺测' if zh else 'No data',9.7,TEXT)
    if style['marginal']:
        x+=80
        b.line(x,line_y,x+23,line_y,LINE,1.5)
        b.text(x+30,line_y,'面积加权均值' if zh else 'Area-weighted mean',9.7,TEXT)
        if style['spread']:
            b.box(x,line_y+13,23,9,BAND)
            b.text(x+30,line_y+17.5,'均值 ± 1 个空间标准差' if zh else 'Mean ± 1 spatial SD',9.7,TEXT)


def design(cfg,items,style):
    extent,mh=viewport(cfg['polygon'],cfg)
    zh=cfg['language']=='zh'
    colw=MW+73+(GAP+SIDE if style['marginal'] else 0)
    cols=min(2,len(items))
    rows=(len(items)+cols-1)//cols
    width=cols*colw
    upper=TOP+GAP if style['marginal'] else 0
    keyspace=22 if cfg['map_key'] else 0
    step=upper+mh+67+keyspace
    bottom=67+upper+mh+(rows-1)*step+keyspace
    height=bottom+(127 if width<725 else 87)
    mm=cfg.get('width_mm',width*25.4/72)
    minsize=min(12.2,cfg.get('target_pt',0)*width*25.4/(72*mm))
    board=Board(width,height,minsize)
    title=cfg['title']
    if cfg.get('synthetic'):
        marker='示意' if zh else 'synthetic'
        if marker not in title.lower():
            title+=' ('+marker+')'
    board.text(15,18,title,15.2,INK,bold=True,fit=width-150 if cfg['period'] else width-35)
    board.text(width-16,18,cfg['period'],12,INK,'right',True,fit=110)
    board.line(14,34,width-15,34,'#AEBFC5',.72)
    for i,item in enumerate(items):
        panel(board,52+(i%cols)*colw,67+upper+i//cols*step,mh,extent,style,cfg,item,i)
    legend(board,bottom+42,cfg,style)
    return board.s,extent,mm
