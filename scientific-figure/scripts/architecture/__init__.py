"""Architecture component library. No data paths or model-runtime dependencies."""
from . import dims
from .canvas import Canvas, BLUE, TEAL, ORANGE, VIOLET, INK, WIRE, WHITE, dark, mix
from .tensors import (matrix, volume, tokens, series, vector, fusion, attention_map,
                      transpose, pool)
from .layers import mlp, conv_stack, operator, residual_add, repeat_block, skip
