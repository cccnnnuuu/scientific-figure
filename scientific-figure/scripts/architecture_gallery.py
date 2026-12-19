"""Render a catalogue of independent model symbols using only synthetic inputs.

Run in scripts/:
    python architecture_gallery.py --output example/architecture.json
    python render.py example/architecture.json --out example
"""
import argparse
from math import cos, exp, pi, sin
from pathlib import Path

from architecture import (
    BLUE, INK, ORANGE, TEAL, VIOLET, WHITE, WIRE, Canvas,
    attention_map, dark, fusion, matrix, mix, mlp, operator,
    residual_add, series, tokens, vector, volume,
)


def waveforms(count, steps):
    """Bounded periodic signals with distinct phase and frequency."""
    return [
        [
            .66 * sin(2 * pi * t / steps * (1 + i / 5) + i * .89)
            + .34 * cos(2 * pi * t / steps * 3 - i * .67)
            for t in range(steps)
        ]
        for i in range(count)
    ]


def weights(heads, variables):
    """Synthetic, row-normalized attention with different patterns per head."""
    result = []
    for h in range(heads):
        rows = []
        for q in range(variables):
            scores = [
                exp(.9 * cos(q * .64 + k * 1.43) + 2 * (k == (q + h) % variables))
                for k in range(variables)
            ]
            total = sum(scores)
            rows.append([v / total for v in scores])
        result.append(rows)
    return result


def build():
    c = Canvas(2100, 1380, "模型架构图组件图鉴")
    c.spec["data_source"] = "Synthetic teaching examples. Each panel is independent."
    rule = mix(WIRE, WHITE, .75)
    c.text(64, 62, "模型架构图组件图鉴", 48, INK, True, align="left")
    c.text(2036, 66, "scientific-figure   /   architecture", 30, WIRE, align="right")
    c.line([(64, 118), (2036, 118)], INK, 3)
    for x in [714, 1386]:
        c.line([(x, 144), (x, 1264)], rule, 1.5)
    for y in [508, 898, 1288]:
        c.line([(64, y), (2036, y)], rule, 1.5)
    c.text(64, 1331, "各格独立示意，数据由脚本合成。标注为原始维度，色阶仅在各自图中比较。",
           24, WIRE, align="left")

    def panel(i, title, function, caption, color):
        """Set headings and return the top-left corner of the 628 × 390 cell."""
        x, y = 64 + ((i - 1) % 3) * 672, 118 + ((i - 1) // 3) * 390
        c.text(x, y + 45, f"{i:02d}", 31, dark(color), True, align="left")
        c.text(x + 62, y + 44, title, 31, INK, True, align="left")
        c.text(x + 625, y + 46, function + "()", 24, dark(color), align="right")
        c.text(x + 314, y + 348, caption, 24, WIRE, width=614)
        return x, y

    signals = waveforms(8, 16)
    features = waveforms(8, 32)
    colors = [BLUE, TEAL, ORANGE, VIOLET]

    x, y = panel(1, "多变量序列", "series", "8 个变量各有 16 步，展示前 4 条", BLUE)
    series(c, "signals", x + 66, y + 91, 496, 218, signals[:4], colors, limits=(-1, 1))

    x, y = panel(2, "输入矩阵", "matrix", "8 行变量 × 16 列时间步", BLUE)
    matrix(c, "observations", x + 98, y + 92, 432, 216, signals, BLUE, limits=(-1, 1))

    x, y = panel(3, "立体特征块", "volume", "8 个通道 × 16 步，斜面表示透视", TEAL)
    volume(c, "block", x + 100, y + 89, 428, 222, signals, TEAL, dx=36, dy=26, limits=(-1, 1))

    x, y = panel(4, "变量令牌", "tokens", "每行 32 维，突出第 8 个变量", BLUE)
    tokens(c, "variables", x + 92, y + 90, 444, 220, features, BLUE,
           bins=16, highlight=7, accent=ORANGE)

    x, y = panel(5, "多头注意力", "attention_map", "共 4 个头，正面为第 1 头的 8 × 8 权重", TEAL)
    attention_map(c, "heads", x + 198, y + 84, 232, 232, weights(4, 8), TEAL, index=0)

    x, y = panel(6, "全连接网络", "mlp", "32 → 8 → 4 → 1，首列抽样显示", VIOLET)
    mlp(c, "regression", x + 85, y + 96, 458, 208, [32, 8, 4, 1], VIOLET, max_nodes=10)

    x, y = panel(7, "向量与算子", "vector", "相邻两项取均值，32 维变为 16 维", ORANGE)
    values = features[2]
    means = [(a + b) / 2 for a, b in zip(values[::2], values[1::2])]
    vector(c, "values", x + 82, y + 89, 40, 224, values, ORANGE,
           bins=32, mode="mean", limits=(-1, 1))
    operator(c, "pool", x + 196, y + 166, 236, 70, "AvgPool1d   k = s = 2", ORANGE)
    vector(c, "means", x + 506, y + 145, 40, 112, means, ORANGE,
           bins=16, mode="mean", limits=(-1, 1))
    c.link("values", "pool")
    c.link("pool", "means")

    x, y = panel(8, "多路特征拼接", "fusion", "沿特征轴拼接，8 + 16 + 8 = 32 维", TEAL)
    arrays = [features[0][:8], features[1][:16], features[2][:8]]
    fusion(c, "joined", x + 443, y + 89, 42, 224, arrays, colors[:3])
    c.text(x + 532, y + 201, "32", 26, INK, True)
    for i, (values, color) in enumerate(zip(arrays, colors)):
        center = y + 117 + 84 * i
        key = f"branch{i}"
        width = 13 * len(values)
        vector(c, key, x + 306 - width, center - 18, width, 36, values, color,
               bins=len(values), vertical=False)
        c.text(x + 266 - width, center, str(len(values)), 24, dark(color), True)
        c.link(key, (x + 440, center), color=dark(color))

    x, y = panel(9, "残差相加", "residual_add", "两路各 32 维，同形状逐项相加", VIOLET)
    signal = features[5]
    activated = [max(0, v) for v in signal]
    combined = [v + a for v, a in zip(signal, activated)]
    vector(c, "input", x + 54, y + 148, 42, 160, signal, VIOLET,
           bins=16, mode="mean", limits=(-1, 2))
    operator(c, "activation", x + 184, y + 193, 148, 70, "ReLU", VIOLET)
    residual_add(c, "sum", x + 424, y + 228, (len(signal),), (len(activated),), r=24)
    vector(c, "output", x + 532, y + 148, 42, 160, combined, VIOLET,
           bins=16, mode="mean", limits=(-1, 2))
    c.link("input", "activation")
    c.link("activation", "sum")
    c.link("input", "sum", start="T", end="T", via=[(x + 75, y + 102), (x + 424, y + 102)])
    c.link("sum", "output")
    return c


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path, help="Destination for diagram JSON")
    args = parser.parse_args()
    print(build().save(args.output))


if __name__ == "__main__":
    main()
