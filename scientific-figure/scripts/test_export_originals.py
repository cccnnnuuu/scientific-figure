"""Portability, privacy and failure handling of the separate local PNG library."""
from hashlib import sha256
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from urllib.parse import unquote

from PIL import Image

import build_atlas as atlas
import export_originals as exporter
from atlas_index import verified_image


class TestOriginals(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory(prefix='atlas-test-')
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.lib = self.base/'旧图库'
        self.out = self.base/'离线整图'
        row = next(c for c in atlas.catalog() if c['details'])
        rel = f"图例 空格/{row['id']}_示意图 #1 95%.png"
        self.png = self.lib/rel
        self.png.parent.mkdir(parents=True)
        Image.new('RGB', (7, 8), 'navy').save(self.png)
        self.row = dict(row, path=rel, sha256=sha256(self.png.read_bytes()).hexdigest())
        mock = patch.object(atlas, 'catalog', return_value=[self.row])
        mock.start()
        self.addCleanup(mock.stop)

    def test_portable_link_and_only_whole_pngs(self):
        (self.lib/'secret.pdf').write_bytes(b'private')
        (self.lib/'local.csv').write_bytes(b'private')
        (self.png.parent/'03-05_crop.png').write_bytes(b'crop')
        metadata = exporter.export_originals(self.lib, self.out)
        self.assertEqual(metadata['count'], 1)
        self.assertEqual(metadata['panel_notes'], len(self.row['details']))
        relocated = self.out.rename(self.base/'移动后 #2')
        self.assertEqual({p.relative_to(relocated).as_posix() for p in relocated.rglob('*') if p.is_file()},
                         {self.row['path'], atlas.LEGACY.name, 'originals.json', '使用说明.txt'})
        self.assertEqual(metadata, json.loads((relocated/'originals.json').read_text(encoding='utf8')))
        html = (relocated/atlas.LEGACY.name).read_text(encoding='utf8')
        self.assertNotIn(str(self.base), html)
        self.assertNotIn(self.base.as_uri(), html)
        payload = re.search(r'<script [^>]*id="catalog"[^>]*>(.*?)</script>', html, re.S)[1]
        [figure] = json.loads(payload)
        self.assertEqual(figure['links'], self.row['links'])
        src = relocated/unquote(figure['src'])
        self.assertEqual(src, verified_image(relocated, self.row))
        self.assertEqual(src.read_bytes(), self.png.read_bytes())
        self.assertIn('%23', figure['src'])
        self.assertIn('%25', figure['src'])

    def test_refuse_existing_destination_or_nested_output(self):
        self.out.mkdir()
        with self.assertRaises(FileExistsError):
            exporter.export_originals(self.lib, self.out)
        repo = self.base/'repo'
        (repo/'examples').mkdir(parents=True)
        (repo/'examples'/'check_release.py').touch()
        with patch.object(atlas, 'HOME', repo/'scientific-figure'):
            for dest in (repo/'out', repo/'scientific-figure'/'lib', self.lib/'out'):
                with self.subTest(dest=dest), self.assertRaises(ValueError):
                    exporter.export_originals(self.lib, dest)
                self.assertFalse(dest.exists())

    def test_reject_bad_input_and_do_not_stage_it(self):
        self.png.write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError, self.row['id']):
            exporter.export_originals(self.lib, self.out)
        self.row['path'] = '../' + self.png.name
        with self.assertRaisesRegex(ValueError, 'Unsafe'):
            exporter.export_originals(self.lib, self.out)
        self.assertEqual(list(self.base.iterdir()), [self.lib])

    def test_copy_check_and_failure_cleanup(self):
        with patch.object(exporter.shutil, 'copyfile', side_effect=lambda src, dst: dst.write_bytes(b'x')):
            with self.assertRaisesRegex(ValueError, '副本验证失败'):
                exporter.export_originals(self.lib, self.out)
        with patch.object(atlas, 'build', side_effect=OSError('disk full')):
            with self.assertRaisesRegex(OSError, 'disk full'):
                exporter.export_originals(self.lib, self.out)
        self.assertEqual(list(self.base.iterdir()), [self.lib])
        self.assertEqual(self.png, verified_image(self.lib, self.row))


if __name__ == '__main__':
    unittest.main()
