"""Measure straight, axis-aligned strokes and rectangular cells in a raster.

All coordinates are pixel centres in the original image, inclusive. A box is
bounded by the centre lines of its four strokes. Colour and thickness describe
the raster appearance, including any antialiasing. Dashes, text, curved edges
and semantic connections are left for review.
"""

from __future__ import annotations

from dataclasses import dataclass
from heapq import nlargest

import numpy as np
from PIL import Image, ImageDraw


# Bound both raster work and the number of line intersections on dense plots.
_MAX_SIDE = 4096
_MAX_AREA = 4_000_000
_MAX_LINES_PER_AXIS = 384
_MAX_BOXES = 384


def _rgb(image: Image.Image) -> Image.Image:
    if "A" in image.getbands() or "transparency" in image.info:
        rgba = image.convert("RGBA")
        background = Image.new("RGB", image.size, "white")
        background.paste(rgba, mask=rgba.getchannel("A"))
        return background
    return image.convert("RGB")


def _hex(rgb) -> str:
    return "#%02x%02x%02x" % tuple(int(round(x)) for x in rgb)


def _palette(pixels, count=10):
    """Find the most populated RGB bins, combining neighbouring noisy tones."""
    pixels = pixels.reshape(-1, 3).astype(np.int16)
    result = []
    for _ in range(count):
        if not len(pixels):
            break
        red, green, blue = (pixels >> 4).T
        bins = (red << 8) + (green << 4) + blue
        winner = np.bincount(bins).argmax()
        centre = np.median(pixels[bins == winner], axis=0).astype(np.int16)
        near = np.max(np.abs(pixels - centre), axis=1) <= 20
        result.append((int(near.sum()), np.median(pixels[near], axis=0)))
        pixels = pixels[~near]
    return [rgb for _, rgb in sorted(result, key=lambda pair: -pair[0])]


@dataclass
class _Line:
    # Oriented scan coordinates, swapping x and y for vertical strokes.
    start: int
    end: int
    pos: float
    width: float
    rgb: tuple

    def export(self, along, across, vertical):
        def project(pixel, scale):
            return round((pixel + 0.5) * scale - 0.5, 2)

        a, b = project(self.start, along), project(self.end, along)
        p = project(self.pos, across)
        x1, y1, x2, y2 = (p, a, p, b) if vertical else (a, p, b, p)
        return dict(x1=x1, y1=y1, x2=x2, y2=y2,
                    width=round(self.width * across, 2), color=_hex(self.rgb))


def _ridges(ink, radius):
    """Keep narrow peaks across a stroke. Filled regions have no such peak."""
    h, w = ink.shape
    padded = np.pad(ink, ((radius, radius), (0, 0)))
    mask = np.zeros_like(ink, dtype=bool)
    for offset in (1, 2, 4, radius):
        top = padded[radius - offset:radius - offset + h]
        bottom = padded[radius + offset:radius + offset + h]
        mask |= ink - np.maximum(top, bottom) >= 27

    # A perpendicular stroke can make the ridge vanish at an intersection.
    # Bridge only short, ink-covered interruptions, leaving white gaps intact.
    for gap in range(1, min(radius, w - 1) + 1):
        join = mask[:, :w - gap - 1] & mask[:, gap + 1:]
        for j in range(1, gap + 1):
            sl = slice(j, w - gap - 1 + j)
            mask[:, sl] |= join & (ink[:, sl] >= 27)
    return mask


def _bands(mask, minimum):
    """Join similar runs on adjacent rows without comparing all run pairs."""
    previous = []
    for y, row in enumerate(mask):
        ends = np.flatnonzero(np.diff(row, prepend=False, append=False)).reshape(-1, 2)
        current = []
        index = 0
        for a, b in ends[ends[:, 1] - ends[:, 0] >= minimum].tolist():
            margin = max(3, (b - a) // 10)
            while index < len(previous) and previous[index][0] < a - margin:
                yield previous[index]
                index += 1
            if index < len(previous):
                left, right, first, last = previous[index]
                if abs(left - a) <= margin and abs(right - b) <= margin:
                    current.append((min(a, left), max(b, right), first, y))
                    index += 1
                    continue
            current.append((a, b, y, y))
        yield from previous[index:]
        previous = current
    yield from previous


def _scan(rgb, ink, minimum, radius):
    mask = _ridges(ink, radius)
    bands = _bands(mask, minimum)
    candidates = (band for band in bands if band[3] - band[2] < radius * 2)
    longest = nlargest(_MAX_LINES_PER_AXIS + 1, candidates, key=lambda b: b[1] - b[0])
    lines = []
    for a, b, first, last in longest[:_MAX_LINES_PER_AXIS]:
        # Median intensity along a stroke resists text, arrows and junctions.
        span = slice(a, b, max(1, (b - a) // 192))
        # A connector may interrupt the centre but leave the antialiased
        # fringe intact. Grow through adjacent rows with majority support.
        while first > 0 and last - first < 2 * radius and np.mean(mask[first - 1, span]) > 0.65:
            first -= 1
        while last + 1 < len(ink) and last - first < 2 * radius and np.mean(mask[last + 1, span]) > 0.65:
            last += 1
        if last - first >= radius * 2:
            continue
        if any(first <= line.pos <= last and a >= line.start - 2 and b <= line.end + 3
               for line in lines):
            continue
        profile = np.median(ink[first:last + 1, span], axis=1)
        peak = int(profile.argmax())
        before = np.median(ink[first - 1, span]) if first else 0
        after = np.median(ink[last + 1, span]) if last + 1 < len(ink) else 0
        baseline = np.linspace(before, after, len(profile) + 2)[1:-1]
        weights = np.clip((profile - baseline) / np.maximum(profile[peak] - baseline, 1), 0, 1)
        weights[peak] = 1
        width = float(weights.sum())
        if b - a < 2.5 * width:
            continue  # Exclude round junction markers and short, solid patches.
        centre = first + np.average(np.arange(len(profile)), weights=weights)
        samples = rgb[first + peak, span]
        color = np.median(samples, axis=0)
        if np.mean(np.max(np.abs(samples - color), axis=1) <= 28) < 0.7:
            continue  # Repeated glyphs and textured regions can mimic peaks.
        lines.append(_Line(a, b - 1, float(centre), width, tuple(color)))
    lines.sort(key=lambda line: (line.pos, line.start))
    return lines, len(longest) > _MAX_LINES_PER_AXIS


def _cells(horizontal, vertical, minimum):
    """Match consecutive horizontal crossings on neighbouring vertical sides.

    The work is bounded by H*V. Stacked boxes sharing a divider are reported
    separately, without also proposing their union as a third rectangle.
    """
    previous = {}
    for side in vertical:
        # A connector terminating on the outside of a box must not count
        # as a horizontal divider on its inside.
        closing, opening = [], []
        for i, line in enumerate(horizontal):
            tolerance = max(3, side.width, line.width)
            if (line.start - tolerance <= side.pos <= line.end + tolerance and
                    side.start - tolerance <= line.pos <= side.end + tolerance):
                if side.pos - line.start >= minimum / 2:
                    closing.append(i)
                if line.end - side.pos >= minimum / 2:
                    opening.append(i)
        for key in zip(closing, closing[1:]):
            left = previous.pop(key, None)
            if left is None:
                continue
            top, bottom = (horizontal[i] for i in key)
            w, h = side.pos - left.pos, bottom.pos - top.pos
            if min(w, h) >= minimum:
                yield w * h, (top, left, bottom, side)
        for key in zip(opening, opening[1:]):
            previous[key] = side


def _box(sides, rgb, sx, sy):
    top, left, bottom, right = sides
    coords = [round((line.pos + 0.5) * scale - 0.5, 2)
              for line, scale in zip((left, top, right, bottom), (sx, sy, sx, sy))]
    width = np.median([line.width * scale
                       for line, scale in zip(sides, (sy, sx, sy, sx))])
    stroke = np.median([line.rgb for line in sides], axis=0)

    def interior(first, last):
        margin = min((last.pos - first.pos) / 4, max(first.width, last.width) + 2)
        lo, hi = round(first.pos + margin), round(last.pos - margin) + 1
        return slice(lo, hi, max(1, (hi - lo) // 64))

    samples = rgb[interior(top, bottom), interior(left, right)]
    fill = _palette(samples, count=1)[0]
    return dict(box=coords, width=round(float(width), 2), fill=_hex(fill), stroke=_hex(stroke))


def analyze(image: Image.Image) -> dict:
    """Return a JSON-compatible measurement report. The source is unchanged."""
    w, h = image.size
    if min(w, h) == 0:
        raise ValueError("Cannot measure an empty image")
    scale = min(1, _MAX_SIDE / max(w, h), (_MAX_AREA / (w * h)) ** 0.5)
    size = (max(1, round(w * scale)), max(1, round(h * scale)))
    source = image if image.mode == "RGB" else _rgb(image)
    if size != image.size:
        source = source.resize(size, Image.Resampling.LANCZOS)
    rgb = np.asarray(source)
    sx, sy = w / size[0], h / size[1]
    # Use deterministic sampling without a grid that might alias periodic lines.
    pixels = rgb.reshape(-1, 3)
    if len(pixels) > 100_000:
        pixels = pixels[np.random.default_rng(0).integers(len(pixels), size=100_000)]
    palette = _palette(pixels)
    # RMS colour distance handles both light and dark backgrounds.
    diff = rgb.astype(np.float32) - palette[0].astype(np.float32)
    ink = np.sqrt(np.mean(diff * diff, axis=2)).astype(np.int16)
    minimum = max(8, round(min(size) / 48))
    radius = max(6, min(9, round(min(size) / 160)))
    horizontal, h_limit = _scan(rgb, ink, minimum, radius)
    vertical, v_limit = _scan(rgb.swapaxes(0, 1), ink.T, minimum, radius)
    lines = [line.export(sx, sy, False) for line in horizontal]
    lines.extend(line.export(sy, sx, True) for line in vertical)
    cells = nlargest(_MAX_BOXES + 1, _cells(horizontal, vertical, minimum - 2),
                     key=lambda candidate: candidate[0])
    boxes = [_box(sides, rgb, sx, sy) for _, sides in cells[:_MAX_BOXES]]
    boxes.sort(key=lambda item: (item["box"][1], item["box"][0]))
    return dict(size=[w, h], analysis_size=list(size), palette=[_hex(c) for c in palette],
                lines=lines, boxes=boxes, truncated=h_limit or v_limit or len(cells) > _MAX_BOXES)


def overlay(image: Image.Image, report: dict) -> Image.Image:
    """Mark horizontal (blue) and vertical (pink) lines and numbered green boxes."""
    result = _rgb(image)
    draw = ImageDraw.Draw(result, "RGBA")
    pen = max(1, round(min(result.size) / 650))
    for line in report["lines"]:
        x1, y1, x2, y2 = (round(line[k]) for k in ("x1", "y1", "x2", "y2"))
        color = (0, 105, 230, 190) if y1 == y2 else (230, 0, 104, 190)
        draw.line((x1, y1, x2, y2), fill=color, width=pen)
    for i, item in enumerate(report["boxes"], 1):
        x1, y1, x2, y2 = (round(v) for v in item["box"])
        color = (0, 123, 71, 230)
        draw.rectangle((x1, y1, x2, y2), outline=color, width=pen)
        label = str(i)
        x, y = x1 + pen + 2, y1 + pen
        a, b, c, d = draw.textbbox((x, y), label)
        if c + 3 < x2 and d + 3 < y2:
            draw.rectangle((x1, y1, c + 2, d + 2), fill=color)
            draw.text((x, y), label, fill="white")
    return result
