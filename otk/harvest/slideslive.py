"""SlidesLive harvester: slide images + slide timings + English transcript for talks that carry a
slideslive_id (icml/iclr/neurips virtual pages embed one for nearly every oral; CoRL 2020-2023 too).

  https://slideslive.com/{id}                         -> player_token
  https://slideslive.com/player/{id}?player_token=... -> #EXT-SL-* lines: VOD-SLIDES-JSON-URL, VOD-SUBTITLES
  slides.json                                         -> [{type: image|video, image:{name,extname}, time(ms)}]
  https://slideslive-slides.b-cdn.net/{id}/slides/original/{name}{ext}?class=432   (≈100 KB png)

Animation builds show up as separate quick slides. A burst of slides each shown < BUILD_SEC is
collapsed into its last frame (the completed build); the transcript of the burst is kept.
Talks that already have a slides PDF only get their transcript stored (transcripts table).
"""
import json
import re
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .. import DECKS
from ..db import connect
from ..fetch import download, get
from ..ingest import ingest_images

CDN = "https://slideslive-slides.b-cdn.net"
# fetched first: closest to the owner's field (robotics / embodied AI / vision)
PRIORITY = re.compile(r"robot|embodied|manipulat|grasp|locomot|navigat|policy|policies|vision-language-action|\bvla\b|"
                      r"world model|reinforcement|imitation|control|driving|3d|video|scene|vision|visual|image|"
                      r"diffusion|generat|multimodal|agent", re.I)
BUILD_SEC = 4.0


def player_meta(sl_id: str) -> dict:
    page = get(f"https://slideslive.com/{sl_id}", cache=False)
    m = re.search(r"player_token=([A-Za-z0-9._-]+)", page) or re.search(r'data-player-token="([^"]+)"', page)
    if not m:
        raise RuntimeError("no player token")
    txt = get(f"https://slideslive.com/player/{sl_id}?player_token={m.group(1)}", cache=False)
    meta = {}
    for line in txt.splitlines():
        if line.startswith("#EXT-SL-"):
            k, _, v = line[8:].partition(":")
            meta[k] = v
    return meta


def parse_vtt(vtt: str) -> list[tuple[float, float, str]]:
    def sec(t):
        h, m, s = (["0"] + t.split(":"))[-3:]
        return int(h) * 3600 + int(m) * 60 + float(s.replace(",", "."))
    cues = []
    for block in re.split(r"\n\s*\n", vtt):
        m = re.search(r"([\d:.,]+)\s*-->\s*([\d:.,]+)[^\n]*\n(.+)", block, re.S)
        if m:
            text = re.sub(r"<[^>]+>", "", m.group(3)).replace("\n", " ").strip()
            if text:
                cues.append((sec(m.group(1)), sec(m.group(2)), text))
    return cues


def transcript(meta: dict) -> list[tuple[float, float, str]]:
    subs = json.loads(meta.get("VOD-SUBTITLES") or "[]")
    en = [s for s in subs if (s.get("language") or "").startswith("en")] or subs
    if not en or not en[0].get("webvtt_url"):
        return []
    return parse_vtt(get(en[0]["webvtt_url"], cache=True))


def collapse(slides: list[dict], total_sec: float | None) -> list[dict]:
    """[(slide, start, end)] with build bursts merged into their final frame."""
    timed = []
    for i, s in enumerate(slides):
        start = s["time"] / 1000
        end = slides[i + 1]["time"] / 1000 if i + 1 < len(slides) else (total_sec or start + 30)
        timed.append({**s, "start": start, "end": end})
    out, burst_start = [], None
    for s in timed:
        if burst_start is None:
            burst_start = s["start"]
        if s["end"] - s["start"] >= BUILD_SEC or s is timed[-1] or s["type"] == "video":
            out.append({**s, "start": burst_start})
            burst_start = None
    return out


def video_tile(path: Path, seconds: float) -> Path:
    from PIL import Image, ImageDraw
    im = Image.new("RGB", (640, 360), (60, 60, 70))
    d = ImageDraw.Draw(im)
    d.text((240, 160), f"VIDEO CLIP  {seconds:.0f}s", fill=(255, 255, 255))
    im.save(path)
    return path


def harvest_talk(con, talk_id: str, sl_id: str, *, with_slides: bool, workers: int = 4) -> str:
    meta = player_meta(sl_id)
    cues = transcript(meta)
    con.execute("DELETE FROM transcripts WHERE talk_id=?", (talk_id,))
    con.executemany("INSERT INTO transcripts (talk_id, start_sec, end_sec, text, source) VALUES (?,?,?,?,?)",
                    [(talk_id, a, b, t, "slideslive") for a, b, t in cues])
    con.execute("UPDATE talks SET has_transcript=? WHERE id=?", (int(bool(cues)), talk_id))
    con.commit()
    if not with_slides:
        return f"transcript {len(cues)} cues"
    js = meta.get("VOD-SLIDES-JSON-URL")
    if not js:
        return f"no slides json; transcript {len(cues)} cues"
    slides = json.loads(get(js, cache=True)).get("slides", [])
    if not slides:
        return "empty slides json"
    total = cues[-1][1] if cues else None
    kept = collapse(slides, total)
    raw = DECKS / talk_id / "sl"
    raw.mkdir(parents=True, exist_ok=True)

    def fetch(s):
        if s["type"] == "image":
            img = s["image"]
            ext = img.get("extname") or ".png"
            return download(f"{CDN}/{sl_id}/slides/original/{img['name']}{ext}?class=432",
                            raw / f"{img['name']}{ext}", min_interval=0.3)
        vid = s.get("video") or {}
        return video_tile(raw / f"video-{vid.get('id', 'x')}.png", (vid.get("duration_ms") or 0) / 1000)

    with ThreadPoolExecutor(workers) as ex:
        images = list(ex.map(fetch, kept))
    spoken = [" ".join(t for a, b, t in cues if s["start"] - 0.5 <= a < s["end"]) for s in kept]
    texts = ["[video clip]" if s["type"] == "video" else "" for s in kept]
    n = ingest_images(talk_id, images, texts, spoken=spoken, t_start=[s["start"] for s in kept], con=con)
    con.execute("UPDATE talks SET slides_url=COALESCE(slides_url, ?) WHERE id=?",
                (f"https://slideslive.com/{sl_id}", talk_id))
    con.commit()
    return f"{n} slides (from {len(slides)} incl. builds), {len(cues)} cues"


def harvest(*, venues=None, years=None, limit=None, transcripts_for_pdf=True, talk_workers=4, log=print) -> dict:
    con = connect()
    where, params = ["slideslive_id IS NOT NULL"], []
    if venues:
        where.append(f"venue IN ({','.join('?' * len(venues))})"); params += venues
    if years:
        where.append(f"year IN ({','.join('?' * len(years))})"); params += years
    rows = con.execute(f"SELECT id, slideslive_id, n_pages, slides_url, has_transcript, title, abstract FROM talks"
                       f" WHERE {' AND '.join(where)} ORDER BY venue, year, id", params).fetchall()
    rows = sorted(rows, key=lambda r: -len(PRIORITY.findall(f"{r['title']} {(r['abstract'] or '')[:600]}")))
    todo = []
    for r in rows:
        has_pdf = (DECKS / r["id"] / "slides.pdf").exists() and r["n_pages"]
        has_sl_deck = (DECKS / r["id"] / "sl").exists() and r["n_pages"]
        if has_pdf and (r["has_transcript"] or not transcripts_for_pdf):
            continue
        if has_sl_deck:
            continue
        todo.append((r["id"], r["slideslive_id"], not has_pdf))
    if limit:
        todo = todo[:limit]
    log(f"slideslive: {len(todo)} talks to fetch")
    con.close()
    st = {"talks": len(todo), "ok": 0, "errors": 0}

    def work(item):
        tid, sl, with_slides = item
        c = connect()
        try:
            return tid, harvest_talk(c, tid, sl, with_slides=with_slides), None
        except Exception as e:
            c.rollback()
            return tid, None, e
        finally:
            c.close()

    with ThreadPoolExecutor(talk_workers) as ex:
        for n, (tid, msg, err) in enumerate(ex.map(work, todo), 1):
            if err:
                st["errors"] += 1
                log(f"  [{n}/{len(todo)}] {tid}: ERROR {err}")
            else:
                st["ok"] += 1
                log(f"  [{n}/{len(todo)}] {tid}: {msg}")
    return st
