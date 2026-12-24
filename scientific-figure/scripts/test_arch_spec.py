"""Regression cases for the automatic architecture path. Values are test fixtures."""
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from architecture.model_spec import load, validate
from architecture.selector import select


def small_spec():
    return dict(
        model="Three streams", references=["04-03"],
        branches=[
            dict(id="series", label="Signals", nodes=[
                dict(id="x", op="input", role="series", shape=[2, 3]),
                dict(id="embed", op="linear", in_features=3, out_features=4, shared=True),
                dict(id="enc", op="encoder", count=3, heads=2, ff_dim=6,
                     shared=False, post_norm=True, dropout=0.1),
                dict(id="ln", op="norm"),
                dict(id="read", op="select", axis=0, index=-1)
            ]),
            dict(id="profile", nodes=[
                dict(id="grid", op="input", role="soil", shape=[2, 6]),
                dict(id="conv", op="conv1d", out_channels=4, kernel=3, padding=1, stride=2),
                dict(id="flat", op="flatten"),
                dict(id="reduce", op="linear", in_features=12, out_features=5)
            ]),
            dict(id="context", nodes=[
                dict(id="site", op="input", role="static", shape=[3]),
                dict(id="site_fc", op="mlp", widths=[3, 4, 2])
            ])
        ],
        head=[
            dict(id="fuse", op="concat", axis_with_batch=1,
                 inputs=["read", "reduce", "site_fc"]),
            dict(id="reg", op="mlp", widths=[11, 4, 1]),
            dict(id="estimate", op="output", shape=[1])
        ])


class ArchitectureSpecTests(unittest.TestCase):
    def setUp(self):
        self.raw = small_spec()
        self.signal, self.channel, self.static = [b["nodes"] for b in self.raw["branches"]]
        self.head = self.raw["head"]

    def test_inference_order_and_no_mutation(self):
        raw_before = deepcopy(self.raw)
        del self.head[0]["inputs"]
        spec = validate(self.raw)
        self.assertEqual(raw_before["branches"], self.raw["branches"])
        self.assertNotIn("inputs", self.raw["head"][0])
        self.assertEqual(validate(spec), spec)
        self.assertEqual(spec["branches"][0]["nodes"][2]["head_dim"], 2)
        self.assertEqual(spec["branches"][0]["nodes"][-1]["index"], 1)
        self.assertEqual(spec["branches"][1]["nodes"][1]["shape"], [4, 3])
        self.assertEqual(spec["head"][0]["shape"], [11])
        self.assertEqual(spec["head"][0]["inputs"], ["read", "reduce", "site_fc"])
        self.assertEqual(spec["head"][0]["axis"], 0)
        self.assertEqual(spec["output_shape"], [1])

    def test_selection_follows_operations_not_references(self):
        plan = select(self.raw)
        self.assertEqual(plan["x"]["component"], "series")
        self.assertEqual(plan["embed"]["component"], "tokens")
        self.assertEqual(plan["conv"]["component"], "conv_stack")
        self.assertEqual(plan["fuse"]["component"], "fusion")
        self.assertEqual(plan["site_fc"]["component"], "mlp")
        self.assertEqual(plan["estimate"]["component"], "scalar")
        self.assertEqual(plan["estimate"]["mode"], "structural")
        self.assertEqual(plan["fuse"]["mode"], "schematic")
        self.assertEqual(plan["enc"]["mode"], "structural")
        self.assertEqual(plan["enc"]["detail_mode"], "schematic")
        self.assertFalse(plan["enc"]["shared"])
        self.raw["references"] = ["07-086"]
        self.assertEqual(select(self.raw), plan)

    def test_evidence_and_order(self):
        self.signal[2].update(attention=[[[.2, .8], [.6, .4]], [[.3, .7], [.5, .5]]],
                              attention_layer=3, head_index=1)
        self.signal[3]["tensor"] = [[1, 2, 3, 4], [5, 6, 7, 8]]
        self.channel[1]["tensor"] = [[0, 1, 2]] * 4
        self.channel[-1]["tensor"] = [9, 10, 11, 12, 13]
        self.static[-1]["tensor"] = [14, 15]
        spec = validate(self.raw)
        self.assertEqual(spec["head"][0]["tensor"], list(range(5, 16)))
        self.assertEqual(spec["branches"][1]["nodes"][2]["tensor"], [0, 1, 2]*4)
        plan = select(spec)
        for key in ("conv", "fuse", "flat", "read"):
            self.assertEqual(plan[key]["mode"], "measured")
        self.assertEqual(plan["enc"]["detail_mode"], "measured")
        self.assertEqual(plan["enc"]["attention_layer"], 3)
        self.assertEqual(plan["enc"]["head_index"], 1)
        self.head[0]["tensor"] = list(reversed(range(5, 16)))
        with self.assertRaisesRegex(ValueError, "fuse.*order"):
            validate(self.raw)

    def test_permitted_negative_axes_and_matrix_merge(self):
        spec = dict(model="Matrix", branches=[
            dict(id="a", nodes=[dict(id="x", op="input", shape=[2, 1], tensor=[[1], [2]])]),
            dict(id="b", nodes=[dict(id="y", op="input", shape=[2, 2], tensor=[[3, 4], [5, 6]])])
        ], head=[dict(id="merge", op="concat", axis=-1, axis_with_batch=2),
                 dict(id="read", op="select", axis_with_batch=-1, index=-1)])
        checked = validate(spec)
        self.assertEqual(checked["head"][0]["axis"], 1)
        self.assertEqual(checked["head"][0]["tensor"], [[1, 3, 4], [2, 5, 6]])
        self.assertEqual(checked["head"][1]["tensor"], [4, 6])
        self.assertEqual(select(spec)["merge"]["component"], "matrix")
        spec["head"][0]["axis_with_batch"] = 1
        with self.assertRaisesRegex(ValueError, "merge.*axis"):
            validate(spec)

    def test_single_branch_file(self):
        spec = dict(model="One", branches=[self.raw["branches"][2]],
                    head=[dict(id="y", op="output", shape=[2])])
        with TemporaryDirectory() as directory:
            file = Path(directory)/"模型.json"
            file.write_text(json.dumps(spec), encoding="utf-8-sig")
            self.assertEqual(load(file)["head"][0]["inputs"], ["site_fc"])

    def test_mismatches_identify_the_operator(self):
        for node, change in [
                (self.signal[0], {"tensor": [[1, 2], [1, 2]]}),
                (self.signal[0], {"shape": [True, 2]}),
                (self.signal[0], {"labels": ["missing row"]}),
                (self.signal[0], {"axes": ["time"]}),
                (self.signal[0], {"display_rows": [1, 1]}),
                (self.signal[0], {"display_rows": [2]}),
                (self.signal[1], {"in_features": 4}),
                (self.signal[1], {"highlight_index": 2}),
                (self.signal[1], {"inputs": ["site"]}),
                (self.signal[2], {"shared": "False"}),
                (self.signal[2], {"post_norm": 1}),
                (self.signal[2], {"heads": 3}),
                (self.signal[2], {"ff_dim": 0}),
                (self.signal[2], {"head_dim": 3}),
                (self.signal[2], {"attention_layer": 0}),
                (self.signal[2], {"attention_limits": [1, 0]}),
                (self.signal[2], {"head_index": 2}),
                (self.signal[2], {"attention": [[[.5, .5], [.6, .4]]]}),
                (self.signal[2], {"attention": [[[.9, .8], [.6, .4]]]*2}),
                (self.signal[2], {"dropout": -0.1}),
                (self.signal[4], {"index": 2}),
                (self.channel[1], {"stride": 0}),
                (self.channel[1], {"shape": [4, 6]}),
                (self.channel[2], {"shape": [11]}),
                (self.static[1], {"widths": [2, 3, 2]}),
                (self.static[0], {"tensor": [0, 1, float("nan")]}),
                (self.head[0], {"inputs": ["site_fc", "read", "reduce"]}),
                (self.head[0], {"axis_with_batch": 0}),
                (self.head[0], {"axis": 1}),
                (self.head[-1], {"shape": [2]}),
                (self.head[-1], {"op": "unverified"})]:
            with self.subTest(node=node["id"], change=change):
                previous = node.copy()
                node.update(change)
                with self.assertRaisesRegex(ValueError, node["id"]):
                    select(self.raw)
                node.clear()
                node.update(previous)

    def test_rejects_unconnected_or_ambiguous_spec(self):
        for key, value in (("output_shape", [2]), ("branches", []), ("head", []),
                           ("head", self.head[1:])):
            with self.subTest(key=key), self.assertRaises(ValueError):
                validate(dict(self.raw, **{key: value}))
        self.static[0]["id"] = "embed"
        with self.assertRaisesRegex(ValueError, "duplicate"):
            validate(self.raw)


if __name__ == "__main__":
    unittest.main()
