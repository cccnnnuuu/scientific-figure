"""Map validated computations to renderable components, independently of a paper."""
import json
from pathlib import Path

from .model_spec import validate


RULES = Path(__file__).resolve().parents[2] / "assets" / "architecture_rules.json"


def select(spec):
    """Return compact decisions keyed by node ID. Never invent missing activations."""
    spec = validate(spec)
    rules = json.loads(RULES.read_text(encoding="utf-8"))
    plan = {}
    nodes = [n for branch in spec["branches"] for n in branch["nodes"]] + spec["head"]
    for n in nodes:
        op, rank = n["op"], len(n["shape"])
        if op == "input":
            fallback = "vector" if rank == 1 else "matrix"
            component = rules["input_by_role"].get(n["role"], fallback)
        elif op == "output" and n["shape"] == [1]:
            component = rules["scalar_output"]
        elif rank == 2 and op in rules["by_matrix_output"]:
            component = rules["by_matrix_output"][op]
        else:
            component = rules["by_operation"][op]
        # These renderers show topology, even if the node also has activation data.
        if component in rules["structural"]:
            mode = "structural"
        elif rank > 2:
            raise ValueError(f"{n['id']}: explicit display axes are needed for rank {rank}")
        else:
            mode = "measured" if "tensor" in n else "schematic"
        choice = dict(component=component, mode=mode, op=op, shape=n["shape"])
        if op == "encoder":
            choice.update(detail=rules["encoder_detail"],
                          detail_mode="measured" if "attention" in n else "schematic",
                          attention_layer=n["attention_layer"], head_index=n["head_index"],
                          count=n["count"], shared=n["shared"])
        if op == "concat":
            choice.update(inputs=n["inputs"], axis=n["axis"], axis_with_batch=n["axis_with_batch"])
        plan[n["id"]] = choice
    return plan
