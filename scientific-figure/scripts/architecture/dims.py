"""Validate tensors and infer diagram dimensions without a model runtime.

Shapes below omit the batch axis unless supplied explicitly. These helpers
describe the declared operators and do not replace checking a model's forward.
"""

from math import isfinite, prod
from numbers import Integral, Real


def _integer(value, name, minimum=1):
    if isinstance(value, bool) or not isinstance(value, Integral) or value < minimum:
        raise ValueError(f"{name} must be an integer >= {minimum}, got {value!r}")
    return int(value)


def _dims(values, name="input_shape"):
    if not isinstance(values, (list, tuple)) or not values:
        raise ValueError(f"{name} must be a nonempty list or tuple of dimensions")
    return tuple(_integer(n, f"{name}[{i}]") for i, n in enumerate(values))


def shape(data):
    """Return the shape of finite real scalars or rectangular nested lists/tuples."""
    def visit(item, path):
        if isinstance(item, (list, tuple)):
            if not item:
                raise ValueError(f"{path} cannot be empty")
            inner = visit(item[0], f"{path}[0]")
            for i in range(1, len(item)):
                actual = visit(item[i], f"{path}[{i}]")
                if actual != inner:
                    raise ValueError(f"Ragged data at {path}[{i}]: expected {inner}, got {actual}")
            return (len(item),) + inner
        if isinstance(item, bool) or not isinstance(item, Real):
            raise ValueError(f"{path} must contain real numbers, got {type(item).__name__}")
        if not isinstance(item, Integral) and not isfinite(item):
            raise ValueError(f"{path} must be finite, got {item!r}")
        return ()

    return visit(data, "data")


def conv1d(input_shape, out_channels, kernel=3, stride=1, padding=0, dilation=1, groups=1):
    """Infer (channels, length) for a symmetric zero-padded 1D convolution."""
    dims = _dims(input_shape)
    if len(dims) != 2:
        raise ValueError(f"Conv1d requires (channels, length), got {dims}")
    channels, length = dims
    out_channels = _integer(out_channels, "out_channels")
    kernel = _integer(kernel, "kernel")
    stride = _integer(stride, "stride")
    padding = _integer(padding, "padding", 0)
    dilation = _integer(dilation, "dilation")
    groups = _integer(groups, "groups")
    if channels % groups or out_channels % groups:
        raise ValueError(f"groups={groups} must divide both {channels} and {out_channels} channels")
    effective = dilation * (kernel - 1) + 1
    padded = length + 2 * padding
    if padded < effective:
        raise ValueError(f"Effective kernel {effective} exceeds padded length {padded}")
    return out_channels, (padded - effective) // stride + 1


def concat(shapes, axis=-1):
    """Join shapes on one axis. Negative axes count from the last dimension."""
    try:
        source = iter(shapes)
    except TypeError as exc:
        raise ValueError("concat requires an iterable of shapes") from exc
    rows = [_dims(dims, f"shapes[{i}]") for i, dims in enumerate(source)]
    if not rows:
        raise ValueError("concat requires at least one shape")
    base = rows[0]
    rank = len(base)
    if isinstance(axis, bool) or not isinstance(axis, Integral) or not -rank <= axis < rank:
        raise ValueError(f"Invalid concat axis {axis!r} for rank {rank}")
    axis = int(axis) % rank
    for dims in rows[1:]:
        if len(dims) != rank or any(x != y for i, (x, y) in enumerate(zip(base, dims)) if i != axis):
            raise ValueError(f"Cannot concatenate {base} and {dims} along axis {axis}")
    return base[:axis] + (sum(row[axis] for row in rows),) + base[axis + 1:]


def residual(a, b):
    """Require equal residual shapes. Apply any projection before this check."""
    left, right = _dims(a, "a"), _dims(b, "b")
    if left != right:
        raise ValueError(f"Residual shapes must match exactly, got {left} and {right}")
    return left


def attention(width, heads):
    """Return per-head width for attention that divides a single width equally."""
    width, heads = _integer(width, "width"), _integer(heads, "heads")
    if width % heads:
        raise ValueError(f"Attention width {width} is not divisible by {heads} equal heads")
    return width // heads


def linear(input_shape, in_features, out_features):
    """Project the last dimension and preserve preceding dimensions."""
    dims = _dims(input_shape)
    in_features = _integer(in_features, "in_features")
    out_features = _integer(out_features, "out_features")
    if dims[-1] != in_features:
        raise ValueError(f"Linear expects {in_features} input features, got {dims[-1]}")
    return dims[:-1] + (out_features,)


def flatten(input_shape):
    """Combine all supplied dimensions. Omit the batch dimension when appropriate."""
    return (prod(_dims(input_shape)),)
