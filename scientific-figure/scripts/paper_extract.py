"""Caption-guided, offline PDF figure extraction. Coordinates are display points.

Render page regions rather than exporting individual image objects. This keeps
vector paths, overlaid type and panels together. All crops are suggestions, not
ground truth. No OCR, external requests or execution of embedded PDF actions.
"""
from dataclasses import dataclass
from pathlib import Path
import math
import re
import unicodedata

import numpy as np
import pymupdf as pdf


_LABEL = re.compile(
    r'^(?:(?:supplementary|extended\s+data)\s+)?'
    r'(?:fig(?:ure)?\.?|图|圖)\s*'
    r'(?P<id>(?:[A-Z]\s*[-.]?\s*)?\d{1,4}(?:[-.]\d+)*[a-z]?|[一二三四五六七八九十百]+)'
    r'(?![A-Z0-9])', re.I)
_REFERENCE = re.compile(
    r'^(?:shows?|illustrates?|presents?|is|was|depicts?|demonstrates?|compares?|'
    r'provides?|gives?|displays?|summarizes?|reports?|indicates?|represents?|'
    r'in|of|and|or|to|through|from|for|we|can|also|here|see)\b|'
    r'^(?:所示|显示|给出|展示|说明|可见|表示|为|中|的|和|与|以及|所绘|所列)', re.I)
_MAX_PIXELS = 15_000_000


@dataclass
class _Line:
    block: int
    box: pdf.Rect
    text: str
    size: float


@dataclass
class _Caption:
    number: str
    text: str
    box: pdf.Rect
    size: float


def _text(page):
    """Collect line geometry without decoding images into the text tree."""
    flags = pdf.TEXTFLAGS_DICT & ~pdf.TEXT_PRESERVE_IMAGES
    lines, captions = [], []
    swap = page.rotation in (90,270)
    matrix = page.rotation_matrix
    for block in page.get_text('dict', flags=flags)['blocks']:
        entries = []
        for item in block.get('lines', []):
            spans = item['spans']
            text = ''.join(s['text'] for s in spans)
            text = ' '.join(unicodedata.normalize('NFKC', text).split())
            if not text or abs(item['dir'][0 if swap else 1]) > .3:
                continue
            box = pdf.Rect(item['bbox']) * matrix
            size = max(s['size'] for s in spans)
            entries.append(_Line(block['number'], box, text, size))
        lines.extend(entries)
        for i, ln in enumerate(entries):
            m = _LABEL.match(ln.text)
            if not m or _REFERENCE.match(ln.text[m.end():].lstrip()):
                continue
            # Don't mistake a wrapped reference inside a body paragraph for
            # a caption starting on a new line.
            if i and entries[i-1].box.width > 130 and (
                    entries[i-1].box.y1 < ln.box.y0 + 3 and
                    ln.box.y0 - entries[i-1].box.y1 < 3 and
                    not re.match(r'[.:|：]', ln.text[m.end():])):
                continue
            bounds = pdf.Rect(ln.box)
            text = ln.text
            for nxt in entries[i+1:i+14]:
                if (_LABEL.match(nxt.text) or nxt.box.y0 > bounds.y1+5 or
                        nxt.box.y0 < bounds.y0-3 or nxt.box.x0 > bounds.x1+15 or
                        nxt.box.x1 < bounds.x0-15):
                    break
                bounds |= nxt.box
                text += ' ' + nxt.text
            number = ''.join(m['id'].split())
            captions.append(_Caption(number, text[:1600], bounds, ln.size))
    return lines, sorted(captions, key=lambda c: (c.box.y0, c.box.x0))


def _graphics(page, rect):
    """Bounding log includes vector figures and inline raster objects."""
    images, paths = [], []
    matrix = page.rotation_matrix
    for kind, bbox in page.get_bboxlog():
        if kind not in ('fill-image', 'fill-path', 'stroke-path', 'fill-shade'):
            continue
        box = (pdf.Rect(bbox) * matrix) & rect
        # abs(Rect) gives the area in square points, including on PyMuPDF
        # builds that do not expose the optional Rect.get_area alias.
        if box.is_empty or abs(box) > abs(rect)*.9:
            continue
        if kind == 'fill-image':
            if min(box.width, box.height) > 8:
                images.append(box)
        elif max(box.width, box.height) > 12:
            paths.append(box)
    return images, paths


def _column(c, captions, lines, images, rect):
    """Choose a full-width or single-column search region at caption height."""
    mid = rect.width / 2
    b = c.box
    # Adjacent captions can be offset vertically or use unequal columns.
    left = (b.x0+b.x1)/2 < mid
    def own(divider):
        return pdf.Rect(0 if left else divider, 0, divider if left else rect.width, rect.height)
    def opposing(box):
        return box.x0 >= b.x1-1 if left else box.x1 <= b.x0+1
    for other in captions:
        r = other.box
        if (other is not c and opposing(r) and
                max(b.y0,r.y0) - min(b.y1,r.y1) < 55):
            if (left and b.x1 <= mid <= r.x0) or (not left and r.x1 <= mid <= b.x0):
                return own(mid)
            return own((b.x1+r.x0)/2 if left else (r.x1+b.x0)/2)
    if b.x0 < mid < b.x1 or abs((b.x0+b.x1)/2 - mid) < .09*rect.width:
        return rect
    # Short left-aligned captions can refer to page-wide plates.
    if any(r.x0 < mid*.7 and r.x1 > mid*1.3 and -4 <= b.y0-r.y1 < 40 for r in images):
        return rect
    neighbors = [ln.box for ln in lines if opposing(ln.box) and
                 ln.box.width > mid*.35 and b.y0-145 < ln.box.y0 < b.y1+10]
    if neighbors:
        if left:
            x = min(r.x0 for r in neighbors)
            return own(mid if x >= mid else (b.x1+x)/2)
        x = max(r.x1 for r in neighbors)
        return own(mid if x <= mid else (x+b.x0)/2)
    if any(((r.x0+r.x1)/2 > mid)==left and r.y1 > b.y0-100 and r.y0 < b.y0 for r in images):
        return own(mid)
    return rect


def _region(c, col, columns, lines, images, paths, below):
    """Stop at article prose and neighboring captions, keeping internal labels."""
    start = c.box.y1 + .5 if below else 0
    end = col.height if below else c.box.y0 - .5
    def in_column(box):
        return col.x0 < (box.x0+box.x1)/2 < col.x1

    # PyMuPDF can merge a chart's bottom labels with its caption in one
    # block. Exclude caption lines before deciding whether it contains prose.
    min_prose_width = col.width * (.32 if col.width > col.height*.6 else .59)
    prose = {ln.block for ln in lines
             if not c.box.intersects(ln.box) and ln.box.width >= min_prose_width
             and len(ln.text) >= 26 and ln.size >= c.size*.91
             and not re.match(r'^\([a-z]\)',ln.text,re.I)}
    boundaries = [pdf.Rect(lane.x0,a.box.y0,lane.x1,a.box.y1)
                  for a,lane in columns if a is not c]
    rules = sorted((p for p in paths if p.height < 2.5 and
                    p.width > col.width*.48 and (p & col).width >= col.width*.43),
                   key=lambda p: p.y0)
    boundaries.extend(p+(0,0,0,1) for p in rules if p.y0 < col.height*.065)
    # Wide table rules separate a table above a plot from the figure itself.
    # Require a table title and repeated matching rule endpoints, since chart
    # gridlines can otherwise be confused with the table's bottom rule.
    if not below:
        tables = [ln.box.y1 for ln in lines if ln.box.y1 < end and in_column(ln.box)
                  and re.match(r'^(?:table|表)\s*[IVXLCDM\d]+', ln.text, re.I)]
        if tables:
            table = max(tables)
            rules = [p for p in rules if table < p.y0 < end-23]
            if rules and rules[0].y0 - table < 85:
                aligned = [p for p in rules if abs(rules[0].x0-p.x0)<4 and
                           abs(rules[0].x1-p.x1)<4]
                if len(aligned) >= 3:
                    boundaries.append(aligned[-1]+(0,0,0,1))
    for ln in lines:
        r = ln.box
        if not in_column(r) and (r & col).width < col.width*.10:
            continue
        header = r.y0 < .065*col.height or r.y1 > .95*col.height
        if not (ln.block in prose and ln.size >= c.size*.87 or header):
            continue
        # A figure can include substantial embedded labels and an OCR layer.
        if any(im.contains(r) for im in images):
            continue
        boundaries.append(r)
    for r in boundaries:
        if r.x1 <= col.x0+2 or r.x0 >= col.x1-2:
            continue
        if below and r.y0 >= start:
            end = min(end, r.y0-.5)
        if not below and r.y1 <= end:
            start = max(start, r.y1+.5)
    region = pdf.Rect(col.x0, start, col.x1, end)
    # A single large plate (possibly landscape) can be surrounded by page
    # furniture and title fragments. Leave a margin around the plate.
    plates = [r for r in images if r.width > col.width*.2 and
              r.height>25 and abs(region & r) > abs(r)*.8]
    if len(plates)==1 and not any((region & p).height>6 and p.width>6 for p in paths):
        plate = plates[0]
        if plate.width > col.width*.4 and plate.height > region.height*.55:
            region &= plate + (-13,-13,13,13)
    return region


def _ink_box(pixels, region, page_box, zoom):
    """Trim a low-resolution search strip and restore modest page margins."""
    bounds = (region * pdf.Matrix(zoom, zoom)).irect
    clip = pixels[max(0,bounds.y0):bounds.y1, max(0,bounds.x0):bounds.x1]
    ink = clip < 236
    rows = np.flatnonzero(ink.any(axis=1))
    cols = np.flatnonzero(ink.any(axis=0))
    if not rows.size or not cols.size:
        return None
    box = pdf.Rect((cols[0]+bounds.x0)/zoom-2, (rows[0]+bounds.y0)/zoom-2,
                   (cols[-1]+1+bounds.x0)/zoom+2, (rows[-1]+1+bounds.y0)/zoom+2)
    box &= region
    if box.width < 36 or box.height < 22 or abs(box) < abs(page_box)*.006:
        return None
    if ink.sum() < abs(box) * (zoom**2) * .002:
        return None
    return box


def _overlap(b, boxes):
    return any(abs(b & x) > .45*min(abs(b),abs(x)) for x in boxes)


def _raster_groups(images, rect, used):
    """Low-confidence fallback, intentionally skipping logos and page scans."""
    candidates = [r for r in images if r.width > .10*rect.width and
                  r.height > .05*rect.height and
                  .008 < abs(r)/abs(rect) < .73 and not _overlap(r,used)]
    if len(candidates) > 120:
        return
    groups = []
    for r in sorted(candidates, key=lambda a: (a.y0, a.x0)):
        b = pdf.Rect(r)
        for other in groups.copy():
            if (b+(-14,-16,14,16)).intersects(other):
                b |= other
                groups.remove(other)
        groups.append(b)
    for b in groups:
        if (b.width >= rect.width*.17 and .02 < abs(b)/abs(rect) < .73
                and not _overlap(b,used)):
            yield (b+(-3,-3,3,3)) & rect


def _candidates(page, rect):
    lines,captions = _text(page)
    images,paths = _graphics(page, rect)
    if not (images or captions and paths):
        return
    zoom = min(1.25, 1700/max(rect.width,rect.height))
    pix = page.get_pixmap(matrix=pdf.Matrix(zoom,zoom), colorspace=pdf.csGRAY,
                          alpha=False, annots=False)
    pixels = np.frombuffer(pix.samples,dtype='uint8').reshape(pix.height,pix.width)
    used = []
    columns = [(c,_column(c,captions,lines,images,rect)) for c in captions]
    for c,col in columns:
        for below in (False,True):
            strip = _region(c,col,columns,lines,images,paths,below)
            if strip.height < 22:
                continue
            box = _ink_box(pixels,strip,rect,zoom)
            if not box or _overlap(box,used):
                continue
            distance = box.y0-c.box.y1 if below else c.box.y0-box.y1
            if distance > 55:
                continue
            raster = any(abs(b & box) > abs(box)*.05 for b in images)
            vector = any((b & box).height > 14 and (b & box).width > 9 for b in paths)
            if not raster and not vector and sum(p.intersects(box) for p in paths)<3:
                continue
            review = ['图注在上方，请核对裁切方向'] if below else []
            if box.x0 <= col.x0+1 or box.x1 >= col.x1-1:
                review.append('图件靠近分栏或页边，请核对是否完整')
            confidence = .89 if raster else .8
            if review:
                confidence = .62
            used.append(box)
            yield box,c.number,c.text,'caption-below' if not below else 'caption-above',confidence,review
            break
    for region in _raster_groups(images,rect,used):
        box = _ink_box(pixels,region,rect,zoom)
        if box and not _overlap(box,used):
            used.append(box)
            yield box,'','','image-region',.41,['未定位图注，请核对图号、边界与多面板归属']


def extract_pdf(path, *, dpi=160, pages=None):
    """Yield page, figure, caption, bbox, png, dpi, method, confidence and review.

    Pages are one-based. Coordinates use the displayed page in PDF points.
    No reliable candidates (including scans without captions) means no rows.
    """
    if type(dpi) is not int or not 36 <= dpi <= 600:
        raise ValueError('dpi 必须是 36 至 600 的整数')
    try:
        doc = pdf.open(Path(path))
    except (OSError,RuntimeError,ValueError) as exc:
        raise ValueError('无法读取 PDF，请检查文件是否损坏或无权访问') from exc
    with doc:
        if not doc.is_pdf or not len(doc):
            raise ValueError('请提供有效的非空 PDF 文件')
        if doc.needs_pass:
            raise ValueError('PDF 已加密，请先提供可直接读取的版本')
        indices = range(1,len(doc)+1) if pages is None else list(pages)
        if any(type(n) is not int or not 1 <= n <= len(doc) for n in indices):
            raise ValueError(f'PDF 页码范围为 1 至 {len(doc)}')
        for n in dict.fromkeys(indices):
            page = doc[n-1]
            rotation = page.rotation
            matrix = page.rotation_matrix
            # PyMuPDF text and art logs are always in unrotated coordinates.
            if rotation in (90,270) and _text(page)[1]:
                # Landscape plates may have a caption rotated to read normally
                # on the displayed page. Measure everything in that view.
                rotation = 0
                matrix = pdf.Matrix(1,1)
            if rotation:
                page.set_rotation(0)
            rect = page.rect
            if rect.is_empty or max(rect.width,rect.height)>20000:
                continue
            candidates = list(_candidates(page,rect))
            if rotation:
                page.set_rotation(rotation)
            for box,figure,caption,method,confidence,review in candidates:
                area = (box*matrix) & page.rect
                resolution = min(dpi, int(72*math.sqrt(_MAX_PIXELS/abs(area))))
                if resolution < dpi:
                    review.append(f'图幅较大，渲染分辨率已限制为 {resolution} dpi')
                image = page.get_pixmap(dpi=resolution,clip=area,alpha=False,
                                        colorspace=pdf.csRGB,annots=False)
                yield dict(page=n,figure=figure,caption=caption,dpi=resolution,
                           bbox=[round(float(a),2) for a in area],
                           png=image.tobytes('png'),method=method,
                           confidence=confidence,review=review)
