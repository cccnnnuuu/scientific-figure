"""Regression tests for ordinary flowcharts, independent of model metadata."""
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
import io
import json
import os
from pathlib import Path
import struct
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import reportlab

import publish
import render
import text_preflight as check
import visual_audit


FONTS = Path(reportlab.__file__).resolve().parent / "fonts"
VERA = FONTS/"Vera.ttf"
CASE = {"name": "Width check", "width": 500, "height": 110, "font": "Arial",
        "nodes": [{"id": "check", "kind": "rect", "stroke": "#553322", "x": 180,
                   "y": 25, "w": 140, "h": 60, "text": "Regional flash drought events", "size": 22}],
        "edges": []}


@unittest.skipUnless(VERA.is_file(), "ReportLab Vera unavailable")
class TextTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        env = patch.dict(os.environ, WINDIR=str(self.root), FLOW_FONT=str(VERA),
                         FLOW_FONT_BOLD=str(FONTS/"VeraBd.ttf"),
                         FLOW_FONT_INDEX="0", FLOW_FONT_BOLD_INDEX="0")
        env.start()
        self.addCleanup(env.stop)
        self.scene = deepcopy(CASE)
        self.node = self.scene["nodes"][0]
        self.path = self.root/"case.json"
        self.out = self.root/"output"

    def cli(self, module, args, code=0):
        self.path.write_text(json.dumps(self.scene), encoding="utf8")
        errors, messages = io.StringIO(), io.StringIO()
        with patch.object(sys, "argv", ["test", str(self.path), *args]), \
                redirect_stderr(errors), redirect_stdout(messages):
            if code:
                with self.assertRaises(SystemExit) as cm:
                    module.main()
                self.assertEqual(cm.exception.code, code)
            else:
                module.main()
        return errors.getvalue(), messages.getvalue()

    def test_plain_render_warns_preserves_label_and_exports(self):
        err, out = self.cli(render, ["--out", str(self.out)])
        self.assertIn("[text_width] check", err)
        self.assertIn("140 px", err)
        self.assertIn("建议换行", err)
        self.assertIn("[wrap_height]", err)
        self.assertIn("review", out)
        for ext in render.EXTS:
            self.assertTrue((self.out/("flow."+ext)).is_file())
        self.assertIn(self.node["text"], (self.out/"flow.svg").read_text(encoding="utf8"))
        self.assertEqual(json.loads(self.path.read_text(encoding="utf8")), CASE)

    def test_strict_stops_all_exporters_before_writing(self):
        for tool, flags in [(render, []), (publish, ["--journal", "JoH"])]:
            with self.subTest(tool=tool.__name__):
                err, _ = self.cli(tool, ["--out", str(self.out), "--strict", *flags], 2)
                self.assertIn("text_width", err)
                self.assertFalse(self.out.exists())

    def test_manual_wrap_and_crlf(self):
        self.node.update(text="A\r\nB\rC", h=78)
        err, out = self.cli(render, ["--check-only", "--strict"])
        self.assertEqual(err, "")
        self.assertIn("passed", out)
        self.assertEqual(render.read(self.path)["nodes"][0]["text"], "A\nB\nC")
        self.assertEqual(list(self.root.iterdir()), [self.path])
        self.node.update(h=60)
        self.assertEqual([row[0] for row in check.inspect_text(self.scene)], ["text_height"])

    def test_width_report_uses_actual_line_number_and_face(self):
        self.node.update(text="x\nRegional flash drought events", bold=True, align="right")
        notes = check.inspect_text(self.scene)
        self.assertIn("第 2 行", notes[0][2])
        x, _, right, _ = publish.label_box(self.node, self.scene, 22)
        self.assertIn(f"{right-x:.2f} px", notes[0][2])
        self.assertEqual(right, self.node["x"] + self.node["w"])

    def test_unbreakable_word_and_per_node_waiver(self):
        self.node.update(text="unbreakableIdentifier2026")
        self.assertNotIn("建议换行", check.inspect_text(self.scene)[0][2])
        self.node["allow_text_overflow"] = True
        self.assertEqual(check.inspect_text(self.scene), [])
        self.assertFalse(publish.fit(self.scene, 190, 7, False)["overflow"])
        self.assertNotIn("label_overflow", {i["code"] for i in visual_audit.analyze(self.scene)["issues"]})
        self.scene["nodes"].append(dict(self.node,id="other",allow_text_overflow=False))
        self.assertEqual({row[1] for row in check.inspect_text(self.scene)}, {"other"})
        self.node["allow_text_overflow"] = "false"
        with self.assertRaisesRegex(ValueError, "allow_text_overflow"):
            check.inspect_text(self.scene)

    def test_missing_glyph_is_fatal_even_with_waiver(self):
        self.node.update(text="Test\n中文", allow_text_overflow=True)
        err, _ = self.cli(render, ["--out", str(self.out)], 2)
        for message in ("font_error", "check", "第 2 行", "Vera.ttf", "U+4E2D"):
            self.assertIn(message, err)
        self.assertNotIn("Traceback", err)
        self.assertFalse(self.out.exists())

    def test_absent_font_stops_before_render(self):
        os.environ["FLOW_FONT"] = str(self.root/"unavailable.ttf")
        err, _ = self.cli(render, ["--out", str(self.out)], 2)
        self.assertIn("unavailable.ttf", err)
        self.assertFalse(self.out.exists())

    def test_cff_error_is_localized_before_export(self):
        path = self.root/"outline.otf"
        path.write_bytes(struct.pack(">4sH6x4s12x", b"OTTO", 1, b"CFF "))
        os.environ["FLOW_FONT"] = str(path)
        err, _ = self.cli(render, ["--out", str(self.out)], 2)
        for text in ("[font_error] check", "outline.otf", "CFF", "TrueType"):
            self.assertIn(text, err)
        self.assertNotIn("Traceback", err)
        self.assertFalse(self.out.exists())

    def test_cjk_wrapping_preserves_explicit_lines(self):
        with patch.object(check, "_width", side_effect=lambda t, *_: len(t)*10):
            self.node.update(text="对照\n地下水储量", w=30, h=90)
            findings = check.inspect_text(self.scene)
        self.assertEqual(len(findings), 1)
        self.assertIn(r"地下水\n储量", findings[0][2])

    def test_one_pixel_tolerance(self):
        x, _, r, _ = check.label_box(self.node, self.scene, 22)
        self.node.update(w=r-x-.9)
        self.assertFalse(check.inspect_text(self.scene))
        self.node.update(w=r-x-1.1)
        self.assertEqual(check.inspect_text(self.scene)[0][0], "text_width")


if __name__ == "__main__":
    unittest.main()
