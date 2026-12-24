"""Self-contained Excel data for native charts. No linked files or user-supplied formulas."""
import io
import math
import xlsxwriter
from xlsxwriter.utility import xl_col_to_name
from chart_model import (COLORS, DEFAULT_DENSITY, density_counts, heading, metrics,
                         regression, serial, validate)


def ref(sheet,col,n=None):
    l=xl_col_to_name(col)
    return f"{sheet}!${l}$2:${l}${n+1}" if n is not None else f"{sheet}!${l}$1"


def _summary(chart,data,fmt):
    mode=chart.get("summary")
    if not mode:
        return None
    s=chart["series"][0]
    name,unit=chart.get("title",""),chart.get("unit","")
    n=len(s["values"])
    data.set_column(4,4,28)
    data.set_column(5,5,46)
    data.write_string("E1",name or "Summary",fmt)
    data.write_string("F1",unit,fmt)
    a,b=f"A2:A{n+1}",f"B2:B{n+1}"
    def metric(row,label,formula,value):
        data.write_string(row-1,4,label)
        data.write_formula(row-1,5,"="+formula,None,value)
    if mode=="metrics":
        _,r,mae,rmse=metrics(chart)
        metric(4,"n",f"COUNT({a})",n)
        metric(5,"R²",f"1-SUMXMY2({a},{b})/DEVSQ({a})",r)
        metric(6,"MAE",f"SUMPRODUCT(ABS({a}-{b}))/F4",mae)
        metric(7,"RMSE",f"SQRT(SUMXMY2({a},{b})/F4)",rmse)
        formula=('="n = "&TEXT(F4,"#,##0")&"    R² = "&TEXT(F5,"0.000")&CHAR(10)'
                 '&"MAE "&TEXT(F6,"0.00")&"   RMSE "&TEXT(F7,"0.00")&IF(F1="",""," "&F1)')
    else:
        if mode=="slope":
            slope,_=regression(range(n),s["values"])
            metric(4,"Slope",f"SLOPE({b},{a})",slope)
            num="0.00"
        else:
            i=s["highlight"]
            metric(4,"Selected value",f"B{i+2}",s["values"][i])
            num="0.0"
        formula='='+('E1&"    "&' if name else '')+'TEXT(F4,"'+num+'")&IF(F1="",""," "&F1)'
    data.write_string("E2","Chart label")
    data.write_formula("F2",formula,None,heading(chart))
    return "Data!$F$2"


def _density(chart,aux,source,fmt):
    """One mark per point. #N/A excludes a row from all other frequency bands."""
    cfg=chart["density"]
    colors=cfg.get("colors",DEFAULT_DENSITY)
    counts=density_counts(chart)
    bands=[min(len(colors),math.ceil(k/cfg["step"])) for k in counts]
    n=len(counts)
    columns=[]
    for idx,h in enumerate(("Cell","Count","Class")):
        aux.write_string(0,idx,h,fmt)
    for j,color in enumerate(colors):
        name="n > "+str(j*cfg["step"])
        if j+1<len(colors):
            name+=f" … {(j+1)*cfg['step']}"
        aux.write_string(0,j+3,name,fmt)
        columns.append(dict(source,name=name,name_ref=ref("Calc",j+3),
                            ys=[v if k==j+1 else None for v,k in zip(source["ys"],bands)],
                            yref=ref("Calc",j+3,n),color=color,marker="circle",trendline=False))
    dx,dy,delta=cfg.get("x_origin",0),cfg.get("y_origin",0),cfg["bin"]
    for i,(x,y,k,count) in enumerate(zip(source["xs"],source["ys"],bands,counts),1):
        r=i+1
        addr=f"INT((Data!A{r}-({dx}))/{delta})"+'&":"&'+f"INT((Data!B{r}-({dy}))/{delta})"
        code="" if y is None else f"{math.floor((x-dx)/delta)}:{math.floor((y-dy)/delta)}"
        aux.write_formula(i,0,f'=IF(COUNT(Data!A{r}:B{r})=2,{addr},"")',None,code)
        aux.write_formula(i,1,f'=IF(A{r}="",0,COUNTIF(A$2:A${n+1},A{r}))',None,count)
        aux.write_formula(i,2,f"=MIN({len(colors)},ROUNDUP(B{r}/{cfg['step']},0))",None,k)
        for j in range(len(colors)):
            aux.write_formula(i,j+3,f"=IF($C{r}={j+1},Data!$B{r},NA())",None,y if k==j+1 else "#N/A")
    return columns


def make_book(chart):
    """Return workbook bytes, chart series with explicit source ranges, and optional title cell."""
    validate(chart)
    dst=io.BytesIO()
    spreadsheet=xlsxwriter.Workbook(dst,{"in_memory":True,"strings_to_urls":False,
                                        "strings_to_formulas":False,"strings_to_numbers":False})
    spreadsheet.set_calc_mode("auto")
    data=spreadsheet.add_worksheet("Data")
    data.freeze_panes(1,1)
    data.set_zoom(92)
    header=spreadsheet.add_format({"bold":True,"bg_color":"#1A5367","font_color":"white","valign":"vcenter"})
    data.set_row(0,25)
    date_style=spreadsheet.add_format({"num_format":"yyyy-mm-dd"})
    numeric=spreadsheet.add_format({"num_format":"0.00#####"})
    kind=chart["type"]
    xy=kind=="scatter"
    data.set_column(0,len(chart["series"])*(2 if xy else 1)-(1 if xy else 0),23)
    def write_col(label,col,values,style):
        data.write_string(0,col,label,header)
        for row,v in enumerate(values,1):
            if isinstance(v,str):
                data.write_string(row,col,v)
            elif v is not None:
                data.write_number(row,col,v,style)
            else:
                data.write_blank(row,col,None,style)
    if not xy:
        labels=chart["categories"]
        if chart.get("date_axis"):
            labels=[serial(x) for x in labels]
        if chart.get("summary")=="slope":
            labels=[int(x) for x in labels]
        write_col(chart.get("x_axis",{}).get("title","Date" if chart.get("date_axis") else "Category"),
                  0,labels,date_style if chart.get("date_axis") else None)
    series=[]
    for i,item in enumerate(chart["series"]):
        xcol,ycol=(i*2,i*2+1) if xy else (0,i+1)
        if xy:
            labels=item["x_values"]
            write_col(chart.get("x_axis",{}).get("title","X"),xcol,labels,numeric)
        write_col(item["name"],ycol,item["values"],numeric)
        n=len(item["values"])
        series.append(dict(item,xs=labels,ys=item["values"],name_ref=ref("Data",ycol),
                           xref=ref("Data",xcol,n),yref=ref("Data",ycol,n),
                           color=item.get("color",COLORS[i%len(COLORS)])))
    title_ref=_summary(chart,data,header)
    if chart.get("summary")=="highlight":
        # With a single <dPt>, Office sometimes lists every date as a legend entry.
        # Use a second, linked native marker series instead. No duplicate line.
        primary=series[0]
        i=primary.pop("highlight")
        n=len(primary["ys"])
        selected=primary["ys"][i]
        data.write_string("C1","Selected point",header)
        data.set_column(2,2,20)
        data.write_formula(i+1,2,f"=IF(ISNUMBER(B{i+2}),B{i+2},NA())",numeric,selected)
        series.append(dict(name=heading(chart),name_ref=title_ref,xs=primary["xs"],xref=primary["xref"],
                           ys=[selected if j==i else None for j in range(n)],yref=ref("Data",2,n),
                           marker="circle",marker_size=primary.get("highlight_size",12),
                           color=primary.get("highlight_color","#B54723"),marker_only=True))
    if chart.get("density") or chart.get("identity"):
        aux=spreadsheet.add_worksheet("Calc")
        if chart.get("density"):
            series=_density(chart,aux,series[0],header)
        if chart.get("identity"):
            ends=[chart["x_axis"][k] for k in ("min","max")]
            aux.write_string(0,28,"1:1",header)
            aux.write_column(1,28,ends)
            series.append(dict(name="1:1",name_ref=ref("Calc",28),xs=ends,ys=ends,
                               xref=ref("Calc",28,2),yref=ref("Calc",28,2),guide=True,
                               color=chart.get("identity_color","#182331"),marker="none",
                               lw=chart.get("identity_lw",1.25)))
        aux.hide()
    spreadsheet.close()
    return dst.getvalue(),series,title_ref
