"""Harvester for the shared "virtual conference" platform used by
icml.cc, iclr.cc, neurips.cc, cvpr.thecvf.com (and other *.thecvf.com sites).

Listing:  {base}/virtual/{year}/events/oral   -> links /virtual/{year}/oral/{id}
Detail:   {base}/virtual/{year}/oral/{id}     -> title, authors, abstract, Slides PDF,
          SlidesLive presentationId, project page, OpenReview/paper links, poster link.
If an oral page has no slides, its paired poster page is tried (authors often upload there).
"""
import html
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.parse import urljoin

from .. import DECKS
from ..db import connect, upsert_talk
from ..fetch import download, get
from ..ingest import ingest_pdf

SITES = {
    "icml": "https://icml.cc",
    "iclr": "https://iclr.cc",
    "neurips": "https://neurips.cc",
    "cvpr": "https://cvpr.thecvf.com",
    "iccv": "https://iccv.thecvf.com",
    "eccv": "https://eccv.ecva.net",
    "wacv": "https://wacv.thecvf.com",
}


def _text(fragment: str) -> str:
    fragment = re.sub(r"<[^>]+>", " ", fragment)
    return re.sub(r"\s+", " ", html.unescape(fragment)).strip()


def _first(pattern: str, page: str, flags=re.S | re.I) -> str | None:
    m = re.search(pattern, page, flags)
    return m.group(1) if m else None


def list_events(venue: str, year: int, kind: str = "oral") -> list[str]:
    base = SITES[venue]
    page = get(f"{base}/virtual/{year}/events/{kind}")
    ids = re.findall(rf"/virtual/{year}/{kind}/(\d+)", page)
    seen, out = set(), []
    for i in ids:
        if i not in seen:
            seen.add(i)
            out.append(i)
    return out


def parse_event(page: str, base: str) -> dict:
    title = _first(r'<h1 class="event-title">(.*?)</h1>', page) or _first(r"<title>(.*?)</title>", page) or ""
    title = re.sub(r"^(ICML|ICLR|NeurIPS|CVPR|ICCV|ECCV|WACV)\s+(Oral|Poster|Spotlight)\s+", "", _text(title))
    authors = _first(r'<div class="event-organizers">(.*?)</div>', page)
    abstract = _first(r'<div class="abstract-text-inner">(.*?)</div>', page)
    session = _first(r'<div class="session-info">(.*?)</div>', page)
    slides = None
    for m in re.finditer(r'<a\s[^>]*href="([^"]+)"[^>]*>(.*?)</a>', page, re.S | re.I):
        href, inner = m.group(1), m.group(0)
        if re.search(r'title="Slides"', inner, re.I) or (re.search(r"/Slides/", href) and href.lower().endswith(".pdf")):
            slides = urljoin(base, href)
            break
    project = _first(r'<a class="action-btn project" href="([^"]+)"', page)
    openreview = _first(r'href="(https?://openreview\.net/(?:forum|pdf)\?id=[^"]+)"', page)
    paper = openreview or _first(r'href="([^"]+)"[^>]*>\s*(?:<i[^>]*></i>\s*)?(?:Paper|PDF)\s*<', page)
    sl_id = _first(r"presentationId:\s*'(\d+)'", page) or _first(r'presentation-embed-(\d+)', page)
    yt = _first(r'youtube(?:-nocookie)?\.com/(?:embed/|watch\?v=)([\w-]{11})', page)
    poster = _first(r'href="(/virtual/\d+/poster/\d+)"', page)
    return {
        "title": title,
        "authors": _text(authors) if authors else None,
        "abstract": _text(abstract) if abstract else None,
        "session": _text(session) if session else None,
        "slides_url": slides,
        "project_url": project,
        "paper_url": urljoin(base, paper) if paper else None,
        "slideslive_id": sl_id,
        "youtube_id": yt,
        "video_url": f"https://slideslive.com/{sl_id}" if sl_id else (f"https://www.youtube.com/watch?v={yt}" if yt else None),
        "poster_path": poster,
    }


def fetch_event(base: str, year: int, kind: str, eid: str) -> dict:
    url = f"{base}/virtual/{year}/{kind}/{eid}"
    ev = parse_event(get(url), base)
    if not ev["slides_url"] and ev["poster_path"]:
        pv = parse_event(get(urljoin(base, ev["poster_path"])), base)
        for k in ("slides_url", "slideslive_id", "youtube_id", "video_url", "paper_url", "project_url"):
            ev[k] = ev[k] or pv[k]
    ev["page_url"] = url
    return ev


def harvest(venue: str, year: int, *, kind: str = "oral", limit: int | None = None,
            pdfs: bool = True, thumbs: bool = True, workers: int = 4, log=print) -> dict:
    """Metadata for every event first (one short transaction), then PDFs downloaded
    concurrently and ingested one by one in this thread as they land."""
    base = SITES[venue]
    ids = list_events(venue, year, kind)
    if limit:
        ids = ids[:limit]
    log(f"[{venue}{year}] {len(ids)} {kind} events")
    stats = {"events": len(ids), "with_slides": 0, "ingested": 0, "errors": 0}

    def one(eid):
        try:
            return eid, fetch_event(base, year, kind, eid), None
        except Exception as e:
            return eid, None, e

    with ThreadPoolExecutor(workers) as ex:
        events = list(ex.map(one, ids))
    con = connect()
    todo = []
    for eid, ev, err in events:
        talk_id = f"{venue}{year}-{kind}-{eid}"
        if err:
            stats["errors"] += 1
            log(f"  {talk_id}: ERROR {err}")
            continue
        page_url = ev.pop("page_url")
        upsert_talk(con, {**ev, "id": talk_id, "venue": venue, "year": year, "kind": kind,
                          "page_url": page_url, "source_id": f"{venue}-virtual"})
        if ev["slides_url"]:
            stats["with_slides"] += 1
            if ev["slides_url"].lower().split("?")[0].endswith(".pdf"):
                todo.append((talk_id, ev))
    con.commit()
    log(f"[{venue}{year}] metadata done: {stats['with_slides']}/{len(ids)} have slides")
    if not pdfs:
        con.close()
        return stats
    done_ids = {r[0] for r in con.execute(f"SELECT id FROM talks WHERE venue=? AND year=? AND n_pages>0", (venue, year))}
    todo = [(t, ev) for t, ev in todo if t not in done_ids]

    def dl(item):
        talk_id, ev = item
        try:
            return talk_id, ev, download(ev["slides_url"], DECKS / talk_id / "slides.pdf"), None
        except Exception as e:
            return talk_id, ev, None, e

    with ThreadPoolExecutor(workers) as ex:
        futs = [ex.submit(dl, it) for it in todo]
        for n, fut in enumerate(as_completed(futs), 1):
            talk_id, ev, pdf, err = fut.result()
            if err:
                stats["errors"] += 1
                log(f"  [{n}/{len(todo)}] {talk_id}: ERROR {err}")
                continue
            try:
                pages = ingest_pdf(talk_id, pdf, thumbs=thumbs, con=con)
                con.commit()
                stats["ingested"] += 1
                log(f"  [{n}/{len(todo)}] {talk_id}: {pages} pages — {ev['title'][:70]}")
            except Exception as e:
                con.rollback()
                stats["errors"] += 1
                log(f"  [{n}/{len(todo)}] {talk_id}: INGEST ERROR {e}")
    con.close()
    return stats
