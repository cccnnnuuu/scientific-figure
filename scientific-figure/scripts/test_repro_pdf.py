"""Local page extraction and coordinate alignment, without any external PDF."""
from tempfile import TemporaryDirectory
from pathlib import Path
import json
import unittest

import reproduce
from reproduction.paper import read_page
try:
    import pymupdf as pdf
except ImportError:
    pdf=None


@unittest.skipUnless(pdf,"PyMuPDF needed for PDF region tests")
class PaperTests(unittest.TestCase):
    def setUp(self):
        self.temp=TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path=Path(self.temp.name)/'paper.pdf'
        with pdf.open() as doc:
            for rotation in (0,90,180,270):
                page=doc.new_page(width=360,height=240)
                page.insert_text((18,50),'Outside')
                page.insert_text((230,110),'Figure')
                page.set_rotation(rotation)
            doc.save(self.path)

    def test_extract_only_visible_region(self):
        out=self.path.parent/'out'
        draft=reproduce.scan(self.path,out,page=1,clip=[200,80,320,130],dpi=144)
        self.assertEqual((draft['width'],draft['height']),(240,100))
        scan=json.loads((out/'source'/'analysis.json').read_text(encoding='utf8'))
        self.assertEqual([s['text'] for s in scan['pdf']['spans']],['Figure'])
        self.assertEqual(draft['source_rgb_sha256'],scan['source_rgb_sha256'])
        self.assertFalse(list(out.rglob('*.pdf')))

    def test_text_and_image_agree_on_rotated_crops(self):
        for n,clip in enumerate(([200,80,320,130],[110,200,160,320],
                                 [40,110,160,160],[80,40,130,160]),1):
            with self.subTest(page=n):
                image,hints=read_page(self.path,n,clip,144)
                self.assertEqual(len(hints['spans']),1)
                hint=hints['spans'][0]
                self.assertEqual(hint['text'],'Figure')
                self.assertLess(image.crop(hint['box']).convert('L').getextrema()[0],100)
                self.assertNotEqual(hint['box'],[0,0,*image.size])

    def test_page_and_clip_errors(self):
        for page,clip in [(None,None),(0,None),(5,None),(1,[-10,20,50,80]),
                          (1,[80,80,50,50])]:
            with self.subTest(page=page,clip=clip), self.assertRaises(ValueError):
                read_page(self.path,page,clip)
        with self.assertRaises(ValueError):
            read_page(self.path,1,dpi=8000)


if __name__=='__main__':
    unittest.main()
