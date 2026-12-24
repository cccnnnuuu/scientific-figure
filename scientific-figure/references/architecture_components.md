# 模型架构图组件库

在技能根目录运行。组件生成已有 `render.py` 使用的布局 JSON。常见顺序分支和向量融合优先使用 [自动构图](layout_rules.md) 与 [组件选择规则](../assets/architecture_rules.json)。其他模型按实际结构单独编写构图脚本。绘图数据留在任务目录。用不同位置、视角、取舍回答当前模型的问题，避免把图鉴的网格当作整图模板。

## 先选表达，再连线

| 本地案例 | 可借鉴的表达 | 组件与使用条件 |
|---|---|---|
| 07-087、07-086 iTransformer | 序列按变量收为一行，突出读出位置，重复层单独展开 | `series`、`tokens`、`repeat_block`、`attention_map`。先核对令牌轴、投影、权重共享与取值下标。 |
| 07-130 DeepProfile、07-121 SSTNet | 一维特征逐级缩短，层组与回归头分开 | `conv_stack`、`volume`、`vector`。卷积步幅、池化、展平分别从代码核准。透视侧面不代表额外的数据轴。 |
| 07-128 MMGF、07-045 SpectralFormer | 多路等高对齐、在接入处复用颜色与维度 | `fusion` 按长度拼接向量，端口先后顺序与代码一致。若有门控或乘权，另用 `operator` 明画。 |
| 07-132 DenseSM、07-114 SGFNet | 总图保留路径，局部图拆开运算 | `matrix`、`mlp`、`residual_add`、`skip`。逐元素加法与沿轴拼接分别绘制。 |

先看对应原图或索引，区分参考风格与实际架构。没有激活数据时用明确标作示意的符号，避免把合成权重当观测。标注示意、截取层号、样本范围与归一化口径。模块名称、色系与方向贯穿整图和细图。虚线用于哪种关系须有图例。

## 立即试用

准备 Python、Pillow、python-pptx、lxml、reportlab，PNG 预览需要 pdftoppm 或 PyMuPDF。非 Windows 按 [渲染说明](flow.md) 设置覆盖所需中英文字符的 FLOW_FONT 和 FLOW_FONT_BOLD。使用空的任务目录，例如从技能根目录运行以下命令。图鉴完全使用合成数据。

```powershell
python -B -m unittest discover -s scripts -p "test_arch*.py"
python -B scripts/architecture_gallery.py --output sample/source/layout.json
python -B scripts/render.py sample/source/layout.json --out sample
```

图鉴即 [可运行示例](../scripts/architecture_gallery.py)。实际绘图把 compose.py 写在任务的 source 目录，从 scripts 导入 architecture。以下片段在 scripts 可导入时直接运行，验证跳接与重复层。矩阵与向量接受嵌套 Python 列表或元组。NumPy 用 .tolist()，PyTorch 先 detach().cpu().tolist()。

```python
from architecture import Canvas, BLUE, operator, repeat_block, residual_add, skip

c = Canvas(820, 300, "Residual example")
operator(c, "input", 40, 125, 140, 70, "X  8 × 32", BLUE)
repeat_block(c, "ff", 280, 90, 200, 140, "FFN", 2, BLUE, shared=False)
residual_add(c, "add", 585, 160, (8, 32), (8, 32))
operator(c, "output", 670, 125, 115, 70, "LN", BLUE)
c.link("input", "ff")
c.link("ff", "add")
skip(c, "identity", "input", "add", 45)
c.link("add", "output")
c.save("sample/source/residual.json")
```

## 坐标、数据与核验

- [画布](../scripts/architecture/canvas.py) 每图一个 Canvas。命名使用英文字母开头的唯一 ID。通常传 `(c,key,x,y,w,h,...)`，位置为含透视面的左上角，宽高单位为布局像素。text 在锚点垂直居中。原生分组仅一层，可用 `with c.group("name")` 收纳自绘基础图元，库组件已自行分组。复杂折线在 PPT 中由多段连接线组成。优先用 c.link("A","B",start="R",end="L",via=[...]) 绑定组，指定 T/B/L/R。自由坐标产生固定端点，移动后需复核。 
- [张量](../scripts/architecture/tensors.py) 里 series 接收变量×步数，默认逐行缩放；可比曲线与矩阵明确传相同 limits。matrix、volume 按完整行列绘制，cells=True 每格单独编辑，默认同色格合为路径。tokens 的 highlight 是从 0 开始的行下标。vector、tokens 默认按连续特征分组算均方根，vector 可选 mode="mean"。attention_map 接收头×查询×键，正面显示 index 指定的一头，默认检查每行概率和。堆叠片数上限 8，真实头数另标。fusion 接收多条一维向量和对应颜色，merged 传实际拼接结果会检查顺序和数值，各段可从 components 下的 segments 读取位置。色段长度表示特征数，不表示贡献率。
- [网络层](../scripts/architecture/layers.py) 里 conv_stack 第二个坐标是中心线 cy，下方留出至少 42 px 标注空间。输入为通道×长度，stages 为若干 (卷积参数字典, 该层输出二维数组)。例如 `[(dict(out_channels=8,kernel=3,padding=1,stride=2), y)]`。默认按通道分组，组件宽度设有下限，精确形状以标注为准。mlp 的 widths 为真实层宽，max_nodes 控制可见节点上限。repeat_block 的 shared 仅记录元数据，请在图中写清共享范围。residual_add 传加法圆心和两条输入的形状，skip 连接上方或下方的旁路。
- [维度函数](../scripts/architecture/dims.py) 有 shape、conv1d、linear、flatten、attention、concat、residual。默认单样本，不含批维。attention 只适用于等宽分头，residual 检查严格等形，若有投影先换算。形状检查不能代替真实前向。各层单独校验切片、重排、拼接、重复参数与训练分支。保存脚本、所需张量、来源和版本。
- JSON 的 components 记录原始维度、显示维度和汇总参数等，text_fit 记录压缩超过 5% 的标签，检查后视情况重排。执行 render.py 后打开预览并核查原生编辑稿中的图层、字体、端点和遮挡。指定期刊时随后按期刊流程复核实际印刷尺寸。交付用独立文件夹，保留 source，按请求决定是否另行压缩。
