"""Write native PowerPoint freeforms and draw.io stencils from a point-based scene.

Each uninterrupted group is kept together in painter's order. Coordinates and
geographic rings are preserved without rasterizing or simplifying the data.
"""
import base64
from functools import lru_cache
from itertools import count, groupby
from pathlib import Path
from urllib.parse import quote
import zlib

from lxml import etree as ET
from PIL import ImageFont
from pptx import Presentation
from pptx.oxml.ns import qn


@lru_cache(None)
def _metrics(family, bold):
    from matplotlib.font_manager import FontProperties, findfont
    try:
        file = findfont(FontProperties(family=family, weight='bold' if bold else 'normal'))
        return ImageFont.truetype(file, 128)
    except (OSError, ValueError):
        return None


def _bounds(it):
    if it['type'] == 'text':
        text, size = it['text'], float(it['size'])
        font = _metrics(it['font'], bool(it.get('bold')))
        width = font.getlength(text) / 128 if font else sum(
            1 if ord(c) > 255 else .6 for c in text)
        w, h = max(.65, width * 1.035 + .13) * size, size * 1.42
        anchor = {'left': 0, 'center': .5, 'right': 1}[it['align']]
        return it['x'] - w * anchor, it['y'] - h / 2, w, h
    if it['type'] != 'path':
        raise ValueError('Unexpected object type: ' + str(it['type']))
    xx, yy = zip(*(pt for ring in it['paths'] for pt in ring))
    x, y = min(xx), min(yy)
    return x, y, max(.1, max(xx) - x), max(.1, max(yy) - y)


def _groups(items):
    for group, run in groupby(items, key=lambda it: str(it.get('group', ''))):
        children = [(it, _bounds(it)) for it in run]
        boxes = [box for it, box in children]
        x = min(b[0] for b in boxes)
        y = min(b[1] for b in boxes)
        w = max(b[0] + b[2] for b in boxes) - x
        h = max(b[1] + b[3] for b in boxes) - y
        yield group, (x, y, w, h), children


def _add(parent, tag, **attrs):
    return ET.SubElement(parent, qn(tag), {k: str(v) for k, v in attrs.items()})


def _paint(node, color):
    if not color or color == 'none':
        _add(node, 'a:noFill')
    else:
        _add(_add(node, 'a:solidFill'), 'a:srgbClr', val=color.lstrip('#').upper())


def _geometry(parent, box, k, group=False):
    x, y, w, h = (round(v*k) for v in box)
    transform = _add(parent, 'a:xfrm')
    _add(transform, 'a:off', x=x, y=y)
    _add(transform, 'a:ext', cx=w, cy=h)
    if group:
        _add(transform, 'a:chOff', x=x, y=y)
        _add(transform, 'a:chExt', cx=w, cy=h)
    return x, y, w, h


def _ppt_item(parent, it, box, k, uid, group):
    label = it['type'] == 'text'
    shape = _add(parent, 'p:sp')
    head = _add(shape, 'p:nvSpPr')
    title = it['text'] if label else f"{group} · {uid}  {it.get('fill') or it.get('stroke') or ''}"
    _add(head, 'p:cNvPr', id=uid, name=title)
    _add(head, 'p:cNvSpPr', txBox=int(label))
    _add(head, 'p:nvPr')
    props = _add(shape, 'p:spPr')
    x0, y0, w, h = _geometry(props, box, k)
    if label:
        _add(_add(props, 'a:prstGeom', prst='rect'), 'a:avLst')
        _paint(props, None)
        _paint(_add(props, 'a:ln', w=0), None)
        _add(props, 'a:effectLst')
        body = _add(shape, 'p:txBody')
        fmt = _add(body, 'a:bodyPr', wrap='none', anchor='ctr', anchorCtr=0,
                   lIns=0, tIns=0, rIns=0, bIns=0, vert='horz')
        _add(fmt, 'a:noAutofit')
        _add(body, 'a:lstStyle')
        para = _add(body, 'a:p')
        alg = {'left': 'l', 'center': 'ctr', 'right': 'r'}[it['align']]
        ppr = _add(para, 'a:pPr', algn=alg, marL=0, marR=0, indent=0)
        _add(_add(ppr, 'a:spcBef'), 'a:spcPts', val=0)
        _add(_add(ppr, 'a:spcAft'), 'a:spcPts', val=0)
        _add(ppr, 'a:buNone')
        run = _add(para, 'a:r')
        rpr = _add(run, 'a:rPr', lang='zh-CN' if 'YaHei' in it['font'] else 'en-US',
                   sz=round(it['size'] * k / 127), b=int(bool(it.get('bold'))), dirty=0)
        _paint(rpr, it['color'])
        for script in ('latin', 'ea', 'cs'):
            _add(rpr, 'a:' + script, typeface=it['font'])
        _add(run, 'a:t').text = str(it['text'])
        return
    geom = _add(props, 'a:custGeom')
    for tag in ('avLst', 'gdLst', 'ahLst', 'cxnLst'):
        _add(geom, 'a:' + tag)
    _add(geom, 'a:rect', l='l', t='t', r='r', b='b')
    stroke = it.get('stroke') if it.get('lw', 0) > 0 else None
    fill = it.get('fill')
    path = _add(_add(geom, 'a:pathLst'), 'a:path', w=w, h=h,
                fill='norm' if fill else 'none', stroke=int(bool(stroke)), extrusionOk=0)
    for ring in it['paths']:
        if not len(ring):
            continue
        for i, (x, y) in enumerate(ring):
            pt = _add(path, 'a:lnTo' if i else 'a:moveTo')
            _add(pt, 'a:pt', x=round(x*k)-x0, y=round(y*k)-y0)
        if it['closed']:
            _add(path, 'a:close')
    _paint(props, fill)
    line = _add(props, 'a:ln', w=round(k * it['lw']) if stroke else 0, cap='flat')
    _paint(line, stroke)
    _add(line, 'a:round')
    _add(props, 'a:effectLst')


def _ppt(groups, width, height, output):
    prs = Presentation()
    k = 12192000 / width  # 13 1/3 inch canvas, EMUs per source point.
    prs.slide_width = round(width*k)
    prs.slide_height = round(height*k)
    prs.core_properties.title = output.stem
    prs.core_properties.author = ''
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    slide.background.fill.solid()
    from pptx.dml.color import RGBColor
    slide.background.fill.fore_color.rgb = RGBColor(255, 255, 255)
    ids = count(2)
    for name, box, children in groups:
        parent = _add(slide.shapes._spTree, 'p:grpSp')
        head = _add(parent, 'p:nvGrpSpPr')
        _add(head, 'p:cNvPr', id=next(ids), name=name)
        _add(head, 'p:cNvGrpSpPr')
        _add(head, 'p:nvPr')
        _geometry(_add(parent, 'p:grpSpPr'), box, k, group=True)
        for item, bounds in children:
            _ppt_item(parent, item, bounds, k, next(ids), name)
    prs.save(str(output))


def _num(x):
    return format(x, '.5f').rstrip('0').rstrip('.') or '0'


def _stencil(item, bounds, k, uid):
    x0, y0, w, h = bounds
    stencil = ET.Element('shape', name=uid, w=_num(w*k), h=_num(h*k),
                         aspect='variable', strokewidth='inherit')
    ET.SubElement(stencil, 'background')
    fg = ET.SubElement(stencil, 'foreground')
    ET.SubElement(fg, 'linejoin', join='round')
    path = ET.SubElement(fg, 'path')
    for ring in item['paths']:
        for i, (x, y) in enumerate(ring):
            ET.SubElement(path, 'line' if i else 'move', x=_num((x-x0)*k), y=_num((y-y0)*k))
        if len(ring) and item['closed']:
            ET.SubElement(path, 'close')
    style = 'fill' if item.get('fill') else ''
    if item.get('stroke') and item.get('lw', 0) > 0:
        style += 'stroke'
    ET.SubElement(fg, style or 'stroke')
    raw = quote(ET.tostring(stencil, encoding='unicode'), safe="~()*!.-'").encode('ascii')
    codec = zlib.compressobj(9, zlib.DEFLATED, -15)
    return 'stencil(' + base64.b64encode(codec.compress(raw) + codec.flush()).decode('ascii') + ')'


def _mx(groups, width, height, output):
    k = 2.0
    mx = ET.Element('mxfile', host='app.diagrams.net', compressed='false')
    page = ET.SubElement(mx, 'diagram', id='regional-map', name=output.stem)
    model = ET.SubElement(page, 'mxGraphModel', grid='0', page='1', pageScale='1',
                          pageWidth=_num(width*k), pageHeight=_num(height*k),
                          background='#FFFFFF', math='0', shadow='0')
    root = ET.SubElement(model, 'root')
    ET.SubElement(root, 'mxCell', id='0')
    ET.SubElement(root, 'mxCell', id='1', parent='0')
    ids = count(2)

    def vertex(uid, parent, bounds, style, value=''):
        el = ET.SubElement(root, 'mxCell', id=uid, parent=parent, vertex='1',
                           value=value, style=style)
        x, y, w, h = (_num(v*k) for v in bounds)
        ET.SubElement(el, 'mxGeometry', {'as': 'geometry'}, x=x, y=y, width=w, height=h)

    for name, box, items in groups:
        gid = 'g' + str(next(ids)) + '-' + name
        vertex(gid, '1', box, 'group;html=0;recursiveResize=1;')
        for it, bounds in items:
            uid = 's' + str(next(ids))
            x, y, w, h = bounds
            if it['type'] == 'text':
                style = ('text;html=0;whiteSpace=nowrap;overflow=visible;spacing=0;'
                         'verticalAlign=middle;fillColor=none;strokeColor=none;'
                         f"align={it['align']};fontFamily={it['font']};fontSize={_num(k*it['size'])};"
                         f"fontColor={it['color']};fontStyle={int(bool(it.get('bold')))};")
            else:
                stencil = _stencil(it, bounds, k, uid)
                fill = it.get('fill') or 'none'
                stroke = it.get('stroke') if it.get('lw', 0) > 0 else 'none'
                style = (f"shape={stencil};strokeColor={stroke or 'none'};fillColor={fill};"
                         f"strokeWidth={_num(k * it.get('lw', 0))};html=0;")
            vertex(uid, gid, (x-box[0], y-box[1], w, h), style, str(it.get('text', '')))
    ET.ElementTree(mx).write(str(output), encoding='utf-8', xml_declaration=True)


def edit(scene, stem):
    """Write <stem>.pptx and <stem>.drawio beside each other, one page each."""
    stem = Path(stem)
    groups = list(_groups(scene['items']))
    for writer, extension in ((_ppt, '.pptx'), (_mx, '.drawio')):
        writer(groups, scene['width'], scene['height'], Path(str(stem) + extension))
