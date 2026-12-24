"""Composable operators, neural projections and verified Conv1d stages."""
from .canvas import dark, mix, INK, WHITE
from .tensors import _volume, pool, transpose, _domain
from . import dims


def operator(c,key,x,y,w,h,text,color,size=23):
    with c.group(key,"operator",label=text):
        c.rect(x,y,w,h,mix(color,WHITE,.89),dark(color),1.8,7)
        c.text(x+w/2,y+h/2,text,size,dark(color,.45),True,w-9)
    return key


def repeat_block(c,key,x,y,w,h,label,count,color,*,shared=False,size=23):
    """An index and up to four sheets show a repeated module, not a tensor."""
    if type(count) is not int or count<1:
        raise ValueError("repeat count must be positive")
    n = min(4,count)
    d = min(9,w*.14/n,h*.18/n)
    fw,fh = w-(n-1)*d,h-(n-1)*d
    with c.group(key,"repeat_block",count=count,shared=shared,label=label):
        for i in reversed(range(n)):
            c.rect(x+i*d,y+(n-1-i)*d,fw,fh,
                   mix(color,WHITE,.55+i*.09) if i else mix(color,WHITE,.9),dark(color),1.8,5)
        c.text(x+fw/2,y+h-fh*.66,label,size,dark(color),True,fw-8)
        c.text(x+fw/2,y+h-fh*.30,"× "+str(count),size+3,dark(color),True,fw-8)
    return key


def skip(c,key,source,addition,track,color=INK,*,below=False):
    """An orthogonal bypass to a horizontal chain's residual addition."""
    side = "B" if below else "T"
    x,a = c.port(source,side)
    y,b = c.port(addition,side)
    if (below and track<=max(a,b)) or (not below and track>=min(a,b)):
        raise ValueError("track must clear the two ports")
    return c.link(source,addition,color,2.5,[(x,track),(y,track)],
                  start=side,end=side,key=key)


def residual_add(c,key,x,y,a,b,r=18,color=INK):
    s = dims.residual(a,b)
    with c.group(key,"residual_add",shape=s):
        c.dot(x,y,r,WHITE,color,2.5)
        d = r*.55
        c.paths([[(x-d,y),(x+d,y)],[(x,y-d),(x,y+d)]],"none",color,3,False)
    return key


def mlp(c,key,x,y,w,h,widths,color,max_nodes=8,*,radius=9,vertical=False):
    """Dense connections between a representative number of neurons per layer."""
    if len(widths)<2 or type(max_nodes) is not int or max_nodes<2:
        raise ValueError("at least two columns and max_nodes >= 2 required")
    dims.flatten(widths)
    counts = [min(k,max_nodes) for k in widths]
    across,along=(w,h) if vertical else (h,w)
    r = min(radius,across/(2.6*max(counts)),along/(3*len(widths)))
    if r<=0:
        raise ValueError("invalid MLP size")
    columns = []
    with c.group(key,"mlp",widths=list(widths),visible=counts,schematic=True):
        for i,n in enumerate(counts):
            t = r+(along-2*r)*i/(len(widths)-1)
            step = (across-2*r)/max(1,max(counts)-1)
            positions=[across/2+(j-(n-1)/2)*step for j in range(n)]
            columns.append([(x+p,y+t) if vertical else (x+t,y+p) for p in positions])
        for a,b in zip(columns,columns[1:]):
            c.paths([[p,q] for p in a for q in b],"none",mix(color,WHITE,.44),1.35,False)
        for i,col in enumerate(columns):
            for px,py in col:
                c.dot(px,py,r,mix(color,WHITE,.6-.5*i/(len(widths)-1)),dark(color),1.5)
    return key


def conv_stack(c,key,x,cy,w,h,data,stages,color,*,channels_shown=10,labels=True,
               label_size=21, min_width=.52):
    """Draw one C × L input and verified Conv1d outputs across w, centered at cy.
    Each stage is (dict(out_channels=..., kernel=..., ...), activation_C_by_L).
    Returns component IDs. Unlike a volume, each stage is separately movable.
    """
    if not stages or not 0<min_width<=1:
        raise ValueError("supply Conv1d stages and valid min_width")
    current = dims.shape(data)
    items = [(current,data,None)]
    for cfg,activation in stages:
        expected = dims.conv1d(current,**cfg)
        current = dims.shape(activation)
        if current!=expected:
            raise ValueError(f"{key}: expected {expected}, got {current}")
        items.append((current,activation,cfg))
    # Horizontal = depth/sequence position. Vertical = ordered channel bins.
    longest = max(s[1] for s,_,_ in items)
    widest = max(s[0] for s,_,_ in items)
    depth = min(w/len(items)*.12,h*.14)
    face = (w*.68-len(items)*depth)/sum(max(min_width,s[1]/longest) for s,_,_ in items)
    gap = .32*w/(len(items)-1)
    ids = []
    for i,((n,length),a,cfg) in enumerate(items):
        tw = face*max(min_width,length/longest)+depth
        th = h*(.61+.39*(n/widest)**.48)
        mat = transpose([pool(row,channels_shown,"rms" if n>channels_shown else "mean")
                         for row in transpose(a)])
        name = f"{key}_{i}"
        with c.group(name,"conv1d" if cfg else "conv_input",shape=(n,length),conv=cfg,
                     view=dims.shape(mat),limits=_domain(mat,None),
                     reduction="RMS" if n>channels_shown else "none"):
            _volume(c,x,cy-th/2,tw,th,mat,color,depth,depth*.7)
        if ids:
            c.link(ids[-1],name,dark(color),2.8)
            if labels:
                c.text(x-gap/2,cy-25,"s="+str(cfg.get("stride",1)),label_size-2,
                       dark(color),True,gap-2)
        if labels:
            center = x+tw/2
            label_w = min(tw+gap*.62,2*center,2*(c.spec["width"]-center))
            c.text(center,cy+h/2+23,f"{n} × {length}",label_size,INK,True,label_w)
        x += tw+gap
        ids.append(name)
    return ids
