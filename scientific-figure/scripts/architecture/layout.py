"""Plan native vector geometry for ordered, multi-input feature encoders."""
from .canvas import Canvas, INK, dark
from .model_spec import validate
from .planner import WIDTH, plan, distribute, flow
from .selector import select
from .routing import connect, into_fusion
from .glyphs import GREY, label, draw_node, draw_fusion, shape_text
from .detail import title, expanded, RULE

HEAD='#864360'
PITCH=254


def _tag(i):
    return chr(97+i)


def _hint(b):
    ns=b['nodes']
    conv=[n for n in ns if n['op']=='conv1d']
    enc=next((n for n in ns if n['op']=='encoder'),None)
    if conv:
        activations={n.get('activation') for n in conv}
        text='Conv1D'
        if len(activations)==1 and conv[0].get('activation'):
            text+=' + '+conv[0]['activation']
        kernels={n['kernel'] for n in conv}
        if len(kernels)==1:
            text+='     k = '+str(conv[0]['kernel'])
        return text+'     Strides '+', '.join(str(n['stride']) for n in conv)
    if enc:
        if sum(n['op']=='encoder' for n in ns)>1:
            return ''
        p=next((n for n in ns if n.get('shared') and n['op']=='linear'),None)
        return (f"Shared projection  {p['in_features']} → {p['out_features']}     " if p else '')+(
            f"{enc['count']} encoder layers" if enc['count']>1 else 'One encoder layer')
    mlp=next((n for n in ns if n['op']=='mlp'),None)
    if mlp:
        acts=set(mlp.get('activations',[]))
        return ('Linear + '+next(iter(acts)) if len(acts)==1 else 'MLP')+'     '+' → '.join(map(str,mlp['widths']))
    return ''


def _foot(n):
    op=n['op']
    if op=='select':
        return n['label']
    if op=='flatten':
        return 'Flatten'
    if op=='norm':
        return shape_text(n)
    if op=='mlp':
        return ' → '.join(map(str,n['widths']))
    if op=='input' and n.get('model_input_shape') and n['model_input_shape']!=n['shape']:
        src=' × '.join(map(str,n['model_input_shape']))
        if n.get('axes')==['variable','month']:
            src=src.replace(' × ', ' mo × ')
        return src+' → '+shape_text(n)
    if op=='input' and n.get('axes'):
        return ' × '.join(f'{v} {k}'+('s' if v!=1 and not k.endswith('s') else '')
                          for v,k in zip(n['shape'],n['axes']))
    return shape_text(n)


def _weights(n):
    return {'series':3.5,'conv_stack':1.1,'repeat_block':1.75,'matrix':1.65,'mlp':3.2,
            'tokens':1.9,'operator':1.6,'vector':.64}.get(n['component'],1)


def _branch(c,b,i,top,choices,color,*,detail_letter=None):
    """Pack a visual lane. The caption and glyph of every stage occupy the same slot."""
    left,right=26,1195
    y=top+143
    ns=b['nodes']
    if i:
        c.line([(24,top),(1211,top)],RULE,1.6)
    title(c,left,top+36,_tag(i),b.get('display_title',b['label']),496,dark(color,.22))
    hint=_hint(b)
    if hint:
        label(c,right,top+36,hint,664,25,GREY,False,'right')
    dense=any(n['op']=='mlp' for n in ns)
    # Expose the output vector as a second drawing of the terminal MLP state.
    terminal=ns[-1]['op']=='mlp' and len(ns[-1]['shape'])==1
    weights=[_weights(choices[n['id']]) for n in ns]
    if dense and ns[0]['op']=='input':
        weights[0]=3.7
    if ns[-1]['op']=='select':
        weights[-1]=1.55
    if terminal:
        weights.append(1.25)
    gap=40 if len(weights)<6 else 32
    widths=distribute(weights,right-left,gap,95)
    first_conv=next((n for n in ns if n['op']=='conv1d'),None)
    high=max([n['out_channels'] for n in ns if n['op']=='conv1d'] or [1])
    x=left
    previous=None
    for pos,n in enumerate(ns):
        key=n['id']
        a=choices[key]
        slot=widths[pos]
        cx=x+slot/2
        typ=a['component']
        w,h=slot-6,131
        caption=_foot(n)
        if typ=='conv_stack':
            w=min(w,60+82*n['shape'][-1]/first_conv['shape'][-1])
            h=91+52*n['shape'][0]/high
        elif typ=='vector':
            if n.get('role')=='static':
                w,h=slot-22,60
                if n.get('labels'):
                    caption='   '.join(n.get('short_labels',n['labels']))
            else:
                w=min(w,48 if n['op']=='flatten' else 60)
                if n['op']=='flatten':
                    caption=str(n['shape'][0])
                if n['op']=='linear':
                    caption='FC   '+str(n['shape'][0])
        elif typ=='mlp':
            w=min(410,w*.9)
            h=145
            caption=n['label']
        elif typ=='repeat_block':
            w=min(226,w)
            h=118
            caption=('See ('+detail_letter+')' if detail_letter and c.spec['architecture']['detail']==key else shape_text(n))
        elif typ=='matrix':
            h=min(117,w*n['shape'][0]/n['shape'][1])
            if n.get('role')=='soil':
                caption=shape_text(n)
        elif typ=='operator':
            w=min(w,182)
        elif typ=='series':
            h=134
        if len(ns)==1:
            w=min(w,395)
        draw_node(c,n,a,cx,y,w,h,color,b['id'])
        if previous:
            connect(c,previous,key,dark(color,.16),pair=(previous,key))
        if n['op']=='input' and n.get('role')=='static' and n.get('labels') and len(n['labels'])<=6:
            names=n.get('short_labels',n['labels'])
            for j,txt in enumerate(names):
                step=(w-min(w*.28,12))/len(names)
                label(c,cx-w/2+(j+.5)*step,top+218,txt,step-2,24.5,dark(color),True)
        elif n['op']=='select':
            label(c,cx,top+231,caption,slot+17,25,dark(color),True)
        else:
            label(c,cx,top+231,caption,slot+min(19,gap-6),25,dark(color),True)
        x+=slot+gap
        previous=key
    if terminal:
        n=ns[-1]
        slot=widths[-1]
        key='view_'+n['id']
        draw_node(c,{**n,'id':key,'op':'readout'},
                  dict(component='vector',mode='measured' if 'tensor' in n else 'schematic'),
                  x+slot/2,y,60,131,color,b['id'])
        connect(c,previous,key,dark(color,.16),role='view')
        label(c,x+slot/2,top+231,shape_text(n),slot,25,dark(color),True)
        previous=key
    return previous


def _joint(c,spec,choices,colors,groups,top,depth):
    n=len(groups)
    inputs=[b['nodes'][-1] for b in spec['branches']]
    head=spec['head']
    has_fusion=head[0]['op']=='concat'
    mid=top+143+(n-1)*PITCH/2
    head_color=HEAD
    x=1262
    c.line([(1223,top+11),(1223,top+depth-11)],RULE,1.6)
    title(c,1250,top+36,_tag(n),head[0]['label']+' and prediction' if has_fusion else 'Prediction',520,head_color)
    start=groups[0]
    if has_fusion:
        node=head[0]
        if len(node['shape'])!=1:
            raise ValueError('Only vector concatenation can be drawn automatically.')
        bar_height=(n-1)*PITCH/(1-(inputs[0]['shape'][0]+inputs[-1]['shape'][0])/(2*node['shape'][0]))
        bar_height=min(bar_height,depth-94)
        start=draw_fusion(c,node,inputs,colors,x,mid-bar_height/2,72,bar_height,True)
        into_fusion(c,groups,start,colors)
        origins={group:src['id'] for group,src in zip(groups,inputs)}
        for e in c.edges:
            if e.get('segment_of')==start:
                e['logical'][0]=origins[e['source']]
        if depth>=650:
            label(c,1566,top+129,'Concatenation',382,31,INK,True)
            if n<=3:
                for j,(src,col) in enumerate(zip(inputs,colors)):
                    shift=1566+(j-(n-1)*.5)*119
                    label(c,shift,top+177,shape_text(src),101,30,dark(col,.13),True)
                    if j:
                        label(c,shift-59.5,top+177,'+',32,27,GREY)
            else:
                label(c,1566,top+177,' + '.join(str(s['shape'][0]) for s in inputs),382,28,head_color,True)
            label(c,1566,top+220,f"{node['shape'][0]:,} features",382,26,GREY)
        else:
            label(c,1566,top+90,f"Concat   {node['shape'][0]:,} features",388,26,INK,True)
        head=head[1:]
    if not head:
        return
    if len(head)>3:
        raise ValueError('Use a combined MLP node for sequential layers in the prediction head.')
    left=1395 if has_fusion else 1290
    gap=40
    weights=[.15 if v['op']=='output' else 2 for v in head]
    slots=distribute(weights,1774-left,gap,53)
    x=left
    for n,slot in zip(head,slots):
        k=n['id']
        choice=choices[k]
        cy=mid if has_fusion else top+143
        height=180 if depth>=650 else 108
        draw_node(c,n,choice,x+slot/2,cy,slot-3,height,head_color,'head')
        connect(c,start,k,head_color,pair=(n['inputs'][0],k))
        if n['op']=='mlp':
            if has_fusion:
                label(c,x+slot/2,cy-height/2-36,n['label'],slot+20,27,INK,True)
            label(c,x+slot/2,cy+height/2+39,' → '.join(map(str,n['widths'][1:])),slot+26,26,INK,True)
        start=k
        x+=slot+gap
    last=head[-1]
    if last['op']=='output':
        output=last['label']
        unit=last.get('unit')
        if depth>=460:
            y=top+depth-(101 if depth>=650 else 74)
            label(c,1562,y,output,410,31,head_color,True)
            if unit:
                label(c,1562,y+44,unit.capitalize()+' output' if unit=='normalized' else unit,405,25,GREY)
        else:
            text=output+(' ('+unit+')' if unit else '')
            label(c,1508,top+282,text,516,25,head_color,True)


def _study(c,study,top):
    """Overview bands are supplied explicitly and may not introduce inference inputs."""
    pairs=[('Data sources','data'),('Preprocessing','preprocess')] if top==0 else [('Evaluation','evaluation')]
    for i,(title_text,k) in enumerate(pairs):
        y=top+94*i
        c.rect(15,y+9,1770,78,'#EFF5F8' if i==0 else '#F5F8F9')
        label(c,32,y+48,title_text,270,29,INK,True,'left')
        items=study[k]
        gap=1450/len(items)
        for j,text in enumerate(items):
            left=313+j*gap
            c.line([(left,y+22),(left,y+74)],RULE,1.5)
            label(c,left+gap/2,y+48,text,gap-21,25,GREY)



def _columns(c,spec,choices,colors,top,depth):
    """Follow each input down its own ordered column into a horizontal feature bar."""
    branches=spec['branches']
    span=1750/len(branches)
    sources=[]
    for i,(b,color) in enumerate(zip(branches,colors)):
        ns=b['nodes']
        left=25+span*i
        if i:
            c.line([(left,top+12),(left,top+depth-14)],RULE,1.5)
        title(c,left+17,top+35,_tag(i+(2 if c.spec['architecture']['detail'] else 0)),b['label'],span-30,dark(color,.22))
        pitch=(depth-63)/len(ns)
        prev=None
        for j,n in enumerate(ns):
            k=n['id']
            a=choices[k]
            cx=left+span*.283
            cy=top+63+(j+.5)*pitch
            h=min(pitch-39,245 if a['component']=='mlp' else 155)
            w=min(span*.465,320)
            if a['component']=='conv_stack':
                w=min(w,72+n['shape'][-1]*24)
            if a['component']=='vector':
                h=min(68,h)
            if a['component']=='matrix':
                w=min(w,h*2.1)
            if a['component']=='repeat_block':
                h=min(118,h)
            if a['component']=='operator':
                w=min(w,185)
            draw_node(c,n,a,cx,cy,w,h,color,b['id'],vertical=True)
            if prev:
                connect(c,prev,k,color,vertical=True,pair=(prev,k))
            prev=k
            lab='s = '+str(n.get('stride')) if n['op']=='conv1d' else ''
            if n['op']=='mlp':
                lab=' → '.join(map(str,n['widths']))
            elif n['op']!='conv1d':
                lab=shape_text(n)
            else:
                lab=shape_text(n)+'    '+lab
            cap=n['label']
            if k==c.spec['architecture']['detail']:
                cap='Layer detail (a)'
            elif n.get('model_input_shape') and n['model_input_shape']!=n['shape']:
                lab=' × '.join(map(str,n['model_input_shape']))+' → '+shape_text(n)
            if n.get('role')=='static' and n.get('labels'):
                cap='\n'.join(n['labels'])
                cy-=66
                label(c,left+span*.56,cy+31,cap,span*.428,25,dark(color),True,'left')
                cy+=125
                cap=''
            if cap:
                label(c,left+span*.56,cy-18,cap,span*.428,25,dark(color),True,'left')
            label(c,left+span*.56,cy+18,lab,span*.428,24.5,GREY,False,'left')
        sources.append(ns[-1])
    y=top+depth+73
    head=spec['head']
    many=head[0]['op']=='concat'
    prev=sources[0]['id']
    if many:
        prev=draw_fusion(c,head[0],sources,colors,53,y,1694,51,False)
        into_fusion(c,[n['id'] for n in sources],prev,colors,vertical=True)
        label(c,54,y+105,head[0]['label']+'    '+shape_text(head[0])+' features',570,31,HEAD,True,'left')
        label(c,54,y+157,' + '.join(shape_text(n) for n in sources),566,28,GREY,False,'left')
        head=head[1:]
    if len(head)>3:
        raise ValueError('Use a combined MLP node for sequential layers in the prediction head.')
    for idx,n in enumerate(head):
        k=n['id']
        cy=y+155+idx*143
        w=282 if n['op']=='mlp' else 233
        draw_node(c,n,choices[k],900,cy,w,127,HEAD,'head',vertical=True)
        connect(c,prev,k,HEAD,vertical=True,pair=(prev,k))
        prev=k
        if n['op']=='mlp':
            label(c,1185,cy-21,n['label'],550,29,HEAD,True,'left')
            label(c,1185,cy+22,' → '.join(map(str,n['widths'])),550,25,INK,False,'left')
        else:
            text=n['label']+(' ('+n['unit']+')' if n.get('unit') else '')
            label(c,1185,cy,text,565,27,HEAD,True,'left')


def compose(spec,layout='auto',references=()):
    """Build an editable Canvas and a serializable record of automatic decisions."""
    spec=validate(spec)
    decision=plan(spec,layout,references)
    choices=select(spec)
    branches=spec['branches']
    nodes=[n for b in branches for n in b['nodes']]+spec['head']
    if any(n.get('training_only') and n['op']!='dropout' for n in nodes):
        raise ValueError('Draw training-only paths separately from the inference graph.')
    encoders=[(n,b['id']) for b in branches for n in b['nodes'] if n['op']=='encoder']
    # Only one representative block is expanded. Repeated stacks retain their labels.
    focus=spec.get('detail_node')
    if focus and not any(n['id']==focus for n,_ in encoders):
        raise ValueError('detail_node must name a branch encoder')
    detail=next((v for v in encoders if v[0]['id']==focus),encoders[0] if encoders else None)
    ct=len(branches)
    colors=list(decision['colors'].values())
    schematic=any(a['mode']=='schematic' or a.get('detail_mode')=='schematic' for a in choices.values())
    which=decision['layout']
    bands=which=='bands'
    col=which=='backbone'
    depth=max(410,max(len(b['nodes']) for b in branches)*129+63) if col else max(ct*PITCH,318)
    top=271 if bands else 0
    detail_h=421 if detail else 0
    if col:
        depth=max(depth,520)
        head_count=len(spec['head'])-(ct>1)
        height=depth+detail_h+169+head_count*143
    else:
        height=top+depth+detail_h+(100 if bands else 0)
    if schematic:
        height+=52
    if height>5376:
        raise ValueError('Split this network into model and detail diagrams')
    c=Canvas(WIDTH,height,spec['model'])
    c.spec['architecture']=dict(layout=which,model=spec['model'],branches=[b['id'] for b in branches],
                                node_groups={n['id']:n['id'] for n in nodes},flow=flow(spec),
                                detail=detail[0]['id'] if detail else None)
    if bands:
        _study(c,spec['study'],0)
        label(c,31,226,spec['model'],1100,35,INK,True,'left')
        c.line([(25,264),(1775,264)],RULE,1.5)
    if col:
        if detail:
            expanded(c,detail[0],0,'a',decision['colors'][detail[1]])
            c.line([(22,detail_h),(1778,detail_h)],RULE,2)
        _columns(c,spec,choices,colors,detail_h,depth)
    else:
        groups=[]
        for i,(branch,color) in enumerate(zip(branches,colors)):
            ref=_tag(ct+1) if detail and branch['id']==detail[1] else None
            groups.append(_branch(c,branch,i,top+i*PITCH,choices,color,detail_letter=ref))
        _joint(c,spec,choices,colors,groups,top,depth)
        if detail:
            expanded(c,detail[0],top+depth+4,_tag(ct+1),decision['colors'][detail[1]])
        if bands:
            _study(c,spec['study'],top+depth+detail_h)
    if schematic:
        label(c,26,height-25,'Unshaded grids and solid segments show shapes only. No activation values are implied.',1735,24,GREY,False,'left')
    decision['nodes']=choices
    return c,decision
