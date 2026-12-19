"""End-to-end tests for the private database using tiny synthetic PDFs."""
import json
from pathlib import Path
import shutil
from subprocess import check_output
import sys
from tempfile import TemporaryDirectory
import unittest

import pymupdf
from lxml import html

from local_collection import ATLAS,check_root,editing,load,save
from paper_library import import_many,parse_pages,revise


class LibraryTests(unittest.TestCase):
    def setUp(self):
        folder=TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root=Path(folder.name).resolve()/'个人图库'
        self.file=self.root.parent/'a & b.pdf'
        with pymupdf.open() as doc:
            for index in (1,2):
                page=doc.new_page(width=600,height=700)
                page.draw_rect((42,110,560,310),fill=(0,.4,.8))
                page.insert_text((42,330),f'Fig. {index}. Time series of rainfall.')
            doc.save(self.file)

    def query(self,*opts):
        runner=Path(__file__).with_name('cases.py')
        return json.loads(check_output([sys.executable,'-B',str(runner),'--collection',
                                      str(self.root),'--json',*opts],encoding='utf8'))

    def test_incremental_lookup_edit_and_restore(self):
        with editing(self.root) as data:
            first=import_many(self.root,data,[self.file],pages=[1])[0]
            self.assertEqual(first['added'],1,first)
            key=first['ids'][0]
            revise(data,key,name='自定标题 </script><script>bad()</script>',category=2,
                   layout='横排对照',tags='时间序列,实测',confirm=True)
            other=self.file.with_name('renamed.PDF')
            shutil.copyfile(self.file,other)
            self.assertEqual(import_many(self.root,data,[other])[0]['added'],1)
            self.assertEqual(import_many(self.root,data,[other])[0]['status'],'duplicate')
            save(self.root,data,[])
        text=(self.root/ATLAS).read_text(encoding='utf8')
        self.assertNotIn('<script>bad()',text)
        self.assertEqual(len(json.loads(html.fromstring(text).get_element_by_id('catalog').text)),2)
        found=self.query('--personal','--tag','实测','--layout','横排对照')
        self.assertEqual([x['id'] for x in found],[key])
        self.assertTrue(found[0]['confirmed'])
        self.assertEqual(self.query('--personal','--same-paper','07-086'),[])
        self.assertEqual(self.query('--personal','--id','07-086'),[])
        self.assertEqual(len(self.query('--same-paper',key)),2)
        pic=Path(found[0]['file'])
        self.assertTrue(pic.resolve().is_relative_to(self.root))
        pic.unlink()
        with editing(self.root) as data:
            self.assertEqual(import_many(self.root,data,[self.file])[0]['restored'],1)
            self.assertTrue(pic.exists())
            revise(data,key,hidden=True)
            save(self.root,data,[])
        self.assertEqual(self.query('--personal','--tag','实测'),[])
        with editing(self.root) as data:
            revise(data,key,hidden=False)
            save(self.root,data,[])
        self.assertEqual(self.query('--id',key)[0]['name'],found[0]['name'])

    def test_missing_or_changed_image_cannot_replace_approved_copy(self):
        with editing(self.root) as data:
            import_many(self.root,data,[self.file],pages=[2])
            case=data['cases'][0]
            path=self.root/case['path']
            path.write_bytes(b'manual change')
            import_many(self.root,data,[self.file],pages=[2])
            rows=save(self.root,data,[])
            self.assertNotIn('src',rows[0])
            self.assertEqual(path.read_bytes(),b'manual change')
        self.assertIsNone(self.query('--id',case['id'])[0]['file'])

    def test_invalid_batch_and_location(self):
        self.assertEqual(parse_pages('1,2-4,3'),[1,2,3,4])
        for spec in ['0','1-0','4-2','*,2']:
            with self.assertRaises(ValueError):
                parse_pages(spec)
        with self.assertRaises(ValueError):
            check_root(self.root.parent)
        with self.assertRaises(ValueError):
            check_root(Path(__file__).resolve().parent/'tmp')
        with editing(self.root) as data:
            result=import_many(self.root,data,[self.file.parent/'missing.pdf',self.file],pages=[1])
            self.assertEqual([r['status'] for r in result],['error','imported'])
            self.assertEqual(len(data['cases']),1)
            with self.assertRaises(ValueError):
                with editing(self.root):
                    pass
            save(self.root,data,[])
        self.assertEqual(len(load(self.root)['cases']),1)

    def test_isolation_of_personal_database(self):
        other=self.root.parent/'copy'
        with editing(self.root) as data:
            import_many(self.root,data,[self.file],pages=[1])
            save(self.root,data,[])
        shutil.copytree(self.root,other)
        with editing(other) as data:
            data['cases'][0]['path']='../private.png'
            (other/'library.json').write_text(json.dumps(data),encoding='utf8')
        with self.assertRaises(ValueError):
            load(other)


if __name__=='__main__':
    unittest.main()
