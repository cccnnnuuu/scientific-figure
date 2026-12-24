"""Exercise the composition planner and CLI on small invented tensors only."""
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from architecture.layout import compose
from architecture.planner import plan
from draw_architecture import candidates
from test_arch_spec import small_spec


def example():
    spec = small_spec()
    spec["study"] = dict(data=["Synthetic inputs"], preprocess=["Scale"], evaluation=["MAE"])
    return spec


class LayoutTests(unittest.TestCase):
    def test_references_cannot_supply_missing_study(self):
        spec = small_spec()
        decision = plan(spec, references=["04-03"])
        self.assertEqual(decision["layout"], "branches")
        self.assertIn("bands", decision["rejected"])
        with self.assertRaisesRegex(ValueError, "missing study"):
            compose(spec, "bands")
        spec["study"] = dict(data=["A"], preprocess=["B"], evaluation=["  "])
        self.assertIn("bands", plan(spec)["rejected"])

    def test_candidate_priorities_and_graph_preservation(self):
        for refs, expected in (([], "branches"), (["04-03"], "bands"), (["07-086"], "backbone")):
            with self.subTest(refs=refs), TemporaryDirectory() as tmp:
                folder = Path(tmp)
                result, decision, report = candidates(example(), folder, references=refs)
                self.assertEqual(result, expected)
                self.assertEqual(report["metrics"]["flow_expected"], 13)
                self.assertEqual({t["name"] for t in decision["trials"]}, {"branches", "backbone", "bands"})
                for trial in decision["trials"]:
                    self.assertEqual(trial["metrics"]["flow_missing"], 0)
                    self.assertTrue((folder/trial["name"]/"visual_audit.json").is_file())
        with TemporaryDirectory() as tmp:
            name, info, _ = candidates(example(), Path(tmp), layout="branches", references=["04-03"])
            self.assertEqual(name, "branches")
            self.assertEqual(len(info["trials"]), 1)

    def test_single_branch_requires_no_fusion(self):
        spec = dict(model="One stream", branches=[small_spec()["branches"][2]],
                    head=[dict(id="y", op="output", shape=[2])])
        canvas, decision = compose(spec)
        self.assertEqual(decision["layout"], "backbone")
        self.assertIsNone(canvas.spec["architecture"]["detail"])
        self.assertEqual(canvas.spec["architecture"]["flow"], [["site", "site_fc"], ["site_fc", "y"]])
        with self.assertRaisesRegex(ValueError, "too few branches"):
            compose(spec, "branches")

    def test_input_axis_and_focus(self):
        spec = example()
        seq = spec["branches"][0]["nodes"]
        seq[0]["model_input_shape"] = [3, 2]
        seq.insert(3, dict(seq[2], id="other_enc", count=1))
        spec["detail_node"] = "other_enc"
        for layout, caption in [("branches", "See ("), ("backbone", "Layer detail")]:
            canvas, _ = compose(spec, layout)
            words = [node.get("text", "") for node in canvas.spec["nodes"]]
            self.assertEqual(sum(caption in s for s in words), 1)
            self.assertTrue(any("3 × 2 → 2 × 3" in s for s in words))
        seq[0]["model_input_shape"] = [4, 2]
        with self.assertRaisesRegex(ValueError, "model_input_shape"):
            compose(spec)

    def test_single_stream_bands_mlp(self):
        spec = example()
        spec["branches"] = spec["branches"][:1]
        spec["head"] = spec["head"][1:]
        spec["head"][0]["widths"][0] = 4
        with TemporaryDirectory() as tmp:
            _, _, report = candidates(spec, Path(tmp), layout="bands")
        self.assertEqual(report["metrics"]["text_overlaps"], 0)
        self.assertEqual(report["metrics"]["flow_missing"], 0)

    def test_fusion_keeps_order_and_proportions(self):
        for layout, axis in (("branches", 3), ("backbone", 2), ("bands", 3)):
            with self.subTest(layout=layout):
                canvas, decision = compose(example(), layout)
                merge = canvas.spec["components"]["fuse"]
                self.assertEqual(merge["axis_with_batch"], 1)
                segments = merge["segments"]
                self.assertEqual([s["color"] for s in segments], list(decision["colors"].values()))
                spans = [s["box"][axis] for s in segments]
                for span, width in zip(spans, (4, 5, 2)):
                    self.assertAlmostEqual(span / sum(spans), width / 11)
                self.assertEqual([e["logical"][0] for e in canvas.edges if e.get("segment_of") == "fuse"],
                                 ["read", "reduce", "site_fc"])

    def test_mlp_layers_follow_the_arrow_direction(self):
        for layout, axis in (("branches", "x"), ("backbone", "y")):
            canvas, _ = compose(example(), layout)
            nodes = {n["id"]: n for n in canvas.spec["nodes"]}
            for key in ("site_fc", "reg"):
                with self.subTest(layout=layout, node=key):
                    coord = [nodes[k][axis] for k in nodes[key]["members"] if nodes[k]["kind"] == "ellipse"]
                    self.assertEqual(coord, sorted(coord))
                    self.assertEqual(len(set(coord)), 3)

    def test_encoder_residuals_and_attention_evidence(self):
        spec = example()
        encoder = spec["branches"][0]["nodes"][2]
        for post, skip in ((True, "ln1"), (False, "a1")):
            encoder["post_norm"] = post
            canvas, _ = compose(spec)
            pairs = [(e["source"], e["target"]) for e in canvas.edges if e.get("role") == "residual"]
            self.assertEqual(pairs, [("inset_enc_in", "inset_enc_a1"), ("inset_enc_"+skip, "inset_enc_a2")])
            self.assertTrue(canvas.spec["components"]["inset_enc_weights"]["schematic"])
        encoder.update(attention=[[[.2, .8], [.6, .4]], [[.3, .7], [.5, .5]]], attention_layer=3, head_index=1)
        canvas, _ = compose(spec)
        weights = canvas.spec["components"]["inset_enc_weights"]
        self.assertEqual(weights["head"], 1)
        self.assertTrue(weights["probabilities"])
        encoder["attention_limits"] = [0, .5]
        with self.assertRaisesRegex(ValueError, "clip"):
            compose(spec)

    def test_cli_layout_only_and_existing_output_protection(self):
        with TemporaryDirectory() as tmp:
            file, out = Path(tmp)/"inputs.json", Path(tmp)/"output"
            file.write_text(json.dumps(example()), encoding="utf8")
            cmd = [sys.executable, "-B", "-X", "utf8", str(Path(__file__).with_name("draw_architecture.py")),
                   str(file), "--out", str(out), "--layout-only", "--reference", "07-086"]
            result = subprocess.run(cmd, capture_output=True, encoding="utf8")
            self.assertEqual(result.returncode, 0, result.stderr)
            decision = json.loads((out/"source"/"decisions.json").read_text(encoding="utf8"))
            self.assertEqual(decision["layout"], "backbone")
            self.assertFalse(list(out.rglob("*.pptx")))
            previous = out/"source"/"layout.json"
            previous.write_text("user edits", encoding="utf8")
            result = subprocess.run(cmd, capture_output=True, encoding="utf8")
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("empty output folder", result.stderr)
            self.assertEqual(previous.read_text(encoding="utf8"), "user edits")


if __name__ == "__main__":
    unittest.main()
