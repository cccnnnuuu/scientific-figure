"""Local PDF input. All exposed coordinates use the displayed page orientation."""
import math
from PIL import Image


def read_page(path, page_number, clip=None, dpi=180):
    """Render a page region and collect text hints. Never copy the full paper."""
    try:
        import pymupdf as pdf
    except ImportError as exc:
        raise RuntimeError("PDF input needs PyMuPDF >= 1.24. A PNG input also works.") from exc
    if type(page_number) is not int or page_number<1:
        raise ValueError("Specify --page starting at 1 for PDF input")
    if type(dpi) is not int or dpi<=0:
        raise ValueError("Use a positive integer DPI")
    with pdf.open(path) as doc:
        if not doc.is_pdf or doc.needs_pass:
            raise ValueError("Supply a readable PDF or an exported PNG")
        if page_number>len(doc):
            raise ValueError(f"Page {page_number} does not exist in a {len(doc)}-page PDF")
        page=doc[page_number-1]
        region=page.rect
        if clip is not None:
            if len(clip)!=4 or not all(map(math.isfinite,clip)):
                raise ValueError("Use four finite coordinates for --clip")
            area=pdf.Rect(clip)
            if area.is_empty or not region.contains(area):
                raise ValueError(f"Use --clip left top right bottom within {list(region)} in points")
            region=area
        zoom=dpi/72
        if (region.width*zoom+2)*(region.height*zoom+2)>16_000_000:
            raise ValueError("Large PDF region. Lower --dpi or select the figure with --clip.")
        pix=page.get_pixmap(dpi=dpi,clip=region,alpha=False,colorspace=pdf.csRGB,annots=False)
        image=Image.frombytes("RGB",(pix.width,pix.height),pix.samples)
        metadata=dict(page=page_number,rotation=page.rotation,dpi=dpi,clip_pt=list(region),spans=[])
        # PDF text APIs report unrotated coordinates even on rotated pages.
        raw=page.get_text("dict",clip=region*page.derotation_matrix,
                          flags=pdf.TEXTFLAGS_DICT & ~pdf.TEXT_PRESERVE_IMAGES)
        for block in raw["blocks"]:
            for line in block.get("lines",[]):
                for span in line["spans"]:
                    if not span["text"].strip():
                        continue
                    loc=(pdf.Rect(span["bbox"])*page.rotation_matrix) & region
                    if loc.is_empty:
                        continue
                    box=[max(0,math.floor(loc.x0*zoom)-pix.x),max(0,math.floor(loc.y0*zoom)-pix.y),
                         min(pix.width,math.ceil(loc.x1*zoom)-pix.x),
                         min(pix.height,math.ceil(loc.y1*zoom)-pix.y)]
                    metadata["spans"].append(dict(text=span["text"],font=span["font"],
                        size_px=round(span["size"]*zoom,3),color="#%06x"%span["color"],box=box))
    return image,metadata
