"""Local regression fixtures for scientific paper imports. No research data."""
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from PIL import Image
import pymupdf as pdf

from paper_extract import extract_pdf


def picture():
    out = BytesIO()
    Image.new('RGB',(240,160),'#005577').save(out,'PNG')
    return out.getvalue()


class FigureDetection(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name)/'多栏论文.pdf'

    def test_two_columns_and_vector_panels(self):
        with pdf.open() as doc:
            page = doc.new_page(width=600,height=760)
            for off in [0,300]:
                page.insert_text((30+off,30),'Journal header',fontsize=8)
                for top in [70,150]:
                    page.draw_rect((35+off,top,260+off,top+60),
                                   color=(1,0,0),fill=(.9,.5,.5))
                page.insert_text((40+off,130),'(a) comparison',fontsize=9)
            page.insert_text((35,230),'Fig. 2. Regional comparisons',fontsize=9)
            page.insert_text((335,230),'Figure S3: Spatial patterns',fontsize=9)
            page.insert_text((35,260),'Figure 2 illustrates the patterns.',fontsize=10)
            doc.save(self.path)
        rows = list(extract_pdf(self.path))
        self.assertEqual([x['figure'] for x in rows],['2','S3'])
        self.assertLess(rows[0]['bbox'][2],300)
        self.assertGreater(rows[1]['bbox'][0],300)
        for row in rows:
            self.assertGreater(row['bbox'][1],45)
            self.assertLess(row['bbox'][1],72)
            self.assertGreater(row['bbox'][3],208)
            self.assertLess(row['bbox'][3],220)
            with Image.open(BytesIO(row['png'])) as image:
                self.assertEqual(image.mode,'RGB')
                self.assertGreater(image.width,440)

    def test_chinese_and_rotated_page(self):
        with pdf.open() as doc:
            for angle in [0,90,180,270]:
                page = doc.new_page(width=420,height=600)
                page.insert_image((60,100,360,300),stream=picture())
                page.insert_text((120,325),'图 ５　实验结果',fontsize=11,fontname='china-s')
                page.set_rotation(angle)
            doc.save(self.path)
        rows = list(extract_pdf(self.path,dpi=72,pages=[1,2,3,4,2]))
        self.assertEqual(len(rows),4)
        self.assertEqual([row['page'] for row in rows],[1,2,3,4])
        for i,row in enumerate(rows):
            self.assertEqual(row['figure'],'5')
            self.assertIn('实验结果',row['caption'].replace(' ',''))
            x,y,r,b = row['bbox']
            self.assertAlmostEqual(r-x,300 if i%2==0 else 200,delta=8)
            self.assertAlmostEqual(b-y,200 if i%2==0 else 300,delta=8)
            with Image.open(BytesIO(row['png'])) as image:
                self.assertAlmostEqual(image.width,r-x,delta=2)
                self.assertLess(image.getpixel((image.width//2,image.height//2))[0],5)

    def test_fallback_omits_logo_scan_and_prose(self):
        with pdf.open() as doc:
            page = doc.new_page(width=600,height=750)
            page.insert_image((10,15,64,51),stream=picture())
            page.insert_image((40,90,250,230),stream=picture())
            page.insert_image((260,90,470,230),stream=picture())
            page = doc.new_page(width=600,height=750)
            page.insert_image(page.rect,stream=picture(),keep_proportion=False)
            page = doc.new_page(width=600,height=750)
            page.insert_text((60,160),'Figure 5: text without any figure.')
            doc.save(self.path)
        rows=list(extract_pdf(self.path))
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]['method'],'image-region')
        self.assertEqual(rows[0]['figure'],'')
        self.assertGreater(rows[0]['bbox'][2]-rows[0]['bbox'][0],425)
        self.assertTrue(rows[0]['review'])

    def test_caption_above_and_page_errors(self):
        with pdf.open() as doc:
            page=doc.new_page(width=500,height=590)
            page.insert_text((60,82),'Figure 1: Comparison across cases')
            page.draw_rect((40,90,460,260),fill=(1,.6,0))
            doc.save(self.path)
        rows=list(extract_pdf(self.path))
        self.assertEqual(rows[0]['method'],'caption-above')
        self.assertGreater(rows[0]['bbox'][1],82)
        for arg in [dict(pages=[0]),dict(pages=[2]),dict(dpi=-1),dict(dpi=9000)]:
            with self.assertRaises(ValueError):
                list(extract_pdf(self.path,**arg))

    def test_text_wrapped_alongside_right_inset(self):
        with pdf.open() as doc:
            page=doc.new_page(width=600,height=780)
            page.insert_text((90,56),'Section title and introduction text extending across both columns')
            for y in range(82,236,12):
                page.insert_text((90,y),'A sentence flows alongside this image in an unequal column.',fontsize=10)
            page.draw_rect((370,96,500,195),fill=(0,.4,.7))
            page.insert_text((370,213),'Figure 1: An inset graph',fontsize=10)
            doc.save(self.path)
        rows=list(extract_pdf(self.path))
        self.assertEqual([x['figure'] for x in rows],['1'])
        self.assertGreater(rows[0]['bbox'][0],365)
        self.assertLess(rows[0]['bbox'][1],98)
        self.assertGreater(rows[0]['bbox'][1],89)

    def test_table_above_plot_not_imported(self):
        with pdf.open() as doc:
            page=doc.new_page(width=600,height=780)
            page.insert_text((60,78),'Table 1. Ablation results and comparisons',fontsize=10)
            for y in [85,103,180]:
                page.draw_line((60,y),(536,y))
            page.insert_text((70,97),'Category')
            page.insert_text((120,136),'0.29')
            page.draw_rect((60,213,536,326),fill=(1,.6,0))
            page.insert_text((60,342),'Fig. 6. Comparison across cases')
            doc.save(self.path)
        rows=list(extract_pdf(self.path))
        self.assertEqual([x['figure'] for x in rows],['6'])
        self.assertGreater(rows[0]['bbox'][1],207)

    def test_unreadable_and_encrypted(self):
        self.path.write_bytes(b'not a paper')
        with self.assertRaisesRegex(ValueError,'PDF'):
            list(extract_pdf(self.path))
        with pdf.open() as doc:
            doc.new_page()
            doc.save(self.path,encryption=pdf.PDF_ENCRYPT_AES_256,
                     owner_pw='owner',user_pw='password')
        with self.assertRaisesRegex(ValueError,'加密'):
            list(extract_pdf(self.path))


if __name__=='__main__':
    unittest.main()
