"""Synthetic regression tests for the formula scene and editable PowerPoint branch."""
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from xml.etree import ElementTree as ET
from zipfile import ZipFile

import mx_export
import ppt_export
import render
import vector_export
from reproduction import equations, review


def sample():
    expr = [{"hat": "V"}, " = ", {"sum": ["i = 1", "N"]},
            {"frac": [{"base": "α", "sub": "i", "sup": 2}, "N"]}]
    return dict(name="Synthetic equations", width=650, height=140, nodes=[
        dict(id="A", kind="formula", x=0, y=0, w=300, h=140, size=36,
             color="#164568", expr=expr),
        dict(id="B", kind="formula", x=350, y=35, w=300, h=70, size=38, italic=True,
             expr=[{"base": {"accent": "L"}, "sub": "j"}, " + ", {"base": "κ", "sup": "n"}, " < β & γ"]),
    ], edges=[dict(id="link", source="A", exit="R", target="B", entry="L")])


class TestEquations(unittest.TestCase):
    def test_fit_and_identity(self):
        spec = sample()
        spec["nodes"][0].update(w=148, h=60)
        spec["nodes"].append(dict(id="A.math0", kind="rect", x=0, y=0, w=5, h=5))
        before = deepcopy(spec)
        result = equations.expand(spec)
        self.assertEqual(before, spec)
        self.assertIsNot(spec["edges"], result["edges"])
        nodes = {n["id"]: n for n in result["nodes"]}
        self.assertEqual(len(nodes), len(result["nodes"]))
        frame = nodes["A"]
        parts = [nodes[k] for k in frame["members"]]
        for axis, extent in (("x", "w"), ("y", "h")):
            self.assertAlmostEqual(min(p[axis] for p in parts), frame[axis])
            self.assertAlmostEqual(max(p[axis]+p[extent] for p in parts), frame[axis]+frame[extent])
        letters = {p["text"]: p for p in parts if "text" in p}
        self.assertTrue(all(p["bold"] and p["font"] == "Times New Roman" for p in letters.values()))
        self.assertFalse(any(p["italic"] for p in letters.values()))
        italics = [nodes[k] for k in nodes["B"]["members"] if "text" in nodes[k]]
        self.assertTrue(all(p["italic"] for p in italics))
        self.assertLess(letters["V"]["size"], 36)
        self.assertLess(letters["2"]["y"], letters["α"]["y"])
        self.assertGreater(letters["i"]["y"], letters["α"]["y"])
        self.assertEqual(sum(p["kind"] == "path" for p in parts), 2)

    def test_reject_bad_expressions(self):
        for expr in ([], " ", True, "a\nb", {"frac": ["x"]}, {"sum": "ab"},
                     {"frac": ["", ""]}, ["y", {"accent": ""}],
                     {"base": "p", "bad": 2}, {"sqrt": "x"}):
            with self.subTest(expr=expr):
                spec = sample()
                spec["nodes"][0]["expr"] = expr
                with self.assertRaisesRegex(ValueError, "Formula A"):
                    equations.expand(spec)

    def test_exports(self):
        with TemporaryDirectory() as directory:
            stem = Path(directory) / "eq"
            raw = sample()
            source = stem.with_suffix(".json")
            source.write_text(json.dumps(equations.expand(raw)), encoding="utf-8")
            resolved = render.read(source)
            ppt = stem.with_suffix(".pptx")
            ppt_export.export(resolved, ppt)
            mx_export.export(resolved, stem.with_suffix(".drawio"))
            vector_export.export(resolved, stem.with_suffix(".svg"), stem.with_suffix(".pdf"))
            render.preview(resolved, stem)
            render.verify(resolved, stem)
            report = review.inspect(stem,resolved,["A","B"])
            self.assertEqual(report["grouped_math"],["A","B"])
            self.assertEqual(report["native_math"],[])

            svg = ET.parse(stem.with_suffix(".svg"))
            group = svg.find(".//{*}g[@id='A']")
            self.assertIn("∑", "".join(group.itertext()))
            self.assertEqual(len(group.findall(".//{*}polyline")), 2)
            group_b = svg.find(".//{*}g[@id='B']")
            self.assertEqual(len(group_b.find(".//{*}polyline").get("points").split()), 3)
            self.assertIsNotNone(group_b.find(".//{*}text[@font-style='italic']"))
            mx = ET.parse(stem.with_suffix(".drawio"))
            self.assertIsNotNone(mx.find(".//mxCell[@value='α'][@parent='A']"))

            before = ppt.read_bytes()
            invalid = deepcopy(raw)
            invalid["nodes"][1]["id"] = "missing"
            with self.assertRaisesRegex(ValueError, "missing"):
                equations.native(ppt, invalid)
            self.assertEqual(before, ppt.read_bytes())
            equations.native(ppt, raw)
            report = review.inspect(stem,resolved,["A","B"],"office")
            self.assertEqual(report["native_math"],["A","B"])
            self.assertEqual(report["grouped_math"],[])
            with ZipFile(ppt) as z:
                slide = ET.fromstring(z.read("ppt/slides/slide1.xml"))
            choices = slide.findall(".//{*}Choice[@Requires='a14']")
            self.assertEqual(len(choices), 2)
            first, second = choices
            native = first.find(".//{*}m/{*}oMathPara/{*}oMath")
            self.assertIsNotNone(native.find("{*}bar/{*}e"))
            fraction = native.find("{*}nary/{*}e/{*}f")
            self.assertIsNotNone(fraction.find("{*}num/{*}sSubSup/{*}sub"))
            self.assertEqual("".join(fraction.find("{*}den").itertext()), "N")
            self.assertIsNotNone(second.find(".//{*}sSub"))
            self.assertIsNotNone(second.find(".//{*}sSup"))
            self.assertIsNotNone(second.find(".//{*}acc/{*}e/{*}r/{*}rPr[@i='1']"))
            self.assertIn(" < β & γ", "".join(second.itertext()))
            for choice, end in zip(choices, ("stCxn", "endCxn")):
                shape = choice.find(".//{*}cNvPr")
                self.assertEqual(shape.get("id"), slide.find(".//{*}"+end).get("id"))
            self.assertFalse(slide.findall(".//{*}Fallback/*"))
            # Simulate a reader that paints both representations, even if the
            # inserted fallback has a fresh ID and a different object name.
            backup = slide.find(".//{*}Fallback")
            ET.SubElement(backup,"{urn:test}grpSp")
            with self.assertRaisesRegex(ValueError,"fallback"):
                review.check_equations(slide,resolved,["A","B"],"office")


if __name__ == "__main__":
    unittest.main()
