"""Self-contained tests for raster measurement. No external figures required."""

import json
import unittest

import numpy as np
from PIL import Image, ImageDraw

if __package__:
    from .reproduction import detect
else:
    from reproduction import detect


class TestMeasurements(unittest.TestCase):
    def measure(self, image):
        report = detect.analyze(image)
        self.assertEqual(json.loads(json.dumps(report, allow_nan=False)), report)
        self.assertEqual(report["size"], list(image.size))
        for line in report["lines"]:
            self.assertTrue(line["x1"] == line["x2"] or line["y1"] == line["y2"])
            self.assertGreater(line["width"], 0)
            for i in (1, 2):
                self.assertTrue(0 <= line[f"x{i}"] < image.width)
                self.assertTrue(0 <= line[f"y{i}"] < image.height)
        return report

    def test_stacked_cells_share_border_and_ignore_external_connector(self):
        image = Image.new("RGB", (270, 160), "white")
        draw = ImageDraw.Draw(image)
        draw.rectangle((55, 15, 194, 68), fill="#ffe8cc", outline="#253851", width=3)
        draw.rectangle((55, 66, 194, 135), fill="#bde8fa", outline="#253851", width=3)
        draw.text((105, 40), "First", fill="black")
        draw.text((105, 96), "Second", fill="black")
        draw.line((4, 36, 55, 36), fill="#253851", width=3)
        draw.line((194, 110, 266, 110), fill="#253851", width=3)
        before = image.tobytes()
        report = self.measure(image)
        self.assertEqual(len(report["boxes"]), 2)
        top, bottom = report["boxes"]
        self.assertEqual(top["box"], [56, 16, 193, 67])
        self.assertEqual(bottom["box"], [56, 67, 193, 134])
        self.assertEqual(top["fill"], "#ffe8cc")
        self.assertEqual(bottom["fill"], "#bde8fa")
        self.assertEqual(top["stroke"], "#253851")
        self.assertEqual(top["width"], 3)
        self.assertIn("#bde8fa", report["palette"])
        marked = detect.overlay(image, report)
        self.assertEqual(marked.size, image.size)
        self.assertEqual(marked.mode, "RGB")
        self.assertNotEqual(marked.tobytes(), before)
        self.assertEqual(image.tobytes(), before)

    def test_strokes_on_dark_background(self):
        image = Image.new("RGB", (128, 100), "#0a0d10")
        draw = ImageDraw.Draw(image)
        draw.line((9, 52, 97, 52), fill="#ffffff", width=3)
        draw.line((108, 15, 108, 90), fill="#ffee88", width=1)
        report = self.measure(image)
        self.assertEqual(report["boxes"], [])
        self.assertEqual(report["lines"], [
            dict(x1=9, x2=97, y1=52, y2=52, width=3, color="#ffffff"),
            dict(x1=108, x2=108, y1=15, y2=90, width=1, color="#ffee88"),
        ])

    def test_antialiasing_noise_and_connector(self):
        image = Image.new("RGB", (900, 550), "white")
        draw = ImageDraw.Draw(image)
        draw.rectangle((129, 133, 749, 430), fill="#e2fad2", outline="#9d2358", width=7)
        draw.ellipse((734, 274, 760, 300), fill="#383838")
        view = image.resize((300, 184), Image.Resampling.LANCZOS)
        noise = np.random.default_rng(13).normal(0, 1.7, (184, 300, 3))
        raster = Image.fromarray(np.clip(np.asarray(view) + noise, 0, 255).astype("uint8"))
        report = self.measure(raster)
        self.assertEqual(len(report["boxes"]), 1)
        item = report["boxes"][0]
        np.testing.assert_allclose(item["box"], [44, 45, 248, 142], atol=1.5)
        self.assertAlmostEqual(item["width"], 7 / 3, delta=1)
        fill_rgb = list(bytes.fromhex(item["fill"][1:]))
        np.testing.assert_allclose(fill_rgb, [226, 250, 210], atol=3)

    def test_transparency_and_extreme_aspect_ratios(self):
        for size in ((1, 1), (1, 97), (80, 2), (1, 15000), (12000, 3)):
            with self.subTest(size=size):
                image = Image.new("RGBA", size, (145, 27, 60, 0))
                report = self.measure(image)
                self.assertEqual(report["lines"], [])
                self.assertEqual(report["boxes"], [])
                self.assertEqual(report["palette"], ["#ffffff"])
                self.assertEqual(detect.overlay(image, report).getpixel((0, 0)), (255, 255, 255))
        with self.assertRaises(ValueError):
            detect.analyze(Image.new("L", (0, 32)))

    def test_downsampled_coordinates_are_in_source_pixels(self):
        image = Image.new("L", (8192, 96), 255)
        draw = ImageDraw.Draw(image)
        draw.rectangle((6392, 10, 7791, 85), outline=0, width=4)
        report = self.measure(image)
        self.assertLess(report["analysis_size"][0], image.width)
        self.assertEqual(len(report["boxes"]), 1)
        np.testing.assert_allclose(report["boxes"][0]["box"], [6394, 12, 7790, 84], atol=1.5)

    def test_dense_grid_has_bounded_adjacent_cells(self):
        image = Image.new("L", (320, 320), 255)
        draw = ImageDraw.Draw(image)
        for offset in range(5, 316, 10):
            draw.line((5, offset, 315, offset), fill=0)
            draw.line((offset, 5, offset, 315), fill=0)
        report = self.measure(image)
        self.assertTrue(report["truncated"])
        self.assertLessEqual(len(report["lines"]), 2 * detect._MAX_LINES_PER_AXIS)
        self.assertGreater(len(report["boxes"]), 0)
        self.assertLessEqual(len(report["boxes"]), detect._MAX_BOXES)
        for item in report["boxes"]:
            x1, y1, x2, y2 = item["box"]
            self.assertEqual((x2 - x1, y2 - y1), (10, 10))


if __name__ == "__main__":
    unittest.main()
