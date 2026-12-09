"""The author's own template (style.template: a .pptx / .potx), so the deck is visibly theirs.

Two kinds of file come in:

1. "master": a real template. Its look lives in the slide master and layouts (background, a band,
   a logo, footer and slide-number placeholders, the title placeholder's style). The deck is built
   on the file itself: its example slides are dropped, every slide is added from one of its layouts
   (the title layout for the title slide, title-only for content slides, blank for slides without a
   title), titles go into the layout's title placeholder with its formatting, the slide number into
   its slide-number placeholder, and the theme fonts and colours become the deck's style.
2. "slides": a past deck whose chrome is drawn on each slide (bars, rules, a logo, a footer line and
   a page number repeated at the same place on most slides; the master is blank). The shapes that
   recur at the same position on most content slides are copied onto every content slide, the
   recurring text box with the largest type is the title slot (a title is written into a copy of it,
   so it keeps its font, size, colour and position), a recurring number equal to the slide index is
   the page number, and the first slide gives the title-slide look (its background, bars and logo;
   the example text on it is dropped, its largest text gives the paper title's slot).

Either way the content area is what the chrome leaves free: chrome along the top pushes the content
down, chrome along the bottom (footer) pulls the bottom up, side strips narrow it.
"""
import colorsys
import copy
import hashlib
import io
import math
import re
import zipfile
from collections import Counter
from pathlib import Path

from lxml import etree
from pptx import Presentation
from pptx.opc.constants import RELATIONSHIP_TYPE as RT
from pptx.opc.packuri import PackURI
from pptx.oxml.ns import qn

EMU = 914400
A = "http://schemas.openxmlformats.org/drawingml/2006/main"
P = "http://schemas.openxmlformats.org/presentationml/2006/main"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
NS = {"a": A, "p": P, "r": R}
TITLE_TYPES = ("title", "ctrTitle")


def load(path) -> Presentation:
    """Open a .pptx, or a .potx / .ppsx with its main content type rewritten so python-pptx takes it."""
    path = Path(path)
    if path.suffix.lower() not in (".pptx", ".potx", ".ppsx", ".pptm", ".potm"):
        raise SystemExit(f"style.template: {path.name} is not a .pptx / .potx (save a .ppt / .key as .pptx first)")
    data = path.read_bytes()
    zin = zipfile.ZipFile(io.BytesIO(data))
    ct = zin.read("[Content_Types].xml").decode("utf-8")
    main = re.search(r'PartName="(/[^"]+)"\s+ContentType="[^"]*presentationml\.[a-z.]*main\+xml"', ct)
    main = main.group(1).lstrip("/") if main else "ppt/presentation.xml"
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for i in zin.infolist():
            b = zin.read(i.filename)
            if i.filename == "[Content_Types].xml":
                b = re.sub(r"application/vnd\.ms-powerpoint\.(template|slideshow|presentation)\.macroEnabled\.main\+xml"
                           r"|application/vnd\.openxmlformats-officedocument\.presentationml\.(template|slideshow)\.main\+xml",
                           "application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml", ct).encode()
            elif i.filename == main:
                # the r: prefix declared on the root: files that declare it on each element would get
                # new slide ids written as 'ns0:id', which OnlyOffice reads as no slide at all
                s = b.decode("utf-8")
                head = re.search(r"<p:presentation\b[^>]*>", s)
                if head and "xmlns:r=" not in head.group(0):
                    s = s[:head.start()] + head.group(0)[:-1].rstrip("/") + f' xmlns:r="{R}">' + s[head.end():]
                    b = s.encode("utf-8")
            z.writestr(i, b)
    return Presentation(io.BytesIO(out.getvalue()))


# ---------------------------------------------------------------- colours and text styles

def _contrast(a: str, b: str) -> float:
    def rl(h):
        c = [int(h.lstrip("#")[i:i + 2], 16) / 255 for i in (0, 2, 4)]
        c = [v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4 for v in c]
        return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]
    x, y = sorted((rl(a), rl(b)), reverse=True)
    return (x + 0.05) / (y + 0.05)


def _lum(h: str) -> float:
    r, g, b = (int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


class Theme:
    def __init__(self, master):
        root = etree.fromstring(master.part.part_related_by(RT.THEME).blob)
        self.scheme = {}
        cs = root.find(".//a:clrScheme", NS)
        for el in cs if cs is not None else []:
            c = el[0] if len(el) else None
            if c is not None:
                self.scheme[etree.QName(el).localname] = (c.get("val") if etree.QName(c).localname == "srgbClr"
                                                          else c.get("lastClr") or "000000").upper()
        fs = root.find(".//a:fontScheme", NS)
        g = lambda k: (fs.find(f"a:{k}/a:latin", NS).get("typeface") if fs is not None and fs.find(f"a:{k}/a:latin", NS) is not None else None)
        self.major, self.minor = g("majorFont"), g("minorFont")
        cm = master._element.find(qn("p:clrMap"))
        self.map = dict(cm.attrib) if cm is not None else {"bg1": "lt1", "tx1": "dk1", "bg2": "lt2", "tx2": "dk2"}

    def font(self, face):
        if not face:
            return None
        return {"+mj-lt": self.major, "+mn-lt": self.minor}.get(face, face)

    def color(self, holder) -> str | None:
        """'#RRGGBB' of the first colour element under holder (a solidFill, bgRef, defRPr...)."""
        if holder is None:
            return None
        for c in holder.iter():
            tag = etree.QName(c).localname
            if tag == "srgbClr":
                base = c.get("val")
            elif tag == "schemeClr":
                v = c.get("val")
                base = self.scheme.get(self.map.get(v, v))
            elif tag == "sysClr":
                base = c.get("lastClr")
            elif tag == "prstClr":
                base = {"black": "000000", "white": "FFFFFF"}.get(c.get("val"), "808080")
            else:
                continue
            if not base:
                return None
            r, g, b = (int(base[i:i + 2], 16) / 255 for i in (0, 2, 4))
            hh, ll, ss = colorsys.rgb_to_hls(r, g, b)
            for m in c:
                k, val = etree.QName(m).localname, int(m.get("val", "100000")) / 100000
                if k == "lumMod":
                    ll *= val
                elif k == "lumOff":
                    ll += val
                elif k == "tint":
                    ll = ll + (1 - ll) * (1 - val)
                elif k == "shade":
                    ll *= val
            r, g, b = colorsys.hls_to_rgb(hh, max(0, min(1, ll)), ss)
            return "#%02X%02X%02X" % (round(r * 255), round(g * 255), round(b * 255))
        return None


def _ph_type(el) -> str | None:
    ph = el.find("./p:nvSpPr/p:nvPr/p:ph", NS)
    return None if ph is None else ph.get("type", "body")


def _box(el) -> tuple | None:
    off = el.find("./p:spPr/a:xfrm/a:off", NS)
    if off is None:
        off = el.find("./p:grpSpPr/a:xfrm/a:off", NS)
    if off is None:
        off = el.find("./p:xfrm/a:off", NS)
    if off is None:
        return None
    ext = off.getparent().find("a:ext", NS)
    return (int(off.get("x")) / EMU, int(off.get("y")) / EMU, int(ext.get("cx")) / EMU, int(ext.get("cy")) / EMU)


def _first(chain, path):
    for el in chain:
        if el is None:
            continue
        hit = el.find(path, NS)
        if hit is not None:
            return hit
    return None


def _insets(bodyPr) -> tuple:
    g = lambda k, d: int(bodyPr.get(k, d)) / EMU if bodyPr is not None else d / EMU
    return g("lIns", 91440), g("tIns", 45720), g("rIns", 91440), g("bIns", 45720)


def text_style(theme, chain_lvl, chain_body, default_font, default_pt=18.0) -> dict:
    """Effective style from a chain of lvl1pPr / pPr / rPr elements (first that sets a property
    wins) and bodyPr elements (anchor, insets, autofit scale)."""
    st = {}
    for el in chain_lvl:
        if el is None:
            continue
        rpr = el if etree.QName(el).localname in ("rPr", "defRPr", "endParaRPr") else el.find("a:defRPr", NS)
        if "align" not in st and etree.QName(el).localname in ("lvl1pPr", "pPr") and el.get("algn"):
            st["align"] = {"l": "left", "ctr": "center", "r": "right", "just": "left", "dist": "center"}.get(el.get("algn"), "left")
        if rpr is None:
            continue
        if "pt" not in st and rpr.get("sz"):
            st["pt"] = int(rpr.get("sz")) / 100
        if "bold" not in st and rpr.get("b") is not None:
            st["bold"] = rpr.get("b") in ("1", "true")
        if "color" not in st:
            sf = rpr.find("a:solidFill", NS)
            if sf is not None:
                st["color"] = theme.color(sf)
        if "font" not in st:
            lat = rpr.find("a:latin", NS)
            if lat is not None and lat.get("typeface"):
                st["font"] = theme.font(lat.get("typeface"))
    body = next((b for b in chain_body if b is not None), None)
    scale = 1.0
    for b in chain_body:
        if b is None:
            continue
        na = b.find("a:normAutofit", NS)
        if na is not None and na.get("fontScale"):
            scale = int(na.get("fontScale")) / 100000
            break
    # "shrink text on overflow" (normAutofit) on the slot: the template's own long titles come out
    # a step smaller rather than wrapping (the first bodyPr that says anything about autofit wins)
    fit = next((etree.QName(c).localname for b in chain_body if b is not None for c in b
                if etree.QName(c).localname in ("normAutofit", "noAutofit", "spAutoFit")), None)
    st["autofit"] = fit == "normAutofit"
    anchor = next((b.get("anchor") for b in chain_body if b is not None and b.get("anchor")), "t")
    st.setdefault("pt", default_pt)
    st["pt"] = round(st["pt"] * scale, 2)
    st.setdefault("bold", False)
    st.setdefault("align", "left")
    st.setdefault("font", default_font)
    st["anchor"] = anchor
    st["insets"] = _insets(body)
    return st


def _run_style(theme, sp) -> dict:
    """Style of the first run of a drawn text shape (kind 2)."""
    txb = sp.find("./p:txBody", NS)
    p0 = txb.find("a:p", NS) if txb is not None else None
    r0 = None
    if p0 is not None:
        r0 = p0.find("a:r/a:rPr", NS)
    chain = [r0, p0.find("a:pPr", NS) if p0 is not None else None,
             txb.find("a:lstStyle/a:lvl1pPr", NS) if txb is not None else None]
    st = text_style(theme, chain, [txb.find("a:bodyPr", NS) if txb is not None else None], theme.minor or "Arial")
    if st.get("color") is None:
        st["color"] = None
    return st


def _text_of(sp) -> str:
    return "\n".join("".join(t.text or "" for t in p.iter(qn("a:t"))) for p in sp.iter(qn("a:p"))).strip()


def _sig(sp) -> str:
    """What a shape looks like apart from where it is: picture bytes, or its spPr / style XML."""
    tag = etree.QName(sp).localname
    if tag == "pic":
        return "pic"
    e = copy.deepcopy(sp)
    for x in e.iter(qn("a:xfrm"), qn("p:xfrm")):
        x.getparent().remove(x)
    for x in list(e.iter(qn("p:cNvPr"))):
        x.attrib.clear()
        for ch in list(x):
            x.remove(ch)
    for x in list(e.iter(qn("p:txBody"))):
        x.getparent().remove(x)
    return hashlib.sha1(etree.tostring(e)).hexdigest()


def _pic_hash(part, sp) -> str:
    blip = sp.find(".//a:blip", NS)
    rid = blip.get(qn("r:embed")) if blip is not None else None
    try:
        return hashlib.sha1(part.related_part(rid).blob).hexdigest() if rid else "nopic"
    except KeyError:
        return "nopic"


def _close(a, b, tol=0.08) -> bool:
    return all(abs(x - y) <= tol for x, y in zip(a, b))


def free_area(SW, SH, obstacles) -> tuple:
    """(l, t, r, b) left free by chrome boxes: chrome in the top band pushes the top down, chrome in
    the bottom band pulls the bottom up, side strips narrow it. Background-sized shapes are ignored."""
    l, t, r, b = 0.0, 0.0, SW, SH
    for x, y, w, h in obstacles:
        if w * h > 0.45 * SW * SH or w <= 0 and h <= 0:
            continue
        if y + h <= 0.4 * SH:
            t = max(t, y + h)
        elif y >= 0.7 * SH:
            b = min(b, y)
        elif x + w <= 0.25 * SW:
            l = max(l, x + w)
        elif x >= 0.75 * SW:
            r = min(r, x)
    return l, t, r, b


# ---------------------------------------------------------------- analysis

class Template:
    """What the template file defines, read once. open() gives a fresh base presentation per pass."""

    def __init__(self, path: Path):
        self.path = Path(path)
        prs = load(self.path)
        self.SW, self.SH = prs.slide_width / EMU, prs.slide_height / EMU
        self.master = prs.slide_masters[0]
        self.theme = Theme(self.master)
        self.warnings: list[str] = []
        slides = list(prs.slides)
        self.kind = "master"
        self.cover = self.content = None
        if len(slides) >= 3:
            self._slides_kind(prs, slides)
        if self.kind == "master":
            self._master_kind(prs)

    # -- layouts
    def _layouts(self, prs):
        lays = list(self.master.slide_layouts)
        types = lambda l: [_ph_type(sp) for sp in l.shapes._spTree.iter(qn("p:sp")) if _ph_type(sp)]
        title = next((l for l in lays if "ctrTitle" in types(l)), None) or next((l for l in lays if "title" in types(l)), lays[0])
        content_like = [l for l in lays if "title" in types(l)]
        only = [l for l in content_like if not set(types(l)) - {"title", "dt", "ftr", "sldNum"}]
        content = (only or sorted(content_like, key=lambda l: len(types(l))) or [lays[0]])[0]
        bare = sorted([l for l in lays if not set(types(l)) & {"title", "ctrTitle"}],
                      key=lambda l: len(set(types(l)) - {"dt", "ftr", "sldNum"}))
        return title, content, (bare[0] if bare else content)

    def _bg(self, *els) -> str | None:
        for el in els:
            bg = el.find("./p:cSld/p:bg", NS) if el is not None else None
            if bg is None:
                continue
            sf = bg.find("./p:bgPr/a:solidFill", NS)
            if sf is not None:
                return self.theme.color(sf)
            ref = bg.find("./p:bgRef", NS)
            if ref is not None:                  # a theme background style in the given colour
                return self.theme.color(ref)
            return None                          # a picture or gradient: measured from the page
        return "#FFFFFF"

    def _ph(self, layout, types):
        for el in (layout._element, self.master._element):
            for sp in el.iter(qn("p:sp")):
                if _ph_type(sp) in types:
                    return sp
        return None

    def _master_ph(self, typ):
        for sp in self.master._element.iter(qn("p:sp")):
            if _ph_type(sp) == typ:
                return sp
        return None

    def _ph_style(self, layout, typ, default_font):
        """Effective text style of a placeholder: layout copy, master copy, master text styles."""
        lay = self._ph(layout, (typ,)) if layout is not None else None
        mtyp = "title" if typ in TITLE_TYPES else "body" if typ in ("subTitle", "body", "obj") else typ
        mas = self._master_ph(mtyp)
        tx = self.master._element.find("./p:txStyles", NS)
        key = "titleStyle" if typ in TITLE_TYPES else "bodyStyle" if mtyp == "body" else "otherStyle"
        sty = tx.find(f"p:{key}/a:lvl1pPr", NS) if tx is not None else None
        lvl = lambda sp: sp.find("./p:txBody/a:lstStyle/a:lvl1pPr", NS) if sp is not None else None
        ppr = lambda sp: sp.find("./p:txBody/a:p/a:pPr", NS) if sp is not None else None
        rpr = lambda sp: sp.find("./p:txBody/a:p/a:r/a:rPr", NS) if sp is not None else None
        bpr = lambda sp: sp.find("./p:txBody/a:bodyPr", NS) if sp is not None else None
        st = text_style(self.theme, [rpr(lay), ppr(lay), lvl(lay), lvl(mas), sty], [bpr(lay), bpr(mas)], default_font)
        box = None
        for sp in (lay, mas):
            if sp is not None and _box(sp):
                box = _box(sp)
                break
        return st, box, lay if lay is not None else mas

    def _layout_obstacles(self, layout) -> list:
        out = []
        show = layout._element.get("showMasterSp", "1") not in ("0", "false")
        els = ([self.master._element] if show else []) + [layout._element]
        for el in els:
            for sp in el.find("./p:cSld/p:spTree", NS):
                tag = etree.QName(sp).localname
                if tag not in ("sp", "pic", "cxnSp", "grpSp", "graphicFrame"):
                    continue
                if tag == "sp" and _ph_type(sp):
                    continue
                b = _box(sp)
                if b:
                    out.append(b)
        return out

    def _master_kind(self, prs):
        th = self.theme
        t_lay, c_lay, b_lay = self._layouts(prs)
        self.layouts = {"title": t_lay, "content": c_lay, "bare": b_lay}
        self.names = {k: v.name for k, v in self.layouts.items()}
        major, minor = th.major or "Arial", th.minor or "Arial"
        # content slides
        tst, tbox, _ = self._ph_style(c_lay, "title", major)
        bst, _, _ = self._ph_style(c_lay, "body", minor)
        obst = self._layout_obstacles(c_lay)
        num = self._ph(c_lay, ("sldNum",))
        ftr = self._ph(c_lay, ("ftr",))
        ftr_text = _text_of(ftr) if ftr is not None else ""
        if ftr is not None and not ftr_text:
            mf = self._master_ph("ftr")
            ftr_text = _text_of(mf) if mf is not None else ""
        for sp in (num, ftr if ftr_text else None):
            if sp is not None and _box(sp):
                obst.append(_box(sp))
        bg = self._bg(c_lay._element, self.master._element)
        # what the author does to titles on their own slides, again and again (centres them, say,
        # while the master sets them left) is their look too
        al = self._slide_title_align(prs, tst.get("align", "left"))
        align_override = None
        if al and al != tst.get("align", "left"):
            self.warnings.append(f"titles {al}-aligned, as on the template's own slides (its master says "
                                 f"{tst.get('align', 'left')})")
            tst = {**tst, "align": al}
            align_override = al
        self.content = {"title_box": tbox, "title": tst, "align_override": align_override, "area": free_area(self.SW, self.SH, obst), "bg": bg, "obst": obst,
                        "page": num is not None, "footer_text": ftr_text,
                        "has_logo": any(True for el in self._chrome_pics(c_lay))}
        self.body = bst
        # title slide
        cst, cbox, _ = self._ph_style(t_lay, "ctrTitle" if self._ph(t_lay, ("ctrTitle",)) is not None else "title", major)
        sst, _, _ = self._ph_style(t_lay, "subTitle" if self._ph(t_lay, ("subTitle",)) is not None else "body", minor)
        cbg = self._bg(t_lay._element, self.master._element)
        cob = self._layout_obstacles(t_lay)
        self.cover = {"title_box": cbox, "title": cst, "sub": sst, "bg": cbg, "obst": cob,
                      "area": free_area(self.SW, self.SH, cob)}

    def _slide_title_align(self, prs, default: str) -> str | None:
        """The alignment most titled slides of the file give their title (>= 60 % of them), from the
        title placeholder (its own paragraph or list style, else the default) or, on a slide without
        one, from the largest text box (>= 28 pt) in the top quarter."""
        AL = {"l": "left", "ctr": "center", "r": "right", "just": "left", "dist": "center"}
        seen = []
        for sl in list(prs.slides)[1:]:
            tree = sl.shapes._spTree
            title = next((sp for sp in tree.iter(qn("p:sp")) if _ph_type(sp) in TITLE_TYPES and _text_of(sp)), None)
            if title is not None:
                ppr = title.find("./p:txBody/a:p/a:pPr", NS)
                lvl = title.find("./p:txBody/a:lstStyle/a:lvl1pPr", NS)
                a = (ppr.get("algn") if ppr is not None else None) or (lvl.get("algn") if lvl is not None else None)
                seen.append(AL.get(a, default) if a else default)
                continue
            best = None
            for sp in tree.iter(qn("p:sp")):
                if _ph_type(sp) or not _text_of(sp):
                    continue
                b = _box(sp)
                if not b or b[1] > 0.25 * self.SH:
                    continue
                sz = next((int(r.get("sz")) / 100 for r in sp.iter(qn("a:rPr")) if r.get("sz")), 18)
                if sz >= 28 and (best is None or sz > best[0]):
                    ppr = sp.find("./p:txBody/a:p/a:pPr", NS)
                    best = (sz, AL.get(ppr.get("algn") if ppr is not None else None, "left"))
            if best:
                seen.append(best[1])
        if not seen:
            return None
        al, n = Counter(seen).most_common(1)[0]
        return al if n >= 0.6 * len(seen) else None

    def _chrome_pics(self, layout):
        show = layout._element.get("showMasterSp", "1") not in ("0", "false")
        for el in ([self.master._element] if show else []) + [layout._element]:
            for sp in el.find("./p:cSld/p:spTree", NS):
                if etree.QName(sp).localname == "pic":
                    yield sp

    def _slides_kind(self, prs, slides):
        """A past deck: find the shapes that recur at one position on most content slides."""
        th = self.theme
        info = []
        for idx, sl in enumerate(slides):
            shapes = []
            for k, sp in enumerate(sl.shapes._spTree):
                tag = etree.QName(sp).localname
                if tag not in ("sp", "pic", "cxnSp", "grpSp", "graphicFrame"):
                    continue
                if tag == "sp" and _ph_type(sp):
                    continue                    # placeholders belong to the master: kind 1
                b = _box(sp)
                if not b:
                    continue
                text = _text_of(sp) if tag == "sp" else ""
                d = {"k": k, "el": sp, "box": b, "tag": tag, "text": text,
                     "sig": _pic_hash(sl.part, sp) if tag == "pic" else ("text" if text else _sig(sp))}
                if text:
                    d["style"] = _run_style(th, sp)
                shapes.append(d)
            info.append(shapes)
        content = info[1:]
        n = len(content)
        need = max(2, math.ceil(0.5 * n))

        def matches(d):
            out = []
            for j, shapes in enumerate(content):
                hit = next((e for e in shapes if e["tag"] == d["tag"] and _close(e["box"], d["box"])
                            and (e["sig"] == d["sig"] or (d["sig"] == "text" and e["sig"] == "text"))), None)
                if hit:
                    out.append((j + 2, hit))            # template slide number (1-based)
            return out

        best, best_n = None, -1
        for j, shapes in enumerate(content):
            rec = [(d, matches(d)) for d in shapes]
            rec = [(d, m) for d, m in rec if len(m) >= need]
            if len(rec) > best_n:
                best, best_n = (j + 1, rec), len(rec)
        if not best or best_n < 2:
            return
        src_idx, rec = best
        chrome, titles, page = [], [], None
        for d, m in rec:
            if d["sig"] != "text":
                chrome.append(d)
                continue
            texts = [e["text"] for _, e in m]
            if len(set(texts)) == 1:
                chrome.append(d)
            elif all(re.fullmatch(r"\d{1,3}", t) and int(t) == no for (no, _), t in zip(m, texts)):
                page = {**d, "pad": len(d["text"]) if d["text"].startswith("0") else 0}
            else:
                titles.append(d)
        title = max(titles, key=lambda d: (d["style"]["pt"], -d["box"][1]), default=None)
        if not chrome and not title:
            return
        self.kind = "slides"
        src = slides[src_idx]
        # drop chrome text that is itself a template slot ("Presenter Name", "[Your Lab]")
        from .build import PLACEHOLDER
        keep = []
        for d in chrome:
            if d["text"] and (PLACEHOLDER.search(d["text"]) or re.search(r"(?i)\b(presenter|your|author)\s+name\b|name@", d["text"])):
                self.warnings.append(f"template: the recurring text {d['text'][:40]!r} is a slot of the template, "
                                     f"not chrome: left out (put the real value in style.footer if you want it)")
                continue
            keep.append(d)
        chrome = keep
        body_runs = Counter()
        fonts = Counter()
        for shapes in content:
            for d in shapes:
                if d.get("style") and not any(_close(d["box"], c["box"]) for c in chrome + titles + ([page] if page else [])):
                    w = len(d["text"])
                    if d["style"].get("color"):
                        body_runs[d["style"]["color"]] += w
                    if d["style"].get("font"):
                        fonts[d["style"]["font"]] += w
        bg = self._bg(src._element, src.slide_layout._element, self.master._element)
        obst = [d["box"] for d in chrome] + ([page["box"]] if page else []) + self._layout_obstacles(src.slide_layout)
        # a thin rule right under the title slot belongs to the title: a slide without a title
        # leaves it out (an empty rule with nothing above it reads as a missing title)
        deco = []
        if title:
            tx, ty, tw, tth = title["box"]
            for d in chrome:
                x, y, w, h = d["box"]
                if not d["text"] and d["tag"] != "pic" and min(w, h) <= 0.08 and ty + tth - 0.1 <= y <= ty + tth + 0.8 \
                        and x < tx + tw and x + w > tx:
                    deco.append(d)
        bare_obst = [d["box"] for d in chrome if d not in deco] + ([page["box"]] if page else []) + \
            self._layout_obstacles(src.slide_layout)
        self.content = {"src": src_idx, "chrome": [d["k"] for d in chrome], "page_k": page["k"] if page else None,
                        "pad": page["pad"] if page else 0, "title_k": title["k"] if title else None,
                        "title_box": title["box"] if title else None, "title": title["style"] if title else None,
                        "area": free_area(self.SW, self.SH, obst), "bg": bg, "page": page is not None, "obst": obst,
                        "title_deco": [d["k"] for d in deco], "area_bare": free_area(self.SW, self.SH, bare_obst),
                        "has_logo": any(d["tag"] == "pic" for d in chrome), "footer_text": "",
                        "layout": src.slide_layout}
        self.body = {"font": fonts.most_common(1)[0][0] if fonts else (th.minor or "Arial"),
                     "color": body_runs.most_common(1)[0][0] if body_runs else None}
        self.layouts = {"content": src.slide_layout, "bare": src.slide_layout, "title": slides[0].slide_layout}
        # the title slide: the first slide's look without its example text
        cov = info[0]
        chrome_texts = {re.sub(r"\s+", " ", d["text"].lower()) for d in chrome if d["text"]}
        texts = [d for d in cov if d["text"] and re.sub(r"\s+", " ", d["text"].lower()) not in chrome_texts]
        ctitle = max(texts, key=lambda d: (d["style"]["pt"], d["box"][2] * d["box"][3]), default=None)
        keep, rules = [], []
        if ctitle:
            band = (ctitle["box"][1] - 0.05, max(d["box"][1] + d["box"][3] for d in texts) + 0.05)
            col = (min(d["box"][0] for d in texts), max(d["box"][0] + d["box"][2] for d in texts))
        order = sorted(texts, key=lambda d: d["box"][1])
        for d in cov:
            if d in texts:
                continue
            x, y, w, h = d["box"]
            if ctitle and band[0] <= y and y + h <= band[1] and x < col[1] and x + w > col[0] and not d["text"]:
                # a rule or box that belongs to the example text's layout: a thin rule between two
                # lines of it (a short gold rule under the subtitle) is kept, to sit between the
                # same lines of ours; anything else goes with the example text
                if min(w, h) <= 0.08 and max(w, h) >= 0.3:
                    above = [t for t in order if t["box"][1] + t["box"][3] <= y + 0.02]
                    below = [t for t in order if t["box"][1] >= y + h - 0.02]
                    if above:
                        rules.append({"k": d["k"], "after": len(above), "w": w, "h": h,
                                      "dx": x - above[-1]["box"][0],
                                      "gap": max(0.08, y - (above[-1]["box"][1] + above[-1]["box"][3])),
                                      "gap_after": max(0.1, below[0]["box"][1] - (y + h)) if below else 0.2})
                continue
            keep.append(d)
        others = sorted((d for d in texts if d is not ctitle), key=lambda d: -len(d["text"]))
        cbg = self._bg(slides[0]._element, slides[0].slide_layout._element, self.master._element)
        sub = {"color": others[0]["style"].get("color") if others else None,
               "font": others[0]["style"].get("font") if others else None}
        cob = [d["box"] for d in keep] + self._layout_obstacles(slides[0].slide_layout)
        self.cover = {"chrome": [d["k"] for d in keep], "rules": rules, "title_k": ctitle["k"] if ctitle else None,
                      "title_box": ctitle["box"] if ctitle else None, "title": ctitle["style"] if ctitle else None,
                      "sub": sub, "bg": cbg, "obst": cob, "area": free_area(self.SW, self.SH, cob)}

    # -- style for the deck
    def style(self) -> dict:
        """Style fields the template defines (they win over presets and the storyboard's style)."""
        c, th = self.content, self.theme
        out = {"title_bar": None, "title_rule": False, "footer": None, "footer_bar": None}
        if c.get("bg"):
            out["bg"] = c["bg"]
        t = c.get("title")
        if t:
            out.update({"title_pt": t["pt"], "title_bold": bool(t.get("bold")), "title_align": t.get("align", "left"),
                        "title_font": t.get("font")})
            if t.get("color"):
                out["title_color"] = t["color"]
        body = self.body or {}
        if body.get("font"):
            out["font"] = body["font"]
        text = body.get("color") or (th.scheme.get(th.map.get("tx1", "dk1")) and "#" + th.scheme[th.map.get("tx1", "dk1")])
        if text:
            out["text"] = text
        if self.kind == "master" and th.scheme.get("accent1"):
            acc = "#" + th.scheme["accent1"]
            # the theme's accent marks highlights only when it stands out on the page (WCAG 4.5:1);
            # a pale accent would make a highlight step nobody sees
            if _contrast(acc, out.get("bg") or "#FFFFFF") >= 4.5:
                out["accent"] = acc
        if c.get("page"):
            out["page_numbers"] = False          # the template's own slot carries the number
        return out

    def cover_style(self, st: dict) -> dict:
        """Overrides for the title slide (its own background, light text on a dark one)."""
        from .diagram import mix
        c = self.cover or {}
        out = {}
        bg = c.get("bg") or st["bg"]
        out["bg"] = bg
        t = c.get("title") or {}
        if t:
            out.update({"big_pt": t["pt"], "title_bold": bool(t.get("bold")), "title_font": t.get("font"),
                        "title_align": t.get("align", "left")})
            if t.get("color"):
                out["title_color"] = t["color"]
        sub = c.get("sub") or {}
        dark = _lum(bg[1:]) < 0.45
        text = sub.get("color") or ("#F2F2F2" if dark else st["text"])
        out["text"] = text
        out["muted"] = mix(text, bg, 0.25)
        if sub.get("font"):
            out["font"] = sub["font"]
        if dark and _lum(st["accent"][1:]) < 0.5:
            out["accent"] = "#F1B82D"
        return out

    def open(self) -> "Base":
        return Base(self)


# ---------------------------------------------------------------- the base presentation of one pass

def _set_text(el, text: str):
    """Replace the text of a shape element, keeping the formatting of its first run."""
    txb = el.find("./p:txBody", NS)
    ps = txb.findall("a:p", NS)
    p = ps[0]
    for q in ps[1:]:
        txb.remove(q)
    rpr = p.find("a:r/a:rPr", NS)
    if rpr is None:
        rpr = p.find("a:fld/a:rPr", NS)
    rpr = copy.deepcopy(rpr) if rpr is not None else None
    end = p.find("a:endParaRPr", NS)
    for ch in list(p):
        if etree.QName(ch).localname in ("r", "br", "fld"):
            p.remove(ch)
    pos = list(p).index(end) if end is not None else len(p)
    for k, line in enumerate(text.split("\n")):
        if k:
            br = etree.Element(qn("a:br"))
            if rpr is not None:
                br.append(copy.deepcopy(rpr))
            p.insert(pos, br)
            pos += 1
        r = etree.Element(qn("a:r"))
        if rpr is not None:
            r.append(copy.deepcopy(rpr))
        etree.SubElement(r, qn("a:t")).text = line
        p.insert(pos, r)
        pos += 1


def _set_box(el, box):
    sppr = el.find("./p:spPr", NS)
    xfrm = sppr.find("a:xfrm", NS)
    if xfrm is None:
        xfrm = etree.Element(qn("a:xfrm"))
        sppr.insert(0, xfrm)
        etree.SubElement(xfrm, qn("a:off"))
        etree.SubElement(xfrm, qn("a:ext"))
    off, ext = xfrm.find("a:off", NS), xfrm.find("a:ext", NS)
    x, y, w, h = (int(round(v * EMU)) for v in box)
    off.set("x", str(x)), off.set("y", str(y)), ext.set("cx", str(w)), ext.set("cy", str(h))


class Base:
    """A fresh copy of the template with its slides removed; adds slides from its layouts and copies
    the drawn chrome (kind 2) onto them."""

    def __init__(self, tpl: Template):
        self.tpl = tpl
        self.prs = load(tpl.path)
        slides = list(self.prs.slides)
        self.src = {}
        if tpl.kind == "slides":
            self.src = {"content": slides[tpl.content["src"]], "cover": slides[0]}
            self.layouts = {"content": slides[tpl.content["src"]].slide_layout,
                            "bare": slides[tpl.content["src"]].slide_layout, "title": slides[0].slide_layout}
        else:
            byname = {l.name: l for l in self.prs.slide_masters[0].slide_layouts}
            self.layouts = {k: byname.get(v.name, self.prs.slide_layouts[0]) for k, v in tpl.layouts.items()}
        # parts the copied chrome points at get partnames of their own (a new picture must not take
        # the name of an unreachable template image that is related again later)
        n = 0
        for sl in self.src.values():
            for rel in list(sl.part.rels.values()):
                if not rel.is_external and rel.reltype in (RT.IMAGE, RT.MEDIA, RT.VIDEO) or \
                        (not rel.is_external and "image" in rel.reltype):
                    pn = rel.target_part.partname
                    if not str(pn).startswith("/ppt/media/tpl-"):
                        n += 1
                        rel.target_part.partname = PackURI(f"/ppt/media/tpl-{n}{pn.ext and '.' + pn.ext}")
        # drop the example slides (and sections that list them)
        lst = self.prs.slides._sldIdLst
        for sid in list(lst):
            rid = sid.get(qn("r:id"))
            lst.remove(sid)
            self.prs.part.drop_rel(rid)
        ext = self.prs.part._element.find("./p:extLst", NS)
        if ext is not None:
            for e in list(ext):
                if "sectionLst" in etree.tostring(e).decode()[:400]:
                    ext.remove(e)

    def new_slide(self, layout_kind: str, chrome: bool = True):
        lay = self.layouts.get(layout_kind) or self.layouts["content"]
        slide = self.prs.slides.add_slide(lay)
        for ph in list(slide.placeholders):          # the title is written later; nothing else is used
            if self.tpl.kind == "master" and layout_kind != "bare" and ph.placeholder_format.type in (1, 3):
                continue
            ph._element.getparent().remove(ph._element)
        if not chrome:
            slide._element.set("showMasterSp", "0")
        return slide

    def _copy(self, slide, el, src_part, name):
        e = copy.deepcopy(el)
        spTree = slide.shapes._spTree
        ids = [int(x) for x in spTree.xpath("//p:cNvPr/@id")] or [1]
        nxt = max(ids) + 1
        for c in e.iter(qn("p:cNvPr")):
            c.set("id", str(nxt))
            nxt += 1
        first = next(e.iter(qn("p:cNvPr")), None)
        if first is not None:
            first.set("name", name)
        self._remap(slide, e, src_part)
        spTree.append(e)
        return e

    def _remap(self, slide, e, src_part):
        for node in e.iter():
            for k, v in list(node.attrib.items()):
                if k.startswith("{%s}" % R) and v in src_part.rels:
                    rel = src_part.rels[v]
                    if rel.is_external:
                        node.set(k, slide.part.relate_to(rel.target_ref, rel.reltype, is_external=True))
                    else:
                        node.set(k, slide.part.relate_to(rel.target_part, rel.reltype))

    def background(self, slide, which: str):
        """Kind 2: the slide background of the template's content / first slide."""
        src = self.src.get("cover" if which == "title" else "content")
        if src is None:
            return
        bg = src._element.find("./p:cSld/p:bg", NS)
        if bg is None:
            return
        csld = slide._element.find(qn("p:cSld"))
        old = csld.find(qn("p:bg"))
        if old is not None:
            csld.remove(old)
        e = copy.deepcopy(bg)
        self._remap(slide, e, src.part)
        csld.insert(0, e)

    def chrome(self, slide, which: str, page_no, n_total, titled: bool = True):
        tpl = self.tpl
        if tpl.kind == "slides":
            spec = tpl.cover if which == "title" else tpl.content
            src = self.src["cover" if which == "title" else "content"]
            els = list(src.shapes._spTree)
            skip = set() if titled or which == "title" else set(spec.get("title_deco") or [])
            for j, k in enumerate(spec.get("chrome", [])):
                if k not in skip:
                    self._copy(slide, els[k], src.part, f"tpl_{j + 1}")
            if which != "title" and spec.get("page_k") is not None and page_no:
                e = self._copy(slide, els[spec["page_k"]], src.part, "page_number")
                _set_text(e, str(page_no).zfill(spec.get("pad") or 0))
            return
        if which == "title":
            return
        lay = self.layouts.get("content")
        if tpl.content.get("page") and page_no:
            sp = self._ph_el(lay, "sldNum")
            if sp is not None:
                e = self._copy(slide, sp, lay.part, "page_number")
                _set_text(e, str(page_no))
        if tpl.content.get("footer_text"):
            sp = self._ph_el(lay, "ftr")
            if sp is not None:
                e = self._copy(slide, sp, lay.part, "tpl_footer")
                if not _text_of(e):
                    _set_text(e, tpl.content["footer_text"])

    def copy_shape(self, slide, which: str, k: int, box: tuple, name: str):
        """Kind 2: one shape of the template's first / content slide, moved to box (a rule the
        layout places between lines of our text)."""
        src = self.src["cover" if which == "title" else "content"]
        e = self._copy(slide, list(src.shapes._spTree)[k], src.part, name)
        x = e.find(".//a:xfrm", NS)
        if x is not None:
            off, ext = x.find("a:off", NS), x.find("a:ext", NS)
            off.set("x", str(int(round(box[0] * EMU)))), off.set("y", str(int(round(box[1] * EMU))))
            ext.set("cx", str(int(round(box[2] * EMU)))), ext.set("cy", str(int(round(box[3] * EMU))))
        return e

    def _ph_el(self, layout, typ):
        for el in (layout._element, layout.slide_master._element):
            for sp in el.iter(qn("p:sp")):
                if _ph_type(sp) == typ:
                    return sp
        return None

    def put_title(self, slide, which: str, text: str, box: tuple, name: str, pt: float | None = None):
        """Write a title into the template's slot: the layout's title placeholder (kind 1) or a copy
        of the template's own title text box (kind 2), keeping its formatting; box is where the
        layout put it (taller than the slot when the title wraps)."""
        tpl = self.tpl
        if tpl.kind == "slides":
            spec = tpl.cover if which == "title" else tpl.content
            if spec.get("title_k") is None:
                return None
            src = self.src["cover" if which == "title" else "content"]
            e = self._copy(slide, list(src.shapes._spTree)[spec["title_k"]], src.part, name)
        else:
            ph = next((p for p in slide.placeholders if p.placeholder_format.type in (1, 3)), None)
            if ph is None:
                return None
            e = ph._element
            e.find("./p:nvSpPr/p:cNvPr", NS).set("name", name)
        _set_text(e, text)
        _set_box(e, box)
        if pt:                                  # one autofit step smaller (clear of our corner logo)
            for rpr in e.iter(qn("a:rPr"), qn("a:endParaRPr")):
                rpr.set("sz", str(int(round(pt * 100))))
            for r_ in e.iter(qn("a:r")):
                if r_.find(qn("a:rPr")) is None:
                    r_.insert(0, etree.Element(qn("a:rPr"), sz=str(int(round(pt * 100)))))
        al = tpl.content.get("align_override") if which != "title" else None
        if al:
            for p_ in e.iter(qn("a:p")):
                ppr = p_.find(qn("a:pPr"))
                if ppr is None:
                    ppr = etree.Element(qn("a:pPr"))
                    p_.insert(0, ppr)
                ppr.set("algn", {"left": "l", "center": "ctr", "right": "r"}[al])
        return e
