"""Inspect diagram objects and connections before export. Leaves the layout untouched."""
import argparse
from collections import Counter
from itertools import combinations
import json
from math import isfinite
from pathlib import Path
import re
from statistics import median

from publish import overlap
from text_preflight import exceeds, label_box
from render import port, read


# Soft starting points for this skill, not rules imposed by any journal.
TEXT_AREA_PCT = 18
BOX_PCT = 75
MIN_GROUPS = 8
DETAIL_PITCH_EM = .5
MIN_CONTRAST = 3.
PICTORIAL = {"conv", "conv1d", "conv2d", "depth_conv", "conv_stack",
             "concat", "fusion", "matrix", "attention_map", "tokens", "volume", "series"}
REVIEW = re.compile(
    r"待核[实对]|需(?:人工)?复核|待确认|检查清单|"
    r"\b(?:TODO|FIXME|confirm intended|needs? checking|before reporting|"
    r"to be (?:verified|confirmed)|manual review|recalculate from)\b", re.I)


def _bounds(n):
    return n["x"], n["y"], n["x"] + n["w"], n["y"] + n["h"]


def _pierces(p, q, box):
    """Clip a finite segment to the open interior, allowing 0.5 px on the border."""
    lo, hi = 0., 1.
    for k in (0, 1):
        a, b = box[k] + .5, box[k + 2] - .5
        dx = q[k] - p[k]
        if b <= a:
            return False
        if abs(dx) < 1e-9:
            if not a < p[k] < b:
                return False
        else:
            u, v = (a - p[k])/dx, (b - p[k])/dx
            lo, hi = max(lo, min(u, v)), min(hi, max(u, v))
    return hi > lo + 1e-9


def _cross(a, b, c, d):
    """Strict crossings only. Split ports, T junctions and shared tracks are allowed."""
    def side(p, q, r):
        return (q[0]-p[0])*(r[1]-p[1]) - (q[1]-p[1])*(r[0]-p[0])
    return (side(a, b, c)*side(a, b, d) < -1e-8 and
            side(c, d, a)*side(c, d, b) < -1e-8)


def _wire_checks(edges, nodes, groups, boxes):
    paths = {}
    text_hits, group_hits, crossings = [], [], []
    for e in edges:
        # The planner can submit a Canvas in memory, without render.read().
        points = e.get("points") or [
            port(nodes[e["source"]], e.get("exit", "R")), *e.get("via", []),
            port(nodes[e["target"]], e.get("entry", "L"))]
        segs = list(zip(points, points[1:]))
        paths[e["id"]] = segs
        ends = {e["source"], e["target"], e.get("segment_of")}
        for key, box in boxes.items():
            if key not in ends and any(_pierces(a, b, box) for a, b in segs):
                text_hits.append([e["id"], key])
        for key, g in groups.items():
            if key in ends:
                continue
            x, y, r, btm = bound = _bounds(g)
            # Older hand layouts pin to anonymous points just inside the intended
            # component. Its connector is not passing through a third component.
            if any(x-.5 <= u <= r+.5 and y-.5 <= v <= btm+.5 for u, v in (points[0], points[-1])):
                continue
            if any(_pierces(a, b, bound) for a, b in segs):
                group_hits.append([e["id"], key])
    for i, j in combinations(paths, 2):
        if any(_cross(a, b, c, d) for a, b in paths[i] for c, d in paths[j]):
            crossings.append([i, j])
    return text_hits, group_hits, crossings


def _text_panel(group, nodes):
    kinds = [nodes[k]["kind"] for k in group["members"]]
    return "text" in kinds and [k for k in kinds if k != "text"] in (["round"], ["rect"])


def _declares(meta, choices):
    return any(str(meta.get(field, "")).lower() in choices for field in ("kind", "op", "visual"))


def _luminance(rgb):
    def linear(channel):
        return channel/12.92 if channel <= .04045 else ((channel+.055)/1.055)**2.4
    return sum(w*linear(int(rgb[i:i+2], 16)/255)
               for w, i in zip((.2126, .7152, .0722), (1, 3, 5)))


def _contrasts(panels, nodes):
    """Only evaluate simple, opaque labels with an unambiguous background."""
    result = {}
    for key in panels:
        parts = [nodes[k] for k in nodes[key]["members"]]
        bg = next(n for n in parts if n["kind"] != "text").get("fill", "none")
        if not bg.startswith("#"):
            continue
        for n in parts:
            fg = n.get("color", "none")
            if n["kind"] == "text" and fg.startswith("#"):
                a, b = sorted((_luminance(bg), _luminance(fg)))
                result[n["id"]] = (b+.05)/(a+.05)
    return result


def _attention_colors(g, meta, nodes):
    """Inspect the actual filled cell paths of a measured attention_map."""
    shape = meta.get("shape") or ()
    if len(shape) != 3 or meta.get("schematic") or not all(type(n) is int for n in shape):
        return None
    colors = Counter()
    for key in g["members"]:
        n = nodes[key]
        if n["kind"] == "path" and n.get("fill", "none") != "none":
            colors[n["fill"]] += len(n["parts"])
    count = sum(colors.values())
    if count and count == shape[-2]*shape[-1]:
        return dict(cells=count, levels=len(colors), dominant_pct=_pct(max(colors.values()), count))
    return None


def _pct(part, total):
    return round(100*part/total, 3) if total else None


def _check_flow(architecture, groups, edges, nodes, meta, flag):
    """Compare declared model arcs with directed connectors, including free fusion pins."""
    flow = architecture.get("flow")
    if flow is None:
        flag("flow_unavailable", "无逻辑连线清单，未核对模型支路的连通性。", severity="info")
        return None, []
    mapping = architecture.get("node_groups", {})
    mapped = {k: mapping.get(k, k) for pair in flow for k in pair}
    missing = [k for k, g in mapped.items() if g not in groups]
    if missing:
        flag("missing_model_group", "逻辑节点缺少可见分组。请核对节点映射。", missing, "error")
    # 'logical' records drawing intent. Never let a stale hint stand in for
    # the physical arrow after a node or an endpoint has been moved.
    model_groups = set(mapped.values())
    proxies = {}
    for e in edges:
        if (e.get("role") == "view" and e.get("arrow", True)
                and e["source"] in model_groups and e["target"] in groups
                and e["target"] not in model_groups):
            proxies.setdefault(e["target"], set()).add(e["source"])
    # Automatic fusion segments are ordered exactly like the incoming model arcs.
    incoming = {}
    for a, b in flow:
        incoming.setdefault(mapped[b], []).append(mapped[a])
    actual = set()
    for e in edges:
        if not e.get("arrow", True) or e.get("role") == "view":
            continue
        source, target = e["source"], e["target"]
        if source in proxies and len(proxies[source]) == 1:
            source = next(iter(proxies[source]))
        if e.get("segment_of"):
            group = e["segment_of"]
            if group not in groups or source not in incoming.get(group, ()):
                continue
            # A free connector pin must touch the claimed segment. For older
            # hand layouts with no segment boxes, check the entire group.
            x, y, right, bottom = _bounds(groups[group])
            segments = meta.get(group, {}).get("segments")
            if segments:
                if len(segments) != len(incoming[group]):
                    continue
                x, y, w, h = segments[incoming[group].index(source)]["box"]
                right, bottom = x+w, y+h
            u, v = port(nodes[target], e.get("entry", "L"))
            if not (x-.5 <= u <= right+.5 and y-.5 <= v <= bottom+.5):
                continue
            target = group
        actual.add((source, target))
    absent = [[a, b] for a, b in flow if (mapped[a], mapped[b]) not in actual]
    if absent:
        flag("missing_model_edge", "部分逻辑连线缺失或箭头方向不一致。请核对分支及融合入口。",
             [f"{a} → {b}" for a, b in absent], "error")
    return len(flow), absent


def analyze(d, *, width_mm=None, min_pt=None):
    """Analyze a render.read() layout or a Canvas.spec. Report percentages, not fractions."""
    issues = []

    def flag(code, msg, ids=(), severity="warning"):
        issues.append(dict(code=code, severity=severity, message=msg, ids=list(ids)))

    width, height = d["width"], d["height"]
    area = width * height
    nodes = {n["id"]: n for n in d["nodes"]}
    edges = d.get("edges", [])
    groups = {k: n for k, n in nodes.items() if n.get("members")}
    labels = {k: n for k, n in nodes.items() if n.get("text", "").strip()}
    text_boxes = [k for k, g in groups.items() if _text_panel(g, nodes)]
    all_meta = d.get("components") or {}
    meta = {k: all_meta[k] for k in groups if isinstance(all_meta.get(k), dict)
            and any(all_meta[k].get(attr) for attr in ("kind", "op", "visual"))}
    design = all_meta.get("design") or {}
    if width_mm is None:
        width_mm = d.get("width_mm") or design.get("target_width_mm")
    for value in (width_mm, min_pt):
        if value is not None and (not isfinite(value) or value <= 0):
            raise ValueError("Expected a positive finite width or font size")
    if min_pt and not width_mm:
        raise ValueError("Supply --width-mm for a physical font check")

    sizes = {k: n.get("size", 22) for k, n in labels.items()}
    boxes, fallback = {}, []
    for key, n in labels.items():
        try:
            boxes[key] = label_box(n, d, sizes[key])
        except (OSError, ValueError) as exc:
            # Give other checks a chance on machines without the requested fonts.
            boxes[key] = _bounds(n)
            fallback.append((key, str(exc)))
    if fallback:
        flag("font_fallback", "字体测量失败，相关文字用外框估算。"+fallback[0][1],
             [key for key, _ in fallback])
    measured = sum((x2-x)*(y2-y) for x, y, x2, y2 in boxes.values())
    body_size = median(sizes.values()) if sizes else None
    area_pct = _pct(measured, area)
    box_pct = _pct(len(text_boxes), len(groups))
    if not groups or len(meta) < len(groups):
        flag("partial_metadata", "缺少部分或全部语义分组。仅核对已标注的算子，未标注处需看图确认。",
             [k for k in groups if k not in meta], "info")
    expected, missing = _check_flow(d.get("architecture") or {}, groups, edges, nodes, meta, flag)
    if len(groups) >= MIN_GROUPS and box_pct >= BOX_PCT:
        flag("text_panels", "文字框占比较高。先检查模型主干能否用图形表达，保留必要的输入说明。", text_boxes)
    if area_pct >= TEXT_AREA_PCT:
        flag("label_density", "标签面积较大。优先将运行参数和长说明移到图注，保留关键维度与单位。")
    contrasts = _contrasts(text_boxes, nodes)
    faint = [k for k, value in contrasts.items() if value < MIN_CONTRAST]
    if faint:
        flag("low_contrast", "文字与同组底色的对比度偏低。请核对缩印后的可读性。", faint)
    ops = [k for k in text_boxes if _declares(meta.get(k, {}), PICTORIAL)]
    if ops:
        flag("text_only_ops", "组件只画了单框和文字。核对是否需要特征块、矩阵或分段向量。", ops)
    editorial = [k for k, n in labels.items() if REVIEW.search(n["text"])]
    if editorial:
        flag("review_copy", "发现疑似审阅备注。确认后移至复核清单，保留读图必要的不确定性标注。", editorial)
    if d.get("text_fit"):
        flag("label_shrink", "部分标签自动缩小超过 5%。按最终版宽复核字号和留白。")

    attn = [k for k, m in meta.items() if _declares(m, {"attention_map"}) and k not in text_boxes]
    small, colors = [], {}
    for key in attn:
        levels = _attention_colors(groups[key], meta[key], nodes)
        if levels:
            colors[key] = levels
        shape = meta[key].get("shape") or ()
        if body_size and len(shape) >= 2 and all(isinstance(n, int) and n > 0 for n in shape[-2:]):
            g = groups[key]
            if min(g["h"]/shape[-2], g["w"]/shape[-1]) < DETAIL_PITCH_EM*body_size:
                small.append(key)
    if small:
        flag("attention_pitch", "注意力图网格相对正文字号偏小。若需分辨单元格，请放大或单列详图。", small)

    colliding = [[a, b] for a, b in combinations(boxes, 2) if overlap(boxes[a], boxes[b])]
    outside = [k for k, n in nodes.items() if n["x"] < 0 or n["y"] < 0 or
               n["x"] + n["w"] > width + .01 or n["y"] + n["h"] > height + .01]
    if outside:
        flag("canvas_bounds", "图元超出画布。", outside, "error")
    overflow = [k for k, (x, y, r, b) in boxes.items()
                if exceeds(nodes[k],r-x,b-y)]
    if overflow:
        flag("label_overflow", "预计文字超出文本框。请调整框宽或重排。", overflow)
    text_hits, group_hits, crossings = _wire_checks(edges, nodes, groups, boxes)
    pairs = dict(text_overlaps=colliding, edge_text_hits=text_hits,
                 edge_group_hits=group_hits, edge_crossings=crossings)
    for code, message in (
        ("text_overlaps", "文字包围框相交。复核上下标、公式和实际字形。"),
        ("edge_text_hits", "连线中心穿过文字包围框。检查箭头附近文字。"),
        ("edge_group_hits", "连线经过其他分组的外框。检查是否穿过内容或仅经过空白。"),
        ("edge_crossings", "连线存在交叉。确认分支关系并考虑调整折点。")):
        if pairs[code]:
            ids = dict.fromkeys(k for pair in pairs[code] for k in pair)
            flag(code, f"{len(pairs[code])} 对" + message, ids)
    pt = {k: s*width_mm*72/(width*25.4) for k, s in sizes.items()} if width_mm else {}
    if min_pt:
        small_type = [k for k, v in pt.items() if v+.005 < min_pt]
        if small_type:
            flag("small_type", "部分标签低于给定的字号目标。请复核上下标或重新排版。", small_type)

    metrics = dict(
        groups=len(groups), components=len(meta), metadata_coverage_pct=_pct(len(meta), len(groups)),
        text_box_groups=len(text_boxes), text_box_pct=box_pct, text_only_ops=ops,
        labels=len(labels), characters=sum(len(n["text"]) for n in labels.values()),
        text_area_pct=area_pct, review_labels=len(editorial), font_fallbacks=len(fallback),
        contrast_labels=len(contrasts), min_contrast=round(min(contrasts.values()), 3) if contrasts else None,
        attention_area_pct=_pct(sum(groups[k]["w"]*groups[k]["h"] for k in attn), area) if attn else None,
        flow_expected=expected, flow_missing=len(missing) if expected is not None else None,
        edges=len(edges), width_mm=width_mm, min_font_pt=round(min(pt.values()), 3) if pt else None,
        **{k: len(v) for k, v in pairs.items()})
    severities = {i["severity"] for i in issues}
    status = "fail" if "error" in severities else "review" if "warning" in severities else "pass"
    return dict(status=status, metrics=metrics, issues=issues, pairs=pairs, missing_flow=missing,
                text_box_ids=text_boxes, attention_ids=attn, attention_colors=colors)


def write_report(report, out):
    """Write a human review and a complete machine-readable report."""
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    m = report["metrics"]
    status = {"pass": "已测项未见异常", "review": "需看图复核", "fail": "发现错误"}[report["status"]]
    coverage = ("未核验" if m["flow_expected"] is None else
                f"{m['flow_expected'] - m['flow_missing']} / {m['flow_expected']}")

    def pct(value):
        return f"{value:.2f}%" if value is not None else "未判定"

    lines = [
        "# 架构图视觉检查", "", f"**{status}**", "",
        "| 检查项 | 测量值 |", "| --- | --- |",
        f"| 具备语义标注的分组 | {m['components']} / {m['groups']} |",
        f"| 单框加文字 | {m['text_box_groups']} / {m['groups']} · {pct(m['text_box_pct'])} |",
        f"| 字符数与估算文字面积 | {m['characters']} · {pct(m['text_area_pct'])} |",
        f"| 已识别的注意力图面积 | {pct(m['attention_area_pct'])} |",
        f"| 逻辑连线匹配 | {coverage} |",
        f"| 疑似审阅备注 | {m['review_labels']} |",
        f"| 标签相交 | {m['text_overlaps']} 对 |",
        f"| 连线与标签、其他组外框相交 | {m['edge_text_hits']} 对、{m['edge_group_hits']} 对 |",
        f"| 连线交叉 | {m['edge_crossings']} 对 |", ""]
    if m["min_font_pt"] is not None:
        lines.extend([f"按 {m['width_mm']:g} mm 版宽估计，最小标签为 {m['min_font_pt']:.2f} pt。", ""])
    if m["contrast_labels"]:
        lines.extend([f"在 {m['contrast_labels']} 个单框纯色标签中，最低文字对比度为 {m['min_contrast']:.2f}∶1。", ""])
    for key, stats in report["attention_colors"].items():
        lines.extend([f"注意力图 {key} 的 {stats['cells']} 个单元格用了 {stats['levels']} 种填色，"
                      f"出现最多的颜色占 {pct(stats['dominant_pct'])}。请结合原始分布核对色阶。", ""])
    if report["issues"]:
        lines.extend(["## 复核位置", ""])
    for issue in report["issues"]:
        ids = "、".join(issue["ids"][:8])
        if len(issue["ids"]) > 8:
            ids += " 等"
        prefix = {"error": "错误", "warning": "提醒", "info": "范围"}[issue["severity"]]
        lines.append(f"- **{prefix}**　{issue['message']}" + (f"涉及 {ids}。" if ids else ""))
    lines.extend(["", "文字面积按字体包围框估算，连线仅检查显式连接器。形状及面积比例只作提示。"
                  "未标注的内容、实际可读性和科学含义需结合预览与模型代码判断。逐项编号见同目录 JSON。", ""])
    (out/"visual_audit.json").write_text(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False)
                                         + "\n", encoding="utf8")
    (out/"visual_audit.md").write_text("\n".join(lines), encoding="utf8")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("layout", type=Path)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--width-mm", type=float)
    ap.add_argument("--min-pt", type=float)
    ap.add_argument("--strict", action="store_true", help="Also return status 2 for review warnings")
    args = ap.parse_args()
    try:
        result = analyze(read(args.layout), width_mm=args.width_mm, min_pt=args.min_pt)
        write_report(result, args.out)
    except (KeyError, ValueError, OSError) as exc:
        ap.error(str(exc))
    print(result["status"], len(result["issues"]), "checks flagged", args.out/"visual_audit.md")
    if result["status"] == "fail" or (args.strict and result["status"] == "review"):
        raise SystemExit(2)


if __name__ == "__main__":
    main()
