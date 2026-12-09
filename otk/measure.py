"""Measure a rendered deck against what real oral decks look like: text load, type sizes, builds,
picture / whitespace share, layout sameness. The numbers feed a QA gate for generated decks.

    python -m otk.measure <talk_id | dir-of-images> [--pdf deck.pdf] [--crop l,t,r,b] [--json] [--pages]

Works on a deck in the database (thumbs/p-NN.jpg, plus slides.pdf when there is one) and on any
folder of page PNG/JPGs. Read-only: never touches the database.

Image metrics are computed on the page scaled to 640 px wide and cut into 8 px cells, so 640 px
thumbnails and 1280 px renders give comparable numbers. Each cell is one of: white (flat page
background), fill (flat other colour), picture (continuous tone: photo, video frame, rendering),
ink (text and line art; pixels alone cannot tell a line chart from a paragraph).
Text metrics come from the PDF text layer (pdftohtml -xml: words, true font sizes, run boxes).
Without a PDF they are absent, never guessed from pixels.

What each number measures and the human distribution (p5..p95 over 1,533 real decks):
paradigm/envelope/README.md.
"""
import argparse
import html
import json
import re
import statistics
import subprocess
import sys
from collections import Counter, deque
from pathlib import Path

import numpy as np
from PIL import Image

from . import DECKS

W, CELL = 640, 8
FLAT_RANGE = 20      # max channel range inside a cell that still counts as one flat colour
BG_TOL = 20          # cell mean within this of the page background colour = whitespace
SOFT_RANGE = 56      # non-flat but below this = continuous tone (photo, gradient), not glyph edges
INK_DOMINANT = 0.55  # high-contrast cell with this share of pixels on one colour = text / line art
INK_TWO_TONE = 0.70  # ... or this share of pixels on its darkest and lightest colours (bold glyphs)
PICTURE_SHARE = 0.12 # a non-background block with this share of tone cells is a picture as a whole
PHOTO_NOISE = 8      # median in-cell range of a flat area from a photo; drawn fills and gradients stay below 5
VIDEO_STUB = (60, 60, 70)   # SlidesLive exports a slide that was a video as a flat page of this colour
SPARSE_WORDS = 15    # a page with at most this many words is a breathing page
LOW_INK = 0.05       # a page with at most this share of text / line-art cells carries almost no text
BUILD_KEPT = 0.6     # share of the emptier page's content that must survive unchanged (trough of the bimodal distribution)
FADE_KEPT, FADE_OVERLAP = 0.4, 0.9   # spotlight builds: same layout, parts dimmed or re-coloured
BUILD_MIN_CONTENT = 0.02
IMG_EXT = {".png", ".jpg", ".jpeg", ".webp"}
WHITE, FILL, PICTURE, INK = 0, 1, 2, 3


# ---------- loading

def _natural(p: Path):
    return [int(s) if s.isdigit() else s for s in re.split(r"(\d+)", p.name)]


def find_deck(target: str) -> tuple[list[Path], Path | None, str]:
    """(page images in order, pdf or None, label) for a talk id or a folder of images."""
    d = Path(target)
    if not d.is_dir():
        d = DECKS / target
        if not d.is_dir():
            raise SystemExit(f"no such talk id or folder: {target}")
        pages = sorted((d / "thumbs").glob("p-*.jpg"), key=_natural)
        pdf = d / "slides.pdf"
        return pages, pdf if pdf.exists() else None, target
    pages = sorted((p for p in d.iterdir() if p.suffix.lower() in IMG_EXT), key=_natural)
    pdfs = list(d.glob("*.pdf"))
    return pages, pdfs[0] if len(pdfs) == 1 else None, d.name


def load_page(path: Path, box: tuple | None = None) -> np.ndarray:
    """Page as an int16 RGB array, 640 px wide, height a multiple of the cell size. The outer
    2 px are replaced by their neighbours: screen captures often carry a 1 px grey edge."""
    im = Image.open(path).convert("RGB")
    if box:
        im = im.crop(tuple(round(f * s) for f, s in zip(box, (im.width, im.height) * 2)))
    h = max(CELL, round(W * im.height / im.width / CELL) * CELL)
    a = np.asarray(im.resize((W, h), Image.LANCZOS), dtype=np.int16).copy()
    a[:2], a[-2:], a[:, :2], a[:, -2:] = a[2], a[-3], a[:, 2:3], a[:, -3:-2]
    return a


# ---------- text, from the PDF

_TEXT = re.compile(r'<text top="(-?\d+)" left="(-?\d+)" width="(\d+)" height="(\d+)" font="(\d+)">(.*?)</text>', re.S)


def pdf_text(pdf: Path) -> list[dict] | None:
    """Per page: text runs as (x0, y0, x1, y1, size, n_words) in page fractions, size being the
    font size (em) over page height, plus the word count of the template chrome left out of the
    runs (page numbers; lines repeated at the same place on half the pages: footer, logo print).
    None when poppler cannot read the file."""
    out = subprocess.run(["pdftohtml", "-xml", "-i", "-zoom", "1", "-stdout", str(pdf)],
                         capture_output=True, timeout=300).stdout.decode("utf-8", "replace")
    # a font is declared once, on the page that first uses it
    size = {i: float(v) for i, v in re.findall(r'<fontspec id="(\d+)" size="(\d+)"', out)}
    pages = []
    for head, body in re.findall(r"<page ([^>]*)>(.*?)</page>", out, flags=re.S):
        pw, ph = (float(re.search(rf'{k}="(\d+)"', head).group(1)) for k in ("width", "height"))
        runs = []
        for y, x, w, h, font, raw in _TEXT.findall(body):
            txt = " ".join(html.unescape(re.sub(r"<[^>]+>", "", raw)).split())
            n = sum(any(ch.isalnum() for ch in word) for word in txt.split())
            if not n:
                continue           # bullets, dashes, lone symbols
            x, y, w, h = float(x), float(y), float(w), float(h)
            runs.append(((x / pw, y / ph, (x + w) / pw, (y + h) / ph, (size.get(font) or h / 1.15) / ph, n),
                         (round(x / pw, 2), round(y / ph, 2), txt)))
        pages.append(runs)
    seen = Counter(key for runs in pages for key in {k for _, k in runs})
    out = []
    for runs in pages:
        chrome = [bool(re.fullmatch(r"\d+(\s*/\s*\d+)?", k[2])) or (len(pages) >= 4 and seen[k] >= len(pages) / 2)
                  for _, k in runs]
        out.append({"runs": [r for (r, _), c in zip(runs, chrome) if not c],
                    "chrome_words": sum(r[5] for (r, _), c in zip(runs, chrome) if c)})
    return out or None


def _size_levels(sizes: list[float]) -> int:
    """Distinct type sizes, merging sizes within 8 % (rounding, superscripts of the same step)."""
    n, start = 0, None
    for s in sorted(sizes):
        if start is None or s > start * 1.08:
            n, start = n + 1, s
    return n


def text_metrics(page: dict) -> dict:
    per_word = sorted(s for *_, s, n in page["runs"] for _ in range(n))
    if not per_word:
        return {"words": 0, "chrome_words": page["chrome_words"], "text_h_min": None, "text_h_p10": None,
                "text_h_median": None, "font_sizes": 0}
    return {"words": len(per_word), "chrome_words": page["chrome_words"],
            "text_h_min": round(per_word[0], 4),
            "text_h_p10": round(per_word[len(per_word) // 10], 4),   # ignores a lone footer / tick label
            "text_h_median": round(statistics.median(per_word), 4),
            "font_sizes": _size_levels(per_word)}


# ---------- pixels

def _components(mask: np.ndarray) -> list[list[tuple[int, int]]]:
    """4-connected components of a small boolean grid."""
    seen = np.zeros_like(mask, dtype=bool)
    rows, cols = mask.shape
    out = []
    for r0, c0 in zip(*np.nonzero(mask)):
        if seen[r0, c0]:
            continue
        seen[r0, c0] = True
        comp, q = [], deque([(r0, c0)])
        while q:
            r, c = q.popleft()
            comp.append((r, c))
            for rr, cc in ((r + 1, c), (r - 1, c), (r, c + 1), (r, c - 1)):
                if 0 <= rr < rows and 0 <= cc < cols and mask[rr, cc] and not seen[rr, cc]:
                    seen[rr, cc] = True
                    q.append((rr, cc))
        out.append(comp)
    return out


def classify(arr: np.ndarray, bg: tuple | None = None) -> np.ndarray:
    """Grid of cell classes: WHITE (flat page background), FILL (flat other colour),
    PICTURE (continuous tone: photo, video frame, rendering, heat map), INK (text and line art).
    bg = the page background RGB when the caller knows it (a deck it built itself); by default it
    is found from the page edge."""
    rows, cols = arr.shape[0] // CELL, arr.shape[1] // CELL
    a = arr.reshape(rows, CELL, cols, CELL, 3).transpose(0, 2, 1, 3, 4).reshape(rows, cols, CELL * CELL, 3)
    rng = (a.max(2) - a.min(2)).max(-1)
    mean, med = a.mean(2), np.median(a, axis=2)
    flat = rng <= FLAT_RANGE
    ring = np.ones((rows, cols), dtype=bool)
    ring[3:-3, 3:-3] = False
    bg = None if bg is None else np.asarray(bg, dtype=float)
    # page background = the most common flat colour around the page edge (a photo's black does
    # not qualify), or anywhere on the page when the edge is covered
    for where in (flat & ring, flat) if bg is None else ():
        if where.sum() >= (0.3 * ring.sum() if where is not flat else 0.05 * flat.size):
            q = (mean[where] // 16).astype(int)
            top = Counter(map(tuple, q)).most_common(1)[0][0]
            bg = np.median(mean[where][(q == top).all(1)], axis=0)
            break
    near = (lambda v: np.abs(v - bg).max(-1) <= BG_TOL) if bg is not None else (lambda v: np.zeros(v.shape[:2], bool))
    dominant = (np.abs(a - med[:, :, None, :]).max(-1) <= 24).mean(2)
    lum = a.sum(-1)
    ends = np.stack([np.take_along_axis(a, f(lum, axis=2)[:, :, None, None], axis=2) for f in (np.argmin, np.argmax)])
    two_tone = (np.abs(a[None] - ends).max(-1) <= 40).any(0).mean(2)
    tone = ~flat & ((rng <= SOFT_RANGE) | ((dominant < INK_DOMINANT) & (two_tone < INK_TWO_TONE)))
    grid = np.full((rows, cols), INK, dtype=np.uint8)
    grid[tone] = PICTURE
    grid[flat] = FILL
    grid[flat & near(mean)] = WHITE
    # A block that does not sit on the page background (photo, coloured box) is judged as a whole:
    # enough tone cells and its flat and hard-edged cells belong to the picture too.
    # Tone cells in runs at most 3 cells thick are glyph edges, dimmed text, box borders, shadows.
    blob = np.zeros((rows, cols), dtype=bool)
    thin = []
    for comp in _components(grid == PICTURE):
        r, c = zip(*comp)
        if min(max(r) - min(r), max(c) - min(c)) >= 3:
            blob[r, c] = True
        else:
            thin.append((r, c))
    off_bg = (grid == FILL) | (grid == PICTURE) | ((grid == INK) & ~near(med))
    for comp in _components(off_bg):
        r, c = zip(*comp)
        if blob[r, c].mean() >= PICTURE_SHARE:
            grid[r, c] = PICTURE
            blob[r, c] = True
    for r, c in thin:
        if not blob[r, c].any():
            grid[r, c] = INK
    # A flat area with sensor noise is the smooth part of a photo (dark table, sky), not a drawn box.
    for comp in _components(grid == FILL):
        r, c = zip(*comp)
        if len(comp) >= 12 and np.median(rng[r, c]) >= PHOTO_NOISE:
            grid[r, c] = PICTURE
    return grid


def _largest_block(mask: np.ndarray, solid: float) -> float:
    """Bounding-box area share of the largest connected block that fills at least `solid` of
    its own box (so frames, rules and stray diagonals do not count)."""
    best = 0.0
    for comp in _components(mask):
        r, c = zip(*comp)
        box = (max(r) - min(r) + 1) * (max(c) - min(c) + 1)
        if len(comp) >= solid * box:
            best = max(best, box / mask.size)
    return best


def _coarse(mask: np.ndarray, rows: int, cols: int) -> np.ndarray:
    """Mean of a cell mask over a rows x cols grid of zones."""
    r = np.linspace(0, mask.shape[0], rows + 1).astype(int)
    c = np.linspace(0, mask.shape[1], cols + 1).astype(int)
    return np.array([[mask[r[i]:r[i + 1], c[j]:c[j + 1]].mean() for j in range(cols)] for i in range(rows)])


def signature(grid: np.ndarray) -> str:
    """3 x 3 zones, each '.' empty, 'p' mostly picture, 't' mostly text / line art."""
    pic, ink = _coarse(grid == PICTURE, 3, 3), _coarse((grid == INK) | (grid == FILL), 3, 3)
    return "/".join("".join("." if p + t < 0.12 else "p" if p >= t else "t" for p, t in zip(pr, tr))
                    for pr, tr in zip(pic, ink))


def image_metrics(grid: np.ndarray, runs: list | None = None) -> dict:
    n = grid.size
    m = {"white": float((grid == WHITE).mean()), "fill": float((grid == FILL).mean()),
         "picture": float((grid == PICTURE).mean()), "ink": float((grid == INK).mean()),
         "largest_picture": _largest_block(grid == PICTURE, 0.4), "signature": signature(grid)}
    if runs is not None:           # the PDF says where the text is: the rest of the ink is line art
        text = np.zeros(grid.shape, dtype=bool)
        rows, cols = grid.shape
        for x0, y0, x1, y1, *_ in runs:
            text[max(0, int(y0 * rows)):int(np.ceil(y1 * rows)), max(0, int(x0 * cols)):int(np.ceil(x1 * cols))] = True
        figure = (grid == PICTURE) | ((grid == INK) & ~text)
        m["text_area"] = float(((grid != WHITE) & text).sum() / n)
        m["figure"] = float(figure.mean())
        m["largest_figure"] = _largest_block(figure, 0.12)
    return {k: round(v, 4) if isinstance(v, float) else v for k, v in m.items()}


def shared_content(prev: np.ndarray, cur: np.ndarray, gp: np.ndarray, gc: np.ndarray) -> np.ndarray | None:
    """Cells that carry content on both pages and are pixel-for-pixel the same."""
    if prev.shape != cur.shape:
        return None
    rows, cols = gp.shape
    d = np.abs(prev - cur).max(-1).reshape(rows, CELL, cols, CELL).transpose(0, 2, 1, 3).reshape(rows, cols, -1)
    return ((d > 48).mean(-1) <= 0.05) & (gp != WHITE) & (gc != WHITE)


def mark_builds(pages: list[dict], grids: list, shared: list) -> None:
    """Set p['kept'], p['overlap'], p['build']. A page is a build step of the one before when most
    of the content of the emptier of the two is still there unchanged on the other (kept), or
    when a good part is unchanged and the rest sits in the same places (overlap: spotlight and
    fade builds). Template chrome (logo, footer, title rule: content that survives most page
    turns) does not count as content."""
    pairs = [s for s in shared if s is not None]
    chrome = np.mean(pairs, axis=0) >= 0.5 if len(pairs) >= 4 else False
    for i, p in enumerate(pages):
        p["kept"], p["overlap"], p["build"] = 0.0, 0.0, False
        if shared[i] is None:
            continue
        on = [(g != WHITE) & ~chrome for g in (grids[i - 1], grids[i])]
        small = min(o.sum() for o in on)
        if small >= BUILD_MIN_CONTENT * grids[i].size:      # a near-empty page builds nothing
            p["kept"] = round(float((shared[i] & ~chrome).sum() / small), 3)
            p["overlap"] = round(float((on[0] & on[1]).sum() / small), 3)
            p["build"] = p["kept"] >= BUILD_KEPT or (p["kept"] >= FADE_KEPT and p["overlap"] >= FADE_OVERLAP)


# ---------- deck

def _stats(xs: list[float]) -> dict | None:
    xs = sorted(x for x in xs if x is not None)
    if not xs:
        return None
    return {"median": round(statistics.median(xs), 4), "p10": round(xs[len(xs) // 10], 4),
            "p90": round(xs[min(len(xs) - 1, len(xs) * 9 // 10)], 4), "min": round(xs[0], 4), "max": round(xs[-1], 4)}


def _cv(xs: list[float]) -> float | None:
    return round(statistics.pstdev(xs) / statistics.mean(xs), 3) if len(xs) > 1 and statistics.mean(xs) > 0 else None


def measure(images: list[Path], pdf: Path | None = None, crop: tuple | None = None,
            bg: tuple | list | None = None) -> dict:
    """{'deck': deck-level metrics, 'pages': per-page metrics, 'notes': [...]}.
    crop = (l, t, r, b) page fractions: where the slide sits when the images are frames of a
    talk recording with a banner or the speaker around it (RSS keyframe decks need this).
    bg = the page background RGB, for a deck whose template is known (a generated deck with a
    title bar and a footer bar, where the bars' colour would win the edge vote); None (the
    default, used for every real deck) finds it from the page edge. A list gives one per page (a
    template whose title slide has its own background); a None in it finds that page's."""
    notes = []
    text = pdf_text(pdf) if pdf else None
    if pdf and text is None:
        notes.append("pdf has no readable pages; text metrics unavailable")
    elif text is not None and len(text) != len(images):
        notes.append(f"pdf has {len(text)} pages but {len(images)} images; text metrics unavailable")
        text = None
    elif text is not None and sum(r[5] for p in text for r in p["runs"]) < 3 * len(text):
        notes.append("pdf has (almost) no text layer; text metrics unavailable")
        text = None
    elif text is None:
        notes.append("no pdf; text metrics unavailable")

    pages, grids, shared, prev = [], [], [], None
    for i, path in enumerate(images):
        arr = load_page(path, crop)
        if (np.abs(arr - VIDEO_STUB).max(-1) <= 12).mean() >= 0.97:
            pages.append({"page": i + 1, "video": True})
            grids.append(None)
            shared.append(None)
            prev = None
            continue
        grid = classify(arr, bg[i] if isinstance(bg, list) else bg)
        p = {"page": i + 1, "video": False, **image_metrics(grid, text[i]["runs"] if text else None)}
        if text:
            p.update(text_metrics(text[i]))
        pages.append(p)
        p["_zones"] = _coarse(grid != WHITE, 9, 16) > 0.15
        grids.append(grid)
        shared.append(shared_content(prev, arr, grids[i - 1], grid) if prev is not None else None)
        prev = arr
    mark_builds(pages, grids, shared)

    n = len(pages)
    still = [p for p in pages if not p["video"]]
    builds = sum(p["build"] for p in pages)
    # one entry per slide: the last state of each build chain
    final = [p for i, p in enumerate(pages) if not p["video"] and (i + 1 == n or not pages[i + 1]["build"])]
    share = lambda xs, test: round(sum(map(test, xs)) / len(xs), 3) if xs else None
    sigs = Counter(p["signature"] for p in final)
    zones = [p["_zones"] for p in final]
    iou = [(a & b).sum() / max(1, (a | b).sum()) for i, a in enumerate(zones) for b in zones[i + 1:]]
    for p in still:
        del p["_zones"]
    deck = {"pages": n, "distinct_slides": n - builds, "build_share": round(builds / n, 3),
            "video_share": round((n - len(still)) / n, 3),
            "white": _stats([p["white"] for p in still]),
            "picture": _stats([p["picture"] for p in still]),
            "ink": _stats([p["ink"] for p in still]),
            "largest_picture": _stats([p["largest_picture"] for p in still]),
            "picture_pages_share": share(still, lambda p: p["largest_picture"] >= 0.25),
            "show_pages_share": round(sum(p["video"] or p["largest_picture"] >= 0.25 for p in pages) / n, 3),
            "low_ink_share": share(still, lambda p: p["ink"] <= LOW_INK),
            "ink_cv": _cv([p["ink"] for p in final]),
            "signature_top_share": round(sigs.most_common(1)[0][1] / len(final), 3) if final else None,
            "signature_top": sigs.most_common(1)[0][0] if final else None,
            "layout_iou": round(float(np.median(iou)), 3) if iou else None}
    if text:
        deck.update({
            "words": _stats([p["words"] for p in still]),
            "words_final": _stats([p["words"] for p in final]),
            "words_over_40_share": share(still, lambda p: p["words"] > 40),
            "sparse_share": share(still, lambda p: p["words"] <= SPARSE_WORDS),
            "words_cv": _cv([p["words"] for p in final]),
            "text_h_min": _stats([p["text_h_min"] for p in still]),
            "text_h_p10": _stats([p["text_h_p10"] for p in still]),
            "text_h_median": _stats([p["text_h_median"] for p in still]),
            "font_sizes": _stats([p["font_sizes"] for p in still if p["words"]]),
            "figure": _stats([p["figure"] for p in still]),
            "largest_figure": _stats([p["largest_figure"] for p in still]),
            "text_area": _stats([p["text_area"] for p in still])})
    return {"deck": deck, "pages": pages, "notes": notes}


def measure_deck(target: str, pdf: str | None = None, crop: tuple | None = None) -> dict:
    images, found, label = find_deck(target)
    if not images:
        raise SystemExit(f"no page images for {target}")
    return {"id": label, **measure(images, Path(pdf) if pdf else found, crop)}


# ---------- CLI

def _fmt(v) -> str:
    if isinstance(v, dict):
        return f"median {v['median']:<7} p10 {v['p10']:<7} p90 {v['p90']:<7} min {v['min']:<7} max {v['max']}"
    return str(v)


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(prog="python -m otk.measure", description=__doc__.split("\n")[0])
    ap.add_argument("target", help="talk id in data/decks, or a folder of page images")
    ap.add_argument("--pdf", help="PDF of the same deck (text metrics); default: slides.pdf / the folder's only pdf")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--pages", action="store_true", help="also print the per-page table")
    ap.add_argument("--crop", help="l,t,r,b fractions of the image that hold the slide (talk-recording frames)")
    a = ap.parse_args(argv)
    res = measure_deck(a.target, a.pdf, tuple(map(float, a.crop.split(","))) if a.crop else None)
    if a.json:
        json.dump(res, sys.stdout, ensure_ascii=False, indent=1)
        print()
        return
    print(res["id"])
    for note in res["notes"]:
        print(f"  note: {note}")
    for k, v in res["deck"].items():
        print(f"  {k:22} {_fmt(v)}")
    if a.pages:
        cols = [c for c in ("page", "video", "build", "kept", "words", "font_sizes", "text_h_min", "text_h_median", "white",
                            "picture", "ink", "largest_picture", "largest_figure", "signature") if c in res["pages"][0]]
        print("  " + "  ".join(cols))
        for p in res["pages"]:
            print("  " + "  ".join(str(p.get(c, "-")) for c in cols))


if __name__ == "__main__":
    main()
