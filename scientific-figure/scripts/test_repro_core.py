"""Regression tests for measured layouts, bounded crops and image comparison."""

from copy import deepcopy
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent))
import reproduce
from reproduction import measure, review


class TestLayout(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name)
        self.image = Image.new("RGB", (200, 120), "white")
        ImageDraw.Draw(self.image).rectangle((20, 30, 100, 90), outline="black", width=2)
        self.plan = dict(width=200, height=120, source_rgb_sha256=measure.digest(self.image),
                         nodes=[], edges=[])

    def compile(self, *nodes):
        plan = dict(self.plan, nodes=list(nodes))
        return measure.compile_nodes(plan, self.image, self.directory)

    def test_reject_changed_reference_even_at_same_dimensions(self):
        changed = self.image.copy()
        changed.putpixel((50, 40), (1, 2, 3))
        for image in (changed, self.image.resize((201, 120))):
            with self.subTest(size=image.size), self.assertRaises(ValueError):
                measure.compile_nodes(self.plan, image, self.directory)

    def test_only_snap_within_radius_and_preserve_manual_plan(self):
        self.plan["detected_boxes"] = [
            dict(box=[20, 30, 100, 90], width=2, fill="#ffffff", stroke="#000000")
        ]
        near = dict(id="near", kind="rect", x=21, y=28, w=80, h=60, snap=dict(radius=2, paint=True))
        far = dict(near, id="far", x=105)
        original = deepcopy(near)
        spec, report = self.compile(near, far)
        fitted, unchanged = spec["nodes"]
        self.assertEqual(near, original)
        self.assertEqual(fitted["lw"], 2)
        self.assertEqual((fitted["x"], fitted["y"]), (20, 30))
        self.assertEqual(unchanged["x"], far["x"])
        self.assertEqual(set(report["snapped"]), {"near"})
        self.assertTrue(any("far" in reason for reason in report["review"]))
        self.assertNotIn("detected_boxes", spec)

    def test_duplicate_or_unsafe_identifiers(self):
        node = dict(kind="rect", id="field", x=1, y=1, w=10, h=12)
        for bad in ("FIELD", "../other", "a/b", "bad name"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.compile(node, dict(node, id=bad))

    def test_no_whole_page_raster_or_tiled_equivalent(self):
        part = dict(kind="sample", id="patch", reason="Test image detail", clip=[0, 0, 100, 120])
        for nodes in (
            [dict(part, clip=[0, 0, 200, 120])],
            [part, dict(part, id="other", clip=[100, 0, 200, 120])],
            [dict(part, reason="  ")],
            [dict(part, kind="image", path="page.png")],
        ):
            with self.subTest(nodes=nodes), self.assertRaises(ValueError):
                self.compile(*nodes)

    def test_crop_union_counts_overlap_once_and_preserves_pixels(self):
        part = dict(kind="sample", id="small", reason="Test detail", clip=[0, 0, 90, 60])
        second = dict(part, id="second", clip=[70, 0, 120, 60])
        spec, report = self.compile(part, second)
        self.assertAlmostEqual(report["raster_fraction"], (120 * 60) / (200 * 120))
        filename = spec["nodes"][0]["path"]
        self.assertFalse(Path(filename).is_absolute())
        crop = measure.bitmap(self.directory / filename)
        self.assertEqual(crop.tobytes(), self.image.crop(part["clip"]).tobytes())
        self.assertEqual(report["images"]["small"]["rgb_sha256"], measure.digest(crop))

    def test_invalid_ink_and_crop_regions(self):
        for rect in ([-1, 0, 2, 2], [1, 0, 201, 1], [0, 0, 2, 121], [5, 1, 5, 8],
                     [2, 6, 1, 7], [2, 6, 7.2, 10]):
            with self.subTest(bounds=rect), self.assertRaises(ValueError):
                measure.bounds(rect, self.image)
        for text in ("", "two\nlines", "blank region"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                measure.fit_ink(self.image, [2, 2, 15, 15], text)

    def test_scan_and_build_preserve_existing_work(self):
        ref = self.directory / "synthetic.png"
        self.image.save(ref)
        out = self.directory / "result"
        draft = reproduce.scan(ref, out)
        layout = out / "source" / "layout.json"
        self.assertTrue(draft["draft"])
        with self.assertRaises(ValueError):
            reproduce.build(layout, out)
        draft["draft"] = False
        reproduce.save(layout, draft)
        original = layout.read_bytes()
        with self.assertRaises(FileExistsError):
            reproduce.scan(ref, out)
        self.assertEqual(layout.read_bytes(), original)
        old = out / "figure.svg"
        old.write_bytes(b"manual edit")
        with self.assertRaises(FileExistsError):
            reproduce.build(layout, out)
        self.assertEqual(old.read_bytes(), b"manual edit")


class TestComparison(unittest.TestCase):
    def test_displacement_is_reported_without_alignment(self):
        left = Image.new("RGB", (160, 110), "white")
        right = left.copy()
        ImageDraw.Draw(left).rectangle((10, 10, 25, 30), fill="black")
        ImageDraw.Draw(right).rectangle((60, 10, 75, 30), fill="black")
        same, _, _ = review.page_metrics(left, left)
        self.assertEqual(same["rgb_mae"], 0)
        self.assertFalse(same["hotspots"])
        moved, _, heat = review.page_metrics(left, right)
        self.assertGreater(moved["rgb_mae"], 0)
        self.assertEqual(moved["missing_dark_px"], 16 * 21)
        self.assertEqual(moved["extra_dark_px"], 16 * 21)
        self.assertTrue(moved["hotspots"])
        self.assertNotEqual(heat.getpixel((14, 14)), heat.getpixel((64, 14)))

    def test_compare_allows_scaling_and_rejects_cropping(self):
        blank = Image.new("RGB", (240, 120), "white")
        stats, preview, _ = review.page_metrics(blank, blank.resize((480, 240)))
        self.assertEqual(preview.size, blank.size)
        self.assertEqual(stats["compared_px"], [480, 240])
        with self.assertRaises(ValueError):
            review.page_metrics(blank, blank.crop((0, 0, 120, 120)))


if __name__ == "__main__":
    unittest.main()
