"""storyboard.json -> deck.pptx (+ .build/measure.pptx).

Each storyboard slide is laid out once into a list of named items (text, media, table, mark); every
build step then draws the same items again on a duplicated slide with some hidden, dimmed or marked,
the way real PDFs show builds. Text is measured with metric-compatible fonts (Liberation Sans for
Arial, Carlito for Calibri, Liberation Serif for Times New Roman), so boxes are sized to their text
and the focal figure gets all the remaining space.

The deck chrome (page numbers, running footer, corner logo, title rule or title bar, background) comes
from a preset in "style" and is drawn on every content slide, the way a lab template is.

Media pasted from a paper PDF ({"pdf": ..., "page": n, "bbox": [...]}) are cropped at 300 dpi and
remember the words inside the crop. .build/measure.pptx is the same deck with those words placed as
text behind the picture, so the gate measures the deck the way a PDF with a vector paste measures
(the figure's labels are in its text layer). deck.pptx itself carries no hidden text.
"""
import hashlib
import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

from lxml import etree
from PIL import Image, ImageDraw, ImageFont
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, MSO_AUTO_SIZE, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Inches, Pt

from . import paths

SW, SH = 13.333, 7.5            # 16:9, inches
MARGIN, TOP, BOTTOM, GAP = 0.6, 0.4, 0.45, 0.25
PAIR_RATIO = 1.5                # a pair's taller picture at most this x the other's height
BAR_H = 0.95                    # title bar height (grows with a two-line title)
LINE = 1.2                      # line height / font size used for box sizing
REF_DPI = 144                   # 1920 px across the slide: a raster's native size on a projector
MAX_UPSCALE = 2.0
PASTE_DPI = 300                 # crops from a paper PDF
DIM_ALPHA = 25                  # % opacity of dimmed pictures in a spotlight step
VIDEO_EXT = {".mp4", ".mov", ".m4v"}

STYLE = {"font": "Arial", "font_cjk": "Microsoft YaHei", "text": "#222222", "muted": "#666666",
         "dim": "#C8C8C8", "accent": "#C0392B", "bg": "#FFFFFF", "title_color": None,
         "title_pt": 36, "body_pt": 24, "sub_pt": 20, "caption_pt": 18, "small_pt": 14, "cite_pt": 10,
         "big_pt": 40, "number_pt": 66, "table_pt": 20,
         "title_font": None, "title_bold": True,
         "title_align": "left", "title_rule": False, "title_bar": None, "title_bar_text": "#FFFFFF",
         "page_numbers": True, "page_format": "{n}", "footer": None, "footer_bar": None,
         "corner_logo": None, "preset": "plain",
         # "pages": every rendered page (build steps included) gets its own number and {N} is the
         # page count, as in PDFs exported from PowerPoint with builds as duplicated slides (79 of 101
         # numbered real PDF decks); "slides": build states share their slide's number and {N} is
         # the slide count (Beamer overlays, 22 of 101).
         "page_count": "pages", "diagram_pt": 16, "diagram_edge": None}

# Lab-template looks seen over and over in real oral decks. A deck picks one (or none: plain).
PRESETS = {
    "plain": {},                                   # white, dark title top-left, small page number
    "rule": {"title_color": "#1F4E79", "title_rule": True, "page_numbers": False,
             "footer": {"left": "{venue}", "center": "{short}", "right": "{n}/{N}"}},
    "banner": {"title_bar": "#9E1B32", "title_pt": 28, "page_numbers": False,
               "footer_bar": "#9E1B32", "footer": {"left": "{presenter}", "center": "{short}", "right": "{affil}"}},
    # purple title bar, thin running footer, no footer bar
    "purple": {"title_bar": "#660874", "title_pt": 32, "page_numbers": False, "footer_bar": None,
                 "footer": {"left": "{venue}", "center": "{short}", "right": "{n}/{N}"}},
    "dark": {"bg": "#000000", "text": "#F2F2F2", "muted": "#B0B0B0", "dim": "#4A4A4A", "accent": "#FF5A4E",
             "title_pt": 32},
    "lab": {"font": "Calibri", "title_color": "#2E75B6", "title_pt": 32, "body_pt": 22,
            "footer": {"left": "{presenter}", "center": "{short}", "right": "{n}/{N}"}, "page_numbers": False},
    # serif titles over a sans body (a Times / Georgia title placeholder kept from an old template)
    "serif": {"title_font": "Times New Roman", "title_bold": False, "title_color": "#1F2A5A", "title_pt": 36},
    # centred, regular-weight titles; the default Office look many decks keep
    "center": {"title_align": "center", "title_bold": False, "title_pt": 36},
}

_FONT_FILES = {
    "Arial": {False: ["/usr/share/fonts/liberation/LiberationSans-Regular.ttf", "/usr/share/fonts/TTF/LiberationSans-Regular.ttf"],
              True: ["/usr/share/fonts/liberation/LiberationSans-Bold.ttf", "/usr/share/fonts/TTF/LiberationSans-Bold.ttf"]},
    "Calibri": {False: ["/usr/share/fonts/carlito/Carlito-Regular.ttf", "/usr/share/fonts/TTF/Carlito-Regular.ttf"],
                True: ["/usr/share/fonts/carlito/Carlito-Bold.ttf", "/usr/share/fonts/TTF/Carlito-Bold.ttf"]},
    "Times New Roman": {False: ["/usr/share/fonts/liberation/LiberationSerif-Regular.ttf"],
                        True: ["/usr/share/fonts/liberation/LiberationSerif-Bold.ttf"]},
    "DejaVu Sans": {False: ["/usr/share/fonts/TTF/DejaVuSans.ttf", "/usr/share/fonts/dejavu/DejaVuSans.ttf"],
                    True: ["/usr/share/fonts/TTF/DejaVuSans-Bold.ttf", "/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf"]},
    "Noto Serif": {False: ["/usr/share/fonts/noto/NotoSerif-Regular.ttf"], True: ["/usr/share/fonts/noto/NotoSerif-Bold.ttf"]},
    "Noto Sans": {False: ["/usr/share/fonts/noto/NotoSans-Regular.ttf"], True: ["/usr/share/fonts/noto/NotoSans-Bold.ttf"]},
}
# template fonts measured with a metric-compatible (or close) face
_FONT_ALIAS = {"Calibri Light": "Calibri", "Helvetica": "Arial", "Helvetica Neue": "Arial", "Liberation Sans": "Arial",
               "Carlito": "Calibri", "Liberation Serif": "Times New Roman", "Times": "Times New Roman",
               "Arial Narrow": "Arial", "Segoe UI": "Arial", "Aptos": "Calibri", "Aptos Display": "Calibri",
               # wide faces: Verdana / Tahoma set about as wide as DejaVu Sans (Bitstream Vera's metrics follow
               # Verdana's), Georgia and the other book serifs about as wide as Noto Serif; measuring them with
               # Arial would make boxes too narrow and the text run out of them
               "Verdana": "DejaVu Sans", "Tahoma": "DejaVu Sans", "Geneva": "DejaVu Sans", "Bitstream Vera Sans": "DejaVu Sans",
               "Century Gothic": "DejaVu Sans", "Trebuchet MS": "Noto Sans", "Open Sans": "Noto Sans", "Lato": "Arial",
               "Georgia": "Noto Serif", "Cambria": "Noto Serif", "Constantia": "Noto Serif", "Palatino": "Noto Serif",
               "Palatino Linotype": "Noto Serif", "Book Antiqua": "Noto Serif", "Garamond": "Noto Serif",
               "Cambria Math": "Noto Serif"}
_FONTS: dict = {}
_FAMILY = ["Arial"]              # the deck's family, set by build()
_CJK = re.compile(r"[　-〿぀-ヿ㐀-䶿一-鿿＀-￯]")


# ---------------------------------------------------------------- text measuring

def _fc_match(family: str, bold: bool) -> str | None:
    """The file fontconfig substitutes for a face we have no metric file for."""
    try:
        r = subprocess.run(["fc-match", "-f", "%{file}", f"{family}:{'bold' if bold else 'regular'}"],
                           capture_output=True, text=True, timeout=10)
        return r.stdout.strip() or None
    except (OSError, subprocess.SubprocessError):
        return None


def known_font(family: str | None) -> bool:
    family = _FONT_ALIAS.get(family, family)
    return family in _FONT_FILES


def _font(bold: bool, family: str | None = None) -> list:
    """Metric fonts for a family: its metric-compatible face; for a face we have none for, both
    Arial and fontconfig's substitute (the wider of the two is taken, so a box never comes out
    narrower than the text set in either)."""
    family = _FONT_ALIAS.get(family, family) if family else None
    fam = family if family in _FONT_FILES else (family or _FAMILY[0])
    if fam not in _FONT_FILES and not family:
        fam = _FAMILY[0]
    key = (fam, bold)
    if key not in _FONTS:
        out = []
        if fam in _FONT_FILES:
            files = _FONT_FILES[fam][bold]
        else:
            files = [_FONT_FILES["Arial"][bold][0], _FONT_FILES["Arial"][bold][1], None]
        f = next((p for p in files if p and Path(p).exists()), None)
        if f:
            out.append(ImageFont.truetype(f, 100))
        if fam not in _FONT_FILES:
            g = _fc_match(fam, bold)
            if g and Path(g).exists() and g.lower().endswith((".ttf", ".otf")):
                out.append(ImageFont.truetype(g, 100))
        _FONTS[key] = out
    return _FONTS[key]


def plain(s: str) -> str:
    return re.sub(r"\^\{[^}]*\}|\^[0-9*†‡,]+", "", s.replace("**", ""))


def width_in(s: str, pt: float, bold: bool = False, family: str | None = None) -> float:
    """Rendered width in inches (font metrics; CJK glyphs one em; superscripts at 2/3 size)."""
    sup = "".join(a or b for a, b in re.findall(r"\^\{([^}]*)\}|\^([0-9*†‡,]+)", s.replace("**", "")))
    s = plain(s)
    fs = _font(bold, family)
    cjk = len(_CJK.findall(s))
    rest = _CJK.sub("", s)
    L = lambda t: max(f.getlength(t) for f in fs) / 100 if fs else 0.55 * len(t)
    w = L(rest)
    if sup:
        w += 0.67 * L(sup)
    return (w + cjk) * pt / 72


WRAP_SAFETY = 0.97              # renderers set text a little wider than the metric fonts measure


def wrap(text: str, pt: float, width: float, bold: bool = False, family: str | None = None) -> list[str]:
    """Greedy word wrap (CJK breaks between characters). Explicit newlines are kept."""
    out = []
    width *= WRAP_SAFETY
    for para in text.split("\n"):
        # a no-break space (U+00A0) keeps words together: author names never break in the middle
        tokens = re.findall(r"[　-鿿＀-￯]|[^ \t　-鿿＀-￯]+[ \t]*|[ \t]+", para)
        line = ""
        for t in tokens:
            if line and width_in((line + t).rstrip(), pt, bold, family) > width:
                out.append(line.rstrip())
                line = t.lstrip()
            else:
                line += t
        out.append(line.rstrip())
    return out


# rendered width / measured width of a line, from OnlyOffice renders of titles at 40-44 pt
# (template-tests/office43, _fixes/verify3/darkmaster, _fixes/verify4/v5-logo*): Carlito sets about
# 1 % wider than its metrics measure; Liberation Sans as measured; Georgia, measured with Noto Serif,
# 2-4 % narrower (kept at 1: never narrower than measured)
_RENDER_K = {"Calibri": 1.01}


def rendered_lines(text: str, pt: float, width: float, bold: bool = False, family: str | None = None) -> int:
    """Lines the renderer sets text on in a box whose text room is width wide: the greedy wrap with
    the renderer's own widths (above), without WRAP_SAFETY's margin. Used where the margin would
    make a decision the render does not bear out (a title beside the corner logo)."""
    fam = _FONT_ALIAS.get(family, family) if family else _FAMILY[0]
    return len(wrap(text, pt, width / WRAP_SAFETY / _RENDER_K.get(fam, 1.0), bold, family))


def text_h(lines: int, pt: float) -> float:
    return lines * pt * LINE / 72


# ---------------------------------------------------------------- items

@dataclass
class Item:
    kind: str                     # text | media | table | mark | rule
    name: str
    box: tuple                    # x, y, w, h in inches
    data: dict = field(default_factory=dict)


def text_item(name, paras, x, y, w, pt, *, bold=False, color="text", align="left", bullets=False,
              anchor="top", h=None, level=0, italic=False, fill=None, font=None) -> Item:
    paras = [paras] if isinstance(paras, str) else list(paras)
    indent = (0.35 if bullets else 0) + 0.4 * level
    inner = w - indent
    n = sum(len(wrap(p, pt, inner, bold, font)) for p in paras)
    need = text_h(n, pt) + (0.1 * pt / 24) * (len(paras) - 1)
    return Item("text", name, (x, y, w, max(h or 0, need)),
                {"paras": paras, "pt": pt, "bold": bold, "color": color, "align": align, "italic": italic,
                 "bullets": bullets, "anchor": anchor, "need": need, "level": level, "fill": fill, "font": font})


def fit(src_wh: tuple, box: tuple, max_wh: tuple | None = None, align: str = "center") -> tuple:
    """Largest rect with the source aspect inside box (and inside max_wh), centred."""
    bx, by, bw, bh = box
    sw, sh = src_wh
    s = min(bw / sw, bh / sh)
    if max_wh:
        s = min(s, max_wh[0] / sw)
    w, h = sw * s, sh * s
    x = bx + (bw - w) / 2 if align == "center" else bx
    return (x, by + (bh - h) / 2, w, h)


def _trim(im) -> tuple:
    """Crop fractions that cut the empty margin (white or transparent) around a logo, so logos are
    sized by what is drawn, not by the padding in the file."""
    im = im.convert("RGBA")
    a = im.getchannel("A")
    rgb = im.convert("RGB").point(lambda v: 255 if v < 235 else 0).convert("L")
    from PIL import ImageChops
    mask = ImageChops.multiply(rgb, a.point(lambda v: 255 if v > 20 else 0))
    if a.getextrema()[0] < 250:                    # transparent background: any opaque pixel counts
        mask = a.point(lambda v: 255 if v > 20 else 0)
    bb = mask.getbbox()
    if not bb:
        return (0, 0, 0, 0)
    W, H = im.size
    return (bb[0] / W, bb[1] / H, 1 - bb[2] / W, 1 - bb[3] / H)


def _logo_spec(spec):
    spec = {"src": spec} if isinstance(spec, str) else dict(spec)
    spec.setdefault("trim", True)
    return spec


def _hash(*parts) -> str:
    return hashlib.sha1("|".join(map(str, parts)).encode()).hexdigest()[:10]


class Ctx:
    """Per-deck state: style, chrome geometry, asset resolution, warnings."""

    def __init__(self, talk_dir: Path, style: dict, meta: dict, tpl=None):
        self.dir, self.style, self.meta, self.warnings = talk_dir, style, meta, []
        self.tpl = tpl                         # the author's template (template.Template) or None
        self.base = None                       # its base presentation in the pass being drawn
        self.defects: list[dict] = []          # geometry problems found at build time; the gate fails them
        self.step: int | None = None           # build state being laid (marks), for the defect's page
        self.work = paths(talk_dir)["work"]
        self.work.mkdir(parents=True, exist_ok=True)
        st = style
        # content area under the chrome
        self.top = TOP + (0.25 if st["title_bar"] else 0)
        self.bottom = SH - BOTTOM - (0.12 if st["footer"] or st["footer_bar"] else 0)
        if tpl is not None:
            # the content area is what the template's chrome leaves free
            _, t, _, b = tpl.content["area"]
            self.top = max(TOP, t + 0.15)
            self.top_bare = max(TOP, (tpl.content.get("area_bare") or tpl.content["area"])[1] + 0.15)
            self.bottom = min(SH - 0.2, b - 0.12)
        if tpl is None:
            self.top_bare = self.top
        self.logo = self.media(_logo_spec(st["corner_logo"]), "corner logo") if st["corner_logo"] else None
        self.logo_w = (self.logo["px"][0] / self.logo["px"][1] * 0.55 + 0.3) if self.logo else 0

    def warn(self, where: str, msg: str):
        w = f"{where}: {msg}"
        if w not in self.warnings:             # states and the measurement copy lay marks again
            self.warnings.append(w)

    def defect(self, where: str, check: str, msg: str, fix: str):
        d = {"where": where, "check": check, "text": msg, "fix": fix}
        if self.step is not None:             # the build state the defect shows in
            d["step"] = self.step
        if d not in self.defects:
            self.defects.append(d)

    # -- media
    def _pdf_crop(self, m: dict, where: str) -> Path:
        """Crop a region of a paper PDF page at PASTE_DPI; remember the words inside it."""
        pdf = (self.dir / m["pdf"]).resolve()
        if not pdf.exists():
            raise SystemExit(f"{where}: missing paper {m['pdf']}")
        page = int(m.get("page", 1))
        info = subprocess.run(["pdfinfo", "-f", str(page), "-l", str(page), str(pdf)], capture_output=True, text=True).stdout
        pw, ph = map(float, re.search(rf"Page\s+{page} size:\s+([\d.]+) x ([\d.]+)", info).groups())
        bb = m.get("bbox") or [0, 0, pw, ph]
        if max(bb) <= 1.0:                                      # fractions of the page
            bb = [bb[0] * pw, bb[1] * ph, bb[2] * pw, bb[3] * ph]
        x0, y0, x1, y1 = bb
        dpi = int(m.get("dpi", PASTE_DPI))
        png = self.work / f"paste-{pdf.stem}-p{page}-{_hash(*bb, dpi, pdf.stat().st_mtime)}.png"
        if not png.exists():
            k = dpi / 72
            subprocess.run(["pdftoppm", "-png", "-r", str(dpi), "-f", str(page), "-l", str(page), "-singlefile",
                            "-x", str(int(x0 * k)), "-y", str(int(y0 * k)), "-W", str(int((x1 - x0) * k)),
                            "-H", str(int((y1 - y0) * k)), str(pdf), str(png.with_suffix(""))], check=True)
        out = subprocess.run(["pdftotext", "-f", str(page), "-l", str(page), "-bbox", str(pdf), "-"],
                             capture_output=True, text=True).stdout
        words = []
        for a, b, c, d, w in re.findall(r'<word xMin="([\d.]+)" yMin="([\d.]+)" xMax="([\d.]+)" yMax="([\d.]+)">(.*?)</word>', out):
            a, b, c, d = map(float, (a, b, c, d))
            if x0 <= (a + c) / 2 <= x1 and y0 <= (b + d) / 2 <= y1:
                words.append(((a - x0) / (x1 - x0), (b - y0) / (y1 - y0), (c - x0) / (x1 - x0), (d - y0) / (y1 - y0), w))
        m["words"], m["bbox_pt"] = words, (x1 - x0, y1 - y0)
        # a preview for placing marks by hand: the crop itself (png) and its text lines with their
        # y span as fractions of the crop, the coordinates "box" marks use
        side = png.with_suffix(".lines.txt")
        if not side.exists():
            side.write_text("".join(f"y {min(w[1] for w in ln):.3f}-{max(w[3] for w in ln):.3f}  x {ln[0][0]:.3f}-"
                                    f"{max(w[2] for w in ln):.3f}  {' '.join(w[4] for w in ln)}\n"
                                    for ln in _text_lines(words)))
        m["preview"] = png
        return png

    def media(self, spec, where: str) -> dict | None:
        """Normalise a media spec and read its size. A spec is a path, or
        {src | pdf+page+bbox | qr, poster, crop, credit}."""
        if spec is None:
            return None
        m = {"src": spec} if isinstance(spec, str) else dict(spec)
        m["paste"] = False
        if m.get("qr"):                                          # a QR code made from a URL
            src = self.work / f"qr-{_hash(m['qr'])}.png"
            if not src.exists():
                import qrcode
                qrcode.make(m["qr"], border=1).save(src)
            m["video"] = False
        elif m.get("pdf") or str(m.get("src", "")).lower().endswith(".pdf"):
            if not m.get("pdf"):
                m["pdf"] = m["src"]
            src = self._pdf_crop(m, where)
            m["paste"], m["video"] = True, False
        else:
            src = (self.dir / m["src"]).resolve()
            if not src.exists():
                raise SystemExit(f"{where}: missing asset {m['src']}")
            m["video"] = src.suffix.lower() in VIDEO_EXT
        m["src"] = src
        if m["video"]:
            poster = m.get("poster")
            if poster:
                poster = (self.dir / poster).resolve()
            else:
                poster = self.work / (src.stem + ".poster.png")
                if not poster.exists():
                    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(src), "-frames:v", "1", str(poster)], check=True)
            m["poster"] = poster
        if m.get("round"):                                       # head shot cut to a circle
            m["src"] = self._round(src)
        with Image.open(m["poster"] if m["video"] else m["src"]) as im:
            pw, ph = im.size
            if m.get("trim") and not m.get("crop"):
                m["crop"] = _trim(im)
        l, t, r, b = m.get("crop") or (0, 0, 0, 0)
        m["px"] = (pw * (1 - l - r), ph * (1 - t - b))
        # a paste is rendered at 300 dpi from vector or the paper's own raster: never capped
        m["max_w"] = 1e9 if m["paste"] or m.get("qr") else float(m.get("upscale", MAX_UPSCALE)) * m["px"][0] / REF_DPI
        m["where"] = where
        return m

    def _round(self, src: Path) -> Path:
        out = self.work / f"round-{src.stem}-{_hash(src, src.stat().st_mtime)}.png"
        if not out.exists():
            with Image.open(src) as im:
                im = im.convert("RGBA")
                s = min(im.size)
                im = im.crop(((im.width - s) // 2, (im.height - s) // 2, (im.width + s) // 2, (im.height + s) // 2))
                mask = Image.new("L", (s, s), 0)
                ImageDraw.Draw(mask).ellipse((0, 0, s - 1, s - 1), fill=255)
                im.putalpha(mask)
                im.save(out)
        return out

    def place(self, name: str, m: dict, box: tuple, align="center") -> Item:
        r = fit(m["px"], box, align=align)
        if r[2] > m["max_w"] * 1.01 and not m["video"]:
            self.warn(m["where"], f"{Path(m['src']).name} is {m['px'][0]:.0f}px wide; capped at "
                                  f"{m.get('upscale', MAX_UPSCALE)}x ({m['max_w']:.1f} in) instead of {r[2]:.1f} in: paste it "
                                  f"from the paper PDF ({{\"pdf\": ..., \"page\": n, \"bbox\": [...]}}), supply a larger "
                                  f"export, or for a photo accept softness with \"upscale\": 3")
            r = fit(m["px"], box, (m["max_w"], 0), align)
        if m.get("words"):
            sizes = sorted(d - b for _, b, _, d, _ in m["words"])
            # word boxes span ascender to descender, about 1.1 x the font size
            pt = sizes[len(sizes) // 2] * r[3] * 72 / 1.1 if sizes else 99
            m["shown_pt"] = round(pt, 1)
            if pt < 9:
                self.warn(m["where"], f"the pasted figure's own text shows at ~{pt:.0f} pt: crop tighter, "
                                      f"or say what it shows and let the picture be")
            text = " ".join(w[4] for w in m["words"])
            junk = re.search(r"Paper ID|Submission #?\d+|\b(Figure|Fig\.|Table|TABLE)\s+([0-9]+|[IVX]+)[.:]", text)
            nums = [w for w in m["words"] if re.fullmatch(r"\d{3}", w[4]) and (w[0] < 0.06 or w[2] > 0.94)]
            if junk or len(nums) >= 3:
                self.warn(m["where"], f"the paste's bbox takes in "
                                      f"{repr(junk.group(0)) if junk else 'line numbers'} from the paper page: tighten the bbox "
                                      f"to the figure itself")
        return Item("media", name, r, m)

    def fill(self, s: str) -> str:
        """Footer placeholders: {venue} {short} {title} {presenter} {affil}; {n} {N} later."""
        return re.sub(r"\{(venue|short|title|presenter|affil)\}", lambda mt: str(self.meta.get(mt.group(1), "")), s)


# ---------------------------------------------------------------- shared pieces

def _clear_of_logo(cx, text, box, ins, st, pt, autofit) -> tuple:
    """A template title slot under our corner logo: (x, w, pt) that keep the title's words off the
    logo. The slot keeps its full width when the words (as wrapped there, centred or aligned as the
    slot sets them) end left of the logo; else, when the template shrinks titles that do not fit
    (normAutofit on its title), one step smaller (90 %, as PowerPoint's first autofit step) if
    that clears the logo without more lines; else only the logo's side of the slot is cut back."""
    x, y, w, h = box
    l, r = ins
    lw, lh = _logo_sizes([cx.logo], 0.55)[0]
    lx = SW - MARGIN * 0.6 - lw
    ly0 = 0.2 + (0.55 - lh) / 2
    lim = lx - 0.12                                 # the words end at least this far left
    if not (y < ly0 + lh and y + h > ly0) or x + w - r <= lim:
        return x, w, pt
    bold, font, al = st["title_bold"], st["title_font"], st["title_align"]

    def reach(pt_, w_=w):
        lines = wrap(text, pt_, w_ - l - r, bold, font)
        wd = max(width_in(ln, pt_, bold, font) for ln in lines) / WRAP_SAFETY
        end = (x + w_ / 2 + wd / 2 if al == "center" else x + w_ - r if al == "right" else x + l + wd)
        return len(lines), end, wd

    n, end, wd = reach(pt)
    if end <= lim:
        return x, w, pt
    if autofit:
        pt2 = round(pt * 0.9)
        n2, end2, _ = reach(pt2)
        if end2 <= lim and n2 <= n:
            return x, w, pt2
    if al == "center":
        # cut the logo's side only as far as the words need: a centred line moves left by the
        # least that clears the logo
        w2 = 2 * (lim - wd / 2 - x)
        n2, end2, _ = reach(pt, w2)
        if w2 < w and n2 <= n and end2 <= lim + 1e-3:
            return x, w2, pt
    wc = w - (x + w - r - lim)
    # would the renderer really set the cut title on more lines than the full slot? Measured as the
    # renderer sets it (rendered_lines), not with the wrapping margin: a title that the margin
    # wraps but the renderer keeps on one line stays at full size, like the deck's other titles
    if autofit and (rendered_lines(text, pt, wc - l - r, bold, font)
                    > rendered_lines(text, pt, w - l - r, bold, font)):
        # the cut alone would wrap the title: the template's autofit step together with the cut
        # keeps its lines (a one-line title next to the logo at 90 %)
        pt2 = round(pt * 0.9)
        wd2 = reach(pt2)[2]
        for w3 in ([2 * (lim - wd2 / 2 - x)] if al == "center" else []) + [wc]:
            n3, end3, _ = reach(pt2, w3)
            if w3 <= w and n3 <= n and end3 <= lim + 1e-3:
                return x, w3, pt2
    return x, wc, pt


def _tpl_title_item(cx, name, text, box, st, pt_key, which) -> Item:
    """A title in the template's own slot (its title placeholder, or its drawn title box): wrapped at
    the slot's width less its insets, at the slot's size; the box grows when the title wraps further
    than the slot holds. Drawn by template.Base.put_title, which keeps the slot's formatting."""
    x, y, w, h = box
    spec = cx.tpl.cover if which == "title" else cx.tpl.content
    l, t, r, b = (spec.get("title") or {}).get("insets", (0.1, 0.05, 0.1, 0.05))
    pt = st[pt_key]
    if which == "content" and cx.logo:             # our corner logo (the template has none): keep clear of it
        x, w, pt = _clear_of_logo(cx, plain(text), (x, y, w, h), (l, r), st, pt,
                                  bool((spec.get("title") or {}).get("autofit")))
    it = text_item(name, plain(text), x + l, y + t, w - l - r, pt, bold=st["title_bold"], font=st["title_font"],
                   color="title_color", align=st["title_align"])
    if pt != st[pt_key]:
        it.data["tpl_pt"] = pt
    need = it.box[3] + t + b
    # the box grows the way the slot is anchored: a bottom-anchored title grows upward
    anchor = (spec.get("title") or {}).get("anchor", "t")
    grow = max(0.0, need - h)
    y -= grow if anchor == "b" else grow / 2 if anchor == "ctr" else 0
    it.box = (x, y, w, h + grow)
    it.data["tpl"] = which
    if need > h + 0.05 and which == "content":
        cx.warn(f"slide title {plain(text)[:40]!r}", f"wraps past the template's title slot ({need:.2f} in for "
                                                    f"{h:.2f} in) and may run into its chrome: shorten the title")
    return it


def _title(s, st, items, cx) -> float:
    """Short title (and optional subtitle) if the slide has one; returns the y where content starts."""
    if not s.get("title"):
        top = cx.top_bare if not st["title_bar"] else TOP
        # the corner logo sits in the top-right corner: a slide without a title starts under it
        return max(top, 0.2 + 0.55 + 0.1) if cx.logo else top
    if cx.tpl is not None:
        box = cx.tpl.content.get("title_box")
        if box:
            it = _tpl_title_item(cx, "title", s["title"], box, st, "title_pt", "content")
        else:                       # a template with chrome but no title slot: our title under its chrome
            it = text_item("title", s["title"], MARGIN, cx.top, SW - 2 * MARGIN, st["title_pt"], bold=st["title_bold"],
                           font=st["title_font"], color="title_color", align=st["title_align"])
        items.append(it)
        y = max(cx.top, it.box[1] + it.box[3] + 0.2)
        if s.get("subtitle"):
            sub = text_item("subtitle", s["subtitle"], MARGIN, y - 0.05, SW - 2 * MARGIN, st["sub_pt"], color="muted")
            items.append(sub)
            y = sub.box[1] + sub.box[3] + 0.15
        return y
    if st["title_bar"]:
        it = text_item("title", s["title"], MARGIN * 0.6, 0.12, SW - 2 * MARGIN - cx.logo_w, st["title_pt"],
                       color="title_bar_text", align=st["title_align"], font=st["title_font"])
        items.append(it)
        # content starts under the bar, never on it
        y = bar_h(it) + 0.2
    else:
        w = SW - 2 * MARGIN - cx.logo_w
        x0 = MARGIN
        if st["title_align"] == "center" and cx.logo_w:
            # a centred title keeps the full width when its words end left of the logo; else it
            # narrows on both sides so that it stays centred on the page
            full = SW - 2 * MARGIN
            lines = wrap(s["title"], st["title_pt"], full, st["title_bold"], st["title_font"])
            wd = max(width_in(ln, st["title_pt"], st["title_bold"], st["title_font"]) for ln in lines) / WRAP_SAFETY
            lw_, _ = _logo_sizes([cx.logo], 0.55)[0]
            if len(lines) == 1 and SW / 2 + wd / 2 <= SW - MARGIN * 0.6 - lw_ - 0.12:
                w = full
            else:
                w, x0 = SW - 2 * MARGIN - 2 * cx.logo_w, MARGIN + cx.logo_w
        it = text_item("title", s["title"], x0, TOP, w,
                       st["title_pt"], bold=st["title_bold"], font=st["title_font"],
                       color="title_color" if st["title_color"] else "text", align=st["title_align"])
        items.append(it)
        y = TOP + it.box[3] + GAP
        if st["title_rule"]:
            items.append(Item("rule", "title_rule", (MARGIN, y - GAP / 2, SW - 2 * MARGIN, 0), {}))
            y += 0.08
    if s.get("subtitle"):
        sub = text_item("subtitle", s["subtitle"], MARGIN, y - 0.1, SW - 2 * MARGIN, st["sub_pt"],
                        color="title_color" if st["title_color"] else "muted")
        items.append(sub)
        y = sub.box[1] + sub.box[3] + 0.15
    return y


def bar_h(title: "Item | None") -> float:
    """Height of the title bar: BAR_H, or more when the title wraps to a second line."""
    return BAR_H if title is None else max(BAR_H, title.box[1] + title.box[3] + 0.12)


def _cite(s, st, items, cx, y_bottom) -> float:
    """Small citation / credit lines at the bottom, the way real decks credit borrowed figures
    ("RT-1: Brohan et al. 2022"); returns the new bottom of the content area."""
    lines = []
    for k in ("cite", "credit"):
        v = s.get(k)
        lines += [v] if isinstance(v, str) else list(v or [])
    lines += [m.get("credit") for m in _media_specs(s) if isinstance(m, dict) and m.get("credit")]
    if not lines:
        return y_bottom
    it = text_item("cite", lines, MARGIN, 0, SW - 2 * MARGIN - 1.2, st["cite_pt"], color="muted")
    it.box = (MARGIN, y_bottom - it.box[3], it.box[2], it.box[3])
    items.append(it)
    return y_bottom - it.box[3] - 0.1


def _media_specs(s) -> list:
    out = [s.get(k) for k in ("image", "video", "media") if s.get(k)]
    out += [x.get("media") or x.get("image") or x.get("video") for x in s.get("items", []) if isinstance(x, dict)]
    return [m for m in out if m]


def _one_media(s):
    return s.get("image") or s.get("video") or s.get("media")


def _authors_line(authors) -> str:
    if isinstance(authors, str):
        return authors
    out = []
    for a in authors:
        if isinstance(a, str):
            out.append(a)
        else:
            sup = ",".join(map(str, a.get("aff", []))) + a.get("mark", "")
            out.append(a["name"].replace(" ", "\u00a0") + (f"^{{{sup}}}" if sup else ""))
    return ", ".join(out)


def _affil_line(aff) -> str:
    if isinstance(aff, str):
        return aff
    return "    ".join(f"^{{{k + 1}}}{a}" for k, a in enumerate(aff)) if len(aff) > 1 else aff[0]


def _logo_sizes(ms, h) -> list[tuple]:
    """(w, h) per logo with about equal visual area: a round seal gets the full row height, a wide
    wordmark a lower one (equal heights make a wordmark dominate the seals)."""
    area = 1.6 * h * h
    out = []
    for m in ms:
        a = m["px"][0] / m["px"][1]
        hh = min(h, (area / a) ** 0.5)
        out.append((a * hh, hh))
    return out


def _logo_row(cx, specs, y, h, where, align="center", x0=None, gap=0.45, max_w=None) -> list:
    ms = [cx.media(_logo_spec(m), where) for m in specs]
    sz = _logo_sizes(ms, h)
    tot = sum(w for w, _ in sz) + gap * (len(sz) - 1)
    scale = min(1.0, (max_w or SW - 2 * MARGIN) / tot) if tot else 1
    sz, gap = [(w * scale, hh * scale) for w, hh in sz], gap * scale
    tot = sum(w for w, _ in sz) + gap * (len(sz) - 1)
    x = x0 if x0 is not None else (SW - tot) / 2 if align == "center" else MARGIN
    out = []
    H = max(hh for _, hh in sz)
    for k, (m, (w, hh)) in enumerate(zip(ms, sz)):
        out.append(Item("media", f"logo{k + 1}", (x, y + (H - hh) / 2, w, hh), m))
        x += w + gap
    return out


def _people(cx, st, people, y, h, where, prefix="head") -> list:
    """Head shots with a name under each, centred in a row."""
    out = []
    n = len(people)
    cw = min(1.9, (SW - 2 * MARGIN) / max(n, 1))
    x = (SW - cw * n) / 2
    for k, p in enumerate(people):
        m = cx.media({"src": p["image"], "round": True}, where)
        d = min(h, cw - 0.2)
        out.append(Item("media", f"{prefix}{k + 1}", (x + (cw - d) / 2, y, d, d), m))
        if p.get("name"):
            out.append(text_item(f"{prefix}{k + 1}_name", p["name"], x, y + d + 0.05, cw, st["cite_pt"] + 1, align="center"))
        x += cw
    return out


# ---------------------------------------------------------------- layouts
# Each returns the items of the slide. Coordinates in inches.

def lay_title(s, st, cx):
    """Title slide anatomy of real orals: institution logos top-left (or a row at the bottom), venue
    logo top-right, paper title, authors with affiliation marks, affiliations, presenter / venue /
    date line, optional head shots or teaser."""
    # identity fields were checked in build() (refused when missing, unless "anonymous": true)
    if cx.tpl is not None:
        return _lay_title_tpl(s, st, cx)
    items = []
    align = s.get("align", "center")
    x, w = (1.2, SW - 2.4) if align == "center" else (MARGIN + 0.2, SW - 2 * MARGIN - 1.5)
    logos_at = s.get("logos_at", "top" if s.get("venue_logo") or len(s.get("logos", [])) <= 3 else "bottom")
    top = TOP
    if s.get("logos") and logos_at == "top":
        items += _logo_row(cx, s["logos"], TOP, 0.65, "title logo", align="left", gap=0.35)
        top = TOP + 0.65 + 0.2
    if s.get("venue_logo"):
        m = cx.media(_logo_spec(s["venue_logo"]), "venue logo")
        lw, lh = _logo_sizes([m], 0.8)[0]
        items.append(Item("media", "venue_logo", (SW - MARGIN - lw, TOP, lw, lh), m))
        top = max(top, TOP + lh + 0.2)
    tcolor = "title_color" if st["title_color"] else "text"
    head = [text_item("paper_title", s["title"], x, 0, w, st["big_pt"], bold=st["title_bold"] or not st["title_font"],
                      align=align, color=tcolor, font=st["title_font"])]
    if s.get("authors"):
        head.append(text_item("authors", _authors_line(s["authors"]), x, 0, w, st["body_pt"] - 4, align=align))
    small = []
    if s.get("affiliations"):
        small.append(_affil_line(s["affiliations"]))
    if s.get("equal"):
        small.append(s["equal"])
    if small:
        head.append(text_item("affiliations", small, x, 0, w, st["small_pt"] + 2, color="muted", align=align))
    last = [v for v in (s.get("presenter"), s.get("venue"), s.get("date")) if v]
    if last:
        head.append(text_item("venue", "    ".join(last) if align == "left" else last, x, 0, w, st["small_pt"] + 2, align=align))
    bottom = SH - BOTTOM
    if s.get("logos") and logos_at == "bottom":
        bottom -= 0.75 + GAP
    people = s.get("headshots", [])
    if people:
        bottom -= 1.15 + 0.35 + GAP
    teaser = cx.media(s.get("image"), "title teaser")
    gaps = [0.3] + [0.12] * 5
    block = sum(i.box[3] for i in head) + sum(gaps[: len(head) - 1])
    y = top + 0.1 if teaser else top + max(0, (bottom - top - block) / 2) * 0.8
    for i, it in enumerate(head):
        it.box = (it.box[0], y, it.box[2], it.box[3])
        y += it.box[3] + (gaps[i] if i < len(gaps) else 0)
    items += head
    if teaser:
        items.append(cx.place("image", teaser, (MARGIN, y + GAP, SW - 2 * MARGIN, bottom - y - GAP)))
    if people:
        items += _people(cx, st, people, bottom + GAP, 1.15, "head shot")
    if s.get("logos") and logos_at == "bottom":
        items += _logo_row(cx, s["logos"], SH - BOTTOM - 0.75, 0.75, "title logo")
    return items


def _free(box, obst) -> bool:
    return not any(_inter_in(box, o) > 0.01 for o in obst)


def _lay_title_tpl(s, st, cx):
    """The title slide on the author's template: the paper title in the template's title slot (its
    size, colour, font), the authors / affiliations / venue under it in the same column and
    alignment, logos in a row at the foot of the free area, the venue logo in a free top corner."""
    cov = cx.tpl.cover
    l, t, r, b = cov["area"]
    obst = cov.get("obst", [])
    items = []
    align = st["title_align"]
    box = cov.get("title_box")
    if not box:
        box = (max(MARGIN, l + 0.3), max(t + 0.3, 1.6), min(SW - MARGIN, r - 0.3) - max(MARGIN, l + 0.3), 1.4)
    title = _tpl_title_item(cx, "paper_title", s["title"], box, st, "big_pt", "title")
    il, _, ir, _ = (cov.get("title") or {}).get("insets", (0.1, 0.05, 0.1, 0.05))
    x, w = box[0] + il, box[2] - il - ir
    # the column may run wider than the title slot, up to the free area
    if align == "left":
        w = max(w, min(r, SW) - 0.4 - x)
    head = []
    if s.get("authors"):
        head.append(text_item("authors", _authors_line(s["authors"]), x, 0, w, st["body_pt"] - 4, align=align))
    small = [v for v in ([_affil_line(s["affiliations"])] if s.get("affiliations") else []) + [s.get("equal")] if v]
    if small:
        head.append(text_item("affiliations", small, x, 0, w, st["small_pt"] + 2, color="muted", align=align))
    last = [v for v in (s.get("presenter"), s.get("venue"), s.get("date")) if v]
    if last:
        head.append(text_item("venue", "    ".join(last), x, 0, w, st["small_pt"] + 2, align=align))
    bottom = min(b, SH) - 0.35
    logos = s.get("logos") or []
    if logos:
        bottom -= 0.7 + GAP
    people = s.get("headshots", [])
    if people:
        bottom -= 1.15 + 0.35 + GAP
    teaser = cx.media(s.get("image"), "title teaser")
    gaps = [0.3] + [0.12] * 5
    rules = {}
    for r_ in cov.get("rules") or []:
        rules.setdefault(min(r_["after"], len(head) + 1), []).append(r_)
    fixed = title.box[3] + sum(i.box[3] for i in head) + sum(r_["h"] for rs in rules.values() for r_ in rs)
    spacing = sum(gaps[k_] for k_ in range(len(head)) if k_ + 1 not in rules) \
        + sum(r_["gap"] + r_["gap_after"] for rs in rules.values() for r_ in rs)
    y = title.box[1]
    over = y + fixed + spacing - bottom
    if over > 0:                    # move the whole block up, never above the free area
        y = max(t + 0.1, y - over)
    over = y + fixed + spacing - bottom
    if over > 0 and spacing > 0:    # then close up the spacing (to a third at most)
        f_ = max(1 / 3, 1 - over / spacing)
        gaps = [g_ * f_ for g_ in gaps]
        rules = {k_: [{**r_, "gap": r_["gap"] * f_, "gap_after": r_["gap_after"] * f_} for r_ in rs]
                 for k_, rs in rules.items()}
        over -= spacing * (1 - f_)
    if over > 0.01:
        cx.warn("title slide", "the title block runs into the logo row on the template's title slide: shorten the "
                               "title or the affiliations")
    title.box = (title.box[0], y, title.box[2], title.box[3])
    items.append(title)
    seq = [title] + head
    y += title.box[3]

    def put_rules(after, y):
        # a thin rule the template draws between two lines of its example text (a short gold rule
        # under the subtitle) goes between the same lines of ours, with the template's spacing
        for j_, r_ in enumerate(rules.get(after, [])):
            prev = seq[after - 1]
            ry = y + r_["gap"]
            rx = prev.box[0] + (prev.box[2] - r_["w"]) / 2 if align == "center" else prev.box[0] + r_["dx"]
            items.append(Item("tplshape", f"tpl_rule{after}{j_ + 1}", (rx, ry, r_["w"], r_["h"]),
                              {"k": r_["k"], "which": "title"}))
            y = ry + r_["h"] + r_["gap_after"]
        return y, bool(rules.get(after))

    y, ruled = put_rules(1, y)
    if not ruled:
        y += gaps[0]
        # a rule or band the template draws right under its title slot stays between title and authors
        for o in sorted(obst, key=lambda o: o[1]):
            if o[0] < x + w and o[0] + o[2] > x and title.box[1] < o[1] < y + 0.3 and o[3] < 1.0:
                y = max(y, o[1] + o[3] + 0.25)
    for i, it in enumerate(head):
        it.box = (it.box[0], y, it.box[2], it.box[3])
        y += it.box[3]
        y, ruled = put_rules(i + 2, y)
        if not ruled:
            y += gaps[i + 1]
    items += head
    if teaser:
        items.append(cx.place("image", teaser, (x, y + 0.1, min(r, SW) - 0.4 - x, bottom - y - 0.1)))
    if people:
        items += _people(cx, st, people, bottom + GAP, 1.15, "head shot")
    if logos:
        ly = min(b, SH) - 0.35 - 0.7
        lx = x if align == "left" else None
        row = _logo_row(cx, logos, ly, 0.7, "title logo", align="left" if align == "left" else "center", x0=lx,
                        max_w=min(r, SW) - 0.4 - (lx if lx is not None else max(l, 0) + 0.4))
        items += row
    if s.get("venue_logo"):
        m = cx.media(_logo_spec(s["venue_logo"]), "venue logo")
        lw, lh = _logo_sizes([m], 0.8)[0]
        spot = (min(r, SW) - MARGIN - lw, TOP, lw, lh)
        if not _free(spot, obst + [title.box]):
            spot = (spot[0], t + 0.1, lw, lh)
        items.append(Item("media", "venue_logo", spot, m))
    return items


def lay_figure(s, st, cx):
    items = []
    y0 = _title(s, st, items, cx)
    y1 = _cite(s, st, items, cx, cx.bottom)
    m = cx.media(_one_media(s), s["_where"])
    lines = s.get("lines", [])
    if len(lines) > 3:
        cx.warn(s["_where"], f"{len(lines)} lines under a figure; real figure slides carry 0-3 short lines")
    cap = text_item("caption", s["caption"], MARGIN, 0, SW - 2 * MARGIN, st["caption_pt"], color="muted",
                    align="center") if s.get("caption") else None
    wide = m["px"][0] / m["px"][1] > 2.2
    if s.get("side") in ("right", "left") and lines and wide:
        cx.warn(s["_where"], "a wide figure (aspect > 2.2) beside text would shrink to a band: the lines go under it")
    if s.get("side") in ("right", "left") and lines and not wide:
        tw = float(s.get("text_w", 4.4))
        tx = SW - MARGIN - tw if s["side"] == "right" else MARGIN
        bl = s.get("side_bullets", False)
        tl = [text_item(f"l{k + 1}", t, tx, 0, tw, st["body_pt"] if not s.get("small") else st["sub_pt"], bullets=bl)
              for k, t in enumerate(lines)]
        th = sum(t.box[3] for t in tl) + 0.25 * (len(tl) - 1)
        y = y0 + max(0, (y1 - y0 - th) / 2) * (0.5 if s.get("text_top") else 1)
        for t in tl:
            t.box = (t.box[0], y, t.box[2], t.box[3])
            y += t.box[3] + 0.25
        fx = MARGIN if s["side"] == "right" else MARGIN + tw + 0.4
        ch = cap.box[3] + 0.1 if cap else 0
        img = cx.place("image", m, (fx, y0, SW - 2 * MARGIN - tw - 0.4, y1 - y0 - ch))
        items.append(img)
        if cap:
            cap.box = (img.box[0], img.box[1] + img.box[3] + 0.1, img.box[2], cap.box[3])
            cap.data["align"] = "center"
            items.append(cap)
        return items + tl
    under_side = bool(s.get("side")) and wide
    tl = [text_item(f"l{k + 1}", t, MARGIN, 0, SW - 2 * MARGIN, st["body_pt"],
                    align="left" if under_side else s.get("align", "center"), bullets=under_side and s.get("side_bullets", False))
          for k, t in enumerate(lines)]
    th = sum(t.box[3] for t in tl) + 0.1 * max(0, len(tl) - 1) + (GAP if tl else 0) + (cap.box[3] + 0.1 if cap else 0)
    img = cx.place("image", m, (MARGIN, y0, SW - 2 * MARGIN, y1 - y0 - th))
    if y1 - y0 - th < 0.45 * (y1 - y0):
        cx.warn(s["_where"], "the figure gets under half of the content height: shorten the title or the lines")
    x, _, w, h = img.box
    if s.get("valign") == "top":
        img.box = (x, y0, w, h)
    else:                           # keep lines right under the figure: centre the group
        img.box = (x, y0 + (y1 - y0 - h - th) / 2, w, h)
    items.append(img)
    y = img.box[1] + img.box[3] + 0.1
    if cap:
        cap.box = (cap.box[0], y, cap.box[2], cap.box[3])
        items.append(cap)
        y += cap.box[3] + 0.1
    y += GAP - 0.1
    for t in tl:
        t.box = (t.box[0], y, t.box[2], t.box[3])
        y += t.box[3] + 0.1
    return items + tl


def lay_full(s, st, cx):
    items = []
    y1 = _cite(s, st, items, cx, SH)
    m = cx.media(_one_media(s), s["_where"])
    items.append(cx.place("image", m, (0, 0, SW, y1)))
    if s.get("overlay"):            # one line over the picture (dark box, white text), as in real video slides
        it = text_item("overlay", s["overlay"], 0.5, 0, SW - 1.0, st["body_pt"], color="title_bar_text",
                       align="center", fill="#000000")
        it.box = (it.box[0], SH - 0.6 - it.box[3], it.box[2], it.box[3])
        items.append(it)
    return items


def lay_pair(s, st, cx):
    items = []
    y0 = _title(s, st, items, cx)
    y1 = _cite(s, st, items, cx, cx.bottom)
    specs = s["items"]
    if len(specs) != 2:
        raise SystemExit(f"{s['_where']}: pair takes exactly two items (use grid for more)")
    ms = [cx.media(x.get("media") or x.get("image") or x.get("video"), s["_where"]) for x in specs]
    gap, W = 0.4, SW - 2 * MARGIN
    caps = [x.get("caption") for x in specs]
    labs = [x.get("label") for x in specs]
    pt = st["caption_pt"] if s.get("small_captions", True) else st["body_pt"]
    cap_h = max((text_item("c", c, 0, 0, (W - gap) / 2, pt).box[3] for c in caps if c), default=0)
    lab_h = text_h(1, pt) + 0.08 if any(labs) else 0
    H = y1 - y0 - (cap_h + 0.15 if cap_h else 0) - lab_h
    asp = [m["px"][0] / m["px"][1] for m in ms]
    # two wide items side by side fill only a band at the top: stack them when that shows more
    Hc = (y1 - y0 - 2 * ((cap_h + 0.12 if cap_h else 0) + lab_h) - gap) / 2
    hc = [min(Hc, W / a, (m["max_w"] / a) if not m["video"] else 1e9) for m, a in zip(ms, asp)]
    hr = min(H, (W - gap) / sum(asp))
    col = s.get("arrange") == "column" or (s.get("arrange") != "row" and
                                           sum(a * h * h for a, h in zip(asp, hc)) > 1.3 * sum(asp) * hr * hr)
    if col:
        y = y0 + max(0, (y1 - y0) - sum(hc) - gap - 2 * (lab_h + (cap_h + 0.12 if cap_h else 0))) / 2
        for k, (m, a, h, c, lb) in enumerate(zip(ms, asp, hc, caps, labs)):
            name = ("left", "right")[k]
            w = a * h
            x = MARGIN + (W - w) / 2
            if lb:
                items.append(text_item(f"{name}_label", lb, x, y, w, pt, align="center", bold=True))
                y += lab_h
            items.append(Item("media", name, (x, y, w, h), m))
            y += h + 0.12
            if c:
                it = text_item(f"{name}_caption", c, MARGIN, y, W, pt, align="center")
                items.append(it)
                y += it.box[3]
            y += gap
        return items
    cap = [m["max_w"] / a if not m["video"] else 1e9 for m, a in zip(ms, asp)]
    h0 = min(H, (W - gap) / sum(asp))              # one common height, no raster cap
    h = min(h0, *cap)
    if h < h0 * 0.99:
        cx.warn(s["_where"], "a pair image is a small raster; capped at 2x")
    # each picture as large as the row allows: a capped (small) raster stops at its cap and the
    # other one takes the width it leaves; at most PAIR_RATIO between the two heights unless the
    # shorter one is at its cap (a near-square screenshot beside a photo strip may stand taller
    # when one common height would leave much of the slide empty)
    R_ = 1.0 if s.get("heights") == "equal" or h0 >= 0.7 * H else PAIR_RATIO
    best = (asp[0] * h * h + asp[1] * h * h, [h, h])
    steps = 120
    for i in range(1, steps + 1):
        a0 = min(H, cap[0]) * i / steps
        a1 = min(H, cap[1], (W - gap - asp[0] * a0) / asp[1])
        if a1 <= 0:
            continue
        lo, hi = (0, 1) if a0 <= a1 else (1, 0)
        hh = [a0, a1]
        if hh[hi] > R_ * hh[lo] + 1e-6 and hh[lo] < cap[lo] * 0.99:
            hh[hi] = R_ * hh[lo]
        area = asp[0] * hh[0] ** 2 + asp[1] * hh[1] ** 2
        if area > best[0] + 1e-6:
            best = (area, hh)
    hs = best[1]
    hmax = max(hs)
    ws = [a * hh for a, hh in zip(asp, hs)]
    x = MARGIN + (W - sum(ws) - gap) / 2
    # the block (labels, pictures, captions) sits in the middle of the content area, so any empty
    # height is shared above and below, not left at the bottom
    top = y0 + lab_h + max(0, (H - hmax) / 2)
    for k, (m, w, hh, c, lb) in enumerate(zip(ms, ws, hs, caps, labs)):
        name = ("left", "right")[k]
        # pictures of unequal height hang from one line, the two labels on one line right above
        # them; a caption stays under its own picture (pinned under the taller one it would float
        # far below the shorter picture)
        items.append(Item("media", name, (x, top, w, hh), m))
        if lb:
            items.append(text_item(f"{name}_label", lb, x, top - lab_h, w, pt, align="center", bold=True))
        if c:
            cw = max(w, 3.0)
            cxp = min(max(MARGIN, x + w / 2 - cw / 2), SW - MARGIN - cw)
            items.append(text_item(f"{name}_caption", c, cxp, top + hh + 0.12, cw, pt, align="center"))
        x += w + gap
    return items


def lay_grid(s, st, cx):
    """3-8 stills or clips in rows (task overview, rollout grid, qualitative comparison), each with an
    optional label above ("SDXL", "Ours") and caption below ("0/6")."""
    items = []
    y0 = _title(s, st, items, cx)
    y1 = _cite(s, st, items, cx, cx.bottom)
    specs = s["items"]
    if not 2 <= len(specs) <= 12:
        raise SystemExit(f"{s['_where']}: grid takes 2-12 items")
    ms = [cx.media(x.get("media") or x.get("image") or x.get("video"), s["_where"]) for x in specs]
    caps, labs = [x.get("caption") for x in specs], [x.get("label") for x in specs]
    pt = st["caption_pt"]
    W, H, gap = SW - 2 * MARGIN, y1 - y0, float(s.get("gap", 0.15))
    # the lines under the grid take their room first, so they stay on the slide and off the footer
    line_its = [text_item(f"l{k + 1}", t, MARGIN, 0, W, st["body_pt"], align="center") for k, t in enumerate(s.get("lines") or [])]
    if line_its:
        H -= GAP + sum(it.box[3] + 0.1 for it in line_its)
    asp = sum(m["px"][0] / m["px"][1] for m in ms) / len(ms)
    # a label may wrap when the cells are narrow; its height is then reserved, not run into the picture
    lab_lines = lambda w: max((len(wrap(lb, pt, w + max(0.2, gap), bold=True)) for lb in labs if lb), default=0)
    # so is a caption's, row by row (the tallest caption of the row): a 3-line caption reserved one
    # line ran down over the pictures of the next row
    cap_lines = lambda w, cols: [max((len(wrap(c, pt, w)) for c in caps[r * cols:(r + 1) * cols] if c), default=0)
                                 for r in range(-(-len(ms) // cols))]
    cap_hs = lambda w, cols: [text_h(n, pt) + 0.08 if n else 0 for n in cap_lines(w, cols)]
    # a caption is as wide as its picture (+0.2 in); when pictures narrower than their column make
    # it wrap further, the columns spread to the full width and each caption takes its column
    # (else the shrinking pictures and the ever taller captions chase each other)
    def cap_w(iw, cw, cols):
        wide = cw + gap - 0.1
        if iw < cw - 1e-6 and cols > 1 and cap_lines(iw + 0.2, cols) != cap_lines(wide, cols):
            return wide, True
        return iw + 0.2, False
    # a row whose items carry no label (or caption) reserves no room for one
    per_row = lambda xs, cols: [any(xs[r * cols:(r + 1) * cols]) for r in range(-(-len(ms) // cols))]
    best = None
    for cols in ([int(s["cols"])] if s.get("cols") else range(1, len(ms) + 1)):
        rows = -(-len(ms) // cols)
        cw = (W - gap * (cols - 1)) / cols
        n_lab_rows = sum(per_row(labs, cols))
        n_lab = 1 if any(labs) else 0
        rc = [text_h(1, pt) + 0.08 if x else 0 for x in per_row(caps, cols)]
        for k_ in range(6):
            lab_h = text_h(n_lab, pt) + 0.05 if n_lab else 0
            ch = (H - n_lab_rows * lab_h - sum(rc) - gap * (rows - 1)) / rows
            if ch <= 0:
                break
            iw = min(cw, ch * asp)
            rc2 = cap_hs(cap_w(iw, cw, cols)[0], cols)
            if lab_lines(iw) <= n_lab and all(abs(a - b) < 1e-6 for a, b in zip(rc2, rc)):
                break
            n_lab = max(n_lab, lab_lines(iw))
            # the room the captions need at this picture width (more or less than reserved); the
            # last round only adds, so what is reserved always holds the words
            rc = rc2 if k_ < 4 else [max(a, b) for a, b in zip(rc, rc2)]
        else:
            lab_h = text_h(n_lab, pt) + 0.05 if n_lab else 0
            ch = (H - n_lab_rows * lab_h - sum(rc) - gap * (rows - 1)) / rows
            iw = min(cw, ch * asp)
        if ch <= 0:
            continue
        if best is None or iw > best[0] + 1e-6:
            best = (iw, cols, rows, cw, ch, lab_h, rc)
    if best is None:
        raise SystemExit(f"{s['_where']}: grid: the labels and captions leave no room for the pictures "
                         f"(shorten them, or use fewer rows)")
    iw, cols, rows, cw, ch, lab_h, rc = best
    ih = iw / asp
    row_lab = [lab_h if x else 0 for x in per_row(labs, cols)]
    row_cap = rc
    capw, spread = cap_w(iw, cw, cols)
    pitch = cw + gap if spread else iw + gap
    tot_h = rows * ih + sum(row_lab) + sum(row_cap) + gap * (rows - 1)
    tot_w = cols * iw + gap * (cols - 1)
    yy = y0 + max(0, (H - tot_h) / 2) * 0.5
    row_y = [yy + sum(row_lab[:r + 1]) + sum(row_cap[:r]) + r * (ih + gap) for r in range(rows)]
    for k, (m, c, lb) in enumerate(zip(ms, caps, labs)):
        r, q = divmod(k, cols)
        n_row = min(cols, len(ms) - r * cols)
        xr = (SW - (n_row * pitch - gap)) / 2 + (pitch - gap - iw) / 2
        cell = (xr + q * pitch, row_y[r], iw, ih)
        img = Item("media", f"g{k + 1}", fit(m["px"], cell), m)
        items.append(img)
        if lb:
            lw = iw + max(0.2, gap)
            lab = text_item(f"g{k + 1}_label", lb, cell[0] + iw / 2 - lw / 2, 0, lw, pt, align="center", bold=True)
            lab.box = (lab.box[0], cell[1] - lab.box[3] - 0.05, lab.box[2], lab.box[3])
            items.append(lab)
        if c:
            items.append(text_item(f"g{k + 1}_caption", c, cell[0] + iw / 2 - capw / 2, cell[1] + ih + 0.06, capw, pt,
                                   align="center"))
    _ = tot_w
    y = yy + tot_h + GAP
    for it in line_its:
        it.box = (it.box[0], y, it.box[2], it.box[3])
        items.append(it)
        y += it.box[3] + 0.1
    return items


def lay_statement(s, st, cx):
    it = text_item("statement", s["text"], 1.6, 0, SW - 3.2, st["big_pt"], align=s.get("align", "center"))
    it.box = (it.box[0], _mid(cx, it.box[3]), it.box[2], it.box[3])
    return [it]


def lay_section(s, st, cx):
    it = text_item("section", s.get("text") or s.get("title"), 1.2, 0, SW - 2.4, st["big_pt"], bold=st["title_bold"],
                   align="center", color="title_color" if st["title_color"] else "text", font=st["title_font"])
    it.box = (it.box[0], _mid(cx, it.box[3]), it.box[2], it.box[3])
    return [it]


def _mid(cx, h) -> float:
    """y of a block of height h in the middle of the page (of the free area on a template)."""
    if cx.tpl is not None:
        return cx.top_bare + max(0, (cx.bottom - cx.top_bare - h) / 2)
    return (SH - h) / 2 - 0.2


def lay_outline(s, st, cx):
    """Talk outline; with "current" (0-based) it is the recurring section slide: the current part
    in the text colour, the others greyed."""
    items = []
    s = {**s, "title": s.get("title", "Outline")}
    y = _title(s, st, items, cx) + 0.3
    cur = s.get("current")
    its = [text_item(f"o{k + 1}", t, MARGIN + 0.6, 0, SW - 2 * MARGIN - 1.2, st["body_pt"] + 4, bullets=True,
                     bold=cur == k, color="text" if cur is None or cur == k else "dim")
           for k, t in enumerate(s["items"])]
    gaps = _stack_gaps(cx, s["_where"], [it.box[3] for it in its], [0.3] * len(its), cx.bottom - y, "outline items")
    for it, g in zip(its, gaps):
        it.box = (it.box[0], y, it.box[2], it.box[3])
        items.append(it)
        y += it.box[3] + g
    return items


def lay_number(s, st, cx):
    items = []
    y0 = _title(s, st, items, cx)
    ns = s["numbers"]
    if not 1 <= len(ns) <= 3:
        raise SystemExit(f"{s['_where']}: number takes one to three numbers")
    W = SW - 2 * MARGIN
    cw = W / len(ns)
    cols = []
    for k, n in enumerate(ns):
        v = text_item(f"n{k + 1}", n["value"], MARGIN + k * cw, 0, cw - 0.3, st["number_pt"], bold=True, color="accent", align="center")
        lab = text_item(f"n{k + 1}_label", n.get("label", ""), MARGIN + k * cw, 0, cw - 0.3, st["body_pt"], align="center") if n.get("label") else None
        cols.append((v, lab))
    hh = max(v.box[3] + (lab.box[3] + 0.1 if lab else 0) for v, lab in cols)
    y = y0 + (cx.bottom - y0 - hh) / 2 - (0.3 if s.get("title") else 0.2)
    for v, lab in cols:
        v.box = (v.box[0], y, v.box[2], v.box[3])
        items.append(v)
        if lab:
            lab.box = (lab.box[0], y + v.box[3] + 0.1, lab.box[2], lab.box[3])
            items.append(lab)
    return items


def _bullet_tree(bl) -> list[tuple[str, int, str]]:
    """[(name, level, text)]: a string is a bullet; a list right after a bullet holds its sub-bullets;
    {"text", "sub"} also works."""
    out, k = [], 0
    for b in bl:
        if isinstance(b, list):
            for j, sb in enumerate(b):
                out.append((f"b{k}_{j + 1}", 1, sb))
        elif isinstance(b, dict):
            k += 1
            out.append((f"b{k}", 0, b["text"]))
            out += [(f"b{k}_{j + 1}", 1, sb) for j, sb in enumerate(b.get("sub", []))]
        else:
            k += 1
            out.append((f"b{k}", 0, b))
    return out


def _stack_gaps(cx, where, heights, gaps, room, what) -> list:
    """Gaps under each of a stack of text boxes laid by their measured heights: the given ones
    when the stack fits the room (the content area left free by the title, the template's chrome
    and the citation), else closed up to 40 % of them; a stack still too tall is a build defect
    (split the slide), never text run over the footer."""
    need = lambda gs: sum(heights) + sum(gs[:-1])
    if not heights or need(gaps) <= room + 0.01:
        return gaps
    for f in (0.8, 0.6, 0.4):
        gs = [g * f for g in gaps]
        if need(gs) <= room + 0.01:
            return gs
    gs = [g * 0.4 for g in gaps]
    cx.defect(where, f"{what} do not fit the content area",
              f"{len(heights)} {what} take {need(gs):.2f} in with their gaps closed up, and the content area under the "
              f"title has {room:.2f} in down to the footer / the template's chrome", "split the slide or cut text")
    return gs


def lay_bullets(s, st, cx):
    items = []
    y0 = _title(s, st, items, cx)
    y1 = _cite(s, st, items, cx, cx.bottom)
    tree = _bullet_tree(s["bullets"])
    if sum(lv == 0 for _, lv, _ in tree) > 6:
        cx.warn(s["_where"], f"{len(tree)} bullets; keep six or fewer top-level ones")
    m = cx.media(_one_media(s), s["_where"])
    W = SW - 2 * MARGIN
    at = s.get("image_at") or ("below" if m and m["px"][0] / m["px"][1] > 2.2 else "right")
    tw = W if not m or at == "below" else W * float(s.get("text_w", 0.45))
    tops = [text_item(name, b, MARGIN, 0, tw, st["body_pt"] if lv == 0 else st["sub_pt"], bullets=True, level=lv)
            for name, lv, b in tree]
    gaps = _stack_gaps(cx, s["_where"], [it.box[3] for it in tops], [0.2 if lv == 0 else 0.08 for _, lv, _ in tree],
                       y1 - y0, "bullets")
    y = y0
    for it, g in zip(tops, gaps):
        it.box = (it.box[0], y, it.box[2], it.box[3])
        items.append(it)
        y += it.box[3] + g
    if m and at == "below":
        items.append(cx.place("image", m, (MARGIN, y + 0.1, W, y1 - y - 0.1)))
        if y1 - y < 0.4 * (y1 - y0):
            cx.warn(s["_where"], "the image under the bullets gets under 40% of the height: fewer bullets or its own slide")
    elif m:
        items.append(cx.place("image", m, (MARGIN + tw + 0.4, y0, W - tw - 0.4, y1 - y0)))
    return items


def _table_size(rows, pt, W, col_w=None) -> tuple[list, list]:
    """Column widths at a readable size: the text keeps its size and long cells (mostly headers)
    wrap, so columns get narrower; first every long header goes to two lines (the widest saving
    first), only then to three. Every cell is measured bold, since a highlight sets it bold.
    Returns the wrapped rows and the widths (their sum may still exceed W: too many columns)."""
    rows = [list(r) for r in rows]
    ncol = len(rows[0])
    colw = lambda j: max(width_in(ln, pt, True) for r in rows if j < len(r) for ln in r[j].split("\n")) + 0.4
    minw = lambda j: max(width_in(wd, pt, True) for r in rows if j < len(r) for wd in r[j].split()) + 0.4 \
        if any(j < len(r) and r[j].split() for r in rows) else 0.4
    cws = [colw(j) for j in range(ncol)]
    fixed = set()
    for j, c in enumerate(col_w or []):
        if c:
            cws[j] = float(c)
            fixed.add(j)

    def two(j):
        """Narrowest width at which every cell of column j takes at most two lines."""
        lo, hi = minw(j), colw(j)
        for _ in range(12):
            mid = (lo + hi) / 2
            if all(len(wrap(ln, pt, mid - 0.4 + 0.01, True)) <= 2 for r in rows if j < len(r) for ln in r[j].split("\n")):
                hi = mid
            else:
                lo = mid
        return hi

    def rewrap(j, target):
        for r in rows:
            if j < len(r):
                r[j] = "\n".join(ln2 for ln in r[j].split("\n") for ln2 in wrap(ln, pt, target - 0.4 + 0.01, True))

    floor2 = {j: two(j) for j in range(ncol)}
    for _ in range(8 * ncol):
        over = sum(cws) - W
        if over <= 0:
            break
        cand = [j for j in range(ncol) if j not in fixed and cws[j] > floor2[j] + 0.05]
        first = bool(cand)
        lim = floor2 if first else {j: minw(j) for j in range(ncol)}
        if not first:
            cand = [j for j in range(ncol) if j not in fixed and cws[j] > lim[j] + 0.05]
        if not cand:
            break
        j = max(cand, key=lambda q: cws[q] - lim[q])
        # second pass: at most halve a column per step, then move on
        rewrap(j, max(floor2[j], cws[j] - over) if first else max(lim[j], cws[j] - over, (cws[j] - 0.4) / 2 + 0.5))
        new = colw(j)
        if new >= cws[j] - 0.01:
            if first:
                floor2[j] = cws[j]          # no gain: leave this column alone in the first pass
            else:
                fixed.add(j)
        cws[j] = new
    return rows, cws


def _hard_wrap(text: str, pt: float, width: float) -> list[str]:
    """wrap(), then lines still wider than width broken between characters."""
    out = []
    for ln in wrap(text, pt, width, True):
        while ln and width_in(ln, pt, True) > width * WRAP_SAFETY and len(ln) > 1:
            k = len(ln) - 1
            while k > 1 and width_in(ln[:k], pt, True) > width * WRAP_SAFETY:
                k -= 1
            out.append(ln[:k])
            ln = ln[k:]
        out.append(ln)
    return out


def lay_table(s, st, cx):
    items = []
    y0 = _title(s, st, items, cx)
    y1 = _cite(s, st, items, cx, cx.bottom)
    rows = [[str(c) for c in r] for r in s["rows"]]
    groups = s.get("groups")
    if len(rows) > 7:
        cx.warn(s["_where"], f"table has {len(rows) - 1} data rows; real decks show ~4-6, or paste the paper's table as a figure")
    W = SW - 2 * MARGIN
    # readable size first: the text keeps its size and long cells (mostly headers) wrap, so the
    # columns get narrower; a table that is still too wide needs fewer columns
    pt = int(s.get("pt", st["table_pt"]))
    if pt < 14:
        cx.warn(s["_where"], f"table set at {pt} pt; slides read at 16-20 pt: show fewer rows or columns instead")
    ncol = len(rows[0])
    src = rows
    col_w = s.get("col_w")
    W0 = _DEFAULT_GEOM[0] - 2 * _DEFAULT_GEOM[2]
    narrow = cx.tpl is not None and W < W0 - 0.3
    if narrow and col_w:
        # column widths in inches were set for the default page: the template's narrower one scales them
        col_w = [c * W / W0 if c else c for c in col_w]
    rows, cws = _table_size(src, pt, W, col_w)
    # a small table (a few columns and rows) is set at body size rather than left as a small
    # block in the middle of an empty slide
    if "pt" not in s and pt < st["body_pt"]:
        r2, c2 = _table_size(src, st["body_pt"], W, col_w)
        h2 = sum(text_h(max(len(c.split("\n")) for c in r), st["body_pt"]) + 0.18 for r in r2)
        if sum(c2) <= W and max(len(c.split("\n")) for r in r2 for c in r) <= 2 and h2 <= 0.6 * (y1 - y0) \
                and sum(cws) < 0.6 * W:
            rows, cws, pt = r2, c2, st["body_pt"]
    if sum(cws) > W + 0.01 and narrow and "pt" not in s:
        # the author's template leaves a narrower page (4:3, side strips) than the one the sizes are
        # set for: step down to 16 pt, the smallest size slides still read at, before calling the
        # table too wide; the build says so
        for p2 in range(pt - 1, 15, -1):
            r2, c2 = _table_size(src, p2, W, col_w)
            if sum(c2) <= W + 0.01:
                cx.warn(s["_where"], f"table set at {p2} pt instead of {pt} pt: the template's content area is "
                                     f"{W:.1f} in wide (set the table's pt to choose)")
                rows, cws, pt = r2, c2, p2
                break
    if sum(cws) > W + 0.01:
        if narrow and "pt" not in s and pt > 16:
            rows, cws, pt = *_table_size(src, 16, W, col_w), 16
        cx.defect(s["_where"], "table too wide at a readable size",
                  f"{ncol} columns need {sum(cws):.1f} in at {pt} pt (slide has {W:.1f} in)",
                  "drop columns, or split the table over two slides; do not shrink the text")
        # drawn at the largest size that fits (the gate fails the slide all the same), so the page
        # does not show words broken inside; only a table too wide even at 10 pt is squeezed
        for p2 in range(pt - 1, 9, -1):
            r2, c2 = _table_size(src, p2, W, col_w)
            if sum(c2) <= W + 0.01:
                rows, cws, pt = r2, c2, p2
                break
    if sum(cws) > W + 0.01:
        f = W / sum(cws)
        cws = [c * f for c in cws]
        # the squeezed columns wrap further, inside words where a word is wider than its column (as
        # the renderer breaks it): row heights (and the lines under the table) follow
        rows = [[("\n".join(l2 for ln in c.split("\n") for l2 in _hard_wrap(ln, pt, cws[j] - 0.4 + 0.01))
                  if j < len(cws) else c) for j, c in enumerate(r)] for r in rows]
    nl = [max(len(c.split("\n")) for c in r) for r in rows]
    rhs = [text_h(n, pt) + 0.18 for n in nl]
    if groups:
        rhs = [text_h(1, pt) + 0.12] + rhs
    tw, th = sum(cws), sum(rhs)
    lines = [text_item(f"l{k + 1}", t, MARGIN, 0, W, st["caption_pt"], align="center")
             for k, t in enumerate(s.get("lines") or [])]
    lh = sum(it.box[3] + 0.08 for it in lines) + (GAP - 0.08 if lines else 0)
    y = y0 + max(0, (y1 - y0 - th) / 2) * (0.4 if s.get("valign") == "top" else 0.85)
    if y + th + lh > y1:            # a tall table moves up so its lines stay on the page
        y = max(y0, y1 - th - lh)
    items.append(Item("table", "table", ((SW - tw) / 2, y, tw, th),
                      {"rows": rows, "cws": cws, "rhs": rhs, "pt": pt, "groups": groups,
                       "highlight": s.get("highlight") or {}}))
    yy = y + th + GAP
    for it in lines:
        it.box = (it.box[0], yy, it.box[2], it.box[3])
        items.append(it)
        yy += it.box[3] + 0.08
    return items


def table_names(it: Item) -> set:
    rows = it.data["rows"]
    return ({f"row{i}" for i in range(len(rows))} | {f"col{j}" for j in range(len(rows[0]))}
            | {f"cell{i}_{j}" for i in range(len(rows)) for j in range(len(rows[0]))})


def lay_closing(s, st, cx):
    """Real endings: "Thank you!" / "Questions?", then the QR code(s) and the link / poster / email
    lines as one group, side by side and centred (icml2026-oral-71077, iclr2024-oral-19778), head
    shots or logos in a row under it. Takeaways belong on their own slide before it. Without any of
    these (an anonymous talk) the thanks line sits alone in the middle of the slide."""
    items = []
    s = {**s, "title": s.get("title", "Thank you!")}
    qrs = s.get("qr", [])
    blocks = []
    for key, size in (("lines", st["body_pt"]), ("poster", st["body_pt"]), ("links", st["body_pt"] - 4),
                      ("email", st["body_pt"] - 4)):
        vals = s.get(key) or []
        vals = [vals] if isinstance(vals, str) else vals
        for k, t in enumerate(vals):
            blocks.append((f"{key[:-1] if key.endswith('s') else key}{k + 1}", t, size, key))
    bottom = SH - BOTTOM if cx.tpl is None else cx.bottom
    if s.get("logos"):
        items += _logo_row(cx, s["logos"], bottom - 0.7, 0.7, "closing logo")
        bottom -= 0.7 + GAP
    if s.get("headshots"):
        items += _people(cx, st, s["headshots"], bottom - 1.45, 1.1, "head shot")
        bottom -= 1.5
    if not qrs and not blocks and not s.get("image"):
        it = text_item("title", s["title"], 1.2, 0, SW - 2.4, st["big_pt"], bold=st["title_bold"], align="center",
                       color="title_color" if st["title_color"] else "text", font=st["title_font"])
        it.box = (it.box[0], (min(bottom, SH) - it.box[3]) / 2 - 0.3 if cx.tpl is None else
                  cx.top_bare + max(0, (bottom - cx.top_bare - it.box[3]) / 2), it.box[2], it.box[3])
        return [it] + items
    y0 = _title(s, st, items, cx) + 0.2
    q = 1.8 if len(qrs) <= 3 else 1.4
    qr_w = len(qrs) * q + 0.4 * max(0, len(qrs) - 1)
    room = SW - 2 * MARGIN - (qr_w + 0.6 if qrs else 0)
    tw = min(room, max([width_in(t, size, False) + 0.15 for _, t, size, _ in blocks] or [0]))
    texts = []
    th = 0
    prev = None
    for name, t, size, key in blocks:
        if prev and prev != key:
            th += 0.15
        it = text_item(name, t, 0, 0, tw, size, color="accent" if key == "links" else "text")
        texts.append((it, th))
        th += it.box[3] + 0.12
        prev = key
    qr_h = q + (text_h(1, st["small_pt"] + 2) + 0.1 if any(isinstance(x, dict) and x.get("label") for x in qrs) else 0) if qrs else 0
    img = cx.media(s.get("image"), s["_where"]) if s.get("image") else None
    gh = max(qr_h, th)
    gw = (qr_w + (0.6 if texts else 0) if qrs else 0) + (tw if texts else 0)
    if img:
        ih = min(bottom - y0 - 0.2, max(gh, 2.2))
        iw = min(img["px"][0] / img["px"][1] * ih, SW - 2 * MARGIN - gw - 0.6)
        ih = iw * img["px"][1] / img["px"][0]
        gw += iw + 0.6
        gh = max(gh, ih)
    x = (SW - gw) / 2
    y = y0 + max(0, (bottom - y0 - gh) / 2 - 0.2)
    if img:
        items.append(Item("media", "image", (x, y + (gh - ih) / 2, iw, ih), img))
        x += iw + 0.6
    if qrs:
        qy = y + (gh - qr_h) / 2
        for k, spec in enumerate(qrs):
            m = cx.media(spec, s["_where"])
            items.append(Item("media", f"qr{k + 1}", (x, qy, q, q), m))
            if isinstance(spec, dict) and spec.get("label"):
                items.append(text_item(f"qr{k + 1}_label", spec["label"], x - 0.3, qy + q + 0.08, q + 0.6, st["small_pt"] + 2,
                                       color="accent", bold=True, align="center"))
            x += q + 0.4
        x += 0.2
    ty = y + (gh - th + 0.12) / 2
    for it, dy in texts:
        it.box = (x, ty + dy, it.box[2], it.box[3])
        items.append(it)
    return items


def lay_diagram(s, st, cx):
    """A diagram drawn for the talk (see diagram.py), with optional bullets or lines above it (or
    beside it with "text_at": "left"), a caption under it and a citation."""
    from . import diagram
    items = []
    y0 = _title(s, st, items, cx)
    y1 = _cite(s, st, items, cx, cx.bottom)
    W = SW - 2 * MARGIN
    x0 = MARGIN
    tree = _bullet_tree(s.get("bullets", []))
    lines = s.get("lines", [])
    side = s.get("text_at") == "left" and (tree or lines)
    tw = W * float(s.get("text_w", 0.35)) if side else W
    y = y0
    for name, lv, b in tree:
        it = text_item(name, b, MARGIN, y, tw, st["sub_pt"] if lv == 0 else st["small_pt"] + 2, bullets=True, level=lv)
        items.append(it)
        y += it.box[3] + (0.12 if lv == 0 else 0.05)
    for k, t in enumerate(lines):
        it = text_item(f"l{k + 1}", t, MARGIN, y, tw, st["sub_pt"])
        items.append(it)
        y += it.box[3] + 0.1
    if side:
        x0, W, y = MARGIN + tw + 0.4, W - tw - 0.4, y0
    elif tree or lines:
        y += 0.15
    cap = None
    if s.get("caption"):
        cap = text_item("caption", s["caption"], x0, 0, W, st["caption_pt"], color="muted", align="center")
        y1 -= cap.box[3] + 0.1
    items += diagram.lay_diagram(s, st, cx, (x0 + 0.1, y + 0.1, W - 0.2, y1 - y - 0.15), sys.modules[__name__])
    if cap:
        cap.box = (cap.box[0], y1 + 0.1, cap.box[2], cap.box[3])
        items.append(cap)
    return items


LAYOUTS = {"title": lay_title, "figure": lay_figure, "video": lay_figure, "full": lay_full, "pair": lay_pair,
           "grid": lay_grid, "statement": lay_statement, "section": lay_section, "outline": lay_outline,
           "number": lay_number, "bullets": lay_bullets, "table": lay_table, "closing": lay_closing,
           "diagram": lay_diagram}
NO_CHROME = {"title", "full"}


# ---------------------------------------------------------------- steps

def states(s: dict) -> list[dict]:
    """Visual states of one slide: base + one per step.
    show: names hidden until that step (or drawn as faint ghosts with "reveal": "ghost").
    spotlight: dim all but these (that step only). highlight: these names (or a table row / column /
    cell) in the accent colour, that step only, so a highlight moves from state to state.
    mark, swap, recolor: from that step on (cumulative).
    Each state also records what changed, for the gate's check on emphasis-only builds."""
    steps = s.get("steps", [])
    lst = lambda v: [v] if isinstance(v, (str, dict)) else list(v or [])
    hidden = {n for st in steps for n in lst(st.get("show"))}
    marks = list(s.get("marks", []))
    swap: dict = {}
    recolor: dict = {}
    base = {"hidden": set(hidden), "focus": None, "marks": list(marks), "swap": {}, "recolor": {},
            "highlight": set(), "table_hl": None, "notes": s.get("notes", ""), "change": [], "emph_only": False}
    out = [base]
    prev_hl = None
    for st in steps:
        hidden -= set(lst(st.get("show")))
        hidden |= set(lst(st.get("hide")))
        new_marks = lst(st.get("mark"))
        # a veil lasts one state (like spotlight), so it can move from row to row; boxes and arrows stay
        veils = [mk for mk in new_marks if mk.get("veil")]
        marks += [mk for mk in new_marks if not mk.get("veil")]
        swap.update(st.get("swap") or {})
        recolor.update(st.get("recolor") or {})
        hl = st.get("highlight")
        table_hl = hl if isinstance(hl, dict) else None
        hl_names = set() if table_hl or not hl else set(lst(hl))
        change = [k for k in ("show", "hide", "spotlight", "swap", "recolor", "highlight", "mark") if st.get(k)]
        boxes = all(("box" in mk or "cells" in mk or "find" in mk) and not mk.get("veil") for mk in new_marks)
        emph = bool(change) and set(change) <= {"mark", "highlight"} and boxes
        # a highlight that moves to another element is a build that walks through the content;
        # one that appears on an otherwise unchanged slide is emphasis only
        hl_key = json.dumps(hl, sort_keys=True, default=str) if hl else None
        moved = "highlight" in change and prev_hl is not None and hl_key != prev_hl and "mark" not in change
        prev_hl = hl_key or prev_hl
        out.append({"hidden": set(hidden), "focus": set(lst(st.get("spotlight"))) or None,
                    "marks": list(marks) + veils, "swap": dict(swap), "recolor": dict(recolor), "highlight": hl_names,
                    "table_hl": table_hl, "notes": st.get("notes", ""), "change": change,
                    "emph_only": emph and not moved})
    return out


def swapped(cx, items, swap: dict, where: str) -> list:
    """A step that replaces a picture in place (the same scene before / after a box is drawn, a
    second rollout): the new media is fitted into the old one's box, centred. On a diagram node
    the value is a new label (a string) or {"text", "image", "color", "icon"}."""
    if not swap:
        return items
    out = []
    for it in items:
        if it.name in swap and it.kind == "media":
            m = cx.media(swap[it.name], where)
            out.append(Item("media", it.name, fit(m["px"], it.box), m))
        elif it.name in swap and it.kind == "shape":
            v = swap[it.name]
            v = {"text": v} if isinstance(v, str) else dict(v)
            d = dict(it.data)
            if "text" in v:
                d["text"] = v["text"]
            if "image" in v:
                d["media"] = cx.media(v["image"], where)
                if d["shape"] not in ("round", "box"):
                    d["shape"] = "image"
            if "icon" in v:
                d["icon"], d["shape"] = v["icon"], "icon"
            if "color" in v:
                from .diagram import colors
                d["fc"], d["lc"] = colors(v["color"], d.get("extra"))
                d["color_name"] = v["color"]
            out.append(Item("shape", it.name, it.box, d))
        elif it.kind == "text" and it.name in swap and isinstance(swap[it.name], str):
            out.append(Item("text", it.name, it.box, {**it.data, "paras": [swap[it.name]]}))
        else:
            out.append(it)
    return out


def _table_rect(tbl: Item, cells) -> tuple:
    r0, c0, r1, c1 = cells
    d = tbl.data
    off = 1 if d["groups"] else 0
    x = tbl.box[0] + sum(d["cws"][:c0])
    y = tbl.box[1] + sum(d["rhs"][: r0 + off])
    return (x, y, sum(d["cws"][c0:c1 + 1]), sum(d["rhs"][r0 + off:r1 + off + 1]))


def _inter_in(a, b) -> float:
    """Overlap area of two (x, y, w, h) rects, in square inches."""
    w = min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0])
    h = min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1])
    return max(0, w) * max(0, h)


def _gap(a, b) -> float:
    """Distance between two (x, y, w, h) rects (0 when they touch or overlap)."""
    dx = max(0, a[0] - (b[0] + b[2]), b[0] - (a[0] + a[2]))
    dy = max(0, a[1] - (b[1] + b[3]), b[1] - (a[1] + a[3]))
    return (dx * dx + dy * dy) ** 0.5


def _text_lines(words) -> list[list]:
    """Words of a paste (fractions) grouped into text lines, top to bottom."""
    lines: list[list] = []
    for w in sorted(words, key=lambda w: ((w[1] + w[3]) / 2, w[0])):
        cy, h = (w[1] + w[3]) / 2, w[3] - w[1]
        if lines and abs(cy - lines[-1][0]) < 0.45 * h:
            lines[-1][1].append(w)
        else:
            lines.append([cy, [w]])
    return [sorted(ws) for _, ws in lines]


def _find_box(mk, tgt, where) -> tuple:
    """A box (fractions of the target media, or inches for a table) around the text "find":
    span "row" (default: the whole width, from half-way to the line above to half-way to the
    line below), "line" (the words of that line) or "word" (the matching words)."""
    q = re.sub(r"\s+", " ", str(mk["find"]).lower()).strip()
    span = mk.get("span", "row")
    if tgt.kind == "table":
        rows = tgt.data["rows"]
        for i, r in enumerate(rows):
            for j, c in enumerate(r):
                if q in re.sub(r"\s+", " ", c.lower()):
                    cells = (i, j, i, j) if span in ("word", "cell") else (i, 0, i, len(r) - 1)
                    return ("in", _table_rect(tgt, cells))
        raise SystemExit(f"{where}: mark find {mk['find']!r}: no table cell contains it")
    words = tgt.data.get("words")
    if not words:
        raise SystemExit(f"{where}: mark find {mk['find']!r} needs a paste from the paper PDF (its words) or a table")
    lines = _text_lines(words)
    for k, ln in enumerate(lines):
        text = " ".join(w[4] for w in ln).lower()
        if q not in text:
            continue
        top, bot = min(w[1] for w in ln), max(w[3] for w in ln)
        h = bot - top
        if span == "word":
            hit = [w for w in ln if any(t in w[4].lower() for t in q.split())]
            x0, x1 = min(w[0] for w in hit), max(w[2] for w in hit)
            return ("frac", (x0 - 0.006, top - 0.15 * h, x1 - x0 + 0.012, 1.3 * h))
        if span == "line":
            x0, x1 = min(w[0] for w in ln), max(w[2] for w in ln)
        else:
            x0, x1 = 0.004, 0.996
        # each edge sits half-way to the next line, but never through glyphs: when the lines overlap
        # in height (the other rows of a multirow table cell sit beside this one) the edge goes in
        # the strip between them that cuts neither, and when there is none that line joins the band.
        # A veil cut shows on any part of the glyphs, a box outline only through their core.
        f0, f1 = (0.1, 0.2) if mk.get("veil") else (0.25, 0.2)
        lim_top = lambda l: min(w[1] + f0 * (w[3] - w[1]) for w in l)      # an edge above this is clear
        lim_bot = lambda l: max(w[3] - f1 * (w[3] - w[1]) for w in l)      # an edge below this is clear
        lo = hi = k
        while True:
            band = lines[lo:hi + 1]
            top, bot = min(w[1] for l in band for w in l), max(w[3] for l in band for w in l)
            a = max((lim_bot(l) for l in lines[:lo]), default=-1.0)
            b = min(lim_top(l) for l in band)
            a2 = max(lim_bot(l) for l in band)
            b2 = min((lim_top(l) for l in lines[hi + 1:]), default=2.0)
            if a > b or a2 > b2:
                lo = min([i for i in range(lo) if lim_bot(lines[i]) > b], default=lo)
                hi = max([i for i in range(hi + 1, len(lines)) if lim_top(lines[i]) < a2], default=hi)
                continue
            up = max(w[3] for l in lines[:lo] for w in l) if lo > 0 else None
            dn = min(w[1] for l in lines[hi + 1:] for w in l) if hi + 1 < len(lines) else None
            y0 = min(max((up + top) / 2, a), b) if up is not None else min(max(0.0, top - 0.3 * h), b)
            y1 = max(min((bot + dn) / 2, b2), a2) if dn is not None else max(min(1.0, bot + 0.3 * h), a2)
            break
        return ("frac", (x0, y0, x1 - x0, y1 - y0))
    raise SystemExit(f"{where}: mark find {mk['find']!r}: not found in the words of the paste")


def _crossing(box, tgt, veil=False) -> list[str]:
    """Words of a paste that an edge of the box (inches) runs through: through the glyph core for an
    outline, through any part of the glyphs for a veil (half a word grey shows at once)."""
    words = tgt.data.get("words") or []
    rx, ry, rw, rh = tgt.box
    bx0, by0, bx1, by1 = box[0], box[1], box[0] + box[2], box[1] + box[3]
    hits = []
    for a, b, c, d, w in words:
        x0, x1 = rx + a * rw, rx + c * rw
        y0, y1 = ry + b * rh, ry + d * rh
        h = y1 - y0
        core = (y0 + 0.1 * h, y1 - 0.2 * h) if veil else (y0 + 0.25 * h, y1 - 0.2 * h)
        xov = min(x1, bx1) - max(x0, bx0) > 0.02
        yov = min(y1, by1) - max(y0, by0) > 0.02
        if xov and (core[0] < by0 < core[1] or core[0] < by1 < core[1]):
            hits.append(w)
        elif yov and (x0 + 0.02 < bx0 < x1 - 0.02 or x0 + 0.02 < bx1 < x1 - 0.02):
            hits.append(w)
    return hits


def _covers(rect, tgt) -> list[str]:
    words = tgt.data.get("words") or []
    rx, ry, rw, rh = tgt.box
    return [w for a, b, c, d, w in words
            if _inter_in(rect, (rx + a * rw, ry + b * rh, (c - a) * rw, (d - b) * rh)) > 0.002]


def mark_items(marks, items, st, where, cx=None) -> list[Item]:
    """Boxes, arrows and labels drawn on a media item (fractions of its placed rect), on table cells
    ("cells": [r0, c0, r1, c1], rows as in "rows"), around the text "find" of a paste or a table, or
    on the slide. A box edge running through the paste's text, or a label covering it, is a defect."""
    out = []
    medias = {i.name: i for i in items if i.kind in ("media", "table")}
    for k, mk in enumerate(marks):
        on = mk.get("on")
        if on == "slide":
            rx, ry, rw, rh = 0, 0, SW, SH
            tgt = None
        else:
            if "cells" in mk or ("find" in mk and not on and not any(i.data.get("words") for i in medias.values() if i.kind == "media")):
                tgt = medias.get(on) if on else next((i for i in medias.values() if i.kind == "table"), None)
            else:
                tgt = medias.get(on) if on else next((i for i in medias.values() if i.kind == "media"), None) \
                    or next(iter(medias.values()), None)
            if not tgt:
                raise SystemExit(f"{where}: mark needs a media item or table to sit on")
            rx, ry, rw, rh = tgt.box
        P = lambda fx, fy: (rx + fx * rw, ry + fy * rh)
        box = None
        if "cells" in mk:
            if tgt is None or tgt.kind != "table":
                raise SystemExit(f"{where}: a 'cells' mark needs a table")
            box = _table_rect(tgt, mk["cells"])
            box = (box[0] - 0.04, box[1] - 0.03, box[2] + 0.08, box[3] + 0.06)
        elif "find" in mk:
            unit, b = _find_box(mk, tgt, where)
            box = (b[0] - 0.04, b[1] - 0.03, b[2] + 0.08, b[3] + 0.06) if unit == "in" else (*P(b[0], b[1]), b[2] * rw, b[3] * rh)
        elif "box" in mk:
            x, y, w, h = mk["box"]
            box = (*P(x, y), w * rw, h * rh)
        if box:
            if mk.get("veil") and tgt is not None:
                # the rest of the picture under a pale veil, the boxed part left clear: how real decks
                # grey out the other rows of a pasted table or the other panels of a figure
                if tgt.kind != "media" or tgt.data.get("video"):
                    raise SystemExit(f"{where}: a veil mark greys out the rest of a picture; on a table use a "
                                     f"highlight step, on a video a box")
                out.append(Item("mark", f"mark{k + 1}_veil", box, {"shape": "veil", "target": tgt.box, "media": tgt.data}))
                if mk.get("outline"):
                    out.append(Item("mark", f"mark{k + 1}_box", box, {"shape": "box"}))
            else:
                out.append(Item("mark", f"mark{k + 1}_box", box, {"shape": "box"}))
            if cx is not None and tgt is not None and tgt.kind == "media":
                hit = _crossing(box, tgt, veil=bool(mk.get("veil")))
                if hit:
                    cx.defect(where, "mark crosses text", f"a box edge runs through the paste's text: {' '.join(hit[:6])}",
                              "place the box with \"find\": \"<text of the row>\" (it snaps between lines), or fix its y / h")
        if "arrow" in mk:
            x0, y0, x1, y1 = mk["arrow"]
            out.append(Item("mark", f"mark{k + 1}_arrow", (*P(x0, y0), *P(x1, y1)), {"shape": "arrow"}))
        if mk.get("label"):
            pt = st["caption_pt"] + 2
            lw = width_in(mk["label"], pt, True) + 0.2
            lh = text_h(1, pt) + 0.06
            if "at" in mk:
                lx, ly = P(*mk["at"])
            elif box:
                # first spot that keeps the label off the picture: next to the box (above, below,
                # right, left), then in the slide margin around the picture at the box's height or
                # column; otherwise on a tag on the picture where it covers none of its text
                cands = [(box[0], box[1] - lh - 0.04), (box[0], box[1] + box[3] + 0.04),
                         (box[0] + box[2] + 0.1, box[1] + box[3] / 2 - lh / 2), (box[0] - lw - 0.1, box[1] + box[3] / 2 - lh / 2)]
                if tgt is not None:
                    tx, ty, tw_, th_ = tgt.box
                    cands += [(tx + tw_ + 0.1, box[1] + box[3] / 2 - lh / 2), (tx - lw - 0.1, box[1] + box[3] / 2 - lh / 2),
                              (box[0], ty - lh - 0.06), (box[0], ty + th_ + 0.06)]
                ok = lambda c: 0.1 <= c[0] and c[0] + lw <= SW - 0.1 and cx_top(st) <= c[1] and c[1] + lh <= SH - 0.45 \
                    and not any(_inter_in((c[0], c[1], lw, lh), i.box) > 0.01 for i in items
                                if i.kind == "text" and i.name not in ("title",) and not i.name.startswith("mark"))
                off = lambda c: tgt is None or tgt.kind != "media" or _inter_in(
                    (c[0], c[1], lw, lh), tgt.box) < 0.05 * lw * lh
                clean = lambda c: tgt is None or tgt.kind != "media" or not _covers((c[0], c[1], lw, lh), tgt)
                # nearest spot wins: a label belongs next to its box, not in a far corner
                gap_to = lambda c: _gap((c[0], c[1], lw, lh), box)
                near = sorted((c for c in cands if ok(c)), key=gap_to)
                pick = next((c for c in near if off(c)), None)
                tag = next((c for c in near if clean(c)), None)
                if pick is None or (tag is not None and gap_to(pick) > 0.6 and gap_to(tag) < gap_to(pick)):
                    pick = tag
                if pick is None:
                    pick = near[0] if near else cands[0]
                if cx is not None and gap_to(pick) > 0.6:
                    cx.warn(where, f"mark label '{mk['label']}' lands {gap_to(pick):.1f} in from its box (no room next to "
                                   f"it): drop the label and say it, or give it \"at\"")
                lx, ly = pick
            else:
                lx, ly = P(*mk["arrow"][:2])
            lx = max(0.1, min(lx, SW - MARGIN - lw))
            on_media = tgt is not None and tgt.kind == "media" and \
                tgt.box[0] - 0.05 <= lx + lw / 2 <= tgt.box[0] + tgt.box[2] + 0.05 and \
                tgt.box[1] - 0.05 <= ly + lh / 2 <= tgt.box[1] + tgt.box[3] + 0.05
            if cx is not None and on_media and _covers((lx, ly, lw, lh), tgt):
                cx.defect(where, "mark label covers the figure's text",
                          f"label '{mk['label']}' sits on the paste over: {' '.join(_covers((lx, ly, lw, lh), tgt)[:6])}",
                          "drop the label (say it), or give it \"at\" in an empty part of the picture")
            # on a picture a label sits on a white tag so it reads; on the page it is plain accent text
            out.append(text_item(f"mark{k + 1}_label", mk["label"], lx, ly, lw, pt, bold=True, color="accent",
                                 fill=st["bg"] if on_media or mk.get("tag") else None, align="center"))
    return out


def cx_top(st) -> float:
    """Top of the area a mark label may use (under a title bar)."""
    return 0.1 + (BAR_H if st.get("title_bar") else 0)


# ---------------------------------------------------------------- drawing

def _rgb(h: str) -> RGBColor:
    return RGBColor.from_string(h.lstrip("#"))


_SUP = re.compile(r"(\^\{[^}]*\}|\^[0-9*†‡,]+)")


def _run(p, text, pt, bold, color, st, italic=False, font=None, accent=True):
    """Add runs to paragraph p; **x** becomes accent-coloured bold (bold in the run's own colour
    when accent is False: a dimmed or ghosted state); ^{1,2} or ^1 a superscript."""
    for k, part in enumerate(re.split(r"\*\*", text)):
        if not part:
            continue
        for piece in _SUP.split(part):
            if not piece:
                continue
            sup = bool(_SUP.fullmatch(piece))
            r = p.add_run()
            r.text = piece.lstrip("^").strip("{}") if sup else piece
            f = r.font
            f.size, f.name = Pt(pt), font or st["font"]
            f.bold = bold or (k % 2 == 1)
            f.italic = italic or None
            f.color.rgb = _rgb(st["accent"] if k % 2 == 1 and accent and color != st["dim"] else color)
            rpr = r._r.get_or_add_rPr()
            if sup:
                rpr.set("baseline", "30000")
            ea = rpr.find(qn("a:ea"))
            if ea is None:
                ea = etree.SubElement(rpr, qn("a:ea"))
            ea.set("typeface", st["font_cjk"])


def _color(st, key):
    return st.get(key) or st["text"] if key in ("title_color",) else st[key]


def draw_text(slide, it: Item, st, dim: bool):
    d = it.data
    x, y, w, h = it.box
    tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tb.name = it.name
    tf = tb.text_frame
    tf.word_wrap = True
    tf.auto_size = MSO_AUTO_SIZE.NONE
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    if d.get("fill"):
        tb.fill.solid()
        tb.fill.fore_color.rgb = _rgb(d["fill"])
        tf.margin_left = tf.margin_right = Inches(0.08)
    tf.vertical_anchor = {"top": MSO_ANCHOR.TOP, "middle": MSO_ANCHOR.MIDDLE}[d["anchor"]]
    color = st["dim"] if dim else _color(st, d["color"])
    for k, para in enumerate(d["paras"]):
        p = tf.paragraphs[0] if k == 0 else tf.add_paragraph()
        p.alignment = {"left": PP_ALIGN.LEFT, "center": PP_ALIGN.CENTER, "right": PP_ALIGN.RIGHT}[d["align"]]
        if k:
            p.space_before = Pt(0.1 * d["pt"] * 72 / 24)
        if d["bullets"]:
            ppr = p._p.get_or_add_pPr()
            lv = d.get("level", 0)
            ppr.set("marL", str(Inches(0.35 + 0.4 * lv)))
            ppr.set("indent", str(-Inches(0.35)))
            bf = etree.SubElement(ppr, qn("a:buFont"))
            bf.set("typeface", "Arial")
            etree.SubElement(ppr, qn("a:buChar")).set("char", "•" if lv == 0 else "–")
        _run(p, para, d["pt"], d["bold"], color, st, d.get("italic", False), d.get("font"),
             accent=not dim and d["color"] != "_ghost")
    return tb


def _dim_picture(pic_shape):
    blip = pic_shape._element.find(".//" + qn("a:blip"))
    if blip is not None:
        fx = etree.Element(qn("a:alphaModFix"))
        fx.set("amt", str(DIM_ALPHA * 1000))
        blip.insert(0, fx)                         # effects precede a:extLst


def draw_figure_text(slide, it: Item, st):
    """Measurement copy only: the words of a paper paste, as text behind the picture, grouped into
    lines, at their place and size (what a vector paste puts into a PDF's text layer)."""
    x, y, w, h = it.box
    m = it.data
    lines: dict = {}
    for a, b, c, d, word in m["words"]:
        key = round(b * 200)
        lines.setdefault(key, []).append((a, b, c, d, word))
    scale = h * 72 / m["bbox_pt"][1]               # points on the slide per point in the paper
    for k, ws in enumerate(lines.values()):
        ws.sort()
        a, b = ws[0][0], min(v[1] for v in ws)
        c, d = ws[-1][2], max(v[3] for v in ws)
        pt = max(4.0, (d - b) * m["bbox_pt"][1] * scale * 0.82)
        tb = slide.shapes.add_textbox(Inches(x + a * w), Inches(y + b * h), Inches(max(0.2, (c - a) * w * 1.3)), Inches(max(0.05, (d - b) * h)))
        tb.name = f"figtext_{it.name}_{k}"
        tf = tb.text_frame
        tf.word_wrap = False
        tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
        r = tf.paragraphs[0].add_run()
        r.text = " ".join(v[4] for v in ws)
        r.font.size, r.font.name = Pt(pt), "Arial"


def draw_media(slide, it: Item, dim: bool, st, measure_layer=False):
    m = it.data
    if measure_layer and m.get("words"):
        draw_figure_text(slide, it, st)
    x, y, w, h = (Inches(v) for v in it.box)
    if m["video"]:
        shp = slide.shapes.add_movie(str(m["src"]), x, y, w, h, poster_frame_image=str(m["poster"]), mime_type="video/mp4")
    else:
        shp = slide.shapes.add_picture(str(m["src"]), x, y, w, h)
    shp.name = it.name
    if m.get("crop") and not m["video"]:
        shp.crop_left, shp.crop_top, shp.crop_right, shp.crop_bottom = m["crop"]
    if m.get("border"):
        shp.line.color.rgb = _rgb(st["muted"])
        shp.line.width = Pt(0.75)
    if dim:
        _dim_picture(shp)


def _cell_border(cell, side: str, pt: float | None, color: str):
    tcPr = cell._tc.get_or_add_tcPr()
    ln = etree.SubElement(tcPr, qn(f"a:ln{side}"))
    if pt:
        ln.set("w", str(Pt(pt)))
        etree.SubElement(etree.SubElement(ln, qn("a:solidFill")), qn("a:srgbClr")).set("val", color.lstrip("#"))
    else:
        etree.SubElement(ln, qn("a:noFill"))


def draw_table(slide, it: Item, st, dim: bool, hidden: set, table_hl: dict | None = None, ghost: bool = False):
    d = it.data
    rows, cws, groups = d["rows"], d["cws"], d["groups"]
    off = 1 if groups else 0
    x, y, w, h = it.box
    # rows not revealed yet at the bottom are left out, so the closing rule sits under the last
    # visible row (as when a person builds the table row by row), not under an empty band
    if not ghost:
        last = max([i for i in range(len(rows)) if f"row{i}" not in hidden] or [0])
        rows = rows[:last + 1]
    rhs = d["rhs"][:len(rows) + off]
    gf = slide.shapes.add_table(len(rows) + off, len(cws), Inches(x), Inches(y), Inches(w), Inches(sum(rhs)))
    gf.name = it.name
    tbl = gf.table
    tblPr = tbl._tbl.tblPr
    for a in ("firstRow", "bandRow"):
        tblPr.set(a, "0")
    sid = tblPr.find(qn("a:tableStyleId"))
    if sid is not None:
        tblPr.remove(sid)
    for j, cw in enumerate(cws):
        tbl.columns[j].width = Inches(cw)
    for i, rh in enumerate(rhs):
        tbl.rows[i].height = Inches(rh)
    hl = table_hl or d["highlight"]
    ghost_c = None
    if ghost:
        from .diagram import mix
        ghost_c = mix(st["text"], st["bg"], 0.85)
    rule = st["dim"] if dim else st["text"]

    def style_cell(c, text, align, bold, color, top, bottom):
        c.fill.background()
        c.margin_left = c.margin_right = Inches(0.12)
        c.margin_top = c.margin_bottom = Inches(0.04)
        c.vertical_anchor = MSO_ANCHOR.MIDDLE
        tf = c.text_frame
        for k, ln in enumerate(text.split("\n")):
            p = tf.paragraphs[0] if k == 0 else tf.add_paragraph()
            p.alignment = align
            _run(p, ln, d["pt"], bold, color, st)
        _cell_border(c, "L", None, rule)
        _cell_border(c, "R", None, rule)
        _cell_border(c, "T", top, rule)
        _cell_border(c, "B", bottom, rule)
        tcPr = c._tc.get_or_add_tcPr()          # schema order: borders before the fill
        for f in tcPr.findall(qn("a:noFill")):
            tcPr.remove(f)
            tcPr.append(f)

    if groups:
        j = 0
        for label, span in groups:
            c = tbl.cell(0, j)
            if span > 1:
                c.merge(tbl.cell(0, j + span - 1))
            for q in range(j, j + span):
                cc = tbl.cell(0, q)
                style_cell(cc, label if q == j else "", PP_ALIGN.CENTER, True, rule if dim else st["text"], 1.5, None)
            if label:
                # the rule under a group label, trimmed at both ends like a paper's \cmidrule (a
                # merged cell's bottom border renders under its first column only in OnlyOffice)
                gx = x + sum(cws[:j]) + 0.08
                gy = y + rhs[0]
                ln = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(gx), Inches(gy),
                                                Inches(gx + sum(cws[j:j + span]) - 0.16), Inches(gy))
                ln.line.color.rgb = _rgb(rule)
                ln.line.width = Pt(0.75)
                ln.name = f"{it.name}_group{j}"
            j += span
    for i, r in enumerate(rows):
        for j in range(len(cws)):
            c = tbl.cell(i + off, j)
            on = hl.get("row") == i or hl.get("col") == j or list(hl.get("cell") or []) == [i, j]
            color = st["dim"] if dim else (st["accent"] if on and i > 0 else st["text"])
            gone = {f"row{i}", f"col{j}", f"cell{i}_{j}"} & hidden
            if gone and ghost:
                color, gone = ghost_c, False
            band = on and table_hl is not None and i > 0 and not dim
            text = "" if gone else (r[j] if j < len(r) else "")
            style_cell(c, text, PP_ALIGN.LEFT if j == 0 else PP_ALIGN.CENTER, i == 0 or (on and i > 0), color,
                       1.5 if (i == 0 and not groups) or i == 1 else None, 1.5 if i == len(rows) - 1 else None)
            if band:                        # a moving highlight: a pale band behind the row / column
                from .diagram import mix
                tcPr = c._tc.get_or_add_tcPr()
                for f in tcPr.findall(qn("a:noFill")):
                    tcPr.remove(f)
                sf = etree.SubElement(tcPr, qn("a:solidFill"))
                etree.SubElement(sf, qn("a:srgbClr")).set("val", mix(st["accent"], st["bg"], 0.76).lstrip("#"))


def draw_mark(slide, it: Item, st):
    if it.data["shape"] == "veil":
        bx, by, bw, bh = it.box
        # drawn as a person does it: the picture faded, and the part in the box cut from the same
        # picture at full strength on top (no semi-transparent overlay: renderers blend those grey)
        tx, ty, tw, th = it.data["target"]
        m = it.data["media"]
        bx0, by0 = max(bx, tx), max(by, ty)
        bx1, by1 = min(bx + bw, tx + tw), min(by + bh, ty + th)
        shp = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, *(Inches(v) for v in (tx, ty, tw, th)))
        shp.fill.solid()
        shp.fill.fore_color.rgb = _rgb(st["bg"])
        shp.line.fill.background()
        _unstyled(shp)
        shp.name = it.name
        faded = Item("media", it.name, (tx, ty, tw, th), m)
        draw_media(slide, faded, True, st)
        l, t, r, b = m.get("crop") or (0, 0, 0, 0)
        sx, sy = 1 - l - r, 1 - t - b
        fx0, fx1 = (bx0 - tx) / tw, (bx1 - tx) / tw
        fy0, fy1 = (by0 - ty) / th, (by1 - ty) / th
        piece = Item("media", it.name, (bx0, by0, bx1 - bx0, by1 - by0),
                     {**m, "crop": (l + fx0 * sx, t + fy0 * sy, r + (1 - fx1) * sx, b + (1 - fy1) * sy), "border": False})
        draw_media(slide, piece, False, st)
        return
    if it.data["shape"] == "box":
        x, y, w, h = (Inches(v) for v in it.box)
        shp = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, x, y, w, h)
        shp.fill.background()
        shp.line.color.rgb = _rgb(st["accent"])
        shp.line.width = Pt(3)
        shp.shadow.inherit = False
    else:
        x0, y0, x1, y1 = (Inches(v) for v in it.box)
        shp = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, x0, y0, x1, y1)
        shp.line.color.rgb = _rgb(st["accent"])
        shp.line.width = Pt(3)
        etree.SubElement(shp.line._get_or_add_ln(), qn("a:tailEnd")).set("type", "triangle")
    shp.name = it.name


def _unstyled(shp):
    """Drop an autoshape's theme style reference (p:style). Fill and line are set explicitly; the
    style's effectRef would otherwise give it the theme's shadow in OnlyOffice even under an
    empty effectLst (a grey hairline along the bottom edge)."""
    shp.shadow.inherit = False
    st = shp._element.find(qn("p:style"))
    if st is not None:
        shp._element.remove(st)


def _bar(slide, name, y, h, color):
    shp = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, Inches(y), Inches(SW), Inches(h))
    shp.fill.solid()
    shp.fill.fore_color.rgb = _rgb(color)
    shp.line.fill.background()
    shp.shadow.inherit = False
    shp.name = name


def draw_chrome(slide, st, cx, layout, page_no, n_total, title):
    """Template elements of a content slide: title bar, footer line or bar, page number, corner logo.
    page_no / n_total follow style.page_count (every page, or slides with builds sharing one).
    On a template, its own chrome comes first (drawn shapes copied from it, or its slide-number /
    footer placeholders); our pieces are drawn only where the template defines none."""
    if cx.base is not None:
        if layout == "full":
            return
        cx.base.chrome(slide, "title" if layout == "title" else "content", page_no, n_total,
                       titled=title is not None and bool(title.data.get("tpl")))
        if layout == "title":
            return
    elif layout in NO_CHROME:
        return
    if st["title_bar"] and title is not None:
        _bar(slide, "title_bar", 0, bar_h(title), st["title_bar"])
    fields = {"n": page_no, "N": n_total}
    fill = lambda s: cx.fill(s).replace("{n}", str(page_no)).replace("{N}", str(n_total))
    if st["footer_bar"]:
        _bar(slide, "footer_bar", SH - 0.34, 0.34, st["footer_bar"])
    if st["footer"]:
        color = "title_bar_text" if st["footer_bar"] else "muted"
        y = SH - 0.31 if st["footer_bar"] else SH - 0.38
        for pos, align, x in (("left", "left", MARGIN * 0.6), ("center", "center", SW / 2 - 3.5), ("right", "right", SW - MARGIN * 0.6 - 3.0)):
            v = st["footer"].get(pos)
            v = fill(v) if v else ""
            if v.strip(" |/-"):
                w = 7.0 if pos == "center" else 3.0
                draw_text(slide, text_item(f"footer_{pos}", v, x, y, w, st["cite_pt"] + 1, color=color, align=align,
                                           bold=bool(st["footer_bar"])), st, False)
    elif st["page_numbers"] and page_no:
        num = st["page_format"].format(**fields)
        x1 = SW - MARGIN                            # right end of the number
        if cx.tpl is not None:
            # a template without a number slot: our number keeps off its chrome (a lab name, a
            # logo in the corner), moving left past whatever it would land on
            tw = width_in(num, st["small_pt"] - 2) + 0.15
            for _ in range(8):
                hit = [o for o in cx.tpl.content.get("obst") or []
                       if o[0] < x1 and o[0] + o[2] > x1 - tw and o[1] < SH - 0.12 and o[1] + o[3] > SH - 0.42]
                if not hit:
                    break
                x1 = min(o[0] for o in hit) - 0.08
        draw_text(slide, text_item("page_number", num, x1 - 1.5, SH - 0.42, 1.5,
                                   st["small_pt"] - 2, color="muted", align="right"), st, False)
    if cx.logo:
        lw, lh = _logo_sizes([cx.logo], 0.55)[0]
        draw_media(slide, Item("media", "corner_logo", (SW - MARGIN * 0.6 - lw, 0.2 + (0.55 - lh) / 2, lw, lh), cx.logo), False, st)


def _names(it: Item) -> set:
    """The names an item answers to in steps: its own, its prefix before "_" (g1 for g1_label) and
    its parents (a diagram node's groups, a token's node)."""
    return {it.name, it.name.split("_", 1)[0]} | set(it.data.get("of") or [])


def draw_state(prs, items, state, st, cx, layout, page_no, n_total, measure_layer=False, ghost=False):
    from . import diagram
    if cx.base is not None:
        kind = "title" if layout == "title" else "content" if any(i.name == "title" and i.data.get("tpl") for i in items) \
            else "bare"
        slide = cx.base.new_slide(kind, chrome=layout != "full")
        if cx.tpl.kind == "slides" and layout != "full":
            cx.base.background(slide, "title" if layout == "title" else "content")
    else:
        slide = prs.slides.add_slide(prs.slide_layouts[6])        # blank
        bg = slide.background.fill
        bg.solid()
        bg.fore_color.rgb = _rgb(st["bg"])
    draw_chrome(slide, st, cx, layout, page_no, n_total, next((i for i in items if i.name == "title"), None))
    focus, hidden, hl = state["focus"], state["hidden"], state.get("highlight") or set()
    # an edge answers to its ends and to everything they answer to (a group that hides its nodes
    # hides the edges between them)
    owner = {it.name: _names(it) for it in items if it.kind == "shape"}
    recolor = state.get("recolor") or {}
    drawn: dict = {}
    for it in items + state["marks_items"]:
        nm = _names(it)
        ends = set(it.data.get("ends") or []) | set(it.data.get("edge_label") or [])
        is_hidden = bool(nm & hidden) or any(owner.get(e, {e}) & hidden for e in ends)
        if is_hidden and not ghost:
            continue
        lit = bool(nm & focus) or (bool(ends) and all(owner.get(e, {e}) & focus for e in ends)) if focus else True
        dim = bool(focus) and it.name not in ("title", "subtitle", "title_rule", "cite") and not it.name.startswith("mark") \
            and not lit
        mode = "ghost" if is_hidden else "dim" if dim else "hl" if (nm & hl) else "normal"
        if it.kind in ("shape", "edge") and (nm & set(recolor)):
            key = next(n for n in [it.name, *sorted(nm - {it.name})] if n in recolor)
            fc, lc = diagram.colors(recolor[key], it.data.get("extra"))
            it = Item(it.kind, it.name, it.box, {**it.data, "fc": fc, "lc": lc, "color_name": recolor[key]})
        if it.kind == "text" and it.data.get("tpl") and cx.base is not None and \
                cx.base.put_title(slide, it.data["tpl"], plain(it.data["paras"][0]), it.box, it.name,
                                  pt=it.data.get("tpl_pt")) is not None:
            continue
        if it.kind == "text":
            if mode == "ghost":
                it = Item("text", it.name, it.box, {**it.data, "color": "_ghost"})
                draw_text(slide, it, {**st, "_ghost": diagram.mix(st["text"], st["bg"], 0.85)}, False)
            elif mode == "hl":
                draw_text(slide, Item("text", it.name, it.box, {**it.data, "color": "accent"}), st, False)
            else:
                draw_text(slide, it, st, dim)
        elif it.kind == "media":
            draw_media(slide, it, mode in ("dim", "ghost"), st, measure_layer)
            pic = slide.shapes[-1]
            if mode == "ghost":
                diagram._alpha(pic, 12)
            if mode == "hl":
                pic.line.color.rgb = _rgb(st["accent"])
                pic.line.width = Pt(3)
        elif it.kind == "table":
            draw_table(slide, it, st, dim, hidden, state.get("table_hl"), ghost)
        elif it.kind == "shape":
            drawn[it.name] = diagram.draw_node(slide, it, st, mode, sys.modules[__name__])
        elif it.kind == "edge":
            diagram.draw_edge(slide, it, st, mode, drawn)
        elif it.kind == "tplshape":
            if cx.base is not None:
                cx.base.copy_shape(slide, it.data["which"], it.data["k"], it.box, it.name)
        elif it.kind == "rule":
            x, y, w, _ = it.box
            ln = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(x), Inches(y), Inches(x + w), Inches(y))
            ln.line.color.rgb = _rgb(st.get("title_color") or st["text"])
            ln.line.width = Pt(1.25)
            ln.name = it.name
        else:
            draw_mark(slide, it, st)
    for ph in list(slide.placeholders):                         # a template slot left empty
        if ph.has_text_frame and not ph.text_frame.text.strip():
            ph._element.getparent().remove(ph._element)
    if state["notes"]:
        slide.notes_slide.notes_text_frame.text = state["notes"]
    return slide


# ---------------------------------------------------------------- deck

def _style(sb: dict, tpl=None) -> dict:
    """STYLE < preset < the storyboard's style < what the author's template defines."""
    user = sb.get("style", {})
    preset = user.get("preset", "plain")
    if preset not in PRESETS:
        raise SystemExit(f"style.preset: one of {', '.join(PRESETS)}")
    st = {**STYLE, **PRESETS[preset], **user}
    if tpl is not None:
        from .diagram import mix
        st.update(tpl.style())
        st["muted"] = mix(st["text"], st["bg"], 0.4)
        st["dim"] = mix(st["text"], st["bg"], 0.75)
        if st.get("corner_logo") and tpl.content.get("has_logo"):
            tpl.warnings.append(f"style.corner_logo ({st['corner_logo']}) left out: the template carries its own logo")
            st["corner_logo"] = None
    return st


def _meta(sb: dict) -> dict:
    t = next((s for s in sb["slides"] if s.get("layout") == "title"), {})
    aff = t.get("affiliations")
    m = {"title": t.get("title", ""), "venue": t.get("venue", ""), "presenter": t.get("presenter", ""),
         "short": (t.get("title", "").split(":")[0] if ":" in t.get("title", "") else t.get("title", "")),
         "affil": aff if isinstance(aff, str) else (aff[0] if aff else "")}
    if not m["presenter"] and t.get("authors"):
        a = t["authors"]
        m["presenter"] = a.split(",")[0] if isinstance(a, str) else (a[0] if isinstance(a[0], str) else a[0]["name"])
    if sb.get("anonymous"):
        # an anonymous talk shows no names anywhere: the footer's {presenter} / {affil} stay empty
        m["presenter"] = m["affil"] = ""
    m.update(sb.get("meta", {}))
    return m


def _video_page(items) -> bool:
    """The page is about a video: a video takes at least 40 % of the slide."""
    return any(i.kind == "media" and i.data.get("video") and i.box[2] * i.box[3] >= 0.4 * SW * SH for i in items)


# template slots: TODO / TBD / XXX, "[...]", an empty "[ ]", and a bracketed description with no digits
# ("[project page]", "[Affiliation 1]" has a digit but also "Affiliation"); citations ("[12]",
# "[Brohan et al. 2022]") carry digits and special tokens ("[CLS]", "[MASK]") are one upper-case word
PLACEHOLDER = re.compile(r"\bTODO\d*\b|\bTBD\b|\bFIXME\b|\bX{3,}\b|\[[^\]]*(?:\.\.\.|…|TODO|TBD)[^\]]*\]|\[\s*\]"
                         r"|\[(?![^\]]*\bet al)(?=[^\]]*[a-z])[^\]\d]{3,40}\]"
                         r"|(?i:\[\s*(?:affiliation|author|name|venue|logo|link|url|email|poster|title|year|date)s?\b[^\]]*\])"
                         r"|(?i:lorem ipsum|\b(?:your|author|presenter|speaker)\s+name\b)|\bA\. Author\b")


_PATH_KEYS = {"src", "pdf", "image", "video", "poster", "media", "logos", "venue_logo", "corner_logo", "layout",
              "id", "from", "to", "on", "icon", "color", "colors", "shape", "preset", "_where"}


def _texts(v, key=None):
    """Every visible string in a storyboard value (file paths and ids left out)."""
    if key in _PATH_KEYS and not isinstance(v, (dict, list)):
        return
    if isinstance(v, str):
        yield v
    elif isinstance(v, dict):
        for k, x in v.items():
            yield from _texts(x, k)
    elif isinstance(v, list):
        for x in v:
            yield from _texts(x, key if key not in ("logos",) else key)


def identity(sb: dict) -> list[str]:
    """What the title and closing slides still need from the author. Identity is never invented and
    never left as a placeholder: a missing field is asked for, or the storyboard says "anonymous":
    true and the slides are laid out as real talks without logos or links are."""
    if sb.get("anonymous"):
        return []
    miss = []
    t = next((s for s in sb["slides"] if s.get("layout") == "title"), None)
    if t is None:
        miss.append("a title slide (layout: title)")
    else:
        au = t.get("authors")
        names = [au] if isinstance(au, str) else [a if isinstance(a, str) else a.get("name", "") for a in au or []]
        if not au or any(not n.strip() or re.search(r"anonym", n, re.I) for n in names):
            miss.append("author names (authors)")
        if not t.get("affiliations"):
            miss.append("affiliations")
        v = t.get("venue") or ""
        if not re.search(r"\b(19|20)\d\d\b", v):
            miss.append("venue and year (venue, e.g. 'CoRL 2025')")
        if not (t.get("logos") or t.get("venue_logo") or sb.get("style", {}).get("corner_logo")):
            miss.append("institution and / or venue logo files (logos, venue_logo)")
        for k in ("title", "authors", "affiliations", "presenter", "venue", "date", "equal"):
            for x in _texts(t.get(k)):
                if PLACEHOLDER.search(x):
                    miss.append(f"{k} (holds a placeholder: {x[:40]!r})")
                    break
    c = next((s for s in sb["slides"] if s.get("layout") == "closing"), None)
    if c is not None:
        if not any(c.get(k) for k in ("links", "qr", "poster", "email")):
            miss.append("closing slide: a project link, QR target, poster number or email (links, qr, poster, email)")
        for k in ("links", "qr", "poster", "email", "lines"):
            for x in _texts(c.get(k)):
                if PLACEHOLDER.search(x):
                    miss.append(f"closing {k} (holds a placeholder: {x[:40]!r})")
                    break
    return miss


def missing_assets(sb: dict, root: Path) -> list[str]:
    """Every file the storyboard names that is not there, listed at once before anything is built."""
    keys = {"src", "pdf", "image", "video", "poster", "media", "logos", "venue_logo", "corner_logo"}
    out = []

    def walk(v, key=None):
        if isinstance(v, dict):
            for k, x in v.items():
                walk(x, k)
        elif isinstance(v, list):
            for x in v:
                walk(x, key)
        elif isinstance(v, str) and key in keys and re.search(r"\.[A-Za-z0-9]{2,4}$", v) and not (root / v).exists():
            out.append(v)
    walk(sb)
    return sorted(set(out))


_DEFAULT_GEOM = (SW, SH, MARGIN)


_GENERIC = {"university", "universities", "institute", "institution", "college", "school", "department", "dept",
            "laboratory", "laboratories", "center", "centre", "technology", "technologies", "science", "sciences",
            "engineering", "national", "research", "academy", "state", "artificial", "intelligence", "computer",
            "computing", "robotics", "group", "company", "corporation", "limited", "with", "from", "and", "for", "the",
            "inc", "ltd", "lab", "labs", "of", "ai"}
# name parts that are also everyday English words (or start sentences and titles as such): on their
# own they are reported only as 'X et al.'
_COMMON_NAME_WORDS = {
    "will", "mark", "grace", "rose", "long", "young", "gray", "grey", "may", "june", "april", "august", "bill",
    "art", "rich", "guy", "max", "ray", "hope", "joy", "faith", "sky", "summer", "frank", "case", "chase", "hunter",
    "cooper", "wood", "woods", "stone", "page", "park", "king", "white", "brown", "green", "black", "bell", "hall",
    "ward", "field", "fields", "hill", "lane", "rice", "price", "cook", "baker", "miller", "smith", "carter", "turner",
    "head", "best", "free", "light", "song", "sun", "star", "wise", "bond", "low", "dean", "bush", "fox", "glass",
    "gold", "lake", "moon", "new", "north", "west", "east", "south", "post", "rock", "rain", "shore", "snow", "storm",
    "victor", "dawn", "eve", "iris", "ivy", "jade", "lily", "pearl", "robin", "ruby", "violet", "angel", "amber",
    "an", "ma", "he", "do", "go", "so", "no", "me", "we", "us", "it", "is", "in", "on", "at", "to", "of", "or",
    "as", "by", "up", "my", "be", "if", "la", "le", "de", "da", "di", "van", "von", "der", "den", "du", "mean",
    "point", "can", "man", "fan", "tan", "pan", "ban", "bin", "wing"}


_WORDS = None
_DICTS = ["/opt/onlyoffice/desktopeditors/dictionaries/en_US/en_US.dic", "/usr/share/hunspell/en_US.dic",
          "/usr/share/myspell/en_US.dic", "/usr/share/dict/words"]


def _english_word(w: str) -> bool:
    """w (a capitalised name part) is also an English word: in a lower-case entry of the English
    word list (OnlyOffice's hunspell dictionary, or the system's), also with an -s / -ed / -ing /
    -er ending ('Manning' from 'man'). Without a word list nothing counts as one."""
    global _WORDS
    if _WORDS is None:
        _WORDS = set()
        for f in [os.environ.get("OTK_WORDS", "")] + _DICTS:
            if f and Path(f).exists():
                for ln in Path(f).read_text(errors="ignore").splitlines():
                    e = ln.split("/")[0].strip()
                    if e and e[0].islower() and e.isalpha():
                        _WORDS.add(e)
                break
    w = w.lower()
    cands = {w}
    for suf in ("s", "es", "ed", "ing", "er", "ers"):
        if w.endswith(suf) and len(w) - len(suf) >= 2:
            b = w[:-len(suf)]
            cands |= {b, b + "e"}
            if len(b) >= 3 and b[-1] == b[-2]:
                cands.add(b[:-1])              # 'manning' -> 'man'
    return any(c in _WORDS for c in cands)


def _who(sb: dict) -> tuple[list[str], list[str]]:
    """Author names (every form the storyboard holds them in) and affiliations of the title slide."""
    t = next((s for s in sb["slides"] if s.get("layout") == "title"), {})
    au = t.get("authors") or []
    raw = [au] if isinstance(au, str) else [a if isinstance(a, str) else a.get("name", "") for a in au]
    names = [n for x in raw for n in re.split(r"\s*(?:,|;|\band\b|&)\s*", plain(x))]
    pres = t.get("presenter") or ""
    names.append(re.sub(r"^(?i:presenter|speaker|presented by)\s*:?\s*", "", plain(pres)))
    for c in sb["slides"]:
        names += [h.get("name", "") for h in c.get("headshots") or [] if isinstance(h, dict)]
    names += [(sb.get("meta") or {}).get("presenter") or ""]
    names = sorted({re.sub(r"[\s\u00a0]+", " ", re.sub(r"[*†‡\d^{}]+", "", n)).strip() for n in names} - {""})
    aff = t.get("affiliations") or []
    affs = [aff] if isinstance(aff, str) else list(aff)
    affs += [(sb.get("meta") or {}).get("affil") or ""]
    return names, sorted({plain(a).strip() for a in affs} - {""})


def _name_hits(names: list[str], affs: list[str]):
    """A test for text that still names an author or an institution: a full name (any spacing or
    case), a name word of 4+ letters in a URL or address, an affiliation or its distinctive words
    ('Tongji', 'Jiao Tong'; not 'University')."""
    pats = [re.compile(r"(?i)(?<![a-z])" + r"[\s\u00a0._-]*".join(map(re.escape, n.split())) + r"(?![a-z])") for n in names]
    url_toks = {w.lower() for n in names for w in re.split(r"[\s,.\-]+", n) if len(w) >= 4}
    toks = set()
    for a in affs:
        pats.append(re.compile(r"(?i)\b" + r"\s+".join(map(re.escape, a.split())) + r"\b"))
        words = [w for w in re.split(r"[^A-Za-z0-9]+", a) if w and w.lower() not in _GENERIC]
        toks |= {w.lower() for w in words if len(w) >= 4 and not w.isdigit()}
        # a pair of short words ('Jiao Tong') names the place as well as one long one
        for w1, w2 in zip(a.split(), a.split()[1:]):
            if w1.lower() not in _GENERIC and w2.lower() not in _GENERIC and len(w1) >= 3 and len(w2) >= 3:
                pats.append(re.compile(r"(?i)\b" + re.escape(w1) + r"\s*" + re.escape(w2) + r"\b"))

    # one part of a name on its own: 'Thanks to Carol', 'Zhang et al. 2024', 'Li and Ma 2024' (a
    # self-citation gives the authors away as well). Matched case-sensitively as a capitalised word
    # (any script: 'Émilie'). A part that is also an English word ('Hang the mug', 'Grant the
    # gripper', 'Manning the robot', and the commonest ones: 'Rose', 'Mark', 'Will') counts only where
    # an English word would not be capitalised: not at the start of a sentence or line, nor in a line
    # set in title case ('We thank Rose for the robot' is reported); a two-letter one ('He', 'Ma')
    # only in a citation ('X et al.', 'X 2024', 'X and Y 2024').
    parts = {p for n in names for p in n.split() if len(n.split()) >= 2 and p[:1].isupper()
             and re.fullmatch(r"[^\W\d_][\w'\-]*", p) and len(p.rstrip(".")) >= 2 and not p.endswith(".")}
    yr = r",?\s*\(?(?:19|20)\d\d\b"
    cite = r"(?=\s+et\s+al\b|" + yr + r"|\s+(?:and|&)\s+[^\W\d_][\w'\-]*" + yr + r")"
    part_pats = []                          # (pattern, only where a sentence does not start)
    for p in sorted(parts):
        word = _english_word(p) or p.lower() in _COMMON_NAME_WORDS
        if len(p) < 3 and word:
            part_pats.append((re.compile(r"(?<![\w-])" + re.escape(p) + cite), False))
        elif word or len(p) < 3:
            part_pats.append((re.compile(r"(?<![\w-])" + re.escape(p) + r"(?![\w-])"), True))
            part_pats.append((re.compile(r"(?<![\w-])" + re.escape(p) + cite), False))
        else:
            part_pats.append((re.compile(r"(?<![\w-])" + re.escape(p) + r"(?![\w-])"), False))
    # an institution's initials ('CMU' for Carnegie Mellon University, 'MIT'), as a capitalised word
    for a in affs:
        ws = [w for w in re.split(r"[^A-Za-z]+", a) if w and w.lower() not in ("of", "and", "for", "the", "at", "in", "de")]
        ini = "".join(w[0] for w in ws).upper()
        if len(ini) >= 3:
            part_pats.append((re.compile(r"(?<![\w-])" + re.escape(ini) + r"(?![\w-])"), False))
        for ab in re.findall(r"\(([A-Z][A-Za-z]{1,9})\)", a):  # 'Carnegie Mellon University (CMU)'
            part_pats.append((re.compile(r"(?<![\w-])" + re.escape(ab) + r"(?![\w-])"), False))
    # a sentence or line starts here (also after a bullet, a quote, a bracket or a dash)
    starts = lambda before: not before.rstrip() or before.rstrip()[-1] in ".!?:;\"“”‘'([•·-–—\n"

    def title_case(x: str, at: int) -> bool:
        """The line holding position at is set in title case ('Results on Long Horizons'): most of
        its other words of 4+ letters (not its first word nor the one at) are capitalised, so a
        capital says nothing about a name."""
        lo, hi = x.rfind("\n", 0, at) + 1, x.find("\n", at)
        ms = list(re.finditer(r"[^\W\d_][\w'\-]*", x[lo:hi if hi >= 0 else len(x)]))
        ws = [m.group(0) for k, m in enumerate(ms) if k and lo + m.start() != at and len(m.group(0)) >= 4]
        return bool(ws) and sum(w[0].isupper() for w in ws) >= 0.6 * len(ws)

    def hits(x: str) -> list[str]:
        out = []
        for pt_ in pats:
            out += [m.group(0) for m in pt_.finditer(x)]
        for pt_, mid in part_pats:
            out += [m.group(0) for m in pt_.finditer(x)
                    if not (mid and (starts(x[:m.start()]) or title_case(x, m.start())))]
        low = x.lower()
        words = set(re.split(r"[^a-z0-9]+", low))
        url = " " not in low.strip() and "." in low
        out += [tk for tk in sorted(toks | (url_toks if url else set())) if tk in words or (url and tk in low)]
        seen = []
        for h in out:                       # 'Tongji' inside 'Tongji University' is one hit
            if not any(h.lower() in o.lower() for o in seen):
                seen = [o for o in seen if o.lower() not in h.lower()] + [h]
        return seen
    return hits


def _anonymize(sb: dict) -> list[str]:
    """"anonymous": true removes names everywhere: the author line, affiliations, equal /
    corresponding marks, presenter, head shots and institution logos on the title slide, head shots,
    logos and email on the closing slide, and the footer's {presenter} / {affil}. Returns what was
    dropped, for a build warning, and the text still holding a name (on a slide or in the notes)."""
    names, affs = _who(sb)
    gone = []
    for s in sb["slides"]:
        keys = {"title": ("authors", "affiliations", "equal", "presenter", "headshots", "logos"),
                "closing": ("headshots", "logos", "email")}.get(s.get("layout"), ())
        for k in keys:
            if s.get(k):
                gone.append(f"{s['layout']}.{k}")
                s.pop(k)
    meta = sb.get("meta") or {}
    for k in ("presenter", "affil"):
        if meta.get(k):
            gone.append(f"meta.{k}")
            meta.pop(k)
    # a name left in a line, a caption or a link ('github.com/<name>/...') still gives the authors away
    hits = _name_hits(names, affs)
    left, notes = {}, {}
    # what the steps draw (a mark's label, a node's swapped label; not the element names they act
    # on nor what a 'find' looks for), and the footer: meta ('short' on every page) and its fields
    step_txt = lambda s: [{k2: v for k2, v in st_.items() if k2 not in
                           ("notes", "show", "hide", "highlight", "spotlight", "recolor", "find", "on")}
                          for st_ in s.get("steps", []) if isinstance(st_, dict)]
    shown = [(s, [{k2: v for k2, v in s.items() if k2 not in ("notes", "steps", "video_todo")}] + step_txt(s))
             for s in sb["slides"]]
    shown.append((None, [meta, (sb.get("style") or {}).get("footer") or {}]))
    for s, vals in shown:
        for x in _texts(vals):
            if re.fullmatch(r"\S+\.[A-Za-z0-9]{2,4}", x) and "/" in x:
                continue                    # a file path (a swapped picture)
            h = hits(x)
            if h:
                left[x] = h
    for k, s in enumerate(sb["slides"]):
        for x in [s.get("notes") or ""] + [st_.get("notes") or "" for st_ in s.get("steps", []) if isinstance(st_, dict)]:
            for h in hits(x):
                notes.setdefault(h, set()).add(k + 1)
    gone += [f"(still on a slide, names {', '.join(map(repr, h))}: {x[:50]!r})" for x, h in sorted(left.items())]
    if notes:
        gone.append("(speaker notes, which travel with the pptx, name " +
                    "; ".join(f"{h!r} on slide {', '.join(map(str, sorted(v)))}" for h, v in sorted(notes.items())) + ")")
    return gone


def _core(prs, sb: dict, cx):
    """Document properties: the paper title, the presenter as author (nobody on an anonymous talk);
    never python-pptx's own 'generated using python-pptx' / 'Steve Canny', nor a template's leftovers."""
    import datetime
    cp = prs.core_properties
    now = datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0, tzinfo=None)
    cp.title = cx.meta.get("title", "") or ""
    who = "" if sb.get("anonymous") else re.sub(r"^(?i:presenter|speaker)\s*:\s*", "", cx.meta.get("presenter", "") or "")
    cp.author = who
    cp.last_modified_by = who
    for k in ("subject", "keywords", "comments", "category", "content_status", "identifier", "language", "version"):
        try:
            setattr(cp, k, "")
        except (ValueError, TypeError):
            pass
    cp.revision = 1
    cp.created = cp.modified = now
    # app.xml: python-pptx ships a stale one (a Mac PowerPoint, 4:3, 0 slides) and a template's own
    # may carry its company or manager; written fresh with the counts of this deck
    n = len(prs.slides)
    notes = sum(1 for sl in prs.slides if sl.has_notes_slide)
    fmt = "Widescreen" if abs(SW / SH - 16 / 9) < 0.02 else "On-screen Show (4:3)" if abs(SW / SH - 4 / 3) < 0.02 \
        else "Custom"
    xml = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
           '<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/extended-properties" '
           'xmlns:vt="http://schemas.openxmlformats.org/officeDocument/2006/docPropsVTypes">'
           f'<TotalTime>0</TotalTime><Application>Microsoft Office PowerPoint</Application>'
           f'<PresentationFormat>{fmt}</PresentationFormat><Slides>{n}</Slides><Notes>{notes}</Notes>'
           '<HiddenSlides>0</HiddenSlides><MMClips>0</MMClips><ScaleCrop>false</ScaleCrop>'
           '<LinksUpToDate>false</LinksUpToDate><SharedDoc>false</SharedDoc><HyperlinksChanged>false</HyperlinksChanged>'
           '<AppVersion>16.0000</AppVersion></Properties>')
    for part in prs.part.package.iter_parts():
        if str(part.partname) == "/docProps/app.xml":
            part._blob = xml.encode("utf-8")


def build(talk_dir) -> dict:
    global SW, SH, MARGIN
    SW, SH, MARGIN = _DEFAULT_GEOM
    p = paths(talk_dir)
    sb = json.loads(p["storyboard"].read_text())
    dropped = _anonymize(sb) if sb.get("anonymous") else []
    gone = missing_assets(sb, p["dir"])
    tpath = sb.get("style", {}).get("template")
    if tpath and not (p["dir"] / tpath).exists():
        gone.append(tpath)
    if gone:
        raise SystemExit("missing asset files (ask the author for them, or fix the paths):\n  - " + "\n  - ".join(gone))
    miss = identity(sb)
    import datetime
    yr = datetime.date.today().year
    t0 = next((x for x in sb["slides"] if x.get("layout") == "title"), {})
    for y in re.findall(r"\b(20\d\d)\b", " ".join(_texts([t0.get("venue"), t0.get("date"), sb.get("meta", {}).get("venue")]))):
        # a venue in a later year than today is the planner's guess far more often than a real
        # acceptance (judges read 'CVPR 2027' as invented); the author confirms it explicitly
        if int(y) > yr + 1 or (int(y) > yr and not sb.get("venue_confirmed")):
            miss.append(f"the venue year: {y} is later than this year ({yr}); take it from the author (if the paper "
                        f"really is accepted there, set \"venue_confirmed\": true)")
    if miss:
        raise SystemExit("refusing to build: the deck's identity is incomplete. Ask the author for:\n  - "
                         + "\n  - ".join(miss)
                         + "\nNever invent these or leave placeholders. If the talk has no names, logos or links "
                           "(an anonymous submission), set \"anonymous\": true at the top of storyboard.json.")
    tpl = None
    if tpath:
        from .template import Template
        tpl = Template(p["dir"] / tpath)
        SW, SH = tpl.SW, tpl.SH
        l, _, r, _ = tpl.content["area"]
        tb = tpl.content.get("title_box")
        m = tb[0] + (tpl.content.get("title") or {}).get("insets", (0.1,))[0] if tb and tb[0] < 0.2 * SW else MARGIN
        MARGIN = min(1.2, max(0.4, m, l + 0.25, SW - r + 0.25))
    st = _style(sb, tpl)
    fam = _FONT_ALIAS.get(st["font"], st["font"])
    _FAMILY[0] = fam
    unknown = sorted({f for f in (st["font"], st.get("title_font")) if f and not known_font(f)})
    if unknown:
        print(f"warn: no metric file for {', '.join(unknown)}; boxes are sized by the wider of Arial and the "
              f"face fontconfig substitutes")
    cx = Ctx(p["dir"], st, _meta(sb), tpl)
    if dropped:
        cx.warn("anonymous", f"names dropped from the slides: {', '.join(dropped)} (an anonymous talk shows none)")
    if tpl is not None and sb.get("anonymous") and (tpl.content.get("has_logo") or tpl.content.get("footer_text")
                                                    or tpl.kind == "slides"):
        cx.warn("anonymous", "the template's own chrome (logo, footer line) stays on every slide and may name the "
                             "institution: use a neutral template for an anonymous talk")
    if tpl is not None:
        for w in tpl.warnings:
            cx.warn("template", w)
        cx.warn("template", f"built on {Path(tpath).name} ({'slide master and layouts' if tpl.kind == 'master' else 'chrome drawn on its slides'}"
                            f", {SW:.2f} x {SH:.2f} in); style.preset and the look fields it defines are ignored")
    cover_st = {**st, **tpl.cover_style(st)} if tpl is not None else st
    st_of = lambda layout: cover_st if layout == "title" else st
    if sb.get("anonymous"):
        t = next((s for s in sb["slides"] if s.get("layout") == "title"), {})
        for x in _texts({k2: v for k2, v in t.items() if k2 != "notes"}):
            if re.search(r"anonym", x, re.I):
                raise SystemExit(f"title slide says {x[:40]!r}: an anonymous talk leaves the author line out (real "
                                 f"talks without names show the title, the venue and maybe a teaser), it does not "
                                 f"announce 'anonymous'")
    from . import diagram
    laid = []
    for k, s in enumerate(sb["slides"]):
        s = {**s, "_where": f"slide {k + 1} ({s.get('layout')}{': ' + s['title'] if s.get('title') else ''})"}
        lay = LAYOUTS.get(s.get("layout"))
        if not lay:
            raise SystemExit(f"{s['_where']}: unknown layout; one of {', '.join(LAYOUTS)}")
        items = lay(s, st_of(s.get("layout")), cx)
        names = set().union(*(_names(i) for i in items)) if items else set()
        for t in (i for i in items if i.kind == "table"):
            names |= table_names(t)
        for stt in states(s):
            used = stt["hidden"] | set(n for st_ in s.get("steps", []) for n in
                                       ([st_["hide"]] if isinstance(st_.get("hide"), str) else st_.get("hide") or [])) \
                | (stt["focus"] or set()) | set(stt["swap"]) | set(stt["recolor"]) | stt["highlight"]
            unknown = used - names
            if unknown:
                raise SystemExit(f"{s['_where']}: steps name unknown elements {sorted(unknown)}; this slide has {sorted(names)}")
        if s.get("video_todo"):
            cx.warn(s["_where"], f"stills stand in for a video (TODO: {s['video_todo']}); measured as a video page")
        for x in _texts({k2: v for k2, v in s.items() if k2 not in ("notes", "video_todo", "_where", "steps")}):
            if PLACEHOLDER.search(x):
                cx.warn(s["_where"], f"placeholder text on the slide: {x[:50]!r} (the gate fails it)")
        laid.append((s, items))
    if not sb.get("style", {}).get("preset") and tpl is None:
        cx.warn("style", "no preset chosen: the deck uses 'plain'; pick the look of your lab's template "
                         f"({', '.join(PRESETS)}) or set the style fields yourself")
    by_pages = st.get("page_count", "pages") != "slides"
    n_states = [len(states(s)) for s, _ in laid]
    n_total = sum(n_states) if by_pages else len(laid)
    out = {}
    for measure_layer in (False, True):
        if tpl is not None:
            cx.base = tpl.open()
            prs = cx.base.prs
        else:
            prs = Presentation()
            prs.slide_width, prs.slide_height = Inches(SW), Inches(SH)
        pages = []
        for k, (s, items) in enumerate(laid):
            for j, stt in enumerate(states(s)):
                # pages: the title slide is page 1 and every build state is a page of its own;
                # slides: build states share their slide's number
                number = len(pages) + 1 if by_pages else k + 1
                its = swapped(cx, items, stt["swap"], s["_where"])
                cx.step = j
                stt["marks_items"] = mark_items(stt["marks"], its, st_of(s["layout"]), s["_where"], cx)
                cx.step = None
                draw_state(prs, its, stt, st_of(s["layout"]), cx, s["layout"], number, n_total, measure_layer,
                           ghost=s.get("reveal") == "ghost")
                main = [i for i in items if i.kind in ("media", "table") and not i.name.startswith(("logo", "qr", "head", "venue"))]
                paste_pt = min((i.data.get("shown_pt") for i in main if i.kind == "media" and i.data.get("shown_pt")), default=None)
                pages.append({"page": len(pages) + 1, "slide": k + 1, "step": j, "layout": s["layout"],
                              "title": s.get("title") or (s.get("text") or "")[:40],
                              "video": _video_page(items) or bool(s.get("video_todo")),
                              "video_todo": s.get("video_todo"),
                              "media": len(main),
                              "lines": sum(i.kind == "text" and re.fullmatch(r"l\d+", i.name) is not None for i in items),
                              "bullets": sum(i.kind == "text" and re.fullmatch(r"b\d+(_\d+)?", i.name) is not None for i in items),
                              "side": bool(s.get("side")) or (s["layout"] == "bullets" and any(i.kind == "media" for i in items)),
                              "paste": any(i.kind == "media" and i.data.get("paste") for i in items),
                              "paste_pt": paste_pt,
                              "media_frac": round(sum(i.box[2] * i.box[3] for i in main) / (SW * SH), 3),
                              "drawn": sum(i.kind in ("shape", "edge") for i in items),
                              "change": stt["change"], "emph_only": stt["emph_only"],
                              "number": number, "of": n_total,
                              "bg": (st_of(s["layout"])["bg"] if tpl is None else
                                     (tpl.cover.get("bg") if s["layout"] == "title" else
                                      None if s["layout"] == "full" else tpl.content.get("bg")))})
        _core(prs, sb, cx)
        if measure_layer:
            prs.save(p["work"] / "measure.pptx")
        else:
            prs.save(p["pptx"])
            out = {"pages": pages, "warnings": cx.warnings, "defects": cx.defects,
                   "preset": st["preset"] if tpl is None else f"template:{Path(tpath).name}",
                   "bg": st["bg"] if tpl is None else tpl.content.get("bg"),
                   "template": None if tpl is None else {"file": str(tpath), "kind": tpl.kind},
                   "tpl_page": tpl is not None and not st["page_numbers"],
                   "minutes": sb.get("minutes"), "slides": len(laid), "page_count": "pages" if by_pages else "slides",
                   "anonymous": bool(sb.get("anonymous"))}
    p["build_log"].write_text(json.dumps(out, indent=1, ensure_ascii=False))
    _ = diagram
    return out
