"""Run from scripts/ with python -B -m unittest test_arch_components."""
import tempfile
import unittest
from pathlib import Path

import architecture as a
import render


def roundtrip(canvas):
    with tempfile.TemporaryDirectory() as folder:
        return render.read(canvas.save(Path(folder) / "架构.json"))


class Components(unittest.TestCase):
    def test_single_conv_near_edges(self):
        c = a.Canvas(640,330)
        a.conv_stack(c,"cnn",20,155,600,170,[[1]*9]*2,
                     [(dict(out_channels=6,stride=2),[[1]*4]*6)],a.BLUE)
        self.assertEqual(roundtrip(c)["components"]["cnn_1"]["shape"],[6,4])

    def test_skip_and_repeat(self):
        c = a.Canvas(640,330)
        a.operator(c,"pre",20,130,100,60,"Proj",a.BLUE)
        a.repeat_block(c,"repeat",200,85,180,150,"FFN",5,a.BLUE)
        a.residual_add(c,"sum",470,160,(7,33),(7,33))
        c.link("pre","repeat")
        c.link("repeat","sum")
        a.skip(c,"bypass","pre","sum",50)
        doc = roundtrip(c)
        self.assertEqual(doc["components"]["repeat"]["count"],5)
        self.assertEqual(doc["edges"][-1]["via"],[[70,50],[470,50]])
        with self.assertRaises(ValueError):
            a.skip(c,"invalid","pre","sum",170)

    def test_non_square_attention_and_tokens(self):
        c = a.Canvas(640, 220)
        a.tokens(c, "source", 30, 40, 180, 120, [[1, -2, 3, -4, 5]] * 3,
                 a.BLUE, bins=2, highlight=2)
        a.attention_map(c, "attn", 320, 40, 220, 120,
                        [[[.25] * 4] * 3] * 2, a.TEAL, index=1)
        c.link("source", "attn")
        doc = roundtrip(c)
        self.assertEqual(doc["components"]["source"]["view"], [3, 2])
        self.assertEqual(doc["components"]["attn"]["shape"], [2, 3, 4])
        self.assertEqual(doc["edges"][0]["points"][0], list(c.port("source", "R")))
        self.assertEqual(a.pool([1, 2, 3, 4, 5], 2, "mean"), [1.5, 4])
        self.assertEqual(a.pool([-3, 3], 1), [3])

    def test_conv_channels_and_stride(self):
        c = a.Canvas(800, 300)
        stages = [(dict(out_channels=6, stride=2), [[1] * 4] * 6),
                  (dict(out_channels=5, kernel=1), [[2] * 4] * 5)]
        ids = a.conv_stack(c, "cnn", 80, 120, 620, 150, [[1] * 9] * 2,
                           stages, a.BLUE, channels_shown=3)
        doc = roundtrip(c)
        meta = [doc["components"][k] for k in ids]
        self.assertEqual([m["shape"] for m in meta], [[2, 9], [6, 4], [5, 4]])
        self.assertEqual(meta[1]["view"], [3, 4])
        self.assertEqual([(e["source"], e["target"]) for e in doc["edges"]],
                         list(zip(ids, ids[1:])))

    def test_fusion_geometry(self):
        arrays = [[1], [2, 3, 4], [5, 6, 7, 8, 9, 10]]
        for vertical in (False, True):
            c = a.Canvas(400, 400)
            a.fusion(c, "joined", 20, 20, 300, 300, arrays, [a.BLUE, a.TEAL, a.ORANGE],
                     vertical=vertical, bins=4, merged=list(range(1, 11)))
            seg = roundtrip(c)["components"]["joined"]["segments"]
            self.assertEqual([s["box"][int(vertical)] for s in seg], [20, 50, 140])
            self.assertEqual([s["box"][2 + int(vertical)] for s in seg], [30, 90, 180])

    def test_repeated_layers_and_skip(self):
        c = a.Canvas(540, 240)
        a.vector(c, "x", 30, 70, 40, 100, [1, 2, -3], a.BLUE)
        a.repeat_block(c, "layer", 150, 70, 200, 100, "MLP", 6, a.TEAL, shared=True)
        a.residual_add(c, "sum", 450, 120, (3,), (3,))
        c.link("x", "layer")
        c.link("layer", "sum")
        a.skip(c, "shortcut", "x", "sum", 30)
        with self.assertRaises(ValueError):
            a.skip(c, "bad_track", "x", "sum", 120)
        doc = roundtrip(c)
        self.assertTrue(doc["components"]["layer"]["shared"])
        self.assertEqual(doc["components"]["layer"]["count"], 6)
        self.assertEqual([p[1] for p in doc["edges"][-1]["points"][1:-1]], [30, 30])

    def test_independent_canvases(self):
        first, second = a.Canvas(240, 160), a.Canvas(240, 160)
        a.matrix(first, "input", 20, 20, 80, 50, [[0, 1], [2, 3]], a.TEAL, cells=True)
        a.operator(second, "input", 30, 20, 160, 60, "Linear", a.BLUE)
        self.assertEqual(roundtrip(first)["components"]["input"]["kind"], "matrix")
        self.assertEqual(roundtrip(second)["components"]["input"]["kind"], "operator")
        self.assertEqual(len(first.items["input"]["members"]), 6)
        with self.assertRaises(ValueError):
            first.rect(5, 5, 20, 20, key="input")

    def test_invalid_inputs(self):
        c = a.Canvas(360, 220)
        box = (c, "test", 20, 20, 120, 100)
        cases = [
            (a.matrix, ([[1], [1, 2]], a.BLUE)),
            (a.matrix, ([[float("nan")]], a.TEAL)),
            (a.matrix, ([[1]], a.BLUE, (1, 1))),
            (a.tokens, ([[1]], a.TEAL, 2, 1)),
            (a.attention_map, ([[[.6, .4]], [[.2, .2]]], a.BLUE)),
            (a.attention_map, ([[[-.1, 1.1]]], a.BLUE)),
            (a.fusion, ([[1], [2]], [a.BLUE])),
            (a.mlp, ([5], a.BLUE)),
        ]
        for fn, args in cases:
            with self.subTest(fn=fn.__name__, args=args), self.assertRaises(ValueError):
                fn(*box, *args)
        with self.assertRaises(ValueError):
            a.fusion(*box, [[1], [2]], [a.BLUE, a.TEAL], merged=[2, 1])
        with self.assertRaises(ValueError):
            a.conv_stack(*box, [[1] * 6], [(dict(out_channels=2), [[0] * 3] * 2)], a.BLUE)
        with self.assertRaises(ValueError):
            with c.group("failed"):
                c.rect(10, 10, 20, 20)
                c.rect(-10, 0, 20, 20)
        self.assertFalse(c.items or c.nodes or c.edges or c.spec["components"])


if __name__ == "__main__":
    unittest.main()
