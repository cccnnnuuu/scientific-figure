"""Text checks shared by normal diagrams, architecture reviews and journal fitting."""
import math
import re
import sys

def normalize(text):
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _height(count, size):
    # Keep the same height estimate as the journal fitter. Baselines are 1.2 em apart.
    return (.99 + (count - 1) * 1.2) * size


def _width(line, node, scene, size):
    # Journal --plan does not require rendering dependencies.
    from vector_export import DEFAULT_FONT, _runs
    family = node.get("font") or scene.get("font") or DEFAULT_FONT
    return sum(w for _, _, w in _runs(line, family, bool(node.get("bold")), size,
                                       node.get("italic", False)))


def label_box(n, d, sz):
    """Estimated ink box in local axes. Preserve the original alignment and line breaks."""
    lines = normalize(n["text"]).split("\n")
    w = max(_width(line, n, d, sz) for line in lines)
    h = _height(len(lines), sz)
    fraction = {"left": 0, "right": 1, "center": .5}[n.get("align", "center")]
    x = n["x"] + fraction * (n["w"] - w)
    y = n["y"] + (n["h"] - h) / 2
    return x, y, x+w, y+h


def exceeds(node, w, h):
    """A per-label waiver only covers box size, never missing fonts or glyphs."""
    return node.get("allow_text_overflow") is not True and (
        w > node["w"] + 1 or h > node["h"] + 1)


# Break at spaces or between Chinese characters. Keep words, formula tokens and
# non-breaking spaces intact. These are suggestions, never edits to the layout.
_TOKENS = re.compile(r"[ \t]+|[\u3400-\u9fff]|[^ \t\u3400-\u9fff]+")


def _suggest(line, node, scene, size):
    result = []
    current, gap, width = "", "", 0
    for m in _TOKENS.finditer(line):
        word = m.group()
        if word.isspace():
            gap = word
            continue
        token = gap + word if current else word
        advance = _width(token, node, scene, size)
        if current and width + advance > node["w"]:
            result.append(current)
            current, width = word, _width(word, node, scene, size)
        else:
            current += token
            width += advance
        gap = ""
        if width > node["w"]:
            return None  # A single unbreakable token already exceeds the width.
    return result + [current] if result else None


def inspect_text(scene):
    """Return diagnostics in source order. Always measure even waived labels."""
    findings = []
    for n in scene["nodes"]:
        if not n.get("text"):
            continue
        key = n["id"]
        if type(n.get("allow_text_overflow", False)) is not bool:
            raise ValueError(f"{key}: allow_text_overflow must be true or false")
        size = n.get("size", 22)
        if type(size) not in (int, float) or not math.isfinite(size) or size <= 0:
            raise ValueError(f"{key}: invalid text size")
        lines = normalize(n["text"]).split("\n")
        new_count = len(lines)
        for number, line in enumerate(lines, 1):
            try:
                width = _width(line, n, scene, size)
            except (OSError, ValueError) as exc:
                weight = "粗体" if n.get("bold") else "常规"
                findings.append(("font_error", key, f"第 {number} 行（{weight}）{exc}"))
                continue
            if not exceeds(n, width, 0):
                continue
            msg = (f"第 {number} 行宽 {width:.2f} px，可用 {n['w']:g} px，"
                   f"超出 {width-n['w']:.2f} px。单行需至少 {math.ceil(width)} px。")
            wrapped = _suggest(line, n, scene, size)
            if wrapped:
                new_count += len(wrapped) - 1
                msg += " 建议换行 " + r"\n".join(wrapped)
            findings.append(("text_width", key, msg))
        h = _height(len(lines), size)
        if exceeds(n, 0, h):
            findings.append(("text_height", key,
                             f"{len(lines)} 行估计高 {h:.2f} px，可用 {n['h']:g} px。"))
        if new_count > len(lines) and _height(new_count, size) > n["h"]:
            findings.append(("wrap_height", key,
                             f"按建议排成 {new_count} 行需约 {math.ceil(_height(new_count, size))} px 高，"
                             f"当前高 {n['h']:g} px。请同时增高，或加宽后减少行数。"))
    return findings


def preflight(scene, *, strict=False):
    """Warn without rewriting text. Font failures and strict-mode issues block export."""
    findings = inspect_text(scene)
    for code, key, detail in findings:
        print(f"[{code}] {key}  {detail}", file=sys.stderr)
    if any(code == "font_error" for code, _, _ in findings):
        raise ValueError("字体预检失败，请检查上面列出的节点和字体。")
    if strict and findings:
        raise ValueError("文字预检未通过，请调整文本框或换行。")
    return findings
