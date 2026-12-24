"""Regression tests for embedded charts, editable data and paste-safe slide fitting."""
import argparse
from copy import deepcopy
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from xml.etree import ElementTree as ET
from zipfile import ZipFile

import chart_audit
from chart_book import make_book
from chart_model import validate, density_counts, heading, serial
import ppt_export
import ppt_fit
import render

DEMO=Path(__file__).resolve().parents[1]/"assets"/"native_charts.json"
LINE=dict(type="line",categories=[2018,2019,2020],summary="slope",
          title="Trend",unit="mm/yr",
          series=[dict(name="Y",values=[8,5,2],trendline=True,trend_lw=2.4,lw=3)])
XY=dict(type="scatter",summary="metrics",identity=True,unit="mm",
        x_axis=dict(min=-20,max=20,step=10),y_axis=dict(min=-20,max=20,step=10),
        density=dict(bin=10,step=1,colors=["#001122","#334455","#667788"]),
        series=[dict(name="Prediction",x_values=[-10,-1,0,1,2,10],values=[-9,-2,1,1,2,11])])


def panel(chart):
    return dict(name="Test",width=680,height=510,nodes=[
        dict(id="trial",kind="chart",x=10,y=10,w=600,h=420,chart=deepcopy(chart))],edges=[])


def cell(sheet,name):
    return sheet.find(".//{*}c[@r='"+name+"']")


def get_width(item):
    return int(item.find("{*}spPr/{*}ln").get("w"))


class ChartTests(unittest.TestCase):
    def setUp(self):
        folder=TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root=Path(folder.name)

    def scene(self,spec):
        self.input=self.root/"plot.json"
        self.input.write_text(json.dumps(spec),encoding="utf8")
        return render.read(self.input)

    def readback(self,scene,variants=()):
        path=self.root/"result.pptx"
        ppt_export.export(scene,path,variants=variants)
        deck=ZipFile(path)
        self.addCleanup(deck.close)
        self.assertIsNone(deck.testzip())
        self.assertNotIn("TargetMode=\"External\"", "".join(
            deck.read(k).decode("utf8") for k in deck.namelist() if k.endswith(".rels")))
        dims=ET.fromstring(deck.read("ppt/presentation.xml")).find("{*}sldSz")
        for i,layout in enumerate([scene]+[v[1] for v in variants],1):
            slide=ET.fromstring(deck.read(f"ppt/slides/slide{i}.xml"))
            chart_audit.audit_charts(deck,layout,slide,i)
            ppt_fit.audit_page(layout,[int(dims.get(k))for k in ("cx","cy")],slide)
        return deck,ET.fromstring(deck.read("ppt/slides/slide1.xml"))

    def test_one_workbook_per_panel_and_no_duplicate_traces(self):
        scene=render.read(DEMO)
        untouched=deepcopy(scene)
        deck,slide=self.readback(scene)
        self.assertEqual(untouched,scene)
        self.assertEqual(len(slide.findall(".//{*}chart")),3)
        self.assertEqual(len([k for k in deck.namelist() if k.endswith(".xlsx")]),3)
        self.assertFalse(slide.findall(".//{*}pic"))
        self.assertEqual(len(slide.findall(".//{*}sp")),1)  # Heading only
        for idx,kind in enumerate(["line","scatter","bar"],1):
            c=ET.fromstring(deck.read(f"ppt/charts/chart{idx}.xml"))
            self.assertIsNotNone(c.find(".//{*}"+kind+"Chart"))
        self.assertEqual(ppt_fit.page_size(self.root/"result.pptx"),(1280,720))

    def test_highlight_and_true_blank_on_calendar_axis(self):
        chart=json.loads(DEMO.read_text(encoding="utf8"))["nodes"][1]["chart"]
        book,series,link=make_book(chart)
        self.assertEqual(link,"Data!$F$2")
        self.assertEqual(series[1]["ys"].count(None),11)
        with ZipFile(BytesIO(book)) as z:
            sheet=ET.fromstring(z.read("xl/worksheets/sheet1.xml"))
            self.assertEqual(int(cell(sheet,"A2").findtext("{*}v")),serial("2021-01-01"))
            self.assertIsNone(cell(sheet,"B5").find("{*}v"))
            self.assertIn("B7",cell(sheet,"C7").findtext("{*}f"))
            self.assertIn("19.0",cell(sheet,"F2").findtext("{*}v"))
        scene=self.scene(panel(chart))
        deck,_=self.readback(scene)
        obj=ET.fromstring(deck.read("ppt/charts/chart1.xml"))
        self.assertIsNotNone(obj.find(".//{*}dateAx"))
        self.assertEqual(obj.find(".//{*}dispBlanksAs").get("val"),"gap")
        self.assertEqual(obj.findall(".//{*}ser")[1].findtext("{*}tx/{*}strRef/{*}f"),link)
        stroke=next(n for n in scene["nodes"] if n.get("stroke")=="#276A9D")
        self.assertEqual(len(stroke["parts"]),2)

    def test_native_trend_with_cell_based_slope(self):
        scene=self.scene(panel(LINE))
        deck,_=self.readback(scene)
        root=ET.fromstring(deck.read("ppt/charts/chart1.xml"))
        ser=root.find(".//{*}ser")
        t=ser.find("{*}trendline")
        self.assertEqual(t.find("{*}trendlineType").get("val"),"linear")
        self.assertEqual(get_width(t),round(2.4*9525))
        blob,_,_=make_book(LINE)
        with ZipFile(BytesIO(blob)) as wb:
            data=ET.fromstring(wb.read("xl/worksheets/sheet1.xml"))
            self.assertEqual(cell(data,"F4").findtext("{*}f"),"SLOPE(B2:B4,A2:A4)")
            self.assertEqual(float(cell(data,"F4").findtext("{*}v")),-3)
            self.assertIn("-3.00",heading(LINE))

    def test_density_one_point_per_pair_and_linked_statistics(self):
        self.assertEqual(density_counts(XY),[2,2,3,3,3,1])
        book,series,ref=make_book(XY)
        self.assertEqual(len(series),4)
        self.assertEqual(ref,"Data!$F$2")
        self.assertTrue(series[-1]["guide"])
        self.assertEqual(series[-1]["xs"],series[-1]["ys"])
        for j,v in enumerate(XY["series"][0]["values"]):
            self.assertEqual([s["ys"][j] for s in series[:-1] if s["ys"][j] is not None],[v])
        with ZipFile(BytesIO(book))as wb:
            main=ET.fromstring(wb.read("xl/worksheets/sheet1.xml"))
            aux=ET.fromstring(wb.read("xl/worksheets/sheet2.xml"))
            self.assertIn("DEVSQ",cell(main,"F5").findtext("{*}f"))
            self.assertIn("COUNTIF",cell(aux,"B2").findtext("{*}f"))
            self.assertIn("NA()",cell(aux,"D2").findtext("{*}f"))
            self.assertEqual(cell(aux,"D2").findtext("{*}v"),"#N/A")
            self.assertEqual(float(cell(aux,"E2").findtext("{*}v")),-9)
        spec=panel(XY)
        spec["nodes"].append(dict(id="next",kind="rect",x=270,y=460,w=80,h=38,fill="#FFFAFA"))
        spec["edges"].append(dict(id="link",source="trial",target="next",exit="B",entry="T",lw=2))
        scene=self.scene(spec)
        self.assertEqual(scene["edges"][0]["source"],"trial__scale")
        _,slide=self.readback(scene)
        self.assertTrue(slide.findall(".//{*}grpSp"))
        self.assertIn("n > 2","".join(slide.itertext()))

    def test_multiseries_scatter_independent_ranges(self):
        c=dict(type="scatter",series=[dict(name="A",x_values=[-2,2,4],values=[2,None,4]),
            dict(name="B",x_values=[1,1,2,4],values=[5,6,3,7],connect=True,lw=2.0)])
        scene=self.scene(panel(c))
        deck,_=self.readback(scene)
        obj=ET.fromstring(deck.read("ppt/charts/chart1.xml"))
        self.assertEqual(obj.findall(".//{*}ser")[1].findtext("{*}yVal/{*}numRef/{*}f"),
                         "Data!$D$2:$D$5")
        self.assertFalse(obj.find(".//{*}ser").findall("{*}yVal/*/*/{*}pt[@idx='1']"))

    def test_untrusted_names_and_categories_are_cell_text(self):
        c=dict(type="column",categories=["=2+2","https://example.org"],
               series=[dict(name="=NOW()",values=[2,-1])])
        book,_,_=make_book(c)
        with ZipFile(BytesIO(book)) as wb:
            data=ET.fromstring(wb.read("xl/worksheets/sheet1.xml"))
            self.assertFalse(data.findall(".//{*}f"))
            self.assertFalse(data.findall(".//{*}hyperlink"))
        self.readback(self.scene(panel(c)))

    def test_reject_bad_input(self):
        s=LINE["series"][0]
        pair=XY["series"][0]
        for c in [
            dict(LINE,categories=[2018,2020,2022]),
            dict(LINE,categories=[2018.2,2019.2,2020.2]),
            dict(LINE,series=[dict(s,values=[1,2,None])]),
            dict(LINE,series=[dict(s,values=[True,2,3])]),
            dict(LINE,series=[dict(s,values=[1,float("inf"),3])]),
            dict(LINE,series=[dict(s,marker_only=True)]),
            dict(LINE,series=[dict(s,highlight=3)]),
            dict(LINE,summary="highlight",series=[dict(s,highlight=0,values=[None,0,1])]),
            dict(LINE,date_axis=True,categories=[2019,2020,2021]),
            dict(LINE,date_axis=True,summary=None,categories=["2024-01-01","2024-01-02","2024-02-01"]),
            dict(LINE,date_axis="false"),
            dict(LINE,x_axis=dict(time_unit="bad")),
            dict(LINE,plot=[0,0,1.4,.7]),
            dict(XY,series=[dict(pair,values=[1,2])]),
            dict(XY,series=[dict(pair,connect=True)]),
            dict(XY,series=[dict(pair,trendline=True)]),
            dict(XY,series=[dict(pair,x_values=[1]*6)]),
            dict(XY,x_axis=dict(step=-1)),
            dict(XY,density={"bin":0,"step":1}),
            dict(XY,density={"bin":1,"step":1.2}),
            dict(XY,density={}),
            dict(XY,series=[pair,pair]),
        ]:
            with self.subTest(chart=c),self.assertRaises(ValueError):
                validate(c)

    def test_fixed_size_chart_override_and_custom_vector_layer(self):
        spec=panel(LINE)
        group=spec["nodes"][0]
        group.update(kind="rect",members=["vector"])
        group["chart"]["box"]=[45,20,460,320]
        spec["nodes"].insert(0,dict(id="vector",kind="rect",x=10,y=10,w=600,h=420))
        spec["pptx"]=dict(preset="wide")
        scene=self.scene(spec)
        _,slide=self.readback(scene,variants=[("Alternate",deepcopy(scene))])
        self.assertFalse(slide.findall(".//{*}sp"))

    def test_paste_fitting_scales_each_dimension_once(self):
        spec=panel(LINE)
        spec.update(width=1920,height=1440,pptx=dict(preset="standard"))
        spec["nodes"].extend([dict(id="box",kind="round",x=700,y=500,w=250,h=140,
            text="Area",size=32,stroke="#192333",lw=4,radius=24),
            dict(id="arrowend",kind="rect",x=1300,y=700,w=200,h=120),
            dict(id="mark",kind="path",parts=[[(1010,100),(1180,400)]],x=1000,y=90,w=190,h=320,
                 lw=4.5,stroke="#1265B8",fill="none",closed=False)])
        spec["edges"]=[dict(id="edge",source="box",target="arrowend",exit="R",entry="L",
                            via=[[1100,570],[1100,760]],lw=5)]
        scene=self.scene(spec)
        self.assertEqual(ppt_fit.transform(scene),(960,720,.5,0,0))
        fit=ppt_fit.project(scene)
        self.assertEqual(fit["nodes"][-3]["radius"],12)
        self.assertEqual(fit["nodes"][-1]["parts"][0][0],(505,50))
        self.assertEqual(fit["edges"][0]["points"][1],(550,285))
        self.assertEqual(fit["edges"][0]["lw"],2.5)
        self.assertIs(ppt_fit.project(fit),fit)
        deck,slide=self.readback(scene)
        self.assertEqual(len(slide.findall(".//{*}cxnSp")),3)
        root=ET.fromstring(deck.read("ppt/charts/chart1.xml"))
        self.assertEqual(get_width(root.find(".//{*}ser")),round(1.5*9525))
        self.assertEqual(get_width(root.find(".//{*}trendline")),round(1.2*9525))
        self.assertEqual(get_width(root.find(".//{*}valAx")),round(1.55*.5*9525))
        self.assertEqual(get_width(root.find(".//{*}majorGridlines")),round(.5*9525))
        # The verifier must detect a regressed line even if geometry looks correct.
        slide.find(".//{*}cxnSp/{*}spPr/{*}ln").set("w","98765")
        with self.assertRaisesRegex(ValueError,"Line width"):
            ppt_fit.audit_page(scene,[960*9525,720*9525],slide)

    def test_read_only_target_presentation_and_margins(self):
        template=self.root/"talk.pptx"
        with ZipFile(template,"w") as z:
            z.writestr("ppt/presentation.xml",'<p><sldSz cx="12192000" cy="6858000"/></p>')
        old=template.read_bytes()
        parser=argparse.ArgumentParser()
        ppt_fit.add_args(parser)
        scene=panel(LINE)
        w,h,k,dx,dy=ppt_fit.cli_page(scene,parser.parse_args(
             ["--pptx-like",str(template),"--pptx-margin","6.35"]))
        self.assertEqual((w,h),(1280,720))
        self.assertAlmostEqual(dy,24)
        self.assertAlmostEqual(dx,(1280-680*k)/2)
        self.assertEqual(template.read_bytes(),old)
        self.assertEqual((scene["width"],scene["height"]),(680,510))
        self.assertEqual(ppt_fit.cli_page(scene,parser.parse_args(
            ["--pptx-size","source","--pptx-margin","0"])),(680,510,1,0,0))
        with self.assertRaises(ValueError):ppt_fit.page_size(self.root/"missing")
        for cfg in [dict(margin_mm=-1),dict(margin_mm=1000),dict(preset="giant"),
                    dict(width=5,height=80),dict(width=1280),dict(height=900,width=1400,preset="wide")]:
            with self.assertRaises(ValueError):ppt_fit.transform(dict(scene,pptx=cfg))

    def test_published_source_can_regenerate_static_plot_after_data_edit(self):
        import publish
        spec=panel(XY)
        spec["nodes"].append(dict(id="aside",kind="rect",x=10,y=450,w=50,h=40,fill="@custom"))
        spec["palette"]={"custom":"#AE5A58"}
        scene=self.scene(spec)
        path=self.root/"published.json"
        publish.public_json(scene,path,self.input)
        clone=json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(len(clone["nodes"]),2)
        self.assertEqual(clone["nodes"][0]["kind"],"chart")
        self.assertEqual(clone["nodes"][1]["fill"],"@custom")
        clone["nodes"][0]["chart"]["series"][0]["values"][2]=13
        updated=self.scene(clone)
        self.assertNotEqual(scene["nodes"],updated["nodes"])
        self.readback(updated)


if __name__=="__main__":
    unittest.main()
