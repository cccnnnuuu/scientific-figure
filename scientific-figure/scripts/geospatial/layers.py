"""Use plot-function for normalization, mapped classes and aligned marginal artists.

Recover each coloured class as native paths instead of embedding the library's
rasterized mesh in vector files. Keep holes and disjoint polygons.
"""
import numpy as np
import cartopy.crs as ccrs
from matplotlib import pyplot as plt
from matplotlib.colors import to_hex, to_rgba
from matplotlib.ticker import MaxNLocator
import shapely as sh
from shapely.geometry.polygon import orient
from ._vendor import plot_function as pf

pj = pf.journal
LINE, BAND = '#00697A', '#CBE9EB'
GAP, SIDE, TOP = 12, 78, 62
MW = 241


def common_style(items, cfg):
    lo = min(a['detail']['min'] for a in items)
    hi = max(a['detail']['max'] for a in items)
    if 'levels' in cfg:
        levels = np.asarray(cfg['levels'], dtype=float)
        if levels.ndim != 1 or len(levels) < 3 or not np.isfinite(levels).all() or not (np.diff(levels)>0).all():
            raise ValueError('levels must contain at least three increasing finite boundaries')
        if levels[0] > lo or levels[-1] < hi:
            raise ValueError(f'Colour levels exclude data ({lo:g} to {hi:g}). Widen the levels.')
    else:
        if lo == hi:
            delta = max(abs(lo)*.1, .5)
            lo, hi = lo-delta, hi+delta
        if lo < 0 < hi:
            hi = max(-lo,hi)
            lo = -hi
        levels = MaxNLocator(nbins=10,steps=[1,2,2.5,5,10]).tick_values(lo,hi)
    palette = cfg.get('palette','RdBu' if lo < 0 < hi else 'viridis')
    if isinstance(palette, list) and any(to_rgba(c)[3] != 1 for c in palette):
        raise ValueError('Use opaque colours in the map palette.')
    missing = to_hex(cfg.get('missing_color','#BCC6CE'))
    cmap, norm = pj.discrete_cmap(palette,levels,extend='neither',bad=missing)
    colors = [to_hex(c) for c in cmap.colors]
    if len(set(colors+[missing])) != len(colors)+1:
        raise ValueError('Use distinct colours for each interval and the missing class.')
    values = [p for it in items for p in it['profiles'].values()]
    spread = cfg.get('spread', True)
    bot = min(float(p.lower.min() if spread else p.center.min()) for p in values)
    top = max(float(p.upper.max() if spread else p.center.max()) for p in values)
    if 'profile_limits' in cfg:
        a,b = map(float,cfg['profile_limits'])
        if not np.isfinite([a,b]).all() or a >= b or a > bot or b < top:
            raise ValueError(f'profile_limits must cover all visible values ({bot:g} to {top:g})')
    else:
        pad = (top-bot)*.07 if top > bot else max(abs(bot)*.05, .5)
        a,b = bot-pad,top+pad
    return dict(levels=levels, colors=colors, cmap=cmap, norm=norm, missing=missing,
                profile_limits=(a,b), spread=spread, marginal=cfg.get('marginals',True))


def viewport(plain, cfg):
    west,south,east,north = plain.bounds
    if 'extent' in cfg:
        l,r,b,t = map(float,cfg['extent'])
        if not (-180<=l<=west<east<=r<=180 and -90<=b<=south<north<=t<=90):
            raise ValueError('extent must enclose the complete study boundary, W E S N')
    else:
        dx,dy = (east-west)*.055,(north-south)*.05
        l,r,b,t = max(-180,west-dx),min(180,east+dx),max(-90,south-dy),min(90,north+dy)
        # Equal local metric scale at the central parallel. Pad very tall or wide regions.
        cos = np.cos(np.deg2rad((b+t)/2))
        extra = max(0,((t-b)/(1.32*cos)-(r-l))/2)
        l,r = max(-180,l-extra),min(180,r+extra)
        extra = max(0,((r-l)*cos*.62-(t-b))/2)
        b,t = max(-90,b-extra),min(90,t+extra)
    aspect = (t-b)/(r-l)/np.cos(np.deg2rad((b+t)/2))
    if not .28 <= aspect <= 2.3 or r-l>=180:
        raise ValueError('Use a regional extent away from the date line and poles.')
    return (l,r,b,t), MW*aspect


def rings(g):
    if g.is_empty:
        return
    if g.geom_type=='Polygon':
        p=orient(g,sign=1.)
        yield p.exterior
        yield from p.interiors
    elif g.geom_type in ('MultiPolygon','GeometryCollection'):
        for part in g.geoms:
            yield from rings(part)


def points(ax,xy):
    pt=ax.transData.transform(np.asarray(xy))*72/ax.figure.dpi
    pt[:,1]=ax.figure.get_figheight()*72-pt[:,1]
    return pt


def profile_paths(ax):
    line=ax.lines[0].get_path().vertices
    ids=np.flatnonzero(np.isfinite(line).all(axis=1))
    runs=np.split(ids,np.where(np.diff(ids)>1)[0]+1)
    paths=[points(ax,line[idx]) for idx in runs if len(idx)]
    bands=[points(ax,p.vertices) for col in ax.collections for p in col.get_paths()]
    return paths,bands


def build(item,plain,style,extent,x,y,mh,width,height):
    fig=plt.figure(figsize=(width/72,height/72),dpi=90)
    try:
        ax=fig.add_axes([x/width,1-(y+mh)/height,MW/width,mh/height],projection=ccrs.PlateCarree())
        result=pf.plot_map(item['field'],ax=ax,coastlines=False,gridlines=False,colorbar=False,
                           extent=extent,title='',cmap=style['cmap'],plotfunc='pcolormesh')
        ax.set_aspect('auto')
        ax.set_axis_off()
        result.artist.set_norm(style['norm'])
        result.artist.set_cmap(style['cmap'])
        profiles=item['profiles']
        def opts(p):
            opts=dict(color=LINE,reference=None,linewidth=1.45)
            if style['spread']:
                opts.update(lower=p.lower,upper=p.upper)
            return opts
        if style['marginal']:
            p=profiles['lon']
            top=pj.add_longitude_profile(ax,p.lon,p.center,height=TOP/mh,pad=GAP/mh,**opts(p))
            top.set_ylim(*style['profile_limits'])
            p=profiles['lat']
            side=pj.add_latitude_profile(ax,p.lat,p.center,width=SIDE/MW,pad=GAP/MW,
                    xlim=style['profile_limits'],ticklabels='none',gridlines=False,**opts(p))
            top.set_axis_off()
            side.set_axis_off()
        fig.canvas.draw()
        array=np.ma.asarray(result.artist.get_array()).reshape(item['field'].shape).filled(np.nan)
        np.testing.assert_allclose(array,item['field'].values,equal_nan=True)
        cells=array.ravel()[item['ids']]
        good=np.isfinite(cells)
        # Last boundary inclusive. Values outside the range were rejected upstream.
        ids=np.clip(style['norm'](np.where(good,cells,style['levels'][0])),0,len(style['colors'])-1)
        classes=np.where(good,ids,-1)
        colors=style['colors']+[style['missing']]
        land=[]
        for code in np.unique(classes):
            geom=sh.union_all(item['polygons'][classes==code])
            land.append((colors[code],[points(ax,np.asarray(r.coords)) for r in rings(geom)]))
        layer={'land':land,'outline':[points(ax,np.asarray(r.coords)) for r in rings(plain)]}
        if style['marginal']:
            for label,dim,child,axis in [('top','lon',top,0),('side','lat',side,1)]:
                paths,bands=profile_paths(child)
                coord=profiles[dim].center.dropna(dim)[dim].values
                xy=np.zeros((len(coord),2))
                xy[:,axis]=coord
                np.testing.assert_allclose(np.concatenate(paths)[:,axis],points(ax,xy)[:,axis],atol=1.e-5)
                layer[label]=paths,bands
        return layer
    finally:
        plt.close(fig)
