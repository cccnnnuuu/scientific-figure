"""Offline classification and sampling tests with invented colour grids."""
import io
import json
from pathlib import Path
import re
import unittest

from PIL import Image

from paper_style import analyze, CATEGORIES


def png(img):
    buf = io.BytesIO()
    img.save(buf, format='PNG')
    return buf.getvalue()


def four_panels():
    # 28.125% blue, 14.0625% each orange and green. Gutters span 10% of each axis.
    img = Image.new('RGB', (200, 160), 'white')
    for i, color in enumerate(['#2469C9', '#D25718', '#2469C9', '#118B53']):
        x, y = 15 + (i % 2)*95, 16 + (i // 2)*76
        img.paste(color, (x, y, x+75, y+60))
    return png(img)


class PaperStyleTests(unittest.TestCase):
    def test_panel_measurements(self):
        raw = four_panels()
        result = analyze(raw, 'Fig. 3. Spatial distribution of groundwater anomalies.')
        self.assertEqual(result, analyze(raw, 'Fig. 3. Spatial distribution of groundwater anomalies.'))
        self.assertEqual(json.loads(json.dumps(result, allow_nan=False)), result)
        self.assertEqual(result['category_id'], 1)
        self.assertEqual(result['layout'], '分面矩阵')
        self.assertEqual(result['ratio'], 1.25)
        self.assertEqual(result['width'], 200)
        self.assertEqual(result['height'], 160)
        style = result['style']
        self.assertEqual([style['columns'], style['rows'], style['panel_estimate']], [2, 2, 4])
        self.assertEqual(style['x_gaps_pct'], [10.0])
        self.assertEqual(style['y_gaps_pct'], [10.0])
        self.assertTrue(style['evidence'] and style['review'])
        self.assertEqual(style['palette'][0], {'hex': '#2469C9', 'pct': 28.125})
        self.assertEqual(result['colors'][0], '#2469C9')
        self.assertTrue(all(re.fullmatch('#[A-F0-9]{6}', s) for s in result['colors']))
        self.assertEqual(result['chromatic_pct'], 56.25)
        self.assertEqual(result['near_white_pct'], 43.75)
        self.assertAlmostEqual(sum(c['pct'] for c in style['palette']), 56.25)

    def test_transparent_pixels_and_greyscale(self):
        img = Image.new('RGBA', (180, 60), (200, 0, 0, 0))
        out = analyze(png(img), '', 'A Transformer architecture for time series')
        self.assertEqual(out['near_white_pct'], 100)
        self.assertEqual(out['colors'], [])
        self.assertEqual(out['category_id'], 0)
        self.assertEqual(out['style']['panel_estimate'], 0)
        self.assertEqual(out['style']['confidence'], '低')
        self.assertNotIn('role', out)
        self.assertIn('核对', ''.join(out['style']['review']))
        img.paste((0, 0, 0, 255), (20, 15, 150, 50))
        gray = analyze(png(img.convert('L')), 'Fig. 3. Estimates.')
        self.assertEqual(gray['colors'], [])

    def test_caption_and_category_contract(self):
        for text, cat, tag in [
            ('图1 研究区及站点分布图', 1, '站点'),
            ('Fig 2. Temporal variation with confidence intervals.', 2, '时间序列'),
            ('Figure 3. Multivariate correla- tions for historical series.', 2, '相关性'),
            ('图 4. 土壤湿度相关系数热图', 2, '热图'),
            ('图5 三维滑动窗口示意', 3, '网格与窗口'),
            ('Workflow for training and validation', 4, '处理流程'),
            ('图7 训练与测试的密度散点图', 5, '散点'),
            ('Fig. 8 Generalization performance of deep networks', 5, '综合评价'),
            ('Fig. 9. Hyperparameter sensitivity to the learning rate.', 5, '综合评价'),
            ('Correlation curves for the CNN decoder', 5, '曲线'),
            ('图 11 地图配色方案与版式', 1, '配色与排版'),
            ('Fig. 12. Colour schemes for accessible graphics.', 6, '配色与排版'),
            ('Fig. 13 Block architecture for self-attention.', 7, '自注意力'),
        ]:
            with self.subTest(caption=text):
                data = analyze(four_panels(), text)
                self.assertEqual(data['category_id'], cat)
                self.assertIn(tag, data['tags'])
                if cat not in (4, 7):
                    self.assertNotIn('模型结构', data['tags'])
        for name in ('cases', 'architecture_cases'):
            path = Path(__file__).resolve().parents[1]/'references'/(name+'.json')
            for row in json.loads(path.read_text(encoding='utf-8-sig'))['cases']:
                self.assertEqual(CATEGORIES[int(row['id'][:2])], row['category'])

    def test_model_details_and_ambiguous_phrases(self):
        data = analyze(four_panels(), 'Overall architecture of iTransformer with attention.',
                       'A study on time-series forecasting')
        self.assertEqual(data['model'], 'iTransformer')
        self.assertEqual(data['domain'], '时间序列')
        self.assertEqual(data['role'], '总架构')
        self.assertIn('模型结构', data['tags'])
        self.assertNotIn('地图', analyze(four_panels(), 'Feature maps of the encoder')['tags'])
        uncertain = analyze(four_panels(), 'Comparison of CNN and Transformer architectures')
        self.assertEqual(uncertain['model'], '待核对')
        self.assertEqual(uncertain['role'], '方法对照')


if __name__ == '__main__':
    unittest.main()
