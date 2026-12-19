"""Rebuild a synthetic intensity diagram from a Pillow bitmap and a checked plan.

Run python examples/reproduction_demo.py --out demo in the repository root.
For custom TrueType faces, set FLOW_FONT and FLOW_FONT_BOLD before running.
"""

import argparse
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scientific-figure" / "scripts"))
import reproduce
from architecture.canvas import _face


INK = "#18344A"
WIRE = "#455E72"


def field():
    """A deterministic, positive field with two lobes and fine texture."""
    y, x = np.mgrid[0:136, 0:250]
    values = np.exp(-((x - 84) / 60) ** 2 - ((y - 81) / 41) ** 2)
    values += .72 * np.exp(-((x - 173) / 41) ** 2 - ((y - 47) / 31) ** 2)
    values += np.random.default_rng(31).uniform(.02, .14, x.shape)
    colors = np.array([[29, 45, 91], [35, 98, 142], [32, 161, 161],
                       [129, 207, 140], [252, 227, 107]])
    rgb = [np.interp(values / values.max(), np.linspace(0, 1, len(colors)), c) for c in colors.T]
    return Image.fromarray(np.dstack(rgb).astype("uint8"))


def font(name, size):
    face = _face(name, True)
    if face is None:
        raise RuntimeError("Set FLOW_FONT and FLOW_FONT_BOLD to installed TrueType files.")
    return face.font_variant(size=size)


def reference():
    """Draw the original directly, without calling the reconstruction renderer."""
    page = Image.new("RGB", (1000, 240), "white")
    draw = ImageDraw.Draw(page)
    page.paste(field(), (35, 72))
    draw.rectangle((374, 71, 626, 209), fill="#EDF5FD", outline="#417DAA", width=3)
    draw.rectangle((714, 71, 966, 209), fill="#EBF7F1", outline="#247F75", width=3)
    for x, title in ((160, "Synthetic field"), (500, "Peak intensity"), (840, "Scaled pixels")):
        draw.text((x, 48), title, font=font("Arial", 26), fill=INK, anchor="ms")
    for start, end in ((285, 375), (625, 715)):
        draw.line((start, 140, end - 6, 140), fill=WIRE, width=3)
        draw.polygon([(end - 12, 135), (end, 140), (end - 12, 145)], fill=WIRE)
    main = font("Times New Roman", 36)
    sub = font("Times New Roman", 25)
    fraction = font("Times New Roman", 32)
    draw.text((500, 153), "M = max(I)", font=main, fill=INK, anchor="ms")
    draw.text((805, 155), "z", font=main, fill=INK, anchor="rs")
    draw.text((806, 164), "i", font=sub, fill=INK, anchor="ls")
    draw.text((832, 155), "=", font=main, fill=INK, anchor="ms")
    draw.text((867, 131), "I", font=fraction, fill=INK, anchor="ms")
    draw.text((874, 139), "i", font=font("Times New Roman", 23), fill=INK, anchor="ls")
    draw.line((852, 144, 890, 144), fill=INK, width=2)
    draw.text((871, 171), "M", font=fraction, fill=INK, anchor="ms")
    return page


def checked_plan(draft):
    """Explicit transcription for this example only. Other images need review."""
    nodes = [
        dict(id="field", kind="sample", clip=[35, 72, 285, 208],
             reason="Preserve the individual synthetic pixel intensities and texture."),
        dict(id="peak", kind="rect", x=374, y=71, w=252, h=138, snap=dict(radius=3, paint=True)),
        dict(id="scaled", kind="rect", x=714, y=71, w=252, h=138, snap=dict(radius=3, paint=True)),
        dict(id="maximum", kind="formula", expr="M = max(I)", x=388, y=90, w=224, h=100,
             size=36, color=INK),
        dict(id="ratio", kind="formula", x=728, y=90, w=224, h=100, size=36, color=INK,
             expr=[{"base": "z", "sub": "i"}, " = ", {"frac": [{"base": "I", "sub": "i"}, "M"]}]),
    ]
    for key, text, x in (("input_title", "Synthetic field", 160),
                         ("peak_title", "Peak intensity", 500),
                         ("scaled_title", "Scaled pixels", 840)):
        nodes.append(dict(id=key, kind="text", text=text, font="Arial", bold=True,
                          ink=[x - 140, 12, x + 140, 64]))
    edges = [dict(id=target + "_link", source=source, target=target,
                  exit="R", entry="L", color=WIRE, lw=3)
             for source, target in (("field", "peak"), ("peak", "scaled"))]
    return dict(draft, nodes=nodes, edges=edges, orthogonal=True, draft=False)


def run(out):
    if out.exists() and any(out.iterdir()):
        raise FileExistsError("Choose a new or empty output directory.")
    with TemporaryDirectory() as directory:
        original = Path(directory) / "Peak_normalization.png"
        reference().save(original)
        draft = reproduce.scan(original, out)
    source = out / "source"
    reproduce.save(source / "layout.json", checked_plan(draft))
    reproduce.build(source / "layout.json", out)
    review = out / "review"
    objects, measures, comparison = [
        json.loads((review / filename).read_text(encoding="utf8"))
        for filename in ("objects.json", "measurements.json", "comparison.json")
    ]
    if (objects["grouped_math"] != ["maximum", "ratio"] or objects["native_math"]
            or objects["ppt_math"] != "group" or objects["rasters"] != ["field"]
            or list(out.rglob("*.pptx")) != [out / "figure.pptx"]
            or objects["ppt_segments"] != 2 or objects["ppt_diagonals"]
            or set(measures["snapped"]) != {"peak", "scaled"}
            or len(measures["labels"]) != 3 or measures["review"]
            or not 0 < measures["raster_fraction"] < .15
            or comparison["rgb_mae"] > 10 or not (review / "compare.html").is_file()):
        raise RuntimeError(f"Inspect the object and pixel reports in {review}")
    print("Verified three fitted labels, two snapped frames, two formulas and one local raster.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True, help="New or empty output directory")
    run(parser.parse_args().out)
