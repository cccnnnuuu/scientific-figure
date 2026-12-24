"""Orthogonal routes for the row/column plans, with native connector endpoints."""
from .canvas import WIRE


def connect(c, source, target, color=WIRE, *, vertical=False, role='forward', pair=None, width=3):
    start,end = ('B','T') if vertical else ('R','L')
    def point(item,port):
        return c.port(item,port) if isinstance(item,str) else item
    a,b=point(source,start),point(target,end)
    dim = 1 if vertical else 0
    if b[dim] <= a[dim]+.05:
        raise ValueError(f'No clearance for {source} -> {target}')
    via = []
    if abs(a[1-dim]-b[1-dim])>1:
        mid = (a[dim]+b[dim])/2
        via = [(a[0],mid),(b[0],mid)] if vertical else [(mid,a[1]),(mid,b[1])]
    edge = c.link(source,target,color,width,via,start=start,end=end)
    c.items[edge]['role']=role
    if pair:
        c.items[edge]['logical']=list(pair)
    return edge


def into_fusion(c, groups, fusion, colors, *, vertical=False):
    """Each incoming wire ends on the correct segment, never on a common ambiguous dot."""
    segments=c.spec['components'][fusion]['segments']
    if len(groups)!=len(segments):
        raise ValueError('Fusion inputs do not match segments')
    for group,segment,color in zip(groups,segments,colors):
        x,y,w,h=segment['box']
        start=c.port(group,'B' if vertical else 'R')
        # Straight when already inside the correct segment, otherwise route to its center.
        if vertical:
            end=(start[0] if x+5<=start[0]<=x+w-5 else x+w/2, y)
        else:
            end=(x,start[1] if y+5<=start[1]<=y+h-5 else y+h/2)
        edge=connect(c,group,end,color,vertical=vertical,pair=(group,fusion))
        c.items[edge]['segment_of']=fusion
