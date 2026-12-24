# 从模型前向记录生成架构图

先核对实际 `forward`、本次配置和输入的轴顺序，再把模型写成 `model_spec.json`。同一份描述可以多次选图和重排。图谱编号影响构图建议，计算结构由模型描述决定。保存本次取样的代码、数据来源、权重版本及核验日志，放在项目的 `source/` 中。

## 两路输入示例

以下是虚构教学结构。第一路将各变量的四步序列投影为六维令牌，经过两层编码器后读取最后一个变量。第二路沿剖面深度卷积。两个分支分别输出 6、8 个特征，拼接后用回归头输出一个标量。示例未提供实测激活，绘制时使用结构示意。

```json
{
  "model": "Two-stream example",
  "branches": [
    {
      "id": "weather", "label": "Weather",
      "nodes": [
        {"id": "series_in", "op": "input", "role": "series", "shape": [3, 4], "label": "Series"},
        {"id": "embed", "op": "linear", "in_features": 4, "out_features": 6, "shared": true, "label": "Projection"},
        {"id": "enc", "op": "encoder", "count": 2, "heads": 2, "ff_dim": 12, "shared": false, "post_norm": true, "label": "Encoder"},
        {"id": "read", "op": "select", "axis": 0, "index": 2, "label": "Token 3"}
      ]
    },
    {
      "id": "profile", "label": "Profile",
      "nodes": [
        {"id": "depth_in", "op": "input", "role": "soil", "shape": [2, 6], "label": "Properties"},
        {"id": "conv", "op": "conv1d", "out_channels": 4, "kernel": 3, "stride": 2, "padding": 1, "label": "Conv1d"},
        {"id": "flat", "op": "flatten", "label": "Flatten"},
        {"id": "proj", "op": "linear", "in_features": 12, "out_features": 8, "label": "Projection"}
      ]
    }
  ],
  "head": [
    {"id": "join", "op": "concat", "inputs": ["read", "proj"], "axis_with_batch": 1, "shape": [14], "label": "Fusion"},
    {"id": "reg", "op": "mlp", "widths": [14, 5, 1], "label": "Regression"},
    {"id": "pred", "op": "output", "label": "Estimate", "shape": [1]}
  ],
  "output_shape": [1],
  "study": {
    "data": ["Weather", "Soil survey"],
    "preprocess": ["Four time steps", "Six depth levels"],
    "evaluation": ["Held-out examples", "Paired comparison"]
  }
}
```

## 结构与维度

- `branches` 是顺序分支列表。各分支的 `nodes` 以一个 `input` 开始。多路模型的 `head` 首节点用 `concat`，按分支声明顺序接入各自的末节点。单路模型直接写后续运算。最终节点的输出与可选 `output_shape` 相符。
- 每个分支和节点都有唯一 `id`，两个命名空间各自独立。以英文字母或下划线开头，其后还可用数字、点及短横线。`label` 控制显示名称，省略时使用 ID。
- `shape` 记录单个样本的运算输出，省略批次轴。输入必须提供。其余节点可从前序形状计算，也可显式声明以便交叉核对。标量用 `[1]`。按实际计算先完成转置，再写入输入数组，另行记录模型入口的原轴顺序。
- `axis` 按不含批次的形状编号，`axis_with_batch` 按首轴为批次的形状编号。两者同时给出时须一致，允许负轴。向量拼接的 `axis=0` 与 `axis_with_batch=1` 表达同一操作。显式 `inputs` 还应与前序节点顺序一致，避免等长分支交换后未被发现。
- `study` 在分区流程布局下包含 `data`、`preprocess` 和 `evaluation` 三个非空字符串列表。按资料有据填写，缺少评价信息时选用其他构图。

| 运算 | 参数与检查 | 组件 |
| --- | --- | --- |
| `input` | `role=series` 用变量 × 时间，`soil` 用属性 × 深度，`static` 用向量。可提供完整行名 `labels` 和各维的 `axes` 名称。序列可用 `display_rows` 指定 1–4 个不同的行号，从 0 起 | 序列、矩阵或向量 |
| `linear` | `in_features`、`out_features` 在末轴做投影。可明确 `shared` 是否跨令牌复用同一投影 | 二维输出用令牌，一维输出用向量 |
| `encoder` | 等宽多头自注意力，`count`、`heads`、`ff_dim` 为正整数。必须声明布尔值 `shared`（跨重复层是否共享权重）、`post_norm`（是否后置归一化）。每头宽度由末轴除以头数 | 重复层和注意力展开 |
| `select` | 默认第 0 轴。指定零起始 `index` 或从末尾计数的负索引。读取单个元素后移除对应的轴 | 令牌读出或向量 |
| `conv1d` | 输入按通道 × 长度。必填 `out_channels`。根据实际配置填写 `kernel`、`stride`、`padding`、`dilation`、`groups`，默认值依次为 3、1、0、1、1。仅支持两侧等量填充 | 卷积特征块 |
| `flatten` | 按当前轴顺序展平全部非批次维度 | 向量 |
| `mlp` | `widths` 必须包含输入和输出层宽。激活函数按代码注明 | 神经元及连线示意 |
| `concat` | 分支输出按指定轴拼接。自动分段融合图用于一维特征，段长表示维数 | 分段融合向量 |
| `norm`、`activation`、`dropout`、`output` | 保持形状。若输出通道数有变，先显式写出投影 | 运算符或输出标记 |

## 数值与示意

`tensor` 可选，提供单样本的完整输出数组，需为规则嵌套的有限实数且符合 `shape`。在输入已知时，程序可以直接核对向量拼接、矩阵读取和展平的数值顺序。卷积与线性层输出仍需从模型中导出。模型训练专用分支、任意跨支路交互或非标准注意力需单独核实。当前自动路径只覆盖顺序分支、编码层内部残差和汇合后的公共头。其他结构可用[组件库](architecture_components.md)单独构图。

`encoder.attention` 接收单层的完整注意力概率，顺序为头 × 查询令牌 × 键令牌。要求非负且每行和接近 1，误差上限为 0.0001。请显式写出实际层号 `attention_layer`（从 1 起）和展示头下标 `head_index`（从 0 起），默认取首层首头。只有单个头的截图或缺少权重时，省略数组并标注示意。不要复制单个头凑足头数。

[组件规则](../assets/architecture_rules.json)区分三类输出。`measured` 表示绘图取值来自提交的数组或其直接重排，数组来源仍需人工核实。`schematic` 表示数据缺失时只显示结构和尺寸。`structural` 表示直接绘制运算关系。编码层的 `detail_mode` 单独说明注意力矩阵是否有数据支持。教学数组需要在最终图注中明确标为示意。

## 单独验证

在技能的 `scripts/` 目录执行下面的 Python 代码，将文件路径替换为本次任务的描述文件。程序只读取 JSON，返回的规范化副本保留原始文件。

```python
from architecture import model_spec, selector

spec = model_spec.load("model_spec.json")
for key, choice in selector.select(spec).items():
    print(key, choice["shape"], choice["component"], choice["mode"])
```

[结构校验](../scripts/architecture/model_spec.py)和[组件选择](../scripts/architecture/selector.py)可发现描述中的维度冲突、缺失参数和无效索引。它们不执行训练代码。提交前仍需与真实前向轨迹逐项核对。
