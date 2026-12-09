"""Slides PDF -> per-page text + thumbnails + pages/pages_fts rows."""
import re
import subprocess
from pathlib import Path

from . import DATA, DECKS
from .db import connect, refresh_segments_fts

THUMB_WIDTH = 640


def deck_dir(talk_id: str) -> Path:
    return DECKS / talk_id


def _clean(s: str) -> str:
    s = s.replace(" ", " ")
    s = re.sub(r"[ \t]+", " ", s)
    s = re.sub(r"\n{3,}", "\n\n", s)
    return s.strip()


def _headline(text: str, running: set[str] = frozenset()) -> str:
    for line in text.splitlines():
        line = line.strip()
        if len(line) >= 3 and not re.fullmatch(r"[\d\W]+", line) and line not in running:
            return line[:160]
    return ""


def _running_lines(texts: list[str]) -> set[str]:
    """Lines repeated on most slides (deck title banners, logos, footers) are not headlines."""
    if len(texts) < 5:
        return set()
    from collections import Counter
    c = Counter()
    for t in texts:
        c.update({l.strip() for l in t.splitlines() if l.strip()})
    return {l for l, n in c.items() if n >= 0.4 * len(texts)}


def extract_pages(pdf: Path) -> list[str]:
    out = subprocess.run(["pdftotext", "-enc", "UTF-8", str(pdf), "-"],
                         capture_output=True, timeout=300)
    # pdftotext exits non-zero on recoverable xref damage but still emits text; only fail on no output
    if out.returncode != 0 and not out.stdout.strip():
        raise RuntimeError(f"pdftotext failed on {pdf}: {out.stderr.decode(errors='replace')[:200]}")
    pages = out.stdout.decode("utf-8", errors="replace").split("\f")
    if pages and not pages[-1].strip():
        pages = pages[:-1]
    return [_clean(p) for p in pages]


def render_thumbs(pdf: Path, outdir: Path) -> list[Path]:
    outdir.mkdir(parents=True, exist_ok=True)
    if not any(outdir.glob("p-*.jpg")):
        subprocess.run(["pdftoppm", "-jpeg", "-jpegopt", "quality=70", "-scale-to-x", str(THUMB_WIDTH),
                        "-scale-to-y", "-1", str(pdf), str(outdir / "p")],
                       capture_output=True, timeout=900)  # damaged PDFs exit non-zero yet render
    return sorted(outdir.glob("p-*.jpg"), key=lambda p: int(p.stem.split("-")[1]))


def ingest_pdf(talk_id: str, pdf: Path, *, thumbs: bool = True, con=None) -> int:
    """(Re)build page rows for one deck. Returns page count."""
    own = con is None
    con = con or connect()
    texts = extract_pages(pdf)
    thumb_paths = render_thumbs(pdf, deck_dir(talk_id) / "thumbs") if thumbs else []
    title = con.execute("SELECT title FROM talks WHERE id=?", (talk_id,)).fetchone()
    title = title["title"] if title else ""
    con.execute("DELETE FROM pages WHERE talk_id=?", (talk_id,))
    con.execute("DELETE FROM pages_fts WHERE talk_id=?", (talk_id,))
    running = _running_lines(texts)
    for i, t in enumerate(texts, 1):
        thumb = str(thumb_paths[i - 1].relative_to(DATA)) if i <= len(thumb_paths) else None
        h = _headline(t, running)
        con.execute("INSERT INTO pages (talk_id, page_no, headline, text, n_chars, thumb) VALUES (?,?,?,?,?,?)",
                    (talk_id, i, h, t, len(t), thumb))
        con.execute("INSERT INTO pages_fts (talk_id, page_no, title, headline, text) VALUES (?,?,?,?,?)",
                    (talk_id, i, title, h, t))
    con.execute("UPDATE talks SET n_pages=?, has_slides=1 WHERE id=?", (len(texts), talk_id))
    refresh_segments_fts(con, talk_id)
    if own:
        con.commit()
        con.close()
    return len(texts)


def ingest_images(talk_id: str, images: list[Path], texts: list[str], *, spoken: list[str] | None = None,
                  t_start: list[float] | None = None, con=None) -> int:
    """Pseudo-deck from slide images (SlidesLive slides, video keyframes): per-slide text (OCR, may be
    empty), the transcript spoken while that slide was up, and its start time in the video."""
    from PIL import Image
    own = con is None
    con = con or connect()
    outdir = deck_dir(talk_id) / "thumbs"
    outdir.mkdir(parents=True, exist_ok=True)
    for old in outdir.glob("p-*.jpg"):
        old.unlink()
    width = max(2, len(str(len(images))))
    thumbs = []
    for i, src in enumerate(images, 1):
        dst = outdir / f"p-{i:0{width}d}.jpg"
        im = Image.open(src).convert("RGB")
        im.thumbnail((THUMB_WIDTH, THUMB_WIDTH * 2))
        im.save(dst, quality=70)
        thumbs.append(dst)
    n = len(images)
    texts = [_clean(t or "") for t in texts] + [""] * max(0, n - len(texts))
    spoken = (spoken or []) + [""] * max(0, n - len(spoken or []))
    t_start = (t_start or []) + [None] * max(0, n - len(t_start or []))
    title = con.execute("SELECT title FROM talks WHERE id=?", (talk_id,)).fetchone()
    title = title["title"] if title else ""
    con.execute("DELETE FROM pages WHERE talk_id=?", (talk_id,))
    con.execute("DELETE FROM pages_fts WHERE talk_id=?", (talk_id,))
    running = _running_lines(texts)
    for i in range(n):
        t, sp = texts[i], (spoken[i] or "").strip()
        h = _headline(t, running) or (sp[:120] if sp else "")
        con.execute("INSERT INTO pages (talk_id, page_no, headline, text, n_chars, thumb, spoken, t_start)"
                    " VALUES (?,?,?,?,?,?,?,?)",
                    (talk_id, i + 1, h, t, len(t), str(thumbs[i].relative_to(DATA)), sp, t_start[i]))
        con.execute("INSERT INTO pages_fts (talk_id, page_no, title, headline, text, spoken) VALUES (?,?,?,?,?,?)",
                    (talk_id, i + 1, title, h, t, sp))
    con.execute("UPDATE talks SET n_pages=?, has_slides=1, has_transcript=? WHERE id=?",
                (n, int(any(spoken)), talk_id))
    refresh_segments_fts(con, talk_id)
    if own:
        con.commit()
        con.close()
    return n
