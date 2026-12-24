"""Regression cases for layout inspection, independent of private papers and models."""
import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import architecture as a
import render
import visual_audit as audit


def codes(report):
    return {i["code"] for i in report["issues"]}


class VisualAuditTests(unittest.TestCase):
    def test_legacy_members_are_not_semantic_evidence(self):
        c = a.Canvas(400, 240)
        a.operator(c, "plain", 40, 40, 120, 56, "Conv", a.BLUE)
        a.vector(c, "feature", 240, 36, 56, 112, [2., 4.], a.ORANGE)
        c.spec.pop("components")
        r = audit.analyze(c.spec)
        self.assertEqual(r["metrics"]["metadata_coverage_pct"], 0)
        self.assertEqual(r["metrics"]["text_box_pct"], 50)
        self.assertIsNone(r["metrics"]["attention_area_pct"])
        self.assertIsNone(r["metrics"]["flow_missing"])
        self.assertTrue({"partial_metadata", "flow_unavailable"} <= codes(r))
        self.assertEqual(r["metrics"]["text_only_ops"], [])

    def test_uninformative_operator_vs_segmented_fusion(self):
        c = a.Canvas(640, 350)
        a.operator(c, "conv", 20, 20, 150, 60, "Conv1d", a.BLUE)
        c.spec["components"]["conv"].update(op="conv1d", visual="volume")
        a.operator(c, "cat", 20, 120, 150, 60, "Concat", a.BLUE)
        c.spec["components"]["cat"]["kind"] = "concat"
        a.fusion(c, "joined", 250, 20, 300, 60, [[1., 2.], [3.]],
                 [a.BLUE, a.ORANGE], vertical=False)
        c.text(300, 260, "Need checking", 13)
        r = audit.analyze(c.spec)
        self.assertEqual(r["metrics"]["text_only_ops"], ["conv", "cat"])
        self.assertEqual(r["metrics"]["review_labels"], 1)
        self.assertIn("review_copy", codes(r))
        self.assertEqual(r["status"], "review")

    def test_equal_frames_and_tiny_attention_are_soft_signals(self):
        c = a.Canvas(1200, 700)
        for i in range(8):
            a.operator(c, "label"+str(i), 20+130*i, 100, 110, 60, "Unit", a.BLUE)
        a.attention_map(c, "attn", 200, 360, 40, 40, [[[.1]*10 for _ in range(10)]], a.TEAL)
        report = audit.analyze(c.spec)
        self.assertEqual(report["status"], "review")
        self.assertTrue({"attention_pitch", "text_panels"} <= codes(report))
        self.assertEqual(report["metrics"]["attention_area_pct"], .19)
        self.assertEqual(report["attention_colors"]["attn"],
                         {"cells": 100, "levels": 1, "dominant_pct": 100.})

    def test_identical_text_and_background(self):
        c = a.Canvas(680, 440)
        with c.group("low", "operator"):
            c.rect(60, 50, 140, 100, "#EEEEEE")
            c.text(130, 100, "caption", 14, "#EEEEEE")
        report = audit.analyze(c.spec)
        self.assertEqual(report["metrics"]["min_contrast"], 1)
        self.assertIn("low_contrast", codes(report))

    def test_edge_geometry_with_and_without_render_read(self):
        c = a.Canvas(600, 450)
        a.operator(c, "box", 185, 130, 130, 70, "Middle", a.BLUE)
        c.link((10, 165), (520, 165), key="across")
        c.link((400, 50), (400, 300), start="B", end="T", key="down")
        # Free pin inside the intended target; not a third-party group hit.
        c.link((90, 140), (189, 140), key="into_box")
        old = copy.deepcopy(c.spec)
        r = audit.analyze(c.spec)
        self.assertEqual(old, c.spec)
        self.assertEqual(r["pairs"]["edge_crossings"], [["across", "down"]])
        self.assertEqual(r["pairs"]["edge_group_hits"], [["across", "box"]])
        self.assertEqual(r["metrics"]["edge_text_hits"], 1)
        with tempfile.TemporaryDirectory() as temp:
            layout = render.read(c.save(Path(temp)/"layout.json"))
            self.assertEqual(r, audit.analyze(layout))
            audit.write_report(r, temp)
            self.assertEqual(json.loads((Path(temp)/"visual_audit.json").read_text(encoding="utf8")), r)
            self.assertIn("连线交叉", (Path(temp)/"visual_audit.md").read_text(encoding="utf8"))

    def test_directions_at_free_segment_pins(self):
        c = a.Canvas(600, 350)
        for x, y, key in [(60, 40, "X"), (60, 170, "Y"), (310, 110, "Z")]:
            a.operator(c, key, x, y, 125, 60, key, a.ORANGE)
        c.spec["architecture"] = dict(flow=[["x", "z"], ["y", "z"]],
                                      node_groups=dict(x="X", y="Y", z="Z"))
        c.link("X", (310, 120), key="wire1")
        c.items["wire1"].update(segment_of="Z", logical=["x", "z"])
        c.link("Y", "Z", key="wire2")
        c.items["wire2"].update(logical=["y", "z"])
        r = audit.analyze(c.spec)
        self.assertEqual(r["metrics"]["flow_expected"], 2)
        self.assertEqual(r["metrics"]["flow_missing"], 0)
        c.items["wire2"].update(source="Z", target="Y")
        r = audit.analyze(c.spec)
        self.assertEqual(r["status"], "fail")
        self.assertEqual(r["missing_flow"], [["y", "z"]])
        c.spec["architecture"]["node_groups"]["x"] = "unknown"
        self.assertIn("missing_model_group", codes(audit.analyze(c.spec)))

    def test_proxy_requires_a_directed_view_connector(self):
        c = a.Canvas(650, 350)
        for x, key in [(40, "A"), (245, "feature"), (440, "Y")]:
            a.operator(c, key, x, 80, 120, 60, key, a.BLUE)
        c.spec["architecture"] = dict(flow=[["A", "Y"]])
        c.link("A", "feature", key="view")
        c.items["view"]["role"] = "view"
        c.link("feature", "Y", key="downstream")
        c.items["downstream"]["logical"] = ["A", "Y"]
        self.assertEqual(audit.analyze(c.spec)["missing_flow"], [])
        c.items["view"]["arrow"] = False
        self.assertEqual(audit.analyze(c.spec)["missing_flow"], [["A", "Y"]])
        c.edges.remove(c.items["view"])
        self.assertEqual(audit.analyze(c.spec)["missing_flow"], [["A", "Y"]])

    def test_fusion_checks_segment_positions_even_with_matching_hints(self):
        c = a.Canvas(540, 340)
        a.fusion(c, "Z", 360, 50, 70, 220, [[1.], [2.]], [a.BLUE, a.ORANGE])
        c.spec["architecture"] = dict(flow=[["A", "Z"], ["B", "Z"]])
        for key, y in [("A", 100), ("B", 200)]:
            a.operator(c, key, 50, y-25, 100, 50, key, a.BLUE)
            edge = c.link(key, (360, y))
            c.items[edge].update(segment_of="Z", logical=[key, "Z"])
        self.assertEqual(audit.analyze(c.spec)["missing_flow"], [])
        c.edges[1]["target"] = c.edges[0]["target"]
        self.assertEqual(audit.analyze(c.spec)["missing_flow"], [["B", "Z"]])

    def test_type_and_geometry_fallbacks(self):
        c = a.Canvas(600, 300)
        c.text(300, 100, "Label", 12)
        c.text(300, 100, "Trial", 12)
        with patch("visual_audit.label_box", side_effect=FileNotFoundError):
            result = audit.analyze(c.spec, width_mm=85, min_pt=7)
        self.assertEqual(result["metrics"]["text_overlaps"], 1)
        self.assertTrue({"font_fallback", "small_type"} <= codes(result))
        self.assertIsNone(result["metrics"]["text_box_pct"])
        with self.assertRaises(ValueError):
            audit.analyze(c.spec, min_pt=7)

    def test_contact_at_border_and_diagonal_near_miss(self):
        box = (10., 10., 20., 20.)
        self.assertFalse(audit._pierces((0, 10), (40, 10), box))
        self.assertFalse(audit._pierces((0, 0), (11, 27), box))
        self.assertTrue(audit._pierces((30, 30), (0, 0), box))
        self.assertFalse(audit._cross((0, 0), (20, 10), (20, 10), (10, 20)))


if __name__ == "__main__":
    unittest.main()
