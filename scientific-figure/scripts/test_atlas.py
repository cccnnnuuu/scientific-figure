"""Full-figure selection contracts for the offline browser and command line."""
import json
from pathlib import Path
from subprocess import check_output
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import build_atlas as atlas


def lookup(*args):
    return json.loads(check_output([sys.executable,'-B','-X','utf8',str(atlas.HOME/'scripts'/'cases.py'),
        *args,'--json'],encoding='utf8'))


class TestAtlas(unittest.TestCase):
    def test_full_figure_index(self):
        rows=atlas.catalog()
        self.assertTrue(all(c['scope']=='整图' and not c.get('src') for c in rows))
        ids=[c['id'] for c in rows]+[d['id'] for c in rows for d in c['details']]
        source=[c['id'] for path in ('cases.json','architecture_cases.json')
                for c in json.loads((atlas.HOME/'references'/path).read_text(encoding='utf8'))['cases']]
        self.assertCountEqual(ids,source)
        self.assertTrue(all(c['links'] and all(v.startswith('https://') for v in c['links'].values()) for c in rows))
        atlas.verify_package(rows)
        blocks=atlas.preview_blocks(rows,atlas.DEFAULT)
        self.assertEqual(len(blocks),1137)
        self.assertEqual(sum(r.get('batch')=='英文文献补录' for r in rows),797)
        self.assertEqual(sum(len(r['details']) for r in rows),36)
        for block in blocks.values():
            raw=atlas.base64.b64decode(bytes(block).split(b'">',1)[1].split(b'<',1)[0],validate=True)
            self.assertEqual((raw[:4],raw[8:12]),(b'RIFF',b'WEBP'))
            self.assertEqual(int.from_bytes(raw[4:8],'little'),len(raw)-8)

    def test_corrupted_payload_is_rejected(self):
        with TemporaryDirectory() as folder:
            broken=Path(folder)/atlas.DEFAULT.name
            broken.write_bytes(atlas.PREVIEW+b'incomplete'+atlas.CATALOG)
            with self.assertRaisesRegex(ValueError,'WebP preview block'):
                atlas.preview_blocks(atlas.catalog(),broken)

    def test_mixed_personal_atlas_preserves_verified_originals(self):
        rows=atlas.catalog()
        for r in rows[1:]:
            r['src']='originals/'+r['id']+'.png'
        rows.append(dict(rows[0],id='U12345678-1-1',user=True))
        page=atlas.render_atlas(rows,live=True)
        self.assertEqual(page.count(atlas.PREVIEW),1)
        self.assertIn(b'<body data-live="1">',page)
        self.assertIn(b'originals/',page)
        self.assertNotIn(b'embedded:U',page)
        self.assertNotIn('src',rows[0])

    def test_lookup_redirects_and_deduplicates(self):
        rows=lookup('--id','03-05','04-01','03-06')
        self.assertEqual([c['id'] for c in rows],['04-01'])
        self.assertEqual(set(rows[0]['matched_detail_ids']),{'03-05','03-06'})
        self.assertEqual(lookup('--id','03-05','--scope','局部图')[0]['id'],'03-05')
        self.assertEqual(lookup('--id','01-09')[0]['id'],'01-25')
        self.assertEqual(lookup('--id','07-086')[0]['id'],'07-086')
        self.assertTrue(all(c['scope']=='整图' for c in lookup('--same-paper','01-19')))

    def test_crlf_checkout(self):
        rows=atlas.catalog()
        with TemporaryDirectory() as folder:
            root=Path(folder)
            (root/'assets').mkdir()
            for asset in (atlas.HOME/'assets').iterdir():
                if asset.suffix in ('.template','.svg'):
                    data=asset.read_text(encoding='utf8').replace('\n','\r\n')
                    (root/'assets'/asset.name).write_bytes(data.encode('utf8'))
            expected=atlas.build(rows)
            with patch.object(atlas,'HOME',root):
                self.assertEqual(expected,atlas.build(rows))


if __name__=='__main__':
    unittest.main()
