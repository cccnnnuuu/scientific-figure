"""Editable OOXML charts for PowerPoint and WPS, with an internal workbook per chart."""
from lxml import etree as ET
from pptx.chart.data import ChartData
from pptx.enum.chart import XL_CHART_TYPE
from pptx.oxml.ns import qn
from chart_book import make_book
from chart_model import heading, serial


def elem(parent,tag,**attributes):
    key=tag if ":" in tag else "c:"+tag
    return ET.SubElement(parent,qn(key),{k:str(v) for k,v in attributes.items()})


def val(parent,tag,value):
    return elem(parent,tag,val=value)


def fill(parent,color):
    if color:
        val(elem(parent,"a:solidFill"),"a:srgbClr",color.lstrip("#").upper())
    else:
        elem(parent,"a:noFill")


def outline(parent,color=None,lw=0,dash=False):
    ln=elem(parent,"a:ln",w=round(lw*9525),cap="flat")
    fill(ln,color)
    if color:
        val(ln,"a:prstDash","dash" if dash else "solid")
        elem(ln,"a:round")


def data_ref(parent,formula,items,numeric=True,fmt="General"):
    src=elem(parent,"numRef" if numeric else "strRef")
    elem(src,"f").text=formula
    cache=elem(src,"numCache" if numeric else "strCache")
    if numeric:
        elem(cache,"formatCode").text=fmt
    val(cache,"ptCount",len(items))
    for i,p in enumerate(items):
        if p is not None:
            elem(elem(cache,"pt",idx=i),"v").text=str(p)


class Writer:
    def __init__(self,c,scale,default_font):
        self.c,self.k,self.kind=c,scale,c["type"]
        self.font=c.get("font",default_font)
        self.ink=c.get("ink","#193449")
        self.fs=c.get("font_size",16)
        self.ts=c.get("title_size",self.fs*1.12)
        if min(self.fs,self.ts)*scale*.75 < 1:
            raise ValueError("Native chart font below 1 pt. Enlarge the chart or use a larger slide.")

    def text(self,parent,size,txt=None,bold=False,rotate=False):
        body=elem(parent,"rich" if txt is not None else "txPr")
        elem(body,"a:bodyPr",rot=-5400000 if rotate else 0,vert="horz",wrap="none",
             lIns=0,tIns=0,rIns=0,bIns=0,anchor="ctr")
        elem(body,"a:lstStyle")
        for line in txt.split("\n") if txt is not None else [""]:
            para=elem(body,"a:p")
            r=elem(elem(para,"a:pPr",algn="ctr"),"a:defRPr",sz=round(size*self.k*75),
                   b=int(bold),lang="zh-CN")
            fill(r,self.ink)
            elem(r,"a:latin",typeface=self.font)
            elem(r,"a:ea",typeface=self.font)
            if line:
                run=elem(para,"a:r")
                elem(run,"a:rPr",lang="zh-CN")
                elem(run,"a:t").text=line
            elem(para,"a:endParaRPr",lang="zh-CN")

    def title(self,parent,txt,formula=None,axis=False,rotate=False):
        title=elem(parent,"title")
        tx=elem(title,"tx")
        size=self.fs if axis else self.ts
        if formula:
            data_ref(tx,formula,[txt],False)
        else:
            self.text(tx,size,txt,not axis,rotate)
        elem(title,"layout")
        val(title,"overlay",0)
        if formula:
            self.text(title,size,bold=True)

    def marker(self,parent,symbol,color,size):
        m=elem(parent,"marker")
        val(m,"symbol",symbol)
        if symbol=="none":
            return
        val(m,"size",max(2,min(72,round(size*self.k*.75))))
        props=elem(m,"spPr")
        fill(props,color)
        outline(props)

    def series(self,parent,i,s):
        ser=elem(parent,"ser")
        val(ser,"idx",i)
        val(ser,"order",i)
        data_ref(elem(ser,"tx"),s["name_ref"],[s["name"]],False)
        props=elem(ser,"spPr")
        xy=self.kind=="scatter"
        if self.kind=="column":
            fill(props,s["color"])
            outline(props)
            val(ser,"invertIfNegative",0)
        else:
            if s.get("marker_only") or (xy and not (s.get("guide") or s.get("connect"))):
                outline(props)
            else:
                outline(props,s["color"],s.get("lw",2.5)*self.k,s.get("dash"))
            self.marker(ser,s.get("marker","circle" if xy else "none"),s["color"],s.get("marker_size",6))
            if "highlight" in s:
                pt=elem(ser,"dPt")
                val(pt,"idx",s["highlight"])
                self.marker(pt,"circle",s.get("highlight_color","#B54723"),s.get("highlight_size",12))
            if s.get("trendline"):
                trend=elem(ser,"trendline")
                outline(elem(trend,"spPr"),s.get("trend_color","#B54723"),
                        s.get("trend_lw",2.5)*self.k,True)
                val(trend,"trendlineType","linear")
                val(trend,"dispRSqr",0)
                val(trend,"dispEq",0)
        date_axis=self.c.get("date_axis")
        data_ref(elem(ser,"xVal" if xy else "cat"),s["xref"],s["xs"],
                 bool(xy or date_axis or self.c.get("summary")=="slope"),
                 "yyyy-mm-dd" if date_axis else "General")
        data_ref(elem(ser,"yVal" if xy else "val"),s["yref"],s["ys"])
        if self.kind!="column":
            val(ser,"smooth",0)

    def axis(self,area,vertical):
        c=self.c
        options=c.get("y_axis" if vertical else "x_axis",{})
        numeric=vertical or self.kind=="scatter"
        date_axis=not vertical and c.get("date_axis")
        ax=elem(area,"valAx" if numeric else "dateAx" if date_axis else "catAx")
        val(ax,"axId",102 if vertical else 101)
        scaling=elem(ax,"scaling")
        val(scaling,"orientation","minMax")
        for key in ("max","min"):
            if key in options and (numeric or date_axis):
                v=options[key]
                val(scaling,key,serial(v) if date_axis else v)
        val(ax,"delete",0)
        val(ax,"axPos","l" if vertical else "b")
        if options.get("grid",numeric):
            gp=elem(elem(ax,"majorGridlines"),"spPr")
            outline(gp,c.get("grid_color","#CFDCE6"),c.get("grid_lw",1)*self.k,True)
        if options.get("title"):
            self.title(ax,options["title"],axis=True,rotate=vertical)
        val_fmt=options.get("format","yyyy" if date_axis else "General")
        elem(ax,"numFmt",formatCode=val_fmt,sourceLinked=0)
        val(ax,"majorTickMark","none")
        val(ax,"minorTickMark","none")
        val(ax,"tickLblPos","low")
        outline(elem(ax,"spPr"),self.ink,c.get("axis_lw",1.55)*self.k)
        self.text(ax,self.fs)
        val(ax,"crossAx",101 if vertical else 102)
        val(ax,"crosses","min")
        step=options.get("step")
        if numeric:
            if vertical and self.kind!="scatter":
                val(ax,"crossBetween","between" if self.kind=="column" else "midCat")
            if step:val(ax,"majorUnit",step)
        else:
            val(ax,"auto",0)
            if not date_axis:val(ax,"lblAlgn","ctr")
            val(ax,"lblOffset",50)
            if date_axis:
                unit=options.get("time_unit","months")
                val(ax,"baseTimeUnit",unit)
                if step:
                    val(ax,"majorUnit",step)
                    val(ax,"majorTimeUnit",unit)
            else:
                if step:
                    val(ax,"tickLblSkip",int(step))
                    val(ax,"tickMarkSkip",int(step))
                val(ax,"noMultiLvlLbl",1)

    def build(self,root,series,title_ref):
        ext=root.find(qn("c:externalData"))
        for ch in list(root):root.remove(ch)
        val(root,"date1904",0)
        val(root,"lang","zh-CN")
        val(root,"roundedCorners",0)
        chart=elem(root,"chart")
        title=heading(self.c)
        # Linked chart titles are blank in some WPS builds. Both editors resolve
        # a cell-backed series name in a native legend, including summary formulas.
        summary=bool(title_ref)
        if summary and self.c.get("summary")!="highlight":
            series[0]["name_ref"],series[0]["name"]=title_ref,title
        elif title and not summary:self.title(chart,title)
        val(chart,"autoTitleDeleted",int(summary or not title))
        area=elem(chart,"plotArea")
        layout=elem(area,"layout")
        if "plot" in self.c:
            manual=elem(layout,"manualLayout")
            val(manual,"layoutTarget","inner")
            val(manual,"xMode","edge")
            val(manual,"yMode","edge")
            for key,n in zip(("x","y","w","h"),self.c["plot"]):
                val(manual,key,n)
        block=elem(area,{"line":"lineChart","scatter":"scatterChart","column":"barChart"}[self.kind])
        if self.kind=="scatter":
            val(block,"scatterStyle","lineMarker")
        elif self.kind=="column":
            val(block,"barDir","col")
            val(block,"grouping","clustered")
        else:
            val(block,"grouping","standard")
        val(block,"varyColors",0)
        for i,s in enumerate(series):self.series(block,i,s)
        if self.kind=="line":
            val(block,"marker",1)
            val(block,"smooth",0)
        if self.kind=="column":
            val(block,"gapWidth",65)
        for n in (101,102):val(block,"axId",n)
        self.axis(area,False)
        self.axis(area,True)
        prop=elem(area,"spPr")
        fill(prop,self.c.get("background","#FFFFFF"))
        outline(prop)
        if summary or self.c.get("legend",len(self.c["series"])>1):
            leg=elem(chart,"legend")
            val(leg,"legendPos","t")
            if summary:
                start=2 if self.c.get("summary")=="highlight" else 1
                for idx in range(start,len(series)+sum(bool(s.get("trendline"))for s in series)):
                    entry=elem(leg,"legendEntry")
                    val(entry,"idx",idx)
                    val(entry,"delete",1)
            elem(leg,"layout")
            val(leg,"overlay",0)
            self.text(leg,self.ts if summary else self.fs,bold=summary)
        # Hidden helper cells hold frequency classes and the 1:1 series.
        val(chart,"plotVisOnly",0)
        val(chart,"dispBlanksAs","gap")
        val(chart,"showDLblsOverMax",0)
        sheet=elem(root,"spPr")
        fill(sheet,self.c.get("background","#FFFFFF"))
        outline(sheet)
        self.text(root,self.fs)
        # ChartData edits the embedded workbook. Never refresh from an external file on open.
        root.append(ext)


def add_chart(slide,chart,geom,scale,font):
    blob,series,title_ref=make_book(chart)
    seed=ChartData()
    seed.categories=["A","B"]
    seed.add_series("Y",[0,1])
    frame=slide.shapes.add_chart(XL_CHART_TYPE.LINE,*geom,seed)
    part=frame.chart.part
    part.chart_workbook.update_from_xlsx_blob(blob)
    Writer(chart,scale,font).build(part._element,series,title_ref)
    return frame
