"""Produce editable static views for files without an embedded workbook."""
import math
from chart_model import (COLORS, DEFAULT_DENSITY, density_counts, heading,
                         regression, serial, validate)


def _density_key(n,default_font):
    """Place an editable color scale below the plot in every format."""
    c=n["chart"]
    den=c["density"]
    inks=den.get("colors",DEFAULT_DENSITY)
    fs=c.get("font_size",16)
    font=c.get("font",default_font)
    height=2.1*fs
    n=dict(n,h=n["h"]-height)
    x,y,w=n["x"],n["y"]+n["h"],n["w"]
    key=n["id"]+"__scale"
    members=[]
    def add(suffix,kind,xx,yy,ww,hh,**props):
        members.append(dict(id=key+suffix,kind=kind,x=xx,y=yy,w=ww,h=hh,**props))
    add("_base","rect",x,y,w,height,fill=c.get("background","#FFFFFF"))
    swatch=w*.9/len(inks)
    for i,color in enumerate(inks):
        add("_c"+str(i),"rect",x+w*.05+swatch*i,y+fs*.2,swatch,fs*.45,fill=color)
    for suffix,label,left,align in [
        ("_low",f'n ≤ {den["step"]}',.05,"left"),
        ("_high",f'n > {(len(inks)-1)*den["step"]}',.52,"right")]:
        add(suffix,"text",x+w*left,y+fs*.78,w*.43,fs*1.15,text=label,align=align,
            size=fs*.85,font=font,color=c.get("ink","#193449"),lock_size=True)
    members.append(dict(id=key,kind="rect",x=x,y=y,w=w,h=height,
                        members=[s["id"] for s in members]))
    return n,members


def expand(scene):
    nodes=[]
    for n in scene["nodes"]:
        if "chart" not in n and n["kind"]!="chart":
            nodes.append(n)
            continue
        chart=validate(n.get("chart"))
        extra=[]
        if n["kind"]=="chart":
            if "box" in chart or n.get("members"):
                raise ValueError("A chart node already defines its own bounding box")
            if "density" in chart:
                n,extra=_density_key(n,scene.get("font","Microsoft YaHei"))
                # Keep the lower port below the key, not through the labels.
                for e in scene["edges"]:
                    for endpoint,side in (("source","exit"),("target","entry")):
                        if e[endpoint]==n["id"] and e[side]=="B":
                            e[endpoint]=extra[-1]["id"]
            children=snapshot(n,scene.get("font","Microsoft YaHei"))
            nodes.extend(children)
            n=dict(n,kind="rect",fill="none",stroke="none",members=[s["id"]for s in children])
        if n["kind"]!="rect" or not n.get("members"):
            raise ValueError("Attach chart to a transparent group or use kind=chart")
        if "box" in chart:
            x,y,w,h=chart["box"]
            if x+w>scene["width"]+.01 or y+h>scene["height"]+.01:
                raise ValueError("Chart outside slide: "+n["id"])
            if any(n["id"]in (e["source"],e["target"])for e in scene["edges"]):
                raise ValueError("Use a matching chart and vector box for connected charts")
        nodes.append(n)
        nodes.extend(extra)
    scene["nodes"]=nodes


def _scale(nums,opt,zero=False):
    lo,hi=min(nums),max(nums)
    if zero:lo,hi=min(lo,0),max(hi,0)
    lo=opt.get("min",lo)
    hi=opt.get("max",hi)
    if lo==hi:
        pad=max(1,abs(lo)*.1)
        if "min" not in opt:lo-=pad
        if "max" not in opt:hi+=pad
    if hi<=lo:raise ValueError("No visible chart range")
    base=10**math.floor(math.log10((hi-lo)/5))
    step=opt.get("step",next(q*base for q in (1,2,2.5,5,10) if q*base>=(hi-lo)/5))
    if "min" not in opt:lo=math.floor(lo/step)*step
    if "max" not in opt:hi=math.ceil(hi/step)*step
    count=math.floor((hi-lo)/step+1e-7)+1
    if count>250:raise ValueError("Too many axis ticks. Increase the tick interval.")
    return lo,hi,[lo+i*step for i in range(count)]


def _label(v,ax):
    fmt=ax.get("format","General")
    if fmt.endswith("%"):v=v*100
    if abs(v)<1e-12:v=0
    if fmt.strip("%").replace("0","").strip(".")=="":
        result=f"{v:.{len(fmt.strip('%').partition('.')[2])}f}"
    else:
        result=f"{v:g}"
    return result+("%" if fmt.endswith("%") else "")


def _x_positions(c,axis,fs,w):
    if c["type"]=="scatter":
        low,high,ticks=_scale([x for s in c["series"]for x in s["x_values"]],axis)
        return None,low,high,[(v,_label(v,axis))for v in ticks]
    cats=c["categories"]
    n=len(cats)
    if not c.get("date_axis"):
        step=int(axis.get("step",max(1,math.ceil(n*4.5*fs/w))))
        x=list(range(n))
        pad=.5 if c["type"]=="column" or n==1 else 0
        return x,-pad,n-1+pad,[(i,str(cats[i]))for i in x[::step]]
    from datetime import date,timedelta
    from calendar import monthrange
    unit=axis.get("time_unit","months")
    def position(d):
        if unit=="days":return serial(d.isoformat())
        if unit=="years":return d.year
        return d.year*12+d.month-1
    start=date.fromisoformat(axis.get("min",cats[0]))
    end=date.fromisoformat(axis.get("max",cats[-1]))
    low,high=position(start),position(end)
    step=int(axis.get("step",max(1,math.ceil((high-low)*5*fs/w))))
    fmt=axis.get("format","yyyy").lower().replace("yyyy","%Y").replace("mm","%m").replace("dd","%d")
    if high<=low:raise ValueError("Use a finer date axis for this interval")
    if (high-low)/step>250:raise ValueError("Too many date ticks")
    ticks=[]
    for value in range(low,high+1,step):
        if unit=="days":
            d=start+timedelta(days=value-low)
        elif unit=="years":
            d=date(value,1,1)
        else:
            yr,m=divmod(value,12)
            d=date(yr,m+1,min(start.day,monthrange(yr,m+1)[1]))
        ticks.append((value,d.strftime(fmt)))
    return [position(date.fromisoformat(v))for v in cats],low,high,ticks


def snapshot(n,default_font):
    """Shared native data, vector axes, lines, density bands, bars, trend and markers."""
    c=n["chart"]
    x,y,w,h=(n[a]for a in ("x","y","w","h"))
    kind=c["type"]
    series=c["series"]
    font=c.get("font",default_font)
    fs=c.get("font_size",16)
    ts=c.get("title_size",1.12*fs)
    fg=c.get("ink","#193449")
    grid=c.get("grid_color","#CFDCE6")
    line_width=c.get("axis_lw",1.55)
    a,b=c.get("x_axis",{}),c.get("y_axis",{})
    title=heading(c)
    names=c.get("legend",len(series)>1)
    children=[]

    def add(shape,xx,yy,ww,hh,**kwargs):
        children.append(dict(id=f"{n['id']}__{len(children)}",kind=shape,
                             x=xx,y=yy,w=ww,h=hh,**kwargs))

    def label(txt,xx,yy,ww,size=fs,bold=False,align="center",color=fg):
        hh=size*1.25*(txt.count("\n")+1)
        add("text",xx,yy-hh/2,ww,hh,text=txt,size=size,color=color,font=font,bold=bold,align=align,lock_size=True)

    def path(parts,color,lw=0,dash=False):
        if parts:
            add("path",x,y,w,h,parts=parts,stroke=color if lw else "none",lw=lw,
                fill="none" if lw else color,closed=not lw,dash=dash)

    def ink(i):return series[i].get("color",COLORS[i%len(COLORS)])

    add("rect",x,y,w,h,fill=c.get("background","#FFFFFF"))
    yt=y+fs*.35
    if title:
        th=ts*1.25*(title.count("\n")+1)
        label(title,x,yt+th/2,w,ts,True)
        yt+=th+fs*.22
    if names:
        slot=(w-2*fs)/len(series)
        for i,s in enumerate(series):
            xx=x+fs+i*slot
            path([[(xx,yt+fs*.75),(xx+fs,yt+fs*.75)]],ink(i),3)
            label(s["name"],xx+1.3*fs,yt+.75*fs,slot-1.3*fs,align="left")
        yt+=fs*1.55
    if b.get("title"):
        label(b["title"],x+fs*.5,yt+fs*.75,w-fs,align="left")
        yt+=fs*1.4
    if c.get("density"):
        den=c["density"]
        colors=den.get("colors",DEFAULT_DENSITY)


    right=x+w-2.05*fs
    left=x+4*fs
    top=yt+fs*.72
    bottom=y+h-(3.3 if a.get("title") else 1.95)*fs
    if right-left<4*fs or bottom-top<2.4*fs:
        raise ValueError(n["id"]+": enlarge the chart panel or simplify its labels")
    labels,xmin,xmax,xt=_x_positions(c,a,fs,right-left)
    ymin,ymax,yticks=_scale([v for s in series for v in s["values"] if v is not None],b,kind=="column")
    def X(v):return left+(v-xmin)/(xmax-xmin)*(right-left)
    def Y(v):return bottom-(v-ymin)/(ymax-ymin)*(bottom-top)
    def point(xx,yy):return X(xx),Y(yy)
    lines=[]
    for v in yticks:
        if b.get("grid",True):lines.append([(left,Y(v)),(right,Y(v))])
        label(_label(v,b),x,Y(v),left-x-.4*fs,align="right")
    for v,text in xt:
        if a.get("grid",kind=="scatter"):lines.append([(X(v),top),(X(v),bottom)])
        slot=min((right-left)/max(1,len(xt)-1),2*(X(v)-x),2*(x+w-X(v)))
        label(text,X(v)-slot/2,bottom+fs,slot)
    if a.get("title"):label(a["title"],x,y+h-.86*fs,w)
    path(lines,grid,c.get("grid_lw",1),True)
    path([[(left,top),(left,bottom),(right,bottom)]],fg,line_width)

    def line(parts,a1,b1,a2,b2):
        # Clip data segments to fixed axes, without inventing points across gaps.
        t0,t1=0.,1.
        for u,v,p,q in ((a1,a2,xmin,xmax),(b1,b2,ymin,ymax)):
            if u==v:
                if not p<=u<=q:return
            else:
                l,r=sorted(((p-u)/(v-u),(q-u)/(v-u)))
                t0,t1=max(t0,l),min(t1,r)
        if t1<=t0:return
        p,q=[point(a1+(a2-a1)*t,b1+(b2-b1)*t) for t in (t0,t1)]
        if parts and parts[-1][-1]==p:parts[-1].append(q)
        else:parts.append([p,q])

    def mark(xx,yy,kind,r):
        k={"circle":14,"triangle":3,"diamond":4,"square":4}[kind]
        theta=math.pi/4 if kind=="square" else 0
        return [(xx+r*math.sin(theta+i*math.tau/k),yy-r*math.cos(theta+i*math.tau/k))
                for i in range(k)]

    if c.get("density"):
        counts=density_counts(c)
    for i,s in enumerate(series):
        xs=s.get("x_values",labels)
        ys=s["values"]
        marks={}
        parts=[]
        data=[]
        for j,(u,v) in enumerate(zip(xs,ys)):
            if v is None:continue
            data.append((u,v))
            if kind=="column":
                width=(right-left)*.74/len(series)/len(xs)
                base=max(ymin,min(ymax,0))
                z=max(ymin,min(ymax,v))
                if z!=base:
                    add("rect",X(u)+(i-len(series)/2)*width,Y(max(base,z)),width,
                        abs(Y(z)-Y(base)),fill=ink(i))
                continue
            if j and (kind=="line" or s.get("connect")) and ys[j-1] is not None:
                line(parts,xs[j-1],ys[j-1],u,v)
            if not (xmin<=u<=xmax and ymin<=v<=ymax):continue
            symbol=s.get("marker","circle" if kind=="scatter" else "none")
            size,color=s.get("marker_size",6),ink(i)
            if c.get("density"):
                color=colors[min(len(colors),math.ceil(counts[j]/den["step"]))-1]
                symbol="circle"
            if j==s.get("highlight"):
                symbol,size,color="circle",s.get("highlight_size",12),s.get("highlight_color","#B54723")
            if symbol!="none":
                marks.setdefault(color,[]).append(mark(*point(u,v),symbol,size/2))
        path(parts,ink(i),s.get("lw",2.5),s.get("dash",False))
        for color in colors if c.get("density") else marks:path(marks.get(color),color)
        if s.get("trendline"):
            parts=[]
            a1,a2=min(k[0]for k in data),max(k[0]for k in data)
            coef,offset=regression(*zip(*data))
            line(parts,a1,coef*a1+offset,a2,coef*a2+offset)
            path(parts,s.get("trend_color","#B54723"),s.get("trend_lw",2.5),True)
    if c.get("identity"):
        parts=[]
        line(parts,xmin,xmin,xmax,xmax)
        path(parts,c.get("identity_color","#182331"),c.get("identity_lw",1.25))
    return children
