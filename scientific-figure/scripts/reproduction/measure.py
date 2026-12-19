"""Image-coordinate evidence for editable reconstruction. All bounds are half-open."""
from copy import deepcopy
import hashlib
import math
from pathlib import Path
import re

import numpy as np
from PIL import Image, ImageOps
from architecture.canvas import _face


def bitmap(path):
    with Image.open(path) as im:
        im=ImageOps.exif_transpose(im)
        if 'A' in im.getbands() or 'transparency' in im.info:
            layer=im.convert('RGBA')
            im=Image.alpha_composite(Image.new('RGBA',im.size,'white'),layer)
        return im.convert('RGB')


def digest(image):
    return hashlib.sha256(image.tobytes()).hexdigest()


def bounds(rect,image):
    if (len(rect)!=4 or any(type(n)!=int for n in rect) or
            not (0<=rect[0]<rect[2]<=image.width and 0<=rect[1]<rect[3]<=image.height)):
        raise ValueError('Invalid pixel bounds '+repr(rect))
    return tuple(rect)


def color(rgb):
    return '#%02X%02X%02X'%tuple(int(round(v)) for v in rgb)


def fit_ink(image,zone,text,*,font=None,bold=None,threshold=70,fit_size=None):
    """Fit a single transcribed label to the ink inside an isolated region.

    Estimate the dominant background on the outside rim, then score candidate
    faces by aspect ratio and shape agreement. Fit baseline from font metrics.
    """
    if not text.strip() or '\n' in text:
        raise ValueError('fit_ink needs one nonempty text line per region')
    x,y,r,b=bounds(zone,image)
    rgb=np.asarray(image.crop((x,y,r,b)),dtype=np.float32)
    border=np.concatenate([rgb[0],rgb[-1],rgb[:,0],rgb[:,-1]])
    bg=np.median(border,axis=0)
    contrast=np.max(abs(rgb-bg),axis=2)
    mask=contrast>=threshold
    rows,cols=mask.nonzero()
    if not len(rows):
        raise ValueError('No contrasting foreground inside '+str(zone))
    left,top=int(cols.min()),int(rows.min())
    right,bottom=int(cols.max()+1),int(rows.max()+1)
    w,h=right-left,bottom-top
    target=mask[top:bottom,left:right]
    options=[]
    names=[font] if font else (['Microsoft YaHei'] if re.search(r'[\u3400-\u9fff]',text)
                               else ['Times New Roman','Arial'])
    for family in names:
        if family not in ('Microsoft YaHei','Times New Roman','Arial'):
            raise ValueError('Unsupported font '+family)
        for weight in ([False,True] if bold is None else [bool(bold)]):
            face=_face(family,weight)
            if not face:
                continue
            a,u,v,z=face.getbbox(text,anchor='ls')
            glyph=face.getmask(text,mode='L')
            box=glyph.getbbox()
            if not box:
                continue
            ink=Image.frombytes('L',glyph.size,bytes(glyph)).crop(box)
            sim=np.asarray(ink.resize((w,h),Image.Resampling.LANCZOS))>=100
            loss=1.-(2.*(target&sim).sum())/max(1,target.sum()+sim.sum())
            loss+=.24*abs(math.log(w*ink.height/h/ink.width))
            factor=(float(fit_size)/100 if fit_size else .91*w/ink.width+.09*h/ink.height)
            baseline=y+(top+bottom)/2-(u+(box[1]+box[3])/2)*factor
            center=x+(left+right)/2+(face.getlength(text)/2-a-(box[0]+box[2])/2)*factor
            options.append((float(loss),family,weight,factor,center,baseline))
    if not options:
        raise ValueError('No usable font. Set FLOW_FONT and FLOW_FONT_BOLD.')
    score,family,weight,factor,cx,base=min(options)
    if not 0<factor<100:
        raise ValueError('Unexpected text scale')
    size=round(factor*100,2)
    cy=base-.35*size
    width=min(max(w+5,size*1.1),2*cx,2*(image.width-cx))
    height=min(size*1.25,2*cy,2*(image.height-cy))
    if min(width,height)<=0:
        raise ValueError('Text anchor outside image')
    fg=rgb[contrast>=np.percentile(contrast[mask],88)]
    result=dict(x=round(cx-width/2,3),y=round(cy-height/2,3),w=round(width,3),
                h=round(height,3),size=size,color=color(np.median(fg,0)),font=family,bold=weight)
    info=dict(ink_box=[x+left,y+top,x+right,y+bottom],sampled_background=color(bg),
              face=family,bold=weight,size=size,shape_cost=round(score,4))
    return result,info


def compile_nodes(original,image,folder):
    """Resolve opt-in measurements and isolated raster islands. No source code execution."""
    spec=deepcopy(original)
    if (spec['width'],spec['height'])!=image.size:
        raise ValueError('Use the same source image dimensions for the working layout')
    if spec.get('source_rgb_sha256') and digest(image)!=spec['source_rgb_sha256']:
        raise ValueError('Reference pixels changed. Reconfirm crop and label bounds.')
    names=set()
    report={'labels':{},'images':{},'snapped':{},'review':[]}
    occupied=Image.new('1',image.size)
    for node in spec['nodes']:
        key=node['id']
        if not re.fullmatch(r'[a-zA-Z_][\w.-]*',key,re.ASCII) or key.casefold() in names:
            raise ValueError('Bad or duplicate identifier '+key)
        names.add(key.casefold())
        if node.get('kind')=='image':
            raise ValueError('Use a sample node with source bounds for a reference image')
        if node.get('kind')=='sample':
            rect=bounds(node.pop('clip'),image)
            if rect==(0,0,*image.size):
                raise ValueError('A whole-page reference is not an editable reconstruction')
            if not node.get('reason','').strip():
                raise ValueError('Describe why this region must stay raster: '+key)
            crop=image.crop(rect)
            filename='insets/part_'+key+'.png'
            dest=folder/filename
            dest.parent.mkdir(parents=True,exist_ok=True)
            crop.save(dest)
            occupied.paste(1,rect)
            node.update(kind='image',path=filename,x=rect[0],y=rect[1],w=crop.width,h=crop.height)
            report['images'][key]={'clip':list(rect),'reason':node['reason'],'rgb_sha256':digest(crop)}
        if 'ink' in node:
            if node.get('kind')!='text':
                raise ValueError('Ink fitting needs a standalone text node: '+key)
            attr,metrics=fit_ink(image,node.pop('ink'),node['text'],font=node.get('font'),
                bold=node.get('bold'),threshold=node.pop('threshold',70),fit_size=node.pop('fixed_size',None))
            if 'color' in node:
                attr.pop('color')
            node.update(attr,align='center')
            report['labels'][key]=metrics
            if metrics['shape_cost']>.38:
                report['review'].append('Check font or region: '+key)
        if 'snap' in node:
            opts=node.pop('snap')
            if node.get('kind') not in ('rect','round') or 'members' in node:
                raise ValueError('Snap supports standalone rectangles')
            before=[node['x'],node['y'],node['x']+node['w'],node['y']+node['h']]
            choices=spec.get('detected_boxes',[])
            ranked=sorted((max(abs(a-b) for a,b in zip(before,q['box'])),i)
                          for i,q in enumerate(choices))
            if ranked and ranked[0][0]<=float(opts.get('radius',4)):
                hit=choices[ranked[0][1]]
                x,y,r,b=hit['box']
                node.update(x=x,y=y,w=r-x,h=b-y)
                if opts.get('paint',False):
                    node.update(fill=hit['fill'],stroke=hit['stroke'],lw=hit['width'])
                report['snapped'][key]={'before':before,'after':hit['box']}
            else:
                report['review'].append('No near match for '+key)
    pixels=occupied.histogram()[1]
    report['raster_fraction']=round(pixels/(image.width*image.height),6)
    if report['raster_fraction']>=.99:
        raise ValueError('Reference crops cover almost the entire page')
    if report['raster_fraction']>.5:
        report['review'].append('Check whether large image regions can be rebuilt from source data.')
    spec.pop('detected_boxes',None)
    # Derive bounds after text fitting, before the native renderer validates the groups.
    table={n['id']:n for n in spec['nodes']}
    for g in spec['nodes']:
        if g.get('members'):
            members=[table[key] for key in g['members']]
            for axis,span in [('x','w'),('y','h')]:
                g[axis]=min(n[axis] for n in members)
                g[span]=max(n[axis]+n[span] for n in members)-g[axis]
    return spec,report
