"""Contact sheets: a grid of slide thumbnails with page numbers, one image per deck/segment.
One image lets a labeler or a matcher see a whole run of slides in a single Read.
If thumbnails are not present locally, ensure_thumbs() fetches them on demand from the talk's
public PDF, SlidesLive deck, or YouTube recording without modifying oral.db."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

from PIL import Image, ImageDraw, ImageFont

from . import DATA, DB_PATH, DECKS, ROOT

THUMB_WIDTH = 640


def _font(size: int):
    for p in ("/usr/share/fonts/TTF/DejaVuSans-Bold.ttf",
              "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
              "/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf",
              "/usr/share/fonts/noto/NotoSans-Bold.ttf",
              "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf",
              "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
              "/System/Library/Fonts/Helvetica.ttc"):
        if Path(p).exists():
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


def thumbs_for(talk_id: str) -> list[Path]:
    d = DECKS / talk_id / "thumbs"
    return sorted(d.glob("p-*.jpg"), key=lambda p: int(p.stem.split("-")[1]))


def _fetch_slideslive_thumbs(talk_id: str, sl_id: str, total_sec: float | None) -> list[Path]:
    from .fetch import download, get
    from .harvest.slideslive import CDN, collapse, player_meta, transcript, video_tile

    meta = player_meta(sl_id)
    js = meta.get("VOD-SLIDES-JSON-URL")
    if not js:
        return []
    slides = json.loads(get(js, cache=True)).get("slides", [])
    if not slides:
        return []
    if total_sec is None:
        cues = transcript(meta)
        total_sec = cues[-1][1] if cues else None
    kept = collapse(slides, total_sec)
    raw = DECKS / talk_id / "sl"
    raw.mkdir(parents=True, exist_ok=True)

    def fetch_one(s):
        if s["type"] == "image":
            img = s["image"]
            ext = img.get("extname") or ".png"
            return download(f"{CDN}/{sl_id}/slides/original/{img['name']}{ext}?class=432",
                            raw / f"{img['name']}{ext}", min_interval=0.3)
        vid = s.get("video") or {}
        return video_tile(raw / f"video-{vid.get('id', 'x')}.png", (vid.get("duration_ms") or 0) / 1000)

    with ThreadPoolExecutor(4) as ex:
        images = list(ex.map(fetch_one, kept))
    outdir = DECKS / talk_id / "thumbs"
    outdir.mkdir(parents=True, exist_ok=True)
    width = max(2, len(str(len(images))))
    for i, src in enumerate(images, 1):
        dst = outdir / f"p-{i:0{width}d}.jpg"
        im = Image.open(src).convert("RGB")
        im.thumbnail((THUMB_WIDTH, THUMB_WIDTH * 2))
        im.save(dst, quality=70)
    return thumbs_for(talk_id)


def _fetch_youtube_thumbs(talk_id: str, youtube_id: str, t_starts: list[float]) -> list[Path]:
    ytdlp = str(ROOT / ".venv" / "bin" / "yt-dlp")
    if not Path(ytdlp).exists():
        ytdlp = shutil.which("yt-dlp") or ""
    if not ytdlp or not shutil.which("ffmpeg") or not t_starts:
        return []
    lo = max(0.0, float(t_starts[0]) - 2.0)
    hi = float(t_starts[-1]) + 25.0
    work = DECKS / talk_id / "yt"
    work.mkdir(parents=True, exist_ok=True)
    clip = work / "clip.mp4"
    if not clip.exists():
        url = f"https://www.youtube.com/watch?v={youtube_id}"
        cmd = [ytdlp, "-q", "--no-warnings",
               "-f", "bv*[height<=480][ext=mp4]/b[height<=480]/b",
               "--merge-output-format", "mp4",
               "--download-sections", f"*{lo:.1f}-{hi:.1f}",
               "-o", str(work / "clip.%(ext)s"), url]
        subprocess.run(cmd, check=True, timeout=1800)
    if not clip.exists():
        found = sorted(work.glob("clip.*"))
        if not found:
            return []
        clip = found[0]
    outdir = DECKS / talk_id / "thumbs"
    outdir.mkdir(parents=True, exist_ok=True)
    width = max(2, len(str(len(t_starts))))
    for i, t0 in enumerate(t_starts, 1):
        t_next = float(t_starts[i]) if i < len(t_starts) else float(t0) + 10.0
        rep = max(float(t0) - lo + 0.5, min(t_next - lo - 0.5, float(t0) - lo + 12.0))
        dst = outdir / f"p-{i:0{width}d}.jpg"
        subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                        "-ss", f"{max(0.0, rep):.2f}", "-i", str(clip),
                        "-frames:v", "1", "-vf", f"scale={THUMB_WIDTH}:-2", "-q:v", "4", str(dst)],
                       check=True, timeout=120)
    return thumbs_for(talk_id)


def ensure_thumbs(talk_id: str) -> list[Path]:
    thumbs = thumbs_for(talk_id)
    if thumbs or os.environ.get("OTK_NO_FETCH") == "1" or not DB_PATH.exists():
        return thumbs
    from .db import connect
    from .fetch import download
    from .ingest import render_thumbs

    pdf = DECKS / talk_id / "slides.pdf"
    if pdf.exists() and pdf.stat().st_size > 0:
        return render_thumbs(pdf, DECKS / talk_id / "thumbs")

    con = connect()
    try:
        row = con.execute("SELECT slides_url, slideslive_id, youtube_id FROM talks WHERE id=?",
                          (talk_id,)).fetchone()
        if not row:
            return []
        total_row = con.execute("SELECT MAX(end_sec) FROM transcripts WHERE talk_id=?", (talk_id,)).fetchone()
        total_sec = total_row[0] if total_row else None
        t_rows = con.execute("SELECT t_start FROM pages WHERE talk_id=? ORDER BY page_no", (talk_id,)).fetchall()
        t_starts = [r[0] for r in t_rows if r[0] is not None]
    finally:
        con.close()

    slides_url = (row["slides_url"] or "").strip()
    sl_id = (row["slideslive_id"] or "").strip()
    yt_id = (row["youtube_id"] or "").strip()

    if slides_url and slides_url.lower().split("?")[0].endswith(".pdf"):
        try:
            print(f"[otk] fetching slides PDF for {talk_id}...", file=sys.stderr)
            download(slides_url, pdf)
            thumbs = render_thumbs(pdf, DECKS / talk_id / "thumbs")
            if thumbs:
                return thumbs
        except Exception as exc:
            print(f"[otk] warning: PDF fetch failed for {talk_id} ({exc})", file=sys.stderr)

    if sl_id:
        try:
            print(f"[otk] fetching SlidesLive thumbnails for {talk_id}...", file=sys.stderr)
            thumbs = _fetch_slideslive_thumbs(talk_id, sl_id, total_sec)
            if thumbs:
                return thumbs
        except Exception as exc:
            print(f"[otk] warning: SlidesLive fetch failed for {talk_id} ({exc})", file=sys.stderr)

    if yt_id and t_starts:
        try:
            print(f"[otk] fetching YouTube keyframes for {talk_id}...", file=sys.stderr)
            thumbs = _fetch_youtube_thumbs(talk_id, yt_id, t_starts)
            if thumbs:
                return thumbs
        except Exception as exc:
            print(f"[otk] warning: YouTube fetch failed for {talk_id} ({exc})", file=sys.stderr)

    return []


def contact_sheet(talk_id: str, pages: tuple[int, int] | None = None, *, cols: int = 5,
                  tile_w: int = 320, max_pages: int = 72) -> Path | None:
    thumbs = ensure_thumbs(talk_id)
    if not thumbs:
        return None
    a, b = pages or (1, len(thumbs))
    a, b = max(1, a), min(len(thumbs), b)
    sel = list(range(a, b + 1))[:max_pages]
    ims = [Image.open(thumbs[p - 1]).convert("RGB") for p in sel]
    if not ims:
        return None
    ratio = ims[0].height / ims[0].width
    tile_h = int(tile_w * ratio)
    if len(ims) > 30:
        cols = max(cols, 8)
    cols = min(cols, len(ims))
    rows = (len(ims) + cols - 1) // cols
    pad, label_h = 6, 22
    sheet = Image.new("RGB", (cols * (tile_w + pad) + pad, rows * (tile_h + label_h + pad) + pad), "white")
    draw = ImageDraw.Draw(sheet)
    font = _font(15)
    for i, (p, im) in enumerate(zip(sel, ims)):
        r, c = divmod(i, cols)
        x = pad + c * (tile_w + pad)
        y = pad + r * (tile_h + label_h + pad)
        draw.text((x + 2, y + 2), f"p{p}", fill=(200, 30, 30), font=font)
        sheet.paste(im.resize((tile_w, tile_h)), (x, y + label_h))
        draw.rectangle([x - 1, y + label_h - 1, x + tile_w, y + label_h + tile_h], outline=(180, 180, 180))
    name = "sheet.jpg" if pages is None else f"sheet-p{a}-{b}.jpg"
    out = DECKS / talk_id / name
    sheet.save(out, quality=80)
    return out


def rel(p: Path) -> str:
    return str(p.relative_to(DATA))
