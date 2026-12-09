"""Gate on the rendered deck: (a) human envelope, (b) AI-tell text lint, (c) rendering defects.

(a) uses otk.measure on pages/*.png + deck.pdf and compares every deck-level metric with the PDF
    section of paradigm/envelope/envelope.json (p5..p95). Decks under 8 pages: reported, not failed.
(b) lints the text of deck.pptx (what was rendered; titles known by shape name) for AI-generated
    deck tells documented in otk/deck/README.md.
(c) matches the PDF text layer of each rendered page to the pptx text boxes: text outside its box or
    the slide, rendered text of two boxes overlapping; pictures reaching past the slide edge.
(d) deck uniformity, from the build log and pages: one skeleton on most slides, too few layouts, a
    takeaway sentence under most figures, no closing slide, a build step nobody can see, pages per
    minute against the talk length.
Every failure names the page / slide and a fix class. Look fixes are subtractive; density fixes may
restore real content (the paper's own figure or table, a citation, a merge), never decoration.
"""
import html
import json
import re
import statistics
import shutil
import subprocess
from collections import defaultdict
from pathlib import Path

import numpy as np
from PIL import Image
from pptx import Presentation

from . import ENVELOPE, paths
from .build import PLACEHOLDER
from ..measure import VIDEO_STUB, measure

KEY = ["words", "words_cv", "words_over_40_share", "sparse_share", "text_area", "layout_iou",
       "largest_figure.max", "font_sizes"]
MIN_PAGES = 8
SUBTRACTIVE = ("Fixes to the look are subtractive: delete an element, shorten text, enlarge the focal element, "
               "split or merge slides. Fixes to density may restore real content: paste the paper's own figure or "
               "table, add the citation of a borrowed figure, merge slides. Adding a box, band, label, callout, "
               "icon or decoration is never a fix.")
# deck-level metrics the PDF envelope cannot speak to: PDFs flatten videos, so its video_share is 0
SKIP = {"video_share", "show_pages_share"}
# reported, not failed: signature_top_share reads photo texture as text (a robot photo grid and a
# results plot under one template get different 3x3 signatures); layout variety is checked from the
# build log instead, in (d)
REPORT_ONLY = {"signature_top_share"}
# chrome and helper shapes: not slide text for the lint
# tpl_: chrome copied from the author's template (its footer line, its logo): not the author's text
CHROME = ("page_number", "footer_", "cite", "figtext_", "corner_logo", "tpl_")

# fix class when a metric is above p95 / below p5
HINT = {
    "words": ("shorten text / split slide", "merge slides"),
    "words.max": ("shorten text / split the fullest slide", "merge slides"),
    "words.min": ("delete text on the emptiest slide or add a statement / full-figure slide", "-"),
    "words_final": ("shorten text / split slide", "merge slides"),
    "words_over_40_share": ("shorten text", "merge slides"),
    "sparse_share": ("merge slides", "split a slide: give one figure, number or question its own slide"),
    "words_cv": ("merge slides", "split slides: let some slides carry one thing only"),
    "text_area": ("shorten text", "merge slides"),
    "font_sizes": ("delete element (fewer size tiers)", "-"),
    "largest_figure.max": ("-", "enlarge focal element (one full or figure slide)"),
    "largest_figure": ("shorten text / split slide", "enlarge focal element"),
    "figure": ("delete element", "enlarge focal element"),
    "layout_iou": ("vary layouts: enlarge focal element on some slides, split or merge slides",
                   "enlarge focal element so slides share one main content area; merge near-empty slides"),
    "white": ("enlarge focal element / merge slides", "delete element / shorten text"),
    "pages": ("merge slides / delete slides", "split slides"),
    "distinct_slides": ("merge slides / delete slides", "split slides"),
    "build_share": ("merge build steps", "split a dense slide into build steps"),
    "ink": ("shorten text / delete element", "merge slides / enlarge focal element"),
    "ink_cv": ("merge the emptiest slides into neighbours", "split slides: let some slides carry one thing only"),
    "low_ink_share": ("merge near-empty slides into neighbours", "-"),
    "text_h_median.min": ("no page is denser than body text; real decks have one (a native table at 20 pt, "
                          "a pasted paper table): turn a text slide into a table, or merge two text slides", "-"),
    "text_h_median": ("use the body size, keep display sizes to statement / number slides", "shorten text instead of shrinking it"),
    "text_h_min": ("-", "delete the small text (credits only at small size)"),
    "text_h_p10": ("-", "delete the small text (credits only at small size)"),
    "picture": ("delete element / merge slides", "enlarge focal element"),
    "largest_picture": ("delete element / merge slides", "enlarge focal element"),
    "picture_pages_share": ("merge full-picture slides", "enlarge focal element (one full photo / video slide)"),
    "show_pages_share": ("merge full-picture slides", "enlarge focal element (one full photo / video slide)"),
    "signature_top_share": ("vary layouts: a grid, a pair, bullets beside a figure, a pasted table; not one skeleton everywhere",
                            "repeat one layout across a run of slides (results pages usually share one)"),
}
HINT_DEFAULT = ("delete element / shorten text", "merge slides / enlarge focal element")

# ---------------------------------------------------------------- words

_CJK = re.compile(r"[㐀-䶿一-鿿]")
_STOP = set("""a an the of to in on for and or with by from at as is are be was were this that these those it its
our we you they their into over under than then via vs not no can does do how what why which who when where
using use used per all any each more most less new""".split())


def nwords(s: str) -> float:
    """English words + CJK characters / 1.6."""
    return len(re.findall(r"[A-Za-z0-9]+(?:['’.\-][A-Za-z0-9]+)*", _CJK.sub(" ", s))) + len(_CJK.findall(s)) / 1.6


def lwords(s: str) -> int:
    """Words that contain a letter (numbers, percentages and arrows are not words: 'BC: 30% to 93%')."""
    return sum(bool(re.search(r"[A-Za-z]{2,}", w)) for w in s.split()) + len(_CJK.findall(s)) // 2


def content_words(s: str) -> set:
    """Content words; a hyphenated compound ('text-only', 'multi-view') is one word."""
    lat = {w.rstrip("s") for w in re.findall(r"[a-z0-9]+(?:-[a-z0-9]+)*", s.lower()) if w not in _STOP and len(w) > 2}
    han = _CJK.findall(s)
    return lat | {a + b for a, b in zip(han, han[1:])}


# ---------------------------------------------------------------- pptx text and geometry

def read_pptx(path: Path) -> list[list[dict]]:
    """Per slide: shapes as {name, kind, box (fractions), paras}."""
    prs = Presentation(str(path))
    W, H = prs.slide_width, prs.slide_height
    out = []
    for slide in prs.slides:
        shapes = []
        for sh in slide.shapes:
            if sh.left is None:
                continue
            box = (sh.left / W, sh.top / H, (sh.left + sh.width) / W, (sh.top + sh.height) / H)
            paras, kind = [], "other"
            if sh.has_text_frame:
                kind = "text"
                paras = [p.text for p in sh.text_frame.paragraphs if p.text.strip()]
            elif getattr(sh, "has_table", False) and sh.has_table:
                kind = "table"
                paras = [c.text for r in sh.table.rows for c in r.cells if c.text.strip()]
            elif sh.shape_type is not None and sh.shape_type in (13, 16):     # PICTURE, MEDIA
                kind = "picture"
            name = sh.name
            if sh.is_placeholder and sh.placeholder_format.type in (1, 3) and name not in ("title", "paper_title"):
                name = "title"                                               # TITLE, CENTER_TITLE
            shapes.append({"name": name, "kind": kind, "box": box, "paras": paras})
        out.append(shapes)
    return out


def master_text(path: Path) -> list[list[dict]]:
    """Per slide: the text a template's slide master and layout draw on it (a lab name, a footer
    line that is not a placeholder), as shapes named tpl_master_*: not on the slide itself, so
    read_pptx does not see them, but the renderer draws them and our text must keep off them."""
    prs = Presentation(str(path))
    W, H = prs.slide_width, prs.slide_height
    shown = lambda el: el.get("showMasterSp", "1") not in ("0", "false")
    out = []
    for slide in prs.slides:
        shapes = []
        lay = slide.slide_layout
        if shown(slide._element):
            srcs = [lay] + ([lay.slide_master] if shown(lay._element) else [])
            for src in srcs:
                for sh in src.shapes:
                    if sh.is_placeholder or not sh.has_text_frame or sh.left is None or not sh.text_frame.text.strip():
                        continue
                    shapes.append({"name": f"tpl_master_{sh.name}", "kind": "text",
                                   "box": (sh.left / W, sh.top / H, (sh.left + sh.width) / W, (sh.top + sh.height) / H),
                                   "paras": [p.text for p in sh.text_frame.paragraphs if p.text.strip()]})
        out.append(shapes)
    return out


_RUN = re.compile(r'<text top="(-?\d+)" left="(-?\d+)" width="(\d+)" height="(\d+)" font="(\d+)">(.*?)</text>', re.S)


def pdf_runs(pdf: Path) -> list[list[dict]]:
    out = subprocess.run(["pdftohtml", "-xml", "-i", "-zoom", "1", "-stdout", str(pdf)],
                         capture_output=True, timeout=300).stdout.decode("utf-8", "replace")
    size = {i: float(v) for i, v in re.findall(r'<fontspec id="(\d+)" size="(\d+)"', out)}
    pages = []
    for head, body in re.findall(r"<page ([^>]*)>(.*?)</page>", out, flags=re.S):
        pw, ph = (float(re.search(rf'{k}="(\d+)"', head).group(1)) for k in ("width", "height"))
        runs = []
        for y, x, w, h, font, raw in _RUN.findall(body):
            txt = " ".join(html.unescape(re.sub(r"<[^>]+>", "", raw)).split())
            if not any(c.isalnum() for c in txt):
                continue
            x, y, w, h = map(float, (x, y, w, h))
            runs.append({"text": txt, "box": (x / pw, y / ph, (x + w) / pw, (y + h) / ph),
                         "size": (size.get(font) or h) / ph})
        pages.append(runs)
    return pages


def _norm(s: str) -> str:
    return re.sub(r"[^0-9a-z㐀-鿿]", "", s.lower())


def _inter(a, b) -> float:
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    return max(0, w) * max(0, h)


def _dist(a, b) -> float:
    dx = max(0, a[0] - b[2], b[0] - a[2])
    dy = max(0, a[1] - b[3], b[1] - a[3])
    return dx + dy


def defects(shapes: list[dict], runs: list[dict], page: int, tpl_chrome=None) -> list[dict]:
    """tpl_chrome(name) says whether a shape is the author's template chrome: two of those
    overlapping is how the template itself is drawn, reported as a warning ("warn": True), not
    failed; chrome against our text fails like any overlap."""
    found = []
    texts = [s for s in shapes if s["kind"] in ("text", "table") and s["paras"] and not s["name"].startswith(("figtext_",))]
    extent = {}
    for r in runs:
        rn = _norm(r["text"])
        b = r["box"]
        if b[0] < -0.005 or b[1] < -0.005 or b[2] > 1.005 or b[3] > 1.005:
            found.append({"check": "text off slide", "page": page, "text": r["text"][:60],
                          "fix": "shorten text / split slide"})
        if not rn:
            continue
        cands = [s for s in texts if rn in _norm(" ".join(s["paras"]))]
        if not cands:
            continue
        s = min(cands, key=lambda s: _dist(b, s["box"]))
        k = id(s)
        # the glyph core: pdftohtml's run box includes the line gap above, which for a 66 pt
        # number reaches into the label above it
        h = b[3] - b[1]
        core = (b[0], b[1] + 0.25 * h, b[2], b[3] - 0.05 * h)
        e = extent.get(k, (s, core))[1]
        extent[k] = (s, (min(e[0], core[0]), min(e[1], core[1]), max(e[2], core[2]), max(e[3], core[3])))
        if s["kind"] == "text":
            sb, tol_y, tol_x = s["box"], 0.6 * r["size"], 0.012
            if b[0] < sb[0] - tol_x or b[2] > sb[2] + tol_x or b[1] < sb[1] - tol_y or b[3] > sb[3] + tol_y:
                found.append({"check": "text overflows its box", "page": page, "shape": s["name"],
                              "text": r["text"][:60], "fix": "shorten text / split slide"})
    ext = list(extent.values())
    for i, (s1, e1) in enumerate(ext):
        for s2, e2 in ext[i + 1:]:
            a = _inter(e1, e2)
            small = min((e[2] - e[0]) * (e[3] - e[1]) for e in (e1, e2))
            # small type (a page number on a lab name) overlaps with little area: half of it is a hit
            if a > 0.1 * small and (a > 0.0005 or a > 0.5 * small):
                if tpl_chrome and tpl_chrome(s1["name"]) and tpl_chrome(s2["name"]):
                    found.append({"check": "template chrome overlaps itself", "page": page, "warn": True,
                                  "shape": f"{s1['name']} / {s2['name']}",
                                  "text": f"{' '.join(s1['paras'])[:20]!r} / {' '.join(s2['paras'])[:20]!r}",
                                  "fix": "the template's own layout: move one of the two in the template"})
                    continue
                found.append({"check": "text boxes overlap", "page": page, "shape": f"{s1['name']} / {s2['name']}",
                              "fix": "shorten text / delete element / split slide"})
    for s in shapes:
        b = s["box"]
        if s["kind"] == "picture" and (b[0] < -0.002 or b[1] < -0.002 or b[2] > 1.002 or b[3] > 1.002):
            found.append({"check": "picture clipped by the slide edge", "page": page, "shape": s["name"],
                          "fix": "split slide (give the picture its own slide) / delete element"})
    # one finding per (check, shape) per page
    seen, out = set(), []
    for f in found:
        k = (f["check"], f.get("shape"))
        if k not in seen:
            seen.add(k)
            out.append(f)
    return out


# ---------------------------------------------------------------- text lint

ANTI = re.compile(r",\s+not\s|\brather than\b|而非|而不是|不是.{0,24}而是|≠", re.I)
LABEL = re.compile(r"^\s*([^:：\n]{1,28})[:：]\s*(.+)")     # "Label: explanation" (not "BC: 0/6")
SEP = re.compile(r"[·—→;；]|--")
PREC = re.compile(r"\d+\.\d{3,}|[\[(]\s*-?\d+(?:\.\d+)?\s*[,–\-]\s*-?\d+(?:\.\d+)?\s*[\])]")
ENUM_TITLE = re.compile(r"\b(two|three|four|five|six|seven|eight|nine|ten|\d+)\s+(key\s+)?(findings?|lessons?|takeaways?|"
                        r"reasons?|things?|insights?|steps?|questions?|challenges?|contributions?|ideas?|pillars?|"
                        r"principles?|observations?|results?|components?|ingredients?)\b"
                        r"|[两二三四五六七八九十]\s?(个|类|项|种|组|条|点|件|大)", re.I)
# a gloss after a list of names ("VIMA, Interleave-VLA: image crops of the object") is not a
# micro-heading; a label made of common words ("Key idea:", "Challenge:") is
HEADING_WORDS = re.compile(r"\b(challenge|problem|issue|idea|insight|key|method|approach|solution|result|takeaway|goal|"
                           r"motivation|limitation|observation|finding|question|answer|benefit|effect|why|how|what|"
                           r"intuition|lesson|summary|conclusion|contribution|advantage|drawback|step|stage|phase)s?\b", re.I)


def gloss_label(label: str) -> bool:
    """A label that names things (methods, datasets, robots: capitalised or with digits / hyphens)."""
    toks = [t for t in re.split(r"[\s,/&+]+", label.strip()) if t]
    if not toks or HEADING_WORDS.search(label):
        return False
    named = [t for t in toks if re.search(r"[A-Z0-9]", t[1:]) or re.search(r"[\d\-]", t) or (t[0].isupper() and len(toks) > 1)]
    return len(named) >= max(1, len(toks) - 1) and ("," in label or any(re.search(r"[A-Z].*[A-Z]|\d|-", t) for t in toks))


META = re.compile(r"\b(?:of|from|in) (?:the|our|this) paper\b|\b(?:Fig(?:ure)?|Tab(?:le)?)\.?\s*(?:\d+|[IVX]+\b)(?:\s*\(?[a-z]\))?",
                  re.I)
SCARE = re.compile(r"[\"“]([^\"“”]{1,40})[\"”]")
ENUM_ANY = re.compile(r"[①-⑳]|(?<![\w./:-])0[1-9](?![\w./:-])")


def lint(slides: list[list[dict]]) -> list[dict]:
    hits = defaultdict(list)          # (check, text, fix) -> pages
    titles = []
    for i, shapes in enumerate(slides, 1):
        title = next((" ".join(s["paras"]) for s in shapes if s["name"] == "title" and s["paras"]), None)
        body = [p for s in shapes if s["name"] not in ("title", "subtitle") and not s["name"].startswith(CHROME)
                and s["kind"] in ("text", "table") for p in s["paras"]]
        prose = [p for s in shapes if s["name"] not in ("title", "subtitle") and not s["name"].startswith(CHROME)
                 and s["kind"] == "text" for p in s["paras"]]
        if title is not None and not any(s["name"] == "paper_title" for s in shapes):
            if not titles or titles[-1][1] != title:        # a title held across a build counts once
                titles.append((i, title))
        alltext = ([title] if title else []) + body
        for t in alltext:
            if ANTI.search(t):
                hits[("antithesis / aphorism syntax", t, "shorten text: say it as a plain statement")].append(i)
            if PREC.search(t):
                hits[("paper-precision number (3+ decimals or interval)", t, "shorten text: round it, move the rest to notes")].append(i)
            if ENUM_ANY.search(t):
                hits[("forced enumeration (circled / zero-padded ordinals)", t, "shorten text: drop the numbering")].append(i)
            for q in SCARE.finditer(t):
                rest = nwords(t.replace(q.group(0), " "))
                if nwords(q.group(1)) <= 3 and (rest >= 3 or t == title) and not re.match(r"\s*[(\[]", t[q.end():]):
                    hits[("coined label or nickname in quotes", t, "shorten text: name the thing plainly, without quotes "
                          "(quotes are for real prompts, instructions and cited sentences)")].append(i)
        if title:
            if re.search(r"[;；]", title):
                hits[("semicolon in title", title, "shorten text: keep one clause")].append(i)
            if ENUM_TITLE.search(title):
                hits[("count in title (forced enumeration)", title, "shorten text: drop the count")].append(i)
        top = [p for s in shapes if s["kind"] == "text" and s["name"] not in ("title", "subtitle")
               and not s["name"].startswith(CHROME) and not re.fullmatch(r"b\d+_\d+", s["name"]) for p in s["paras"]]
        labels = [p for p in top if (mt := LABEL.match(p)) and "://" not in p and lwords(mt.group(2)) >= 3
                  and not gloss_label(mt.group(1))]
        if len(labels) > 1:
            hits[("label-prefix micro-headings (more than one 'Label:' line)", " | ".join(labels)[:120],
                  "delete element / shorten text: keep at most one label")].append(i)
        for t in [title] + prose if title else prose:
            mt = META.search(t)
            if mt:
                hits[("paper meta-caption (the slide says where in the paper it came from)", t,
                      "delete element: drop the figure / table number and 'of the paper'; a borrowed figure gets a "
                      "short credit in cite, the paper's own figure needs none")].append(i)
        everything = [p for s in shapes if not s["name"].startswith("figtext_") for p in s["paras"]]
        for t in everything:
            if PLACEHOLDER.search(t):
                hits[("unfilled placeholder", t, "ask the author for the real value (names, logos, venue, link, "
                      "poster number); never leave a placeholder or invent it")].append(i)
        nsep = sum(len(SEP.findall(t)) for t in alltext)
        if nsep > 2:
            hits[(f"separator glyphs as glue ({nsep} of · — → ;)", " ".join(alltext)[:100], "shorten text: plain words or a line break")].append(i)
        if title:
            tw = content_words(title)
            if len(tw) >= 3 and not title.rstrip().endswith(("?", "？")):
                for p in prose:
                    if nwords(p) >= 4 and len(tw & content_words(p)) / len(tw) >= 0.5:
                        hits[("claim stated in the title and again in the body", f"{title} || {p}", "delete element: keep the claim once")].append(i)
    out = [{"check": c, "pages": sorted(set(pp)), "text": t, "fix": f} for (c, t, f), pp in hits.items()]
    if titles:
        lens = [nwords(t) for _, t in titles]
        mean, long_ = statistics.mean(lens), [(i, t) for (i, t), n in zip(titles, lens) if n >= 8]
        share = len(long_) / len(lens)
        if mean > 7 or share > 0.25:
            out.append({"check": f"titles too long (mean {mean:.1f} words, {share:.0%} at 8+; real median 3)",
                        "pages": [i for i, _ in long_], "text": " | ".join(t for _, t in long_)[:200],
                        "fix": "shorten text: a label, a question or a claim of at most ~6 words"})
        short = [(i, t) for (i, t), n in zip(titles, lens) if n <= 2]
        if len(lens) >= 6 and len(short) / len(lens) > 0.8:
            out.append({"check": f"titles uniformly terse ({len(short)} of {len(lens)} have 1-2 words; real decks: median 3 "
                                 f"words, 53% at <= 3, some longer: 'Recovering Cameras is a Pre-requisite for 3D Vision', "
                                 f"'Results (ScanNet dataset)')",
                        "pages": [i for i, _ in short], "text": " | ".join(t for _, t in short)[:200],
                        "fix": "write some titles out: a plain description of the slide ('Memory as context tokens'), a "
                               "question, or the label with its qualifier ('Ablation: prompt format')"})
    return out


# ---------------------------------------------------------------- envelope

def _flat(deck: dict):
    for k, v in deck.items():
        if isinstance(v, dict) and "median" in v:
            yield k, v["median"]
            yield k + ".max", v["max"]
            yield k + ".min", v["min"]
        elif isinstance(v, (int, float)) and not isinstance(v, bool):
            yield k, v


def percentile(v: float, e: dict) -> float:
    pts = [(5, e["p5"]), (25, e["p25"]), (50, e["p50"]), (75, e["p75"]), (95, e["p95"])]
    if v < e["p5"]:
        return 0.0
    if v > e["p95"]:
        return 100.0
    lo = [q for q, x in pts if x <= v]
    hi = [q for q, x in pts if x >= v]
    a, b = max(lo), min(hi)
    xa, xb = dict(pts)[a], dict(pts)[b]
    return float(a) if xb == xa else a + (b - a) * (v - xa) / (xb - xa)


def envelope(metrics: dict, n_pages: int, counts: dict | None = None) -> list[dict]:
    """Every PDF-envelope metric against p5..p95. A share over n pages is only known to one page:
    it passes when moving one page in or out would put it inside (at 13 pages a single low-ink page
    is 0.077, two are 0.154 against a p95 of 0.148)."""
    env = json.loads(ENVELOPE.read_text())["pdf"]
    counts = counts or {}
    rows = []
    for k, e in env.items():
        if k == "n" or k in SKIP or k not in metrics or metrics[k] is None:
            continue
        v = float(metrics[k])
        ok = bool(e["p5"] <= v <= e["p95"])
        n = counts.get(k)
        slack = False
        if not ok and k.endswith("_share") and n:
            ok = slack = (v - 1 / n) <= e["p95"] and (v + 1 / n) >= e["p5"]
        hint = HINT.get(k) or HINT.get(k.split(".")[0]) or HINT_DEFAULT
        rows.append({"metric": k, "value": v, "p5": e["p5"], "p50": e["p50"], "p95": e["p95"],
                     "pct": round(percentile(v, e)), "key": k in KEY, "ok": ok, "one_page": slack,
                     "enforced": n_pages >= MIN_PAGES and k not in REPORT_ONLY,
                     "fix": None if ok else hint[0] if v > e["p95"] else hint[1]})
    rows.sort(key=lambda r: (not r["key"], KEY.index(r["metric"]) if r["key"] else 0, r["metric"]))
    return rows


# ---------------------------------------------------------------- deck uniformity

SINGLE = {"figure", "video", "table"}      # one asset in the middle of the page
CONTENT = {"figure", "video", "full", "pair", "grid", "bullets", "table", "number", "statement", "diagram"}
MAX_EMPH = 2            # build steps that only add a box / highlight on an otherwise unchanged slide


def uniformity(log: dict, slides: list[list[dict]]) -> list[dict]:
    """What a judge sees at a glance on a generated deck: the same skeleton on every slide (title,
    one centred asset, a sentence under it), a takeaway sentence under every figure, a talk too long
    or too short for its slot. Read from the build log (one entry per distinct slide)."""
    out = []
    first = {}
    for pg in log.get("pages", []):
        first.setdefault(pg["slide"], pg)
    content = [pg for pg in first.values() if pg["layout"] in CONTENT]
    n = len(content)
    if n >= 6:
        single = [pg for pg in content if pg["layout"] in SINGLE and pg.get("media", 1) <= 1 and not pg.get("side")]
        if len(single) / n > 0.7:
            out.append({"check": f"one skeleton on {len(single)} of {n} content slides (title, one centred figure or "
                                 f"table, lines under it); real decks put bullets beside figures, show grids and pairs, "
                                 f"paste tables, leave some slides without a title",
                        "pages": [pg["page"] for pg in single],
                        "fix": "turn some slides into bullets + figure, pair or grid; merge a figure with its explanation "
                               "into one side-by-side slide"})
        kinds = {pg["layout"] + ("+side" if pg.get("side") else "") for pg in content}
        need = 4 if n >= 10 else 3
        if len(kinds) < need:
            out.append({"check": f"only {len(kinds)} kinds of content slide ({', '.join(sorted(kinds))})",
                        "pages": [], "fix": f"use at least {need}: e.g. figure, bullets beside a figure, grid or pair, table"})
    # a sentence under most figures (the one-takeaway-per-slide caption)
    figs = [pg for pg in first.values() if pg["layout"] in ("figure", "video", "pair", "grid", "full")]
    capped = []
    for pg in figs:
        shapes = slides[pg["page"] - 1] if pg["page"] - 1 < len(slides) else []
        lines = [p for sh in shapes if re.fullmatch(r"l\d+", sh["name"]) for p in sh["paras"]]
        caps = [p for sh in shapes if re.fullmatch(r"caption|(left|right|g\d+)_caption", sh["name"]) for p in sh["paras"]]
        if any(lwords(t) >= 5 for t in lines) or any(lwords(t) >= 7 for t in caps):
            capped.append(pg["page"])
    if len(figs) >= 4 and len(capped) >= 3 and len(capped) / len(figs) > 0.4:
        out.append({"check": f"a takeaway sentence under {len(capped)} of {len(figs)} figures; real figure slides mostly "
                             f"carry no line or a fragment ('Results on LIBERO', 'Ours'), the speaker says the point",
                    "pages": capped, "fix": "delete element: keep the sentence in the notes, or cut it to a label"})
    # the ending: real decks close on thanks / Q&A with a link, QR, poster number or contact
    if first:
        last = first[max(first)]
        shapes = slides[last["page"] - 1] if last["page"] - 1 < len(slides) else []
        has_link = any(sh["name"].startswith(("link", "qr", "email", "poster")) for sh in shapes) or \
            any(re.search(r"https?://|\w\.(io|org|com|edu|net)\b|github|@", p) for sh in shapes for p in sh["paras"])
        if last["layout"] != "closing" and not has_link:
            out.append({"check": f"the deck ends on '{last['title'] or last['layout']}' with no thank-you, link, QR, poster "
                                 f"number or contact; real orals end on one of these",
                        "pages": [last["page"]],
                        "fix": "end with a closing slide (Thank you / Questions?, project link, QR, poster number); the "
                               "takeaways stay on their own slide before it"})
    # builds that only put a box or highlight around something, on an otherwise unchanged slide
    emph = [pg for pg in log.get("pages", []) if pg.get("emph_only")]
    if len(emph) > MAX_EMPH:
        out.append({"check": f"{len(emph)} build steps only add a box or highlight around an element on a duplicated slide "
                             f"(at most {MAX_EMPH} per deck); human builds reveal content (diagram parts, tokens, rows) and "
                             f"move one highlight along",
                    "pages": [pg["page"] for pg in emph],
                    "fix": "merge the step into its slide (say it), or make it a real build: reveal the row / node "
                           "(show), walk a highlight across elements (highlight), grey out the rest (spotlight)"})
    # nothing made for the talk: every visual a paper crop or a photo
    if n >= 8 and not any(pg.get("drawn") for pg in content):
        out.append({"check": f"no visual made for the talk: all {n} content slides show paper crops, photos or tables; "
                             f"real decks redraw the method as their own diagram and grow it over several slides",
                    "pages": [],
                    "fix": "redraw the method figure as a diagram slide (layout: diagram) and build it up with show / "
                           "highlight / recolor steps"})
    # a paper table or figure pasted small, alone on a slide
    for pg in first.values():
        if pg["layout"] in ("figure", "table") and pg.get("paste_pt") and pg.get("media_frac", 1) < 0.3 \
                and pg["paste_pt"] < 14 and not pg.get("lines") and not pg.get("bullets"):
            out.append({"check": f"a paste shown at ~{pg['paste_pt']:.0f} pt on {pg['media_frac']:.0%} of an otherwise empty "
                                 f"slide (a tiny paper table on an empty page)",
                        "pages": [pg["page"]],
                        "fix": "crop to the rows and columns you talk about so it fills the slide, or retype them as a "
                               "native table (layout: table) at 20 pt"})
    minutes = log.get("minutes")
    if minutes:
        n_pages = len(log.get("pages", []))
        ppm = n_pages / minutes
        if not 1.2 <= ppm <= 4.0:
            out.append({"check": f"{n_pages} pages for a {minutes}-minute talk ({ppm:.1f} per minute; real orals run "
                                 f"about 1.5-3)", "pages": [],
                        "fix": "split slides / add build steps" if ppm < 1.2 else "merge or delete slides"})
    return out


def numbering(slides: list[list[dict]], log: dict) -> list[dict]:
    """Page numbers on the rendered pages follow one convention: every page counts ("n" = the page,
    "N" = the page count), or build states share their slide's number ("N" = the slide count). A
    counter like '2/15' on two pages of an 18-page deck is the tell of a plan numbered before the
    builds were added."""
    got = []
    for i, shapes in enumerate(slides, 1):
        for sh in shapes:
            if sh["name"] == "page_number" or sh["name"].startswith("footer_"):
                t = " ".join(sh["paras"])
                m = re.search(r"\b(\d+)\s*/\s*(\d+)\b", t) or (re.fullmatch(r"\s*(\d+)\s*", t) if sh["name"] == "page_number" else None)
                if m:
                    got.append((i, int(m.group(1)), int(m.group(2)) if m.lastindex and m.lastindex > 1 else None))
    if not got:
        return []
    pages = log.get("pages", [])
    slide_of = {pg["page"]: pg["slide"] for pg in pages}
    n_pages, n_slides = len(slides), len({pg["slide"] for pg in pages}) or len(slides)
    by_page = all(n == i and N in (None, n_pages) for i, n, N in got)
    by_slide = bool(slide_of) and all(n == slide_of.get(i) and N in (None, n_slides) for i, n, N in got)
    if by_page or by_slide:
        return []
    bad = [i for i, n, N in got if n != i or N not in (None, n_pages)][:6]
    return [{"check": "page numbers follow neither convention (every page counts, or builds share their slide's number "
                      "and N is the slide count)", "page": bad[0] if bad else 0, "shape": "page_number",
             "text": "; ".join(f"p{i}: {n}" + (f"/{N}" if N else "") for i, n, N in got if i in bad),
             "fix": "rebuild: the builder numbers pages itself (style.page_count)"}]


def near_duplicates(images: list[Path], log: dict) -> list[str]:
    """Build steps that change almost nothing (under 0.2 % of the page): reported, not failed."""
    out = []
    prev = None
    step = {pg["page"]: pg["step"] for pg in log.get("pages", [])}
    for i, f in enumerate(images, 1):
        a = np.asarray(Image.open(f).convert("RGB").resize((640, 360))).astype(int)
        if prev is not None and step.get(i):
            d = float((np.abs(a - prev).max(-1) > 48).mean())
            if d < 0.002:
                out.append(f"p{i - 1} -> p{i} changes {d:.2%} of the page")
        prev = a
    return out


# ---------------------------------------------------------------- gate

def _measure_inputs(p: dict, images: list[Path], log: dict) -> tuple[list[Path], Path]:
    """Pages and PDF the envelope is measured on. A page that is about a video becomes the
    SlidesLive video stub, which otk.measure leaves out of the still-page metrics (a video is not
    a picture slide). The text layer comes from .build/measure.pdf when it exists (pasted paper
    figures carry their words, as a vector paste does)."""
    video = {pg["page"] for pg in log.get("pages", []) if pg.get("video")}
    pdf = p["work"] / "measure.pdf"
    if not pdf.exists() or pdf.stat().st_mtime < p["pdf"].stat().st_mtime - 120:
        pdf = p["pdf"]
    if not video:
        return images, pdf
    d = p["work"] / "measure-pages"
    shutil.rmtree(d, ignore_errors=True)
    d.mkdir(parents=True)
    out = []
    for i, f in enumerate(images, 1):
        g = d / f.name
        if i in video:
            with Image.open(f) as im:
                Image.new("RGB", im.size, VIDEO_STUB).save(g)
        else:
            shutil.copy(f, g)
        out.append(g)
    return out, pdf


def _counts(m: dict) -> dict:
    pages = m["pages"]
    still = [q for q in pages if not q["video"]]
    final = [q for i, q in enumerate(pages) if not q["video"] and (i + 1 == len(pages) or not pages[i + 1].get("build"))]
    c = {k: len(still) for k in ("picture_pages_share", "low_ink_share", "words_over_40_share", "sparse_share")}
    c.update({"signature_top_share": len(final), "build_share": len(pages)})
    return c


def gate(talk_dir) -> dict:
    p = paths(talk_dir)
    images = sorted(p["pages"].glob("p-*.png"))
    if not images or not p["pdf"].exists():
        raise SystemExit("render first: no pages/ or deck.pdf")
    log = json.loads(p["build_log"].read_text()) if p["build_log"].exists() else {"pages": [], "warnings": []}
    m_images, m_pdf = _measure_inputs(p, images, log)
    # the deck's own background colour, from the build: with a title bar and a footer bar the bars
    # would otherwise win measure's edge vote for the page background (and every white cell
    # would count as a coloured fill)
    rgb = lambda h: tuple(int(h.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4)) if h else None
    # one background per page when the build knows it (a template's title slide has its own)
    bgs = [rgb(pg.get("bg", log.get("bg"))) for pg in log.get("pages", [])]
    bg = bgs if len(bgs) == len(m_images) and any(bgs) else rgb(log.get("bg"))
    m = measure(m_images, m_pdf, bg=bg)
    metrics = dict(_flat(m["deck"]))
    n_pages = len(images)
    rows = envelope(metrics, n_pages, _counts(m))
    slides = read_pptx(p["pptx"])
    runs = pdf_runs(p["pdf"])
    tpl_page = bool(log.get("tpl_page"))
    tpl_chrome = (lambda n: n.startswith("tpl_") or (tpl_page and n == "page_number")) if log.get("template") else None
    extra = master_text(p["pptx"]) if log.get("template") else [[] for _ in slides]
    defs = [d for i, (sh, rn, ex) in enumerate(zip(slides, runs, extra), 1) for d in defects(sh + ex, rn, i, tpl_chrome)]
    tpl_warn = [d for d in defs if d.get("warn")]
    defs = [d for d in defs if not d.get("warn")]
    if len(slides) != len(runs):
        defs.append({"check": f"pptx has {len(slides)} slides but the pdf {len(runs)} pages", "page": 0, "fix": "re-render"})
    lints = lint(slides)
    defs += [{"check": d["check"], "page": next((pg["page"] for pg in log["pages"]
                                                 if d["where"].startswith(f"slide {pg['slide']} ")
                                                 and d.get("step", pg["step"]) == pg["step"]), 0),
              "shape": "", "text": d["text"], "fix": d["fix"]} for d in log.get("defects", [])]
    defs += numbering(slides, log)
    uni = uniformity(log, slides)
    dups = near_duplicates(images, log)
    if dups:
        uni.append({"check": "build step that changes almost nothing (a judge sees two identical pages): " + "; ".join(dups),
                    "pages": [], "fix": "merge the step, or make the change visible (a larger box, a revealed row or picture)"})
    fail_env = [r for r in rows if not r["ok"] and r["enforced"]]
    warns = list(log["warnings"])
    by, first = {}, {}
    for d in tpl_warn:
        by.setdefault(d["shape"], []).append(d["page"])
        first.setdefault(d["shape"], d["text"])
    for shp, pgs in by.items():
        txt = first[shp]
        warns.append(f"the template's own chrome overlaps on the page ({txt}, {shp}) on {len(pgs)} pages "
                     f"(p{pgs[0]}{' ...' if len(pgs) > 1 else ''}): drawn that way by the template, not failed; "
                     f"move one of the two in the template")
    res = {"pass": not (fail_env or lints or defs or uni), "pages": n_pages, "envelope": rows, "lint": lints,
           "uniformity": uni, "defects": defs, "warnings": warns, "page_map": log["pages"], "notes": m["notes"],
           "measured_on": {"pdf": str(m_pdf.name), "video_pages": sum(pg.get("video", False) for pg in log["pages"])},
           "rule": SUBTRACTIVE}
    p["gate"].write_text(json.dumps(res, indent=1, ensure_ascii=False))
    return res


def report(res: dict) -> str:
    where = {pg["page"]: f"slide {pg['slide']}" + (f" step {pg['step']}" if pg["step"] else "") for pg in res["page_map"]}
    pages = lambda ps: ", ".join(f"p{q}" + (f" ({where[q]})" if q in where else "") for q in ps[:6]) + (" ..." if len(ps) > 6 else "")
    L = [f"GATE {'PASS' if res['pass'] else 'FAIL'}  ({res['pages']} pages)"]
    L.append("\n(a) human envelope, PDF decks (n=362)" +
             ("" if res["pages"] >= MIN_PAGES else f"  -- under {MIN_PAGES} pages: reported, not failed"))
    L.append(f"  {'metric':22} {'value':>8} {'pct':>4}   p5 .. p50 .. p95")
    for r in res["envelope"]:
        if r["key"] or not r["ok"] or r.get("one_page"):
            flag = ("+1" if r.get("one_page") else "  ") if r["ok"] else ("!!" if r["enforced"] else "~ ")
            pct = "<5" if r["pct"] == 0 and not r["ok"] else ">95" if r["pct"] == 100 and not r["ok"] else str(r["pct"])
            L.append(f"{flag}{r['metric']:22} {r['value']:>8} {pct:>4}   {r['p5']} .. {r['p50']} .. {r['p95']}"
                     + (f"   fix: {r['fix']}" if r["fix"] else ""))
    n_ok = sum(r["ok"] for r in res["envelope"])
    L.append(f"  {n_ok}/{len(res['envelope'])} metrics inside p5..p95 (non-key metrics shown only when outside; "
             f"+1 = a share inside within one page)")
    mo = res.get("measured_on")
    if mo:
        L.append(f"  measured on {mo['pdf']}" + (f", {mo['video_pages']} video pages as video stubs" if mo["video_pages"] else ""))
    L.append("\n(b) text lint (AI tells)" + ("  none" if not res["lint"] else ""))
    for f in res["lint"]:
        L.append(f"!! {f['check']}: {pages(f['pages'])}\n     \"{f['text']}\"\n     fix: {f['fix']}")
    L.append("\n(d) deck uniformity" + ("  none" if not res.get("uniformity") else ""))
    for f in res.get("uniformity", []):
        L.append(f"!! {f['check']}" + (f": {pages(f['pages'])}" if f["pages"] else "") + f"\n     fix: {f['fix']}")
    L.append("\n(c) rendering defects" + ("  none" if not res["defects"] else ""))
    for d in res["defects"]:
        L.append(f"!! {d['check']}: {pages([d['page']])} {d.get('shape', '')} {d.get('text', '')}\n     fix: {d['fix']}")
    if res["warnings"]:
        L.append("\nbuild warnings (not failed)")
        L += [f"   {w}" for w in res["warnings"]]
    for n in res["notes"]:
        L.append(f"note: {n}")
    L.append("\n" + res["rule"])
    return "\n".join(L)
