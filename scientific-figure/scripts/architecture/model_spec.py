"""Validate sample-wise tensor flow in ordered branches and their common head.

This module checks a JSON description against itself and supplied tensors. It
never imports, executes or guesses a user's model. Keep forward evidence with
the task and compare it with the normalized result before drawing.
"""
from copy import deepcopy
import json
from pathlib import Path
import re

from . import dims


def _name(value, field):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be a non-empty string")
    return value


def _identify(item, seen, location):
    if not isinstance(item, dict):
        raise ValueError(f"{location} must be an object")
    key = _name(item.get("id"), location + ".id")
    if not re.fullmatch(r"[A-Za-z_][A-Za-z_0-9.-]*", key) or key in seen:
        raise ValueError(f"{location}: invalid or duplicate id {key!r}")
    seen.add(key)
    _name(item.setdefault("label", key), key + ".label")
    return key


def _positive(node, key):
    n = node.get(key)
    if type(n) is not int or n < 1:
        raise ValueError(f"{key} must be a positive integer")
    return n


def _shape(value):
    if not isinstance(value, (tuple, list)) or not value or any(
            type(n) is not int or n < 1 for n in value):
        raise ValueError("shape must contain positive integers, excluding the batch axis")
    return tuple(value)


def _axis(node, rank, default):
    """Accept Python negative axes. Normalize two coordinate conventions once."""
    axes = []
    for key, offset in (("axis", 0), ("axis_with_batch", 1)):
        if key not in node:
            continue
        ax = node[key]
        n = rank + offset
        if type(ax) is not int or not -n <= ax < n:
            raise ValueError(f"invalid {key}={ax!r} for rank {n}")
        ax = ax % n - offset
        if ax < 0:
            raise ValueError("axis_with_batch cannot select the batch dimension")
        axes.append(ax)
    if len(set(axes)) > 1:
        raise ValueError("axis and axis_with_batch disagree")
    node["axis"] = axes[0] if axes else default % rank
    node["axis_with_batch"] = node["axis"] + 1
    return node["axis"]


def _encoder(node, shape):
    if len(shape) != 2:
        raise ValueError("encoder expects [tokens, embedding_width]")
    tokens, width = shape
    count = _positive(node, "count")
    heads = _positive(node, "heads")
    _positive(node, "ff_dim")
    for key in ("shared", "post_norm"):
        if type(node.get(key)) is not bool:
            raise ValueError(f"encoder.{key} must explicitly be true or false")
    head_dim = dims.attention(width, heads)
    if "head_dim" in node and _positive(node, "head_dim") != head_dim:
        raise ValueError(f"expected head_dim={head_dim}")
    node["head_dim"] = head_dim
    node.setdefault("attention_layer", 1)
    node.setdefault("head_index", 0)
    if _positive(node, "attention_layer") > count:
        raise ValueError(f"attention_layer must be in 1..{count}")
    idx = node["head_index"]
    if type(idx) is not int or not 0 <= idx < heads:
        raise ValueError(f"head_index must be in 0..{heads-1}")
    if "attention" in node:
        expected = (heads, tokens, tokens)
        actual = dims.shape(node["attention"])
        if actual != expected:
            raise ValueError(f"attention expects {expected}, got {actual}")
        for head in node["attention"]:
            for row in head:
                if min(row) < 0 or abs(sum(row)-1) > 1e-4:
                    raise ValueError("attention probabilities must be nonnegative and sum to one")
    return shape


def _derived_tensor(node, values):
    """Propagate only exact selections, reshapes and concatenations of known samples."""
    if node.setdefault("tensor", values) != values:
        raise ValueError(f"{node['op']} tensor disagrees with source values or order")


def _concat(node, sources):
    shapes = [n["shape"] for n in sources]
    axis = _axis(node, len(shapes[0]), -1)
    result = dims.concat(shapes, axis)
    if all("tensor" in n for n in sources):
        arrays = [n["tensor"] for n in sources]
        if axis == 0:
            _derived_tensor(node, [v for arr in arrays for v in arr])
        elif axis == 1:
            _derived_tensor(node, [[v for row in rows for v in row] for rows in zip(*arrays)])
    return result


def _infer(node, sources):
    op = node["op"]
    if op == "input":
        shape = _shape(node.get("shape"))
        role = node.setdefault("role", "static" if len(shape) == 1 else "matrix")
        _name(role, "role")
        if role in ("series", "soil", "matrix", "tokens") and len(shape) != 2:
            raise ValueError(f"{role} needs a matrix shape")
        if role == "static" and len(shape) != 1:
            raise ValueError("static needs a vector shape")
        if role == "series" and shape[1] < 2:
            raise ValueError("series needs at least two samples")
        return shape
    if op == "concat":
        return _concat(node, sources)
    src = sources[0]
    shape = tuple(src["shape"])
    if op == "linear":
        return dims.linear(shape, _positive(node, "in_features"), _positive(node, "out_features"))
    if op == "encoder":
        return _encoder(node, shape)
    if op == "select":
        axis = _axis(node, len(shape), 0)
        idx = node.get("index")
        if type(idx) is not int or not -shape[axis] <= idx < shape[axis]:
            raise ValueError(f"select.index {idx!r} out of bounds on axis {axis}")
        node["index"] = idx % shape[axis]
        if "tensor" in src and len(shape) <= 2:
            if axis == 0:
                values = src["tensor"][node["index"]]
                _derived_tensor(node, values if len(shape) > 1 else [values])
            else:
                _derived_tensor(node, [row[node["index"]] for row in src["tensor"]])
        return shape[:axis] + shape[axis+1:] or (1,)
    if op == "conv1d":
        if "in_channels" in node and _positive(node, "in_channels") != shape[0]:
            raise ValueError("in_channels differs from preceding channels")
        cfg = {"kernel": 3, "padding": 0, "stride": 1, "dilation": 1, "groups": 1}
        return dims.conv1d(shape, _positive(node, "out_channels"),
                           **{k: node.setdefault(k, v) for k, v in cfg.items()})
    if op == "flatten":
        if "tensor" in src and len(shape) == 2:
            _derived_tensor(node, [v for row in src["tensor"] for v in row])
        return dims.flatten(shape)
    if op == "mlp":
        widths = _shape(node.get("widths"))
        if len(widths) < 2 or widths[0] != shape[-1]:
            raise ValueError(f"mlp.widths must start with {shape[-1]} and include the output")
        return dims.linear(shape, widths[0], widths[-1])
    if op in ("activation", "norm", "output", "dropout"):
        return shape
    raise ValueError(f"unsupported operation {op!r}")


def _display_fields(node):
    """Reject invalid optional annotations before rendering any candidate."""
    shape = node["shape"]
    if "model_input_shape" in node:
        initial = _shape(node["model_input_shape"])
        if node["op"] != "input" or (initial != tuple(shape) and
                (len(shape) != 2 or initial != tuple(reversed(shape)))):
            raise ValueError("model_input_shape must match or transpose a two-axis input")
    for key, count in (("axes", len(shape)), ("labels", shape[0])):
        if key in node:
            items = node[key]
            if not isinstance(items, list) or len(items) != count:
                raise ValueError(f"{key} needs {count} names")
            for item in items:
                _name(item, key)
    if "short_labels" in node:
        names = node["short_labels"]
        if ("labels" not in node or not isinstance(names, list) or len(names) != shape[0]
                or any(not isinstance(v, str) or not v.strip() for v in names)):
            raise ValueError("short_labels must align with labels")
    if "highlight_index" in node:
        index = node["highlight_index"]
        if type(index) is not int or not 0 <= index < shape[0]:
            raise ValueError("highlight_index outside the token axis")
    if "display_rows" in node:
        rows = node["display_rows"]
        if (not isinstance(rows, list) or not 1 <= len(rows) <= 4
                or any(type(i) is not int or not 0 <= i < shape[0] for i in rows)
                or len(set(rows)) != len(rows)):
            raise ValueError("display_rows needs 1–4 distinct valid row indices")
    for key in ("limits", "attention_limits"):
        if key in node:
            limits = node[key]
            if dims.shape(limits) != (2,) or limits[0] >= limits[1]:
                raise ValueError(f"{key} requires two increasing finite numbers")


def _node(node, seen, location, sources, first_in_branch=False, first_in_head=False):
    key = _identify(node, seen, location)
    try:
        op = _name(node.get("op"), "op")
        if first_in_branch != (op == "input"):
            raise ValueError("input must be the first and only input node of each branch")
        if (first_in_head and len(sources) > 1) != (op == "concat"):
            raise ValueError("multiple branches require concat as the first head node only")
        inputs = [s["id"] for s in sources]
        if node.setdefault("inputs", inputs) != inputs:
            raise ValueError(f"inputs must follow the declared computation order {inputs}")
        for flag in ("shared", "training_only"):
            if flag in node and type(node[flag]) is not bool:
                raise ValueError(f"{flag} must be true or false")
        if "dropout" in node:
            p = node["dropout"]
            if type(p) not in (int, float) or not 0 <= p <= 1:
                raise ValueError("dropout probability must be in [0, 1]")
        if "attention" in node and op != "encoder":
            raise ValueError("attention requires encoder metadata")
        expected = _infer(node, sources)
        if "shape" in node and _shape(node["shape"]) != expected:
            raise ValueError(f"{op} expects shape {expected}, got {node['shape']}")
        node["shape"] = list(expected)
        _display_fields(node)
        if "tensor" in node:
            actual = dims.shape(node["tensor"])
            if actual != expected:
                raise ValueError(f"tensor expects {expected}, got {actual}")
    except ValueError as exc:
        raise ValueError(f"{key}: {exc}") from exc


def validate(spec):
    """Return a normalized copy. Shape and axis errors include the offending ID."""
    if not isinstance(spec, dict):
        raise ValueError("model specification must be an object")
    spec = deepcopy(spec)
    _name(spec.get("model"), "model")
    if "study" in spec and not isinstance(spec["study"], dict):
        raise ValueError("study must be an object")
    branches = spec.get("branches")
    if not isinstance(branches, list) or not branches:
        raise ValueError("branches must be a nonempty list")
    branch_ids, node_ids, ends = set(), set(), []
    for pos, branch in enumerate(branches):
        key = _identify(branch, branch_ids, f"branches[{pos}]")
        if "display_title" in branch:
            _name(branch["display_title"], key+".display_title")
        nodes = branch.get("nodes")
        if not isinstance(nodes, list) or not nodes:
            raise ValueError(f"{key}: nodes must be a nonempty list")
        for i, node in enumerate(nodes):
            _node(node, node_ids, f"{key}.nodes[{i}]", [nodes[i-1]] if i else [],
                  first_in_branch=(i == 0))
            if node["op"] == "output":
                raise ValueError(f"{node['id']}: output belongs at the end of head")
        ends.append(nodes[-1])
    head = spec.get("head")
    if not isinstance(head, list) or not head:
        raise ValueError("head must be a nonempty list")
    for i, node in enumerate(head):
        _node(node, node_ids, f"head[{i}]", [head[i-1]] if i else ends, first_in_head=(i == 0))
        if node["op"] == "output" and i+1 < len(head):
            raise ValueError(f"{node['id']}: output must be last")
    if "output_shape" in spec and _shape(spec["output_shape"]) != tuple(head[-1]["shape"]):
        raise ValueError("output_shape differs from the final node")
    spec["output_shape"] = head[-1]["shape"].copy()
    return spec


def load(path):
    """Read a local JSON file without importing or executing model code."""
    return validate(json.loads(Path(path).read_text(encoding="utf-8-sig")))
