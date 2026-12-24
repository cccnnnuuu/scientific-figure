"""Draw one semantic node. Texture always comes from a supplied tensor."""
from .canvas import INK, WHITE, mix, dark
from .layers import mlp, operator, repeat_block
from .tensors import matrix, tokens, vector, pool, transpose, fusion, _volume

GREY = '#455D70'
INK_BLUE = '#18334B'


def shape_text(n):
    return ' × '.join(str(v) for v in n['shape'])


def label(c,x,y,s,w,sz=26,col=INK,bold=False,align='center'):
    return c.text(x,y,str(s),sz,col,bold,width=w,align=align)


def structure(c,key,x,y,w,h,color,shape,kind='schematic'):
    """A uniform wireframe shows axes without fabricated activation magnitudes."""
    m,n=(min(9,shape[0]),min(12,shape[-1])) if len(shape)>1 else (min(12,shape[0]),1)
    if len(shape)==1 and w>h:
        m,n=n,m
    dx=min(w*.18,15)
    dy=min(h*.13,10)
    with c.group(key,kind,shape=shape,schematic=True):
        c.paths([[(x,y+dy),(x+dx,y),(x+w,y),(x+w-dx,y+dy)]],mix(color,WHITE,.7),dark(color),1.5)
        c.paths([[(x+w-dx,y+dy),(x+w,y),(x+w,y+h-dy),(x+w-dx,y+h)]],mix(color,WHITE,.25),dark(color),1.5)
        c.rect(x,y+dy,w-dx,h-dy,mix(color,WHITE,.87),dark(color),1.6)
        for i in range(1,n):
            u=x+(w-dx)*i/n
            c.line([(u,y+dy),(u,y+h)],WHITE,1.6)
        for i in range(1,m):
            v=y+dy+(h-dy)*i/m
            c.line([(x,v),(x+w-dx,v)],WHITE,1.6)


def traces(c,node,x,y,w,h,color):
    a=node['tensor']
    names=node.get('labels') or []
    # Use explicit row indices for a subset. No inference from the names of the data.
    idx=node.get('display_rows') or sorted({0,min(len(a)-1,len(a)//3),len(a)-1})
    if len(idx)>4 or not all(type(i)==int and 0<=i<len(a) for i in idx):
        raise ValueError('display_rows must contain 1–4 valid series indices')
    lh=h/len(idx)
    offset=min(95,.39*w) if names else 0
    left=x+offset
    with c.group(node['id'],'series',shape=node['shape'],rows=idx,scale='per-row range'):
        for r,i in enumerate(idx):
            data=a[i]
            lo,hi=min(data),max(data)
            if names:
                label(c,x,y+(r+.5)*lh,names[i],offset-7,24.5,dark(color),True,'left')
            bottom=y+(r+.89)*lh
            c.line([(left,bottom),(x+w,bottom)],mix(color,WHITE,.58),1.3)
            coords=[(left+(w-offset-3)*j/(len(data)-1),bottom-.77*lh*((v-lo)/(hi-lo) if hi>lo else .5))
                    for j,v in enumerate(data)]
            c.line(coords,color,3.8)
            c.dot(*coords[-1],3.2,color,'none')


def draw_node(c,n,choice,cx,cy,width,height,color,branch,*,vertical=False):
    """All dimensions are local drawing units. Nodes remain native, single-level groups."""
    key=n['id']
    component=choice['component']
    shape=n['shape']
    x,y=cx-width/2,cy-height/2
    a=n.get('tensor')
    if component=='repeat_block':
        repeat_block(c,key,x,y,width,height,'Encoder',n['count'],color,shared=n['shared'],size=27)
    elif component=='operator':
        title=n.get('short') or n['label'].replace('Final LayerNorm','Final LN')
        operator(c,key,x,cy-min(height/2,31),width,min(height,62),title,color,25)
    elif component=='mlp':
        mlp(c,key,x,y,width,height,n['widths'],color,max_nodes=5,radius=10.5,vertical=vertical)
    elif n['op']=='output' and shape==[1]:
        with c.group(key,'scalar',shape=[1]):
            c.dot(cx,cy, min(23,width*.43,height*.44),mix(color,WHITE,.88),color,2.4)
            label(c,cx,cy,'ŷ',min(width,38),29,color,True)
    elif a is None:
        structure(c,key,x,y,width,height,color,shape,component)
    elif component=='series':
        traces(c,n,x,y,width,height,color)
    elif component=='matrix':
        matrix(c,key,x,y,width,height,a,color,limits=n.get('limits'),gap=1.5)
    elif component=='tokens':
        tokens(c,key,x,y,width,height,a,color,bins=11,highlight=n.get('highlight_index'))
    elif component=='conv_stack':
        # The row/column planner already routes the individual stages, so a
        # single stage is drawn with the same channel reduction as conv_stack.
        bins=min(shape[0],10)
        view=transpose([pool(row,bins) for row in transpose(a)])
        with c.group(key,'conv1d',shape=shape,view=[bins,shape[1]],reduction='RMS',
                     stride=n.get('stride',1),kernel=n.get('kernel',3)):
            _volume(c,x,y,width,height,view,color,min(21,width*.19),min(15,height*.19),gap=1.3)
    elif component=='vector':
        vector(c,key,x,y,width,height,a,color,bins=14,vertical=height>width,
               limits=n.get('limits'),mode='mean' if n['op']=='input' else 'rms')
    else:
        raise ValueError('Unsupported component '+component)
    c.spec['components'][key].update(op=n['op'],branch=branch,mode=choice['mode'],
                                      visual=component,shape=shape)
    return key


def draw_fusion(c,n,sources,colors,x,y,w,h,vertical):
    """Length denotes dimensionality. Fall back to solid segments when values are absent."""
    key=n['id']
    if len(n['shape'])!=1:
        raise ValueError('Automatic fusion drawing requires vector inputs. Specify a projection or custom layout for matrices.')
    if 'tensor' in n:
        arrays=[]
        for s in sources:
            k=sum(len(t) for t in arrays)
            arrays.append(n['tensor'][k:k+s['shape'][0]])
        fusion(c,key,x,y,w,h,arrays,colors,vertical,bins=54,merged=n['tensor'])
        mode='measured'
    else:
        offset,total=0,n['shape'][0]
        segments=[]
        with c.group(key,'fusion',segments=segments,shape=n['shape'],schematic=True):
            for s,color in zip(sources,colors):
                k=s['shape'][0]
                box=(x,y+offset*h/total,w,k*h/total) if vertical else (x+offset*w/total,y,k*w/total,h)
                segments.append(dict(length=k,start=offset,color=color,box=box))
                c.rect(*box,mix(color,WHITE,.2),dark(color),1.5)
                offset+=k
        mode='schematic'
    c.spec['components'][key].update(op='concat',branch='head',mode=mode,visual='fusion',
                                     axis_with_batch=n['axis_with_batch'])
    return key
