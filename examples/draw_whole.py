"""Rebuild two original whole-figure examples from synthetic arrays (standard library).

Run from any directory with Python 3.10+. No paper images, data files or fonts
are bundled. Each figure uses the same non-geographic, made-up millimetre scale.
"""
from collections import defaultdict
from html import escape
from math import cos, exp, floor, pi, sin
from pathlib import Path
from statistics import fmean
from xml.etree import ElementTree


OUT = Path(__file__).resolve().parents[1] / "scientific-figure" / "assets"
INK, SOFT, GRID, EDGE = "#162F43", "#405A68", "#DEE6E9", "#98AEB8"
BLUE, RUST, GAP = "#005D76", "#B84E22", "#D9DEE1"
# Thirteen equal-width bins centred on -48, -40, ..., 48 mm.
PALETTE = ("#8E321D", "#B64926", "#D56435", "#E99055", "#F6B87B", "#FADCB1",
           "#F5F3E9", "#CDE6E5", "#96D0D6", "#5CB0C0", "#3488A6", "#176585", "#164364")


def n(x):
    return f"{x:.3f}".rstrip("0").rstrip(".")


def num(x):
    return str(x).replace("-", "−")


def path(points):
    return "M" + " ".join(f"{n(x)},{n(y)}" for x, y in points)


class Paper:
    def __init__(self, title, description):
        self.items = ['<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="688" '
                      'viewBox="0 0 1200 688" font-family="Arial, sans-serif" role="img">',
                      f'<title>{escape(title)} (synthetic example)</title>',
                      f'<desc>{escape(description)}</desc>']
        self.box(0, 0, 1200, 688, "#FFFFFF")
        self.text(34, 42, title, 28, bold=True)
        self.text(1166, 41, "Synthetic example", 17, SOFT, "end")
        self.line(34, 60, 1166, 60, EDGE, 1.4)

    def text(self, x, y, string, size=16, color=INK, anchor="start", bold=False, vertical=False):
        rotate = f' transform="rotate(-90 {n(x)} {n(y)})"' if vertical else ""
        weight = ' font-weight="700"' if bold else ""
        self.items.append(f'<text x="{n(x)}" y="{n(y)}" fill="{color}" font-size="{size}" '
                          f'text-anchor="{anchor}"{weight}{rotate}>{escape(str(string))}</text>')

    def shape(self, d, stroke="none", width=1, fill="none", dash=""):
        extra = f' stroke-dasharray="{dash}"' if dash else ""
        self.items.append(f'<path d="{d}" fill="{fill}" stroke="{stroke}" '
                          f'stroke-width="{width}" stroke-linejoin="round"{extra}/>')

    def line(self, x1, y1, x2, y2, color=GRID, width=1, dash=""):
        self.shape(path([(x1, y1), (x2, y2)]), color, width, dash=dash)

    def box(self, x, y, w, h, fill="none", stroke="none", width=1):
        self.items.append(f'<rect x="{n(x)}" y="{n(y)}" width="{n(w)}" height="{n(h)}" '
                          f'fill="{fill}" stroke="{stroke}" stroke-width="{width}"/>')

    def dot(self, x, y, r, fill, edge="none", width=1):
        self.items.append(f'<circle cx="{n(x)}" cy="{n(y)}" r="{r}" fill="{fill}" '
                          f'stroke="{edge}" stroke-width="{width}"/>')

    def panel(self, x, y, letter, heading):
        self.text(x, y, f"({letter})", 21, BLUE, bold=True)
        self.text(x+36, y, heading, 20, bold=True)

    def raster(self, grid, cell_w, cell_h, x=0, y=0):
        """Merge same-colour runs so even dense fields remain compact vector paths."""
        tiles = defaultdict(list)
        for row, values in enumerate(grid):
            start = 0
            colors = [GAP if v is None else PALETTE[6+floor((v+4)/8)] for v in values]
            while start < len(values):
                end = start+1
                while end < len(values) and colors[end] == colors[start]:
                    end += 1
                w = n((end-start)*cell_w)
                tiles[colors[start]].append(
                    f"M{n(x+start*cell_w)},{n(y+row*cell_h)}h{w}v{n(cell_h)}h-{w}Z")
                start = end
        self.items.append('<g shape-rendering="crispEdges">')
        for fill, parts in tiles.items():
            self.shape("".join(parts), fill=fill)
        self.items.append("</g>")

    def legend(self, x, y, height):
        self.text(x+10, y-15, "mm", 16, SOFT, "middle", True)
        step = height/13
        for i, fill in enumerate(reversed(PALETTE)):
            self.box(x, y+i*step, 20, step+.15, fill)
            if not i % 2:
                q = y+(i+.5)*step
                self.line(x+20, q, x+25, q, EDGE)
                self.text(x+31, q+5.2, num(48-i*8), 15, SOFT)
        self.box(x, y, 20, height, stroke=EDGE, width=.7)

    def save(self, filename):
        svg = "\n".join(self.items+["</svg>",""])
        ElementTree.fromstring(svg)
        data = svg.encode("utf8")
        assert len(data) < 70000
        OUT.mkdir(parents=True, exist_ok=True)
        (OUT/filename).write_bytes(data)
        print(filename, len(data), "bytes")


def anomaly(x, y):
    def bump(a, b, w, h):
        return exp(-((x-a)/w)**2 - ((y-b)/h)**2)
    return (39*bump(37, 48, 22, 16) + 23*bump(86, 21, 21, 11)
            - 41*bump(99, 54, 30, 19) - 30*bump(62, 33, 11, 12)
            + 8*sin(x/7-y/11) + 5*cos(x/3+y/4) + 3*sin(x/2-y/2))


def field():
    # Local coordinates in km. Full rectangular cells are aggregated first.
    # Both maps use the same synthetic basin boundary as a display mask.
    fine = [[anomaly(3*j+1.5, 3*i+1.5) for j in range(48)] for i in range(28)]
    coarse = [[fmean(fine[i+r][j+c] for r in range(4) for c in range(4))
               for j in range(0, 48, 4)] for i in range(0, 28, 4)]
    assert max(abs(v) for row in fine for v in row) < 52
    assert abs(fmean(map(fmean, fine))-fmean(map(fmean, coarse))) < 1e-10
    basin = ("M4,40.5L7,36 12,35 14,29 20,28 24,24 26,17 32,14 39,16 44,14 "
             "49,17 56,16 59,19 65,16 69,10 75,10 80,6 88,5 93,9 98,8 101,14 "
             "107,16 111,19 118,18 121,21 126,19 132,23 131,29 136,31 135,36 "
             "140,40.5 136,45 132,46 127,52 123,51 122,57 116,61 110,61 105,67 "
             "100,66 94,74 87,75 82,78 77,75 71,76 66,72 59,73 55,68 49,70 "
             "43,67 40,62 36,63 31,60 24,61 18,56 18,52 11,52 8,46 5,45Z")
    fig = Paper("Spatial resolution of water storage anomalies",
                "A synthetic basin at 12 and 3 km resolution, with a common colour scale. "
                "Coarse values are means of sixteen fine cells. The profile follows the same row.")
    fig.items.append(f'<defs><clipPath id="basin"><path d="{basin}"/></clipPath></defs>')
    scale = 456/144
    top, bottom = 111, 377
    for x0, grid, step, letter, title in [(78, coarse, 12, "a", "Coarse grid"),
                                          (604, fine, 3, "b", "Downscaled grid")]:
        fig.panel(x0, 94, letter, title)
        fig.text(x0+456, 94, f"{step} km", 18, SOFT, "end", True)
        fig.box(x0, top, 456, 266, "#FAFCFC", EDGE)
        for x in range(0, 145, 24):
            xp = x0+x*scale
            if 0 < x < 144:
                fig.line(xp, top, xp, bottom)
            fig.text(xp, 398, x, 15, SOFT, "middle")
        for y in range(0, 85, 12):
            yp = bottom-y*scale
            if 0 < y < 84:
                fig.line(x0, yp, x0+456, yp)
            fig.text(x0-11, yp+5, y, 15, SOFT, "end")
        fig.text(x0+228, 420, "Easting (km)", 16, SOFT, "middle")
        fig.items.append(f'<g transform="translate({x0} {top}) scale({scale})"><g clip-path="url(#basin)">')
        fig.raster(grid, step, step)
        fig.items.append("</g>")
        fig.shape(basin, "#355563", .53)
        fig.items.append("</g>")
        yp = top+40.5*scale
        fig.line(x0+4*scale, yp, x0+140*scale, yp, "#FFFFFF", 3.5)
        fig.line(x0+4*scale, yp, x0+140*scale, yp, INK, 1.7, "6 4")
        for x, mark in [(4, "A"), (140, "A′")]:
            xp = x0+x*scale
            fig.dot(xp, yp, 4, INK, "#FFFFFF", 1.5)
            fig.text(xp, yp-11, mark, 17, INK, "middle", True)
    fig.text(25, 244, "Northing (km)", 16, SOFT, "middle", vertical=True)
    fig.legend(1094, top, bottom-top)
    fig.panel(78, 460, "c", "Profile along A–A′")
    fig.line(729, 454, 766, 454, RUST, 3)
    fig.text(775, 460, "12 km grid", 16)
    fig.line(893, 454, 930, 454, BLUE, 3)
    fig.dot(911.5, 454, 3.8, BLUE)
    fig.text(939, 460, "3 km grid", 16)
    X = lambda x: 78+x*982/144
    Y = lambda v: 548-v*1.47
    for value in (-48, -24, 0, 24, 48):
        yp = Y(value)
        fig.line(X(0), yp, X(144), yp, EDGE if not value else GRID)
        fig.text(67, yp+5, num(value), 15, SOFT, "end")
    fig.text(25, 548, "Anomaly (mm)", 16, SOFT, "middle", vertical=True)
    for x in range(0, 145, 24):
        fig.text(X(x), 642, x, 15, SOFT, "middle")
    fig.text(X(72), 670, "Easting (km)", 16, SOFT, "middle")
    step_points = []
    for j, val in enumerate(coarse[3]):
        step_points.extend([(X(max(4, 12*j)), Y(val)), (X(min(140, 12*(j+1))), Y(val))])
    fig.shape(path(step_points), RUST, 2.7)
    trace = [(X(3*j+1.5), Y(v)) for j, v in enumerate(fine[13]) if 4 <= 3*j+1.5 <= 140]
    fig.shape(path(trace), BLUE, 2.9)
    for x, y in trace:
        fig.dot(x, y, 3.45, BLUE, "white", .95)
    fig.save("field.svg")


def temporal():
    # Twelve synthetic sub-basins over eight complete calendar years.
    def value(i, t):
        phase = (t-2)*pi/6
        return (17*sin(phase+i*.14) + 6*cos(phase*2-i*.26) + 9*cos(t*.105)
                + 7*sin(t*.23+i*.54) + 4*cos(t*.47-i*.6) + (i-5.5)*.9)
    months = range(96)
    gap = range(45, 52)
    grid = [[None if t in gap else value(i, t) for t in months] for i in range(12)]
    assert max(abs(v) for row in grid for v in row if v is not None) < 52
    fig = Paper("Monthly water storage anomalies",
                "One regional mean and the 10th to 90th percentile range of twelve synthetic "
                "sub-basins. Both panels omit the same seven months and share a time axis.")
    fig.panel(94, 95, "a", "Regional series")
    fig.line(511, 89, 549, 89, BLUE, 3.2)
    fig.text(560, 95, "Mean", 16)
    fig.box(655, 81, 28, 15, "#B8DFE2")
    fig.text(693, 95, "10th–90th percentile", 16)
    fig.box(887, 81, 28, 15, GAP)
    fig.text(925, 95, "Missing months", 16)
    X = lambda t: 94+t*10
    Y = lambda v: 218-v*2.2
    for t in range(0, 97, 12):
        fig.line(X(t), Y(48), X(t), Y(-48))
    for v in (-48, -32, -16, 0, 16, 32, 48):
        fig.line(X(0), Y(v), X(96), Y(v), EDGE if not v else GRID)
        fig.text(83, Y(v)+5, num(v), 15, SOFT, "end")
    fig.text(32, 218, "Anomaly (mm)", 17, SOFT, "middle", vertical=True)
    fig.box(X(gap.start), Y(48), len(gap)*10, Y(-48)-Y(48), GAP)
    for part in (range(gap.start), range(gap.stop, 96)):
        lower, upper, mean = [], [], []
        for t in part:
            ranked = sorted(row[t] for row in grid)
            x = X(t+.5)
            # Linear interpolation at indices 1.1 and 9.9 of 12 sorted values.
            lower.append((x, Y(.9*ranked[1]+.1*ranked[2])))
            upper.append((x, Y(.1*ranked[9]+.9*ranked[10])))
            mean.append((x, Y(fmean(ranked))))
        fig.shape(path(upper+lower[::-1])+"Z", fill="#B8DFE2")
        fig.shape(path(mean), BLUE, 3.1)
        for i in (0, -1):
            fig.dot(*mean[i], 3.5, BLUE)
    fig.panel(94, 371, "b", "Sub-basin anomalies")
    fig.text(X(96), 371, "Monthly values", 16, SOFT, "end")
    fig.raster(grid, 10, 19, X(0), 389)
    for i in range(12):
        fig.text(83, 389+19*i+14.5, f"S{i+1:02}", 15, SOFT, "end")
        if i:
            fig.line(X(0), 389+19*i, X(96), 389+19*i, "#FFFFFF", .75)
    fig.text(32, 503, "Sub-basin", 17, SOFT, "middle", vertical=True)
    for t in range(0, 96, 12):
        if t:
            fig.line(X(t), 389, X(t), 617, "#FFFFFF", 2)
        for y in (345, 640):
            fig.text(X(t+6), y, 2010+t//12, 16, SOFT, "middle")
    fig.box(X(0), 389, 960, 228, stroke=EDGE, width=.8)
    fig.legend(1094, 389, 228)
    fig.text(X(48), 670, "Year", 17, SOFT, "middle")
    fig.save("temporal.svg")


if __name__ == "__main__":
    field()
    temporal()
