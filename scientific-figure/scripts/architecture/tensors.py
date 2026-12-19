"""Vector representations of arrays. All positions include any visible projection."""
from collections import defaultdict
from math import sqrt, isfinite
from . import dims
from .canvas import mix, dark, WHITE, INK


def transpose(data):
    _rank(data,2)
    return [list(col) for col in zip(*data)]


def _rank(data,rank):
    s = dims.shape(data)
    if len(s)!=rank:
        raise ValueError(f"need rank {rank}, got {s}")
    return s


def pool(values,bins,mode="rms"):
    """Partition an ordered axis, with no dropping or duplication of values."""
    n, = _rank(values,1)
    if type(bins) is not int or bins<1 or mode not in ("mean","rms"):
        raise ValueError("pool expects positive bin count and mean or rms")
    k = min(n,bins)
    result = []
    for i in range(k):
        a = values[round(n*i/k):round(n*(i+1)/k)]
        result.append(sum(a)/len(a) if mode=="mean" else sqrt(sum(v*v for v in a)/len(a)))
    return result


def _domain(data,limits):
    if limits is not None:
        lo,hi = limits
        if not isfinite(lo) or not isfinite(hi) or hi<=lo:
            raise ValueError("limits require two increasing finite values")
    else:
        lo,hi = min(map(min,data)),max(map(max,data))
        if lo==hi:
            return (min(lo,0), max(hi,1))
    return lo,hi


def _grid(c,x,y,w,h,data,color,limits=None,gap=1.,cells=False):
    """Batch equal fills into native compound paths or use a rectangle per cell."""
    m,n = _rank(data,2)
    dx,dy = w/n,h/m
    if min(dx,dy)<=0 or gap<0:
        raise ValueError("invalid grid size")
    space = min(gap, .22*min(dx,dy))
    lo,hi = _domain(data, limits)
    palette = [mix(mix(color,WHITE,.93),dark(color,.26),i/15) for i in range(16)]
    paths = defaultdict(list)
    c.rect(x,y,w,h,WHITE)
    for i,row in enumerate(data):
        for j,v in enumerate(row):
            col = palette[round(15*max(0,min(1,(v-lo)/(hi-lo))))]
            u,t = x+j*dx+space/2,y+i*dy+space/2
            r,b = u+dx-space,t+dy-space
            if cells:
                c.rect(u,t,r-u,b-t,col)
            else:
                paths[col].append([(u,t),(r,t),(r,b),(u,b)])
    for col,parts in paths.items():
        c.paths(parts,col,col,.12)
    c.rect(x,y,w,h,"none",dark(color),1.25)


def matrix(c,key,x,y,w,h,data,color,limits=None,*,gap=1.,cells=False):
    s = _rank(data,2)
    limits = _domain(data,limits)
    with c.group(key,"matrix",shape=s,limits=limits,cells=cells):
        _grid(c,x,y,w,h,data,color,limits,gap,cells)
    return key


def _volume(c,x,y,w,h,data,color,dx=14,dy=10,limits=None,gap=1.,cells=False):
    if not 0<dx<w or not 0<dy<h:
        raise ValueError("projection must fit inside volume")
    u,t = x+w-dx,y+dy
    c.paths([[(x,t),(x+dx,y),(x+w,y),(u,t)]],mix(color,WHITE,.64),dark(color),1.35)
    c.paths([[(u,t),(x+w,y),(x+w,y+h-dy),(u,y+h)]],mix(color,WHITE,.12),dark(color),1.35)
    _grid(c,x,t,w-dx,h-dy,data,color,limits,gap,cells)


def volume(c,key,x,y,w,h,data,color,dx=14,dy=10,limits=None,*,gap=1.,cells=False):
    s = _rank(data,2)
    limits = _domain(data,limits)
    with c.group(key,"volume",shape=s,limits=limits,cells=cells):
        _volume(c,x,y,w,h,data,color,dx,dy,limits,gap,cells)
    return key


def tokens(c,key,x,y,w,h,data,color,bins=10,highlight=None,*,accent=INK,limits=None):
    rows,n = _rank(data,2)
    if highlight is not None and not (type(highlight) is int and 0<=highlight<rows):
        raise ValueError("invalid token index")
    view = [pool(row,bins) for row in data]
    limits = _domain(view,limits)
    dx,dy = min(w*.11,15),min(h*.07,10)
    with c.group(key,"tokens",shape=(rows,n),view=dims.shape(view),reduction="RMS",
                 highlight=highlight,limits=limits):
        _volume(c,x,y,w,h,view,color,dx,dy,limits)
        if highlight is not None:
            rh = (h-dy)/rows
            c.rect(x-1,y+dy+rh*highlight,w-dx+2,rh,"none",accent,3.2)
    return key


def series(c,key,x,y,w,h,data,colors,*,limits=None,lw=3.):
    """Aligned traces with independent min/max by default, or one shared domain."""
    rows,n = _rank(data,2)
    if n<2 or len(colors)!=rows:
        raise ValueError("need two or more steps and a color for each trace")
    ranges = [_domain([row],limits) for row in data]
    with c.group(key,"series",shape=(rows,n),limits=ranges):
        pitch = h/rows
        for i,(row,col,(lo,hi)) in enumerate(zip(data,colors,ranges)):
            base = y+pitch*(i+.89)
            c.line([(x,base),(x+w,base)],mix(col,WHITE,.58),1.2)
            pts = [(x+j*w/(n-1),base-.78*pitch*min(1,max(0,(v-lo)/(hi-lo))))
                   for j,v in enumerate(row)]
            c.line(pts,col,lw)
            c.dot(*pts[-1],lw*.92,col,"none")
    return key


def vector(c,key,x,y,w,h,values,color,bins=12,vertical=True,*,limits=None,mode="rms"):
    v = pool(values,bins,mode)
    view = [[q] for q in v] if vertical else [v]
    limits = _domain(view,limits)
    with c.group(key,"vector",shape=(len(values),),bins=len(v),vertical=vertical,
                 reduction=mode,limits=limits):
        _volume(c,x,y,w,h,view,color,min(w*.28,12),min(h*.25,8),limits,.9)
    return key


def fusion(c,key,x,y,w,h,arrays,colors,vertical=True,*,bins=48,merged=None):
    """Concatenate feature vectors. Segment size = number of features, never importance."""
    shapes = [_rank(v,1) for v in arrays]
    total, = dims.concat(shapes)
    if len(arrays)!=len(colors) or type(bins) is not int or bins<1:
        raise ValueError("one color per branch and positive bin count required")
    if merged is not None and [i for a in arrays for i in a]!=list(merged):
        raise ValueError("concatenation mismatch: order or values")
    segments = []
    offset = 0
    with c.group(key,"fusion",shape=(total,),axis=-1,reduction="RMS",segments=segments):
        for v,col in zip(arrays,colors):
            k = len(v)
            t = offset/total
            box = (x,y+t*h,w,k*h/total) if vertical else (x+t*w,y,k*w/total,h)
            vv = pool(v,max(1,round(k*bins/total)))
            view = [[q] for q in vv] if vertical else [vv]
            _grid(c,*box,view,col,gap=1.2)
            segments.append(dict(start=offset,length=k,color=col,box=box,
                                 limits=_domain(view,None),bins=len(vv)))
            offset += k
    return key


def attention_map(c,key,x,y,w,h,heads,color,index=0,limits=(0,1),*,probabilities=True):
    """A stack of heads, with just the selected matrix on the front."""
    count,q,k = _rank(heads,3)
    if type(index) is not int or not 0<=index<count:
        raise ValueError("head index out of bounds")
    if probabilities and any(abs(sum(row)-1)>1e-4 or min(row)<0
                             for head in heads for row in head):
        raise ValueError("attention probabilities must be nonnegative and sum to 1 per row")
    depth = min(count-1,7)
    step = min(5.,min(w,h)*.19/max(depth,1))
    shift = depth*step
    limits = _domain(heads[index],limits)
    with c.group(key,"attention_map",shape=(count,q,k),head=index,limits=limits,
                 probabilities=probabilities,visible_sheets=depth+1):
        for i in reversed(range(1,depth+1)):
            c.rect(x+i*step,y+shift-i*step,w-shift,h-shift,mix(color,WHITE,.82),dark(color),1.)
        _grid(c,x,y+shift,w-shift,h-shift,heads[index],color,limits,.55)
    return key
