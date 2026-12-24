"""One encoder expansion. Attention is an observed example, never invented."""
from .canvas import INK, WHITE, mix, dark
from .layers import residual_add, skip, operator
from .tensors import attention_map
from .routing import connect
from .glyphs import GREY, label, structure, shape_text

RULE='#AAC0CC'


def title(c,x,y,letter,text,width,col=INK):
    label(c,x,y,'('+letter+')  '+text,width,34,col,True,'left')


def expanded(c,enc,top,letter,color):
    """Height 418, width 1800. The two bypasses reflect pre/post norm explicitly."""
    key='inset_'+enc['id']+'_'
    heads,hd,ff=enc['heads'],enc['head_dim'],enc['ff_dim']
    shape=enc['shape']
    w=shape[-1]
    post=enc['post_norm']
    y=top+202
    if top>0:
        c.line([(22,top),(1778,top)],RULE,2)
    title(c,25,top+40,letter,'One encoder layer',580)
    sharing='Shared weights' if enc['shared'] else 'Layer-specific weights'
    if enc['count']==1:
        sharing='Single layer'
    label(c,1160,top+40,sharing+'   /   '+('Post-norm' if post else 'Pre-norm'),575,25,GREY,False,'right')
    c.line([(1187,top+20),(1187,top+397)],RULE,1.6)
    norm1,norm2=key+'ln1',key+'ln2'
    att,ffn=key+'mhsa',key+'ffn'
    a1,a2=key+'a1',key+'a2'
    start,end=key+'in',key+'out'
    for node,px,cap in ((start,63,'X'),(end,1130,'Y')):
        with c.group(node,'interface'):
            c.rect(px-33,y-36,66,72,'#F0F5F8',INK,2)
            label(c,px,y,cap,60,32,INK,True)
    a,b = (143,654) if post else (252,738)
    for node,px,name,sub in [(att,a,'Self-attention',f'{heads} heads × {hd}'),(ffn,b,'Feed-forward',f'{w} → {ff} → {w}')]:
        with c.group(node,'attention' if node==att else 'feed_forward'):
            c.rect(px,y-50,230,100,mix(color,WHITE,.87),color,2.2,5)
            label(c,px+115,y-18,name,218,27,dark(color),True)
            label(c,px+115,y+19,sub,218,25,INK)
    for node,px in ((norm1,511 if post else 135),(norm2,983 if post else 607)):
        operator(c,node,px,y-37,78,74,'LN','#9C721F',26)
    for node,px in ((a1,436 if post else 545),(a2,933 if post else 1017)):
        residual_add(c,node,px,y,shape,shape,22)
    if post:
        # Leave enough space after the second residual node for an arrowhead.
        order=[start,att,a1,norm1,ffn,a2,norm2,end]
    else:
        order=[start,norm1,att,a1,norm2,ffn,a2,end]
    for src,dst in zip(order,order[1:]):
        connect(c,src,dst,INK,role='detail',width=2.7)
    for src,dst,tag in ((start,a1,'skip1'),(norm1 if post else a1,a2,'skip2')):
        ek=skip(c,key+tag,src,dst,y-101,INK)
        c.items[ek]['role']='residual'
    label(c,25,top+307,'X, Y    '+shape_text(enc),365,26,INK,True,'left')
    label(c,25,top+361,'LN   Layer normalization',390,25,GREY,False,'left')
    label(c,430,top+307,'Q, K, V per head    '+str(shape[0])+' × '+str(hd),715,26,INK,True,'left')
    notes=[]
    if enc.get('activation'):
        notes.append(enc['activation'])
    if enc.get('dropout'):
        notes.append('Dropout '+str(enc['dropout'])+' during training')
    if notes:
        label(c,430,top+361,'    /    '.join(notes),710,25,GREY,False,'left')
    title(c,1219,top+40,chr(ord(letter)+1),'Attention weights',550)
    size=273
    x=1230
    idx=enc['head_index']
    if 'attention' in enc:
        heads_data=enc['attention']
        peak=max(map(max,heads_data[idx]))
        domain=enc.get('attention_limits',[0,max(.01,min(1,round(peak+.005,2)))])
        if domain[0]>min(map(min,heads_data[idx])) or domain[1]<peak:
            raise ValueError('Attention limits would clip values in the selected head')
        attention_map(c,key+'weights',x,top+84,size,size,heads_data,color,idx,domain)
        label(c,1530,top+123,'Layer '+str(enc['attention_layer']),224,27,INK,True,'left')
        label(c,1530,top+166,'Head '+str(idx+1)+' of '+str(heads),231,26,GREY,False,'left')
        label(c,1530,top+223,'Rows   queries',233,25,GREY,False,'left')
        label(c,1530,top+261,'Cols    keys',233,25,GREY,False,'left')
        for i in range(16):
            col=mix(mix(color,WHITE,.93),dark(color,.26),i/15)
            c.rect(1530+14*i,top+300,14,20,col)
        label(c,1530,top+349,f'{domain[0]:g}',95,24,INK,False,'left')
        label(c,1754,top+349,f'{domain[1]:g}',110,24,INK,False,'right')
    else:
        structure(c,key+'weights',x,top+84,size,size,color,[shape[0]]*2,'attention_map')
        label(c,1530,top+164,'Schematic',240,27,INK,True,'left')
        label(c,1530,top+213,f'{heads} heads',240,26,GREY,False,'left')
    label(c,x+size/2,top+384,f'{shape[0]} × {shape[0]}',290,25,INK,True)
