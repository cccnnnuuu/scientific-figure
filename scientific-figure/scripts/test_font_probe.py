"""Portable PDF font checks. No installed desktop fonts or conversion tools required."""
import os
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import reportlab

from font_probe import check_sfnt
import vector_export as vector


FONTS = Path(reportlab.__file__).resolve().parent / "fonts"
VERA, BOLD = FONTS / "Vera.ttf", FONTS / "VeraBd.ttf"
has_vera = unittest.skipUnless(VERA.is_file() and BOLD.is_file(), "ReportLab Vera fonts unavailable")


def _collection(*faces):
    """Bundle local test faces in a TTC, making table offsets file-relative."""
    result = bytearray(struct.pack(">4sII", b"ttcf", 0x10000, len(faces)) + bytes(4 * len(faces)))
    for i, contents in enumerate(faces):
        result += bytes(-len(result) % 4)
        base = len(result)
        struct.pack_into(">I", result, 12 + i * 4, base)
        result += contents
        count, = struct.unpack_from(">H", contents, 4)
        for n in range(count):
            field = 20 + 16 * n
            old, = struct.unpack_from(">I", contents, field)
            struct.pack_into(">I", result, base + field, old + base)
    return result


def _cff(tag):
    return struct.pack(">4sH6x4s12x", b"OTTO", 1, tag)


class FontTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        env = patch.dict(os.environ, WINDIR=str(self.root))
        env.start()
        self.addCleanup(env.stop)
        for key in ("FLOW_FONT", "FLOW_FONT_BOLD", "FLOW_FONT_INDEX", "FLOW_FONT_BOLD_INDEX"):
            os.environ.pop(key, None)

    def test_cff_and_cff2_before_pdf_registration(self):
        f = self.root / "mixed.ttc"
        f.write_bytes(_collection(_cff(b"CFF "), _cff(b"CFF2")))
        with patch.object(vector, "TTFont") as constructor:
            for i, kind in enumerate(("CFF", "CFF2")):
                with self.subTest(i=i), self.assertRaisesRegex(
                        ValueError, fr"mixed.ttc.*索引 {i}.*{kind}.*FLOW_FONT.*TrueType"):
                    vector._register(str(f), i)
            constructor.assert_not_called()

    def test_malformed_or_bad_index(self):
        f = self.root / "bad.ttf"
        for contents in (b"ttcf", b"bad", b"ttcf" + bytes(8), b"\x00\x01" + bytes(10)):
            f.write_bytes(contents)
            with self.assertRaisesRegex(ValueError, "bad.ttf"):
                check_sfnt(f)
        f.write_bytes(_cff(b"CFF "))
        with self.assertRaisesRegex(ValueError, "FLOW_FONT_INDEX"):
            check_sfnt(f, 1)
        for value in ("-1", "2.5", "X"):
            with self.subTest(index=value), patch.dict(
                    os.environ, FLOW_FONT=str(f), FLOW_FONT_INDEX=value):
                with self.assertRaisesRegex(ValueError, "FLOW_FONT_INDEX"):
                    vector._font("Arial", False)

    def test_invalid_override_does_not_silently_select_a_system_file(self):
        win = self.root / "Fonts"
        win.mkdir()
        (win / "arial.ttf").write_bytes(_cff(b"CFF "))
        os.environ["FLOW_FONT"] = str(self.root / "absent.ttf")
        with self.assertRaisesRegex(FileNotFoundError, "FLOW_FONT.*absent.ttf"):
            vector._font("Arial", False)

    @has_vera
    def test_collection_by_index_not_extension_and_independent_bold(self):
        f = self.root / "collection.OTF"
        f.write_bytes(_collection(VERA.read_bytes(), BOLD.read_bytes()))
        os.environ.update(FLOW_FONT=str(f), FLOW_FONT_BOLD=str(f), FLOW_FONT_BOLD_INDEX="1")
        normal = vector._font("Arial", False)
        bold = vector._font("Arial", True)
        self.assertEqual((normal.flow_index, bold.flow_index), (0, 1))
        self.assertNotEqual(normal.fontName, bold.fontName)
        self.assertNotEqual(normal.face.name, bold.face.name)
        self.assertIs(vector._font("Arial", True), bold)
        for weight in (False, True):
            runs = list(vector._runs("A ≥ ≤ ° ²", "Arial", weight, 18))
            self.assertGreater(runs[0][2], 0)
        del os.environ["FLOW_FONT_BOLD"]
        os.environ["FLOW_FONT_INDEX"] = "1"
        self.assertIs(vector._font("Arial", True), bold)

    @has_vera
    def test_glyph_message_identifies_face_codepoint_and_remedy(self):
        os.environ.update(FLOW_FONT=str(VERA), FLOW_FONT_BOLD=str(BOLD))
        with self.assertRaisesRegex(ValueError, "VeraBd.ttf.*索引 0.*中.*U\\+4E2D.*FLOW_FONT_BOLD"):
            list(vector._runs("A ≥ ≤ ° ² 中", "Arial", True, 18))

    @has_vera
    def test_nonzero_face_in_mixed_collection(self):
        f = self.root / "mixed.ttc"
        f.write_bytes(_collection(_cff(b"CFF "), VERA.read_bytes()))
        os.environ.update(FLOW_FONT=str(f), FLOW_FONT_INDEX="1")
        self.assertEqual(vector._font_source("Arial", False), (str(f.resolve()), 1))
        self.assertEqual(vector._font("Arial", False).flow_index, 1)
        with self.assertRaisesRegex(ValueError, "CFF"):
            vector._register(str(f), 0)


if __name__ == "__main__":
    unittest.main()
