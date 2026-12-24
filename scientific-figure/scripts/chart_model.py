"""Validate data series once for editable PowerPoint charts and vector views."""
import math
from collections import Counter
from datetime import date
import re

COLORS = ["#216C9D","#BE5129","#008579","#735697","#9B7100","#884160"]
DEFAULT_DENSITY = ["#203665","#287BBF","#3CACA1","#AED85F","#F9B302","#FD6A02","#E02702","#840401"]


def number(x, positive=False):
    if type(x) not in (int,float) or not math.isfinite(x) or (positive and x<=0):
        raise ValueError("Expected a finite " + ("positive " if positive else "") + "number")
    return x


def rgb(value):
    if not isinstance(value,str) or not re.fullmatch(r"#[a-fA-F0-9]{6}",value):
        raise ValueError("Use #RRGGBB for chart colors")
    return value


def string(value):
    if not isinstance(value,str) or not value or len(value)>255:
        raise ValueError("Chart labels must be strings of 1–255 characters")
    return value


def serial(value):
    if not isinstance(value,str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}",value):
        raise ValueError("Chart dates must use YYYY-MM-DD")
    d=date.fromisoformat(value)
    if d<date(1900,3,1):
        raise ValueError("Use calendar dates from 1900-03-01 onward")
    return (d-date(1899,12,30)).days


def booleans(obj,*props):
    for k in props:
        if k in obj and not isinstance(obj[k],bool):
            raise ValueError(k+" must be a boolean")


def validate(chart):
    if not isinstance(chart,dict):
        raise ValueError("chart must be an object")
    kind=chart.get("type")
    if kind not in ("line","column","scatter"):
        raise ValueError("Choose chart type line, column or scatter")
    booleans(chart,"date_axis","legend","identity")
    if "identity_lw" in chart:number(chart["identity_lw"],True)
    if "identity_color" in chart:rgb(chart["identity_color"])
    if "title" in chart and chart["title"]!="":
        string(chart["title"])
    if "unit" in chart:
        string(chart["unit"])
    if "font" in chart:
        string(chart["font"])
    for prop in ("font_size","title_size","axis_lw","grid_lw"):
        if prop in chart:
            number(chart[prop],True)
    for key in ("background","ink","grid_color"):
        if key in chart:
            rgb(chart[key])
    series=chart.get("series")
    if not isinstance(series,list) or not 1<=len(series)<=64:
        raise ValueError("Provide 1–64 chart series")
    dates=chart.get("date_axis",False)
    if dates and kind!="line":
        raise ValueError("date_axis requires a line chart")
    if kind=="scatter" and "categories" in chart:
        raise ValueError("Scatter uses x_values instead of categories")
    if kind!="scatter":
        cats=chart.get("categories")
        if not isinstance(cats,list) or not cats:
            raise ValueError("Provide categories for a line or column chart")
        if dates:
            dates_list=[serial(d)for d in cats]
            if len(dates_list)<2:
                raise ValueError("A calendar axis needs at least two distinct dates")
            if any(b<=a for a,b in zip(dates_list,dates_list[1:])):
                raise ValueError("Dates must be strictly increasing")
        else:
            for x in cats:
                if isinstance(x,str):string(x)
                else:number(x)
    for item in series:
        if not isinstance(item,dict) or "name" not in item or "values" not in item:
            raise ValueError("Each chart series needs a name and values")
        if set(item)&{"marker_only","guide","name_ref","xref","yref","xs","ys"}:
            raise ValueError("Chart workbook links are derived from the supplied values")
        booleans(item,"connect","trendline","dash")
        if kind!="scatter" and ("x_values" in item or "connect" in item):
            raise ValueError("Only scatter series support x_values or connect")
        string(item["name"])
        if "color" in item:rgb(item["color"])
        ys=item["values"]
        if not isinstance(ys,list) or not 1<=len(ys)<=1048575 or not any(y is not None for y in ys):
            raise ValueError("Series needs a nonempty array with at least one numerical observation")
        for y in ys:
            if y is not None:number(y)
        if kind=="scatter":
            xs=item.get("x_values")
            if not isinstance(xs,list) or len(xs)!=len(ys):
                raise ValueError("Scatter X/Y array lengths differ")
            for x in xs:number(x)
        elif len(ys)!=len(cats):
            raise ValueError("Series and category lengths differ")
        if "marker" in item and item["marker"] not in ("none","circle","diamond","square","triangle"):
            raise ValueError("Unsupported marker")
        if kind=="scatter" and item.get("marker")=="none" and not item.get("connect"):
            raise ValueError("Scatter points need a marker or connecting line")
        if kind=="line" and item.get("marker","none")=="none" and "highlight" not in item:
            if not any(a is not None and b is not None for a,b in zip(ys,ys[1:])):
                raise ValueError("Use markers to display isolated observations")
        for prop in ("lw","marker_size","highlight_size"):
            if prop in item:number(item[prop],True)
        if "highlight" in item:
            h=item["highlight"]
            if kind!="line" or type(h) is not int or not 0<=h<len(ys) or ys[h] is None:
                raise ValueError("Highlight requires a valid zero-based line data index")
            rgb(item.get("highlight_color","#B54723"))
        if item.get("trendline"):
            if kind=="column" or sum(y is not None for y in ys)<2:
                raise ValueError("A trendline requires two or more observations")
            if kind=="scatter" and len({x for x,y in zip(xs,ys) if y is not None})<2:
                raise ValueError("Trend requires distinct X positions")
            rgb(item.get("trend_color","#B54723"))
            number(item.get("trend_lw",2.5),True)
    for k in ("x_axis","y_axis"):
        ax=chart.get(k,{})
        if not isinstance(ax,dict):raise ValueError("Invalid axis options")
        booleans(ax,"grid")
        if "time_unit" in ax and (not dates or k!="x_axis" or ax["time_unit"] not in ("days","months","years")):
            raise ValueError("time_unit must be days, months or years on the calendar axis")
        if dates and k=="x_axis":
            unit=ax.get("time_unit","months")
            length={"days":10,"months":7,"years":4}[unit]
            if len(set(x[:length] for x in cats))!=len(cats):
                raise ValueError("Use a finer calendar time_unit to keep dates separate")
        if k=="x_axis" and not dates and kind!="scatter" and ({"min","max"}&set(ax)):
            raise ValueError("Categorical X limits are fixed by categories")
        for prop in ("min","max"):
            if prop in ax:
                (serial if dates and k=="x_axis" else number)(ax[prop])
        if "min" in ax and "max" in ax and ax["max"]<=ax["min"]:
            raise ValueError("Axis max must exceed min")
        if "step" in ax:
            number(ax["step"],True)
            if kind!="scatter" and k=="x_axis" and int(ax["step"])!=ax["step"]:
                raise ValueError("Category or calendar axis step must be a whole number")
        for prop in ("title","format"):
            if prop in ax:string(ax[prop])
    if "box" in chart:
        if not isinstance(chart["box"],(list,tuple)) or len(chart["box"])!=4 or not all(number(t)>=0 for t in chart["box"]) or min(chart["box"][2:])<=0:
            raise ValueError("Chart box uses [x,y,width,height]")
    if "plot" in chart:
        p=chart["plot"]
        if not isinstance(p,(list,tuple)) or len(p)!=4 or not all(0<=number(t)<=1 for t in p) or min(p[2:])<=0 or p[0]+p[2]>1 or p[1]+p[3]>1:
            raise ValueError("Inner plot uses [x,y,width,height] fractions within the chart")
    if "density" in chart:
        cfg=chart["density"]
        if kind!="scatter" or len(series)!=1 or not isinstance(cfg,dict):
            raise ValueError("Density needs one XY scatter dataset")
        s=series[0]
        if s.get("connect") or s.get("trendline") or s.get("marker","circle")!="circle":
            raise ValueError("Density uses unconnected circles and a separate color key")
        number(cfg.get("bin"),True)
        number(cfg.get("step"),True)
        if int(cfg["step"])!=cfg["step"]:
            raise ValueError("Density step must be a whole number of samples")
        for prop in ("x_origin","y_origin"):
            number(cfg.get(prop,0))
        inks=cfg.get("colors",DEFAULT_DENSITY)
        if not isinstance(inks,list) or not 2<=len(inks)<=24:
            raise ValueError("Use 2–24 density classes")
        for c in inks:rgb(c)
        if len(inks)*len(series[0]["values"])>500000:
            raise ValueError("Use fewer frequency bands or a smaller dataset for an editable density plot")
    mode=chart.get("summary")
    if mode is not None:
        if len(series)!=1:raise ValueError("Use one dataset for dynamic summaries")
        a=series[0]
        if mode=="metrics" and kind=="scatter":
            if any(v is None for v in a["values"]) or len(set(a["x_values"]))<2:
                raise ValueError("Metrics require complete pairs and variable reference values")
        elif mode=="slope" and kind=="line":
            if not a.get("trendline") or any(y is None for y in a['values']):
                raise ValueError("Slope requires a complete line with a trendline")
            if (dates or len(cats)<2
                    or not all(re.fullmatch(r"[0-9]{1,4}",str(x)) for x in cats)
                    or any(int(b)-int(a)!=1 for a,b in zip(cats,cats[1:]))):
                raise ValueError("Slope assumes consecutive calendar years on a category axis")
        elif mode=="highlight" and kind=="line":
            if "highlight" not in a:raise ValueError("Select a highlight index")
        else:
            raise ValueError("Choose metrics for XY or slope/highlight for lines")
    if chart.get("identity"):
        if kind!="scatter" or not all(p in chart.get("x_axis",{})for p in ("min","max")):
            raise ValueError("1:1 guide needs a scatter chart and explicit X limits")
    return chart


def density_counts(chart):
    cfg=chart["density"]
    s=chart["series"][0]
    def index(x,y):
        if y is None:return None
        return (math.floor((x-cfg.get("x_origin",0))/cfg["bin"]),
                math.floor((y-cfg.get("y_origin",0))/cfg["bin"]))
    cells=[index(x,y)for x,y in zip(s["x_values"],s["values"])]
    counts=Counter(cells)
    return [counts[z]if z is not None else 0 for z in cells]


def regression(x,y):
    n=len(x)
    mx,my=sum(x)/n,sum(y)/n
    den=sum((v-mx)**2 for v in x)
    if not den:raise ValueError("Need at least two distinct X positions")
    a=sum((u-mx)*(v-my)for u,v in zip(x,y))/den
    return a,my-a*mx


def metrics(chart):
    series=chart["series"][0]
    x,y=series["x_values"],series["values"]
    n=len(x);avg=sum(x)/n
    sse=sum((a-b)**2 for a,b in zip(x,y))
    return n,1-sse/sum((a-avg)**2 for a in x),sum(abs(a-b)for a,b in zip(x,y))/n,(sse/n)**.5


def heading(chart):
    mode=chart.get("summary")
    name=chart.get("title","")
    s=chart["series"][0]
    unit=chart.get("unit","")
    if mode=="metrics":
        n,r,mae,rmse=metrics(chart)
        return f"n = {n:,}    R² = {r:.3f}\nMAE {mae:.2f}   RMSE {rmse:.2f} {unit}".strip()
    if mode=="slope":
        slope,_=regression(range(len(s["values"])),s["values"])
        return f"{name}    {slope:.2f} {unit}".strip()
    if mode=="highlight":
        return f'{name}    {s["values"][s["highlight"]]:.1f} {unit}'.strip()
    return name
