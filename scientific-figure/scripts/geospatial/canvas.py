"""A shared point-coordinate canvas for publication and editable diagrams."""
from pathlib import Path
import os
import re
import numpy as np
import matplotlib as mpl
import matplotlib.pyplot as plt
from matplotlib import font_manager as fm
from matplotlib.path import Path as MPath
from matplotlib.patches import PathPatch
from matplotlib.transforms import Affine2D
from matplotlib.textpath import TextToPath
from PIL import Image
from .layers import pj
from .editable import edit

INK, TEXT, FRAME = '#172D3A','#364F5D','#879AA2'


def fonts():
    available={f.name for f in fm.fontManager.ttflist}
    custom=None
    for key in ('FLOW_FONT','FLOW_FONT_BOLD'):
        if not os.environ.get(key):
            continue
        path=Path(os.environ[key]).expanduser()
        fm.fontManager.addfont(str(path))
        family=fm.FontProperties(fname=str(path)).get_name()
        custom=custom or family
    def first(options):
        return custom or next((v for v in options if v in available),None)
    return (first(['Arial','Liberation Sans','DejaVu Sans']),
            first(['Microsoft YaHei','Noto Sans CJK SC','Source Han Sans SC','PingFang SC','SimHei']))


class Board:
    def __init__(self,width,height,minsize=0):
        self.s=dict(width=width,height=height,items=[])
        self.g='Title'
        self.minsize=minsize
        self.en,self.zh=fonts()
        self.measurer=TextToPath()

    def path(self,ps,fill=None,stroke=None,lw=0,closed=False):
        paths=[np.round(np.asarray(p,dtype=float),5).tolist() for p in ps if len(p)>1]
        if not paths:
            return
        self.s['items'].append(dict(type='path',group=self.g,paths=paths,closed=closed,
                                    fill=fill,stroke=stroke,lw=lw))

    def line(self,x,y,x2,y2,c=FRAME,w=.55):
        self.path([[(x,y),(x2,y2)]],stroke=c,lw=w)

    def box(self,x,y,w,h,fill=None,c=None,lw=.55):
        self.path([[(x,y),(x+w,y),(x+w,y+h),(x,y+h),(x,y)]],fill,c,lw if c else 0,True)

    def text(self,x,y,s,size=10,c=INK,align='left',bold=False,fit=None):
        if not s:
            return
        font=self.zh if re.search(r'[\u3000-\u9fff\uff00-\uffef]',s) else self.en
        if not font:
            raise ValueError('Set FLOW_FONT and FLOW_FONT_BOLD to fonts covering your language.')
        size=max(float(size),self.minsize)
        if fit:
            prop=fm.FontProperties(family=font,size=size,weight='bold' if bold else 'normal')
            w=self.measurer.get_text_width_height_descent(s,prop,ismath=False)[0]
            if w>fit:
                size*=fit/w
                if size < 7:
                    raise ValueError(f'Shorten this label to fit the panel: {s}')
        self.s['items'].append(dict(type='text',group=self.g,x=float(x),y=float(y),text=s,
            font=font,align=align,size=size,color=c,bold=bold))


def render(scene,stem,width_mm,dpi):
    w,h=scene['width'],scene['height']
    scale=width_mm*72/(25.4*w)
    if not 0<width_mm<=600 or not 72<=dpi<=2400 or (width_mm*dpi/25.4)**2*h/w>115_000_000:
        raise ValueError('Review print dimensions. Choose a smaller dpi or width.')
    fig=plt.figure(figsize=(w*scale/72,h*scale/72),dpi=144,facecolor='white')
    transform=Affine2D().scale(1/w,-1/h).translate(0,1)+fig.transFigure
    labels=[]
    try:
        for idx,it in enumerate(scene['items']):
            if it['type']=='text':
                art=fig.text(it['x']/w,1-it['y']/h,it['text'],fontsize=it['size']*scale,
                    fontname=it['font'],fontweight='bold' if it['bold'] else 'normal',color=it['color'],
                    horizontalalignment=it['align'],verticalalignment='center',zorder=idx+1,
                    parse_math=False)
                labels.append(art)
            else:
                elements=[]
                for pts in it['paths']:
                    if it['closed'] and pts[-1]!=pts[0]:
                        pts=pts+[pts[0]]
                    elements.append(MPath(np.array(pts),closed=it['closed']))
                art=PathPatch(MPath.make_compound_path(*elements),facecolor=it['fill'] or 'none',
                    edgecolor=it['stroke'] or 'none',linewidth=it['lw']*scale,
                    joinstyle='round',capstyle='round',transform=transform,clip_on=False,zorder=idx+1)
                fig.add_artist(art)
            art.set_gid(f"layer_{idx}_"+it['group'].replace(' ','_'))
        fig.canvas.draw()
        boxes=[l.get_window_extent() for l in labels]
        for j,box in enumerate(boxes):
            if box.xmin<0 or box.ymin<0 or box.xmax>fig.bbox.width or box.ymax>fig.bbox.height:
                raise ValueError('Text outside page: '+labels[j].get_text())
            for k in range(j):
                if box.overlaps(boxes[k]):
                    raise ValueError('Overlapping labels: '+labels[k].get_text()+' / '+labels[j].get_text())
        pj.save_figure(fig,stem,formats=('png','svg','pdf'),dpi=dpi,bbox_inches=None,pad_inches=0)
    finally:
        plt.close(fig)
    png=stem.with_suffix('.png')
    with Image.open(png) as im:
        rgb=im.convert('RGB')
    rgb.save(png,dpi=(dpi,dpi))
    edit(scene,stem)
    return {'text_objects':len(labels),'path_objects':len(scene['items'])-len(labels),
            'width_mm':width_mm,'height_mm':width_mm*h/w,'dpi':dpi,'pixels':list(rgb.size)}
