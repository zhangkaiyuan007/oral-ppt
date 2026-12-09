"""otk command line. Run via bin/otk."""
import argparse
import json
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path

from . import DATA, DECKS, ROOT
from .db import connect, replace_segments, upsert_talk

TAXONOMY = ROOT / "paradigm" / "taxonomy.json"


def _range(s: str | None) -> tuple[int, int] | None:
    if not s:
        return None
    a, _, b = s.partition("-")
    return int(a), int(b or a)


def _taxonomy() -> dict:
    return json.loads(TAXONOMY.read_text()) if TAXONOMY.exists() else {}


# ---------------------------------------------------------------- harvest / add
def cmd_harvest_virtual(a):
    from .harvest.virtual_site import harvest
    st = harvest(a.venue, a.year, kind=a.kind, limit=a.limit, pdfs=not a.no_pdf, thumbs=not a.no_thumbs,
                 log=lambda m: print(m, flush=True))
    print(json.dumps(st))


def cmd_harvest_slideslive(a):
    from .harvest.slideslive import harvest
    st = harvest(venues=a.venue, years=a.year, limit=a.limit, transcripts_for_pdf=not a.skip_pdf_transcripts,
                 log=lambda m: print(m, flush=True))
    print(json.dumps(st))


def cmd_add_youtube(a):
    """One talk from a YouTube URL, or many from a JSONL file of {id, venue, year, title, url, start?, end?, ...}."""
    from .harvest.youtube import add_youtube
    items = []
    if a.jsonl:
        items = [json.loads(l) for l in Path(a.jsonl).read_text().splitlines() if l.strip()]
    else:
        items = [{"id": a.id, "venue": a.venue, "year": a.year, "title": a.title, "kind": a.kind,
                  "authors": a.authors, "paper_url": a.paper_url, "url": a.url, "start": a.start, "end": a.end}]
    con = connect()
    done = {r[0] for r in con.execute("SELECT id FROM talks WHERE n_pages > 0")}
    con.close()
    for it in items:
        if it["id"] in done and not a.force:
            print(f"skip {it['id']} (already ingested)")
            continue
        url, start, end = it.pop("url"), it.pop("start", None), it.pop("end", None)
        it.setdefault("kind", "oral")
        try:
            add_youtube(it, url, start=start, end=end, log=lambda m: print(m, flush=True))
        except Exception as e:
            print(f"ERROR {it['id']}: {e}", flush=True)


def cmd_add(a):
    """Add one talk by hand (author-page slides, a deck you were sent, ...)."""
    from .fetch import download
    from .ingest import ingest_pdf
    con = connect()
    upsert_talk(con, {"id": a.id, "venue": a.venue, "year": a.year, "kind": a.kind, "title": a.title,
                      "authors": a.authors, "slides_url": a.slides_url, "video_url": a.video_url,
                      "paper_url": a.paper_url, "project_url": a.project_url, "source_id": "manual"})
    pdf = None
    if a.pdf:
        pdf = DECKS / a.id / "slides.pdf"
        pdf.parent.mkdir(parents=True, exist_ok=True)
        pdf.write_bytes(Path(a.pdf).read_bytes())
    elif a.slides_url and a.slides_url.lower().split("?")[0].endswith(".pdf"):
        pdf = download(a.slides_url, DECKS / a.id / "slides.pdf")
    if pdf:
        print(f"{a.id}: {ingest_pdf(a.id, pdf, con=con)} pages")
    con.commit()


# ---------------------------------------------------------------- stats
def cmd_stats(a):
    con = connect()
    print("venue  year  talks  with_slides  pages  llm_labeled  heuristic")
    for r in con.execute("""
        SELECT t.venue, t.year, COUNT(*) n, SUM(t.has_slides) s, SUM(t.n_pages) p,
          SUM(EXISTS(SELECT 1 FROM segments g WHERE g.talk_id=t.id AND g.labeler LIKE 'llm%')) l,
          SUM(EXISTS(SELECT 1 FROM segments g WHERE g.talk_id=t.id AND g.labeler='heuristic')) h
        FROM talks t GROUP BY t.venue, t.year ORDER BY t.venue, t.year"""):
        print(f"{r['venue']:<7}{r['year']:<6}{r['n']:<7}{r['s'] or 0:<13}{r['p'] or 0:<7}{r['l'] or 0:<13}{r['h'] or 0}")
    tot = con.execute("SELECT COUNT(*), SUM(has_slides), SUM(n_pages) FROM talks").fetchone()
    print(f"TOTAL talks={tot[0]} decks={tot[1]} pages={tot[2]}")


# ---------------------------------------------------------------- search / show / sheet
def _filt(a) -> dict:
    return {"venue": a.venue, "year": a.year, "kind": a.kind, "contribution": a.contribution,
            "archetype": a.archetype, "topic": a.topic}


def cmd_search(a):
    from .search import search_pages, search_segments
    con = connect()
    q = " ".join(a.query)
    if a.pages:
        rows = search_pages(con, q, k=a.k, per_talk=a.per_talk, raw=a.raw, **_filt(a))
    else:
        rows = search_segments(con, q, roles=a.role, k=a.k, per_talk=a.per_talk, raw=a.raw, **_filt(a))
    if a.sheets:
        from .sheet import contact_sheet
        for r in rows:
            rng = (r["page_start"], r["page_end"]) if "page_start" in r else (r["page_no"], r["page_no"])
            p = contact_sheet(r["talk_id"], rng, cols=min(4, rng[1] - rng[0] + 1))
            r["sheet"] = str(p) if p else None
    _emit(rows, a.json)


def _emit(rows: list[dict], as_json: bool):
    if as_json:
        print(json.dumps(rows, ensure_ascii=False, indent=1))
        return
    for i, r in enumerate(rows, 1):
        where = f"p{r['page_start']}-{r['page_end']}" if "page_start" in r else f"p{r['page_no']}"
        print(f"{i:>2}. [{r.get('role', 'page')}] {r['talk_id']} {where}  ({r['venue']} {r['year']}, "
              f"{r.get('contribution') or '?'}/{r.get('archetype') or '?'})  score={r.get('score', r.get('rrf', 0)):.3f}")
        print(f"    title: {r['title'][:110]}")
        if r.get("headline"):
            print(f"    headline: {r['headline'][:160]}")
        if r.get("summary"):
            print(f"    summary: {r['summary'][:300]}")
        if r.get("devices"):
            print(f"    devices: {', '.join(r['devices'])}")
        if r.get("snippet"):
            print(f"    text: {r['snippet'][:240].replace(chr(10), ' / ')}")
        if r.get("sheet"):
            print(f"    sheet: {r['sheet']}")


def cmd_show(a):
    con = connect()
    t = con.execute("SELECT * FROM talks WHERE id=?", (a.talk_id,)).fetchone()
    if not t:
        sys.exit(f"no talk {a.talk_id}")
    prof = con.execute("SELECT * FROM profiles WHERE talk_id=?", (a.talk_id,)).fetchone()
    from .db import best_labeler
    lab = best_labeler(con, a.talk_id)
    segs = con.execute("SELECT * FROM segments WHERE talk_id=? AND labeler=? ORDER BY seg_no",
                       (a.talk_id, lab)).fetchall() if lab else []
    rng = _range(a.pages)
    pages = con.execute("SELECT page_no, headline, text, spoken, t_start, thumb FROM pages WHERE talk_id=? ORDER BY page_no",
                        (a.talk_id,)).fetchall()
    if rng:
        pages = [p for p in pages if rng[0] <= p["page_no"] <= rng[1]]
    if a.json:
        print(json.dumps({"talk": dict(t), "profile": dict(prof) if prof else None,
                          "segments": [dict(s) for s in segs],
                          "pages": [dict(p) for p in pages] if a.text else None}, ensure_ascii=False, indent=1))
        return
    print(f"# {t['title']}\n{t['venue'].upper()} {t['year']} {t['kind']} — {t['authors'] or ''}")
    for k in ("page_url", "slides_url", "video_url", "project_url", "paper_url"):
        if t[k]:
            print(f"{k}: {t[k]}")
    print(f"pages: {t['n_pages']}  deck dir: {DECKS / a.talk_id}")
    if prof:
        print(f"contribution={prof['contribution']} archetype={prof['archetype']} slides={prof['n_slides']}")
        print(f"hook: {prof['hook']}\ntakeaway: {prof['takeaway']}")
    if segs:
        print(f"\n## segments ({lab})")
        for s in segs:
            print(f"  {s['seg_no']:>2}. p{s['page_start']}-{s['page_end']} [{s['role']}] {s['headline'] or ''}")
            if s["summary"]:
                print(f"      {s['summary']}")
            dev = json.loads(s["devices"] or "[]")
            if dev:
                print(f"      devices: {', '.join(dev)}")
    if a.text:
        print("\n## page text")
        for p in pages:
            ts = f"  (video {int(p['t_start'] // 60)}:{int(p['t_start'] % 60):02d})" if p["t_start"] is not None else ""
            print(f"--- p{p['page_no']} | {p['headline']}{ts}\n{(p['text'] or '')[:a.max_chars]}")
            if p["spoken"]:
                print(f"    [spoken] {p['spoken'][:a.max_chars]}")


def cmd_sheet(a):
    from .sheet import contact_sheet
    p = contact_sheet(a.talk_id, _range(a.pages), cols=a.cols)
    print(p if p else "no thumbnails")


# ---------------------------------------------------------------- labeling I/O
def cmd_export(a):
    """Dump compact decks for an LLM labeler (and build their contact sheets)."""
    from .sheet import contact_sheet
    con = connect()
    if a.ids:
        ids = a.ids
    else:
        cond = "t.has_slides=1"
        if a.unlabeled:
            cond += " AND NOT EXISTS (SELECT 1 FROM segments g WHERE g.talk_id=t.id AND g.labeler LIKE 'llm%')"
        if a.venue:
            cond += f" AND t.venue IN ({','.join(repr(v) for v in a.venue)})"
        ids = [r[0] for r in con.execute(f"SELECT t.id FROM talks t WHERE {cond} ORDER BY t.venue, t.year, t.id")]
        ids = ids[a.offset:a.offset + a.n] if a.n else ids[a.offset:]
    decks = []
    for tid in ids:
        t = con.execute("SELECT id, venue, year, kind, title, abstract, n_pages FROM talks WHERE id=?", (tid,)).fetchone()
        pages = con.execute("SELECT page_no, text, spoken FROM pages WHERE talk_id=? ORDER BY page_no", (tid,)).fetchall()
        sheet = contact_sheet(tid) if a.sheets else None
        decks.append({**dict(t), "abstract": (t["abstract"] or "")[:1200],
                      "sheet": str(sheet) if sheet else None,
                      "pages": [{"p": p["page_no"], "text": (p["text"] or "")[:a.max_chars],
                                 **({"spoken": p["spoken"][:a.max_chars]} if p["spoken"] else {})} for p in pages]})
    out = json.dumps(decks, ensure_ascii=False, indent=0)
    if a.out:
        Path(a.out).write_text(out)
        print(f"wrote {len(decks)} decks to {a.out}")
    else:
        print(out)


def validate_label(lab: dict, n_pages: int, tax: dict) -> list[str]:
    errs = []
    segs = sorted(lab.get("segments", []), key=lambda s: int(s["page_start"]))
    if not segs:
        return ["no segments"]
    expect = 1
    for s in segs:
        a, b = int(s["page_start"]), int(s["page_end"])
        if a != expect:
            errs.append(f"gap/overlap at p{expect} (segment starts p{a})")
        if b < a:
            errs.append(f"bad range p{a}-{b}")
        expect = b + 1
        if tax.get("roles") and s["role"] not in tax["roles"]:
            errs.append(f"unknown role {s['role']!r}")
        for d in s.get("devices") or []:
            if tax.get("devices") and d not in tax["devices"]:
                errs.append(f"unknown device {d!r}")
    if expect - 1 != n_pages:
        errs.append(f"segments end at p{expect - 1}, deck has {n_pages}")
    if tax.get("archetypes") and lab.get("archetype") and lab["archetype"] not in tax["archetypes"]:
        errs.append(f"unknown archetype {lab['archetype']!r}")
    for k, sec in (("contribution", "contributions"), ("contribution_secondary", "contributions"),
                   ("archetype_secondary", "archetypes")):
        if tax.get(sec) and lab.get(k) and lab[k] not in tax[sec]:
            errs.append(f"unknown {k} {lab[k]!r}")
    if not lab.get("contribution") or not lab.get("archetype"):
        errs.append("contribution and archetype are required")
    return errs


def cmd_import_labels(a):
    con = connect()
    tax = _taxonomy()
    labels = json.loads(Path(a.file).read_text())
    if isinstance(labels, dict):
        labels = labels.get("decks") or [labels]
    ok = bad = 0
    for lab in labels:
        t = con.execute("SELECT n_pages FROM talks WHERE id=?", (lab["talk_id"],)).fetchone()
        if not t:
            print(f"skip unknown {lab['talk_id']}")
            bad += 1
            continue
        errs = validate_label(lab, t["n_pages"], tax)
        if errs and not a.force:
            print(f"REJECT {lab['talk_id']}: {'; '.join(errs)}")
            bad += 1
            continue
        if a.dry_run:
            ok += 1
            continue
        replace_segments(con, lab["talk_id"], lab["segments"], a.labeler)
        con.execute("INSERT OR REPLACE INTO profiles (talk_id, contribution, archetype, arc, hook, takeaway, labeler,"
                    " n_slides, contribution2, archetype2) VALUES (?,?,?,?,?,?,?,?,?,?)",
                    (lab["talk_id"], lab.get("contribution"), lab.get("archetype"),
                     json.dumps([s["role"] for s in sorted(lab["segments"], key=lambda s: int(s["page_start"]))]),
                     lab.get("hook"), lab.get("takeaway"), a.labeler, lab.get("n_slides"),
                     lab.get("contribution_secondary"), lab.get("archetype_secondary")))
        if lab.get("topics"):
            con.execute("UPDATE talks SET topics=? WHERE id=?", (json.dumps(lab["topics"], ensure_ascii=False), lab["talk_id"]))
        ok += 1
    con.commit()
    print(f"{'valid' if a.dry_run else 'imported'} {ok}, rejected {bad}")
    if bad and not ok:
        sys.exit(1)


# ---------------------------------------------------------------- paradigm statistics
def cmd_arcs(a):
    """Empirical paradigm priors: role shares, slide counts, common arcs, per filter."""
    con = connect()
    where, params = ["1=1"], []
    if a.venue:
        where.append(f"t.venue IN ({','.join('?' * len(a.venue))})"); params += a.venue
    if a.contribution:
        where.append(f"p.contribution IN ({','.join('?' * len(a.contribution))})"); params += a.contribution
    if a.archetype:
        where.append(f"p.archetype IN ({','.join('?' * len(a.archetype))})"); params += a.archetype
    if a.topic:
        for tp in a.topic:
            where.append("LOWER(t.topics) LIKE ?"); params.append(f"%{tp.lower()}%")
    rows = con.execute(f"""SELECT t.id, t.n_pages, p.arc, p.archetype, p.contribution FROM profiles p
                           JOIN talks t ON t.id=p.talk_id WHERE {' AND '.join(where)}""", params).fetchall()
    if not rows:
        sys.exit("no labeled talks match")
    print(f"talks: {len(rows)}   median slides: {statistics.median(r['n_pages'] for r in rows)}")
    print("archetypes:", ", ".join(f"{k}={v}" for k, v in Counter(r["archetype"] for r in rows).most_common()))
    print("contributions:", ", ".join(f"{k}={v}" for k, v in Counter(r["contribution"] for r in rows).most_common()))
    share, present, pos = defaultdict(list), Counter(), defaultdict(list)
    for r in rows:
        segs = con.execute("SELECT role, page_start, page_end FROM segments WHERE talk_id=? AND labeler LIKE 'llm%' ORDER BY seg_no", (r["id"],)).fetchall()
        n = max(1, r["n_pages"])
        acc = Counter()
        for s in segs:
            acc[s["role"]] += s["page_end"] - s["page_start"] + 1
            pos[s["role"]].append((s["page_start"] - 1) / n)
        for role, c in acc.items():
            share[role].append(c / n)
            present[role] += 1
    print("\nrole                     in%   share-of-slides(median when present)  typical position")
    for role, c in present.most_common():
        print(f"  {role:<24}{100 * c / len(rows):>4.0f}%  {100 * statistics.median(share[role]):>5.1f}%"
              f"{'':>32}{statistics.median(pos[role]):.2f}")
    print("\nmost common arcs (consecutive duplicates collapsed):")
    frame = {"title", "closing", "non_content", "backup", "signpost"}   # navigation/chrome: not part of the arc

    def collapse(arc):
        out = []
        for x in json.loads(arc or "[]"):
            if x in frame:
                continue
            if not out or out[-1] != x:
                out.append(x)
        return " → ".join(out)
    for arc, c in Counter(collapse(r["arc"]) for r in rows).most_common(a.top):
        print(f"  {c:>3}× {arc}")


# ---------------------------------------------------------------- embeddings (venv only)
def cmd_embed(a):
    from .embed import build
    print(build(force=a.force))


def cmd_match(a):
    from .embed import hybrid
    con = connect()
    rows = hybrid(con, " ".join(a.query), roles=a.role, k=a.k, per_talk=a.per_talk, **_filt(a))
    if a.sheets:
        from .sheet import contact_sheet
        for r in rows:
            p = contact_sheet(r["talk_id"], (r["page_start"], r["page_end"]),
                              cols=min(4, r["page_end"] - r["page_start"] + 1))
            r["sheet"] = str(p) if p else None
    _emit(rows, a.json)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="otk", description="oral talks kit")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("harvest-virtual", help="harvest orals from icml/iclr/neurips/cvpr/iccv/eccv virtual sites")
    p.add_argument("venue"); p.add_argument("year", type=int)
    p.add_argument("--kind", default="oral"); p.add_argument("--limit", type=int)
    p.add_argument("--no-pdf", action="store_true"); p.add_argument("--no-thumbs", action="store_true")
    p.set_defaults(fn=cmd_harvest_virtual)

    p = sub.add_parser("harvest-slideslive", help="slide images + transcript from SlidesLive for talks with a slideslive_id")
    p.add_argument("--venue", nargs="*"); p.add_argument("--year", nargs="*", type=int)
    p.add_argument("--limit", type=int); p.add_argument("--skip-pdf-transcripts", action="store_true")
    p.set_defaults(fn=cmd_harvest_slideslive)

    p = sub.add_parser("add-youtube", help="pseudo-deck from a YouTube talk (keyframes + subtitles)")
    p.add_argument("--jsonl", help="batch file: one {id,venue,year,title,url,start?,end?} per line")
    p.add_argument("--id"); p.add_argument("--venue"); p.add_argument("--year", type=int); p.add_argument("--title")
    p.add_argument("--kind", default="oral"); p.add_argument("--authors"); p.add_argument("--paper-url")
    p.add_argument("--url"); p.add_argument("--start", help="hh:mm:ss into the video"); p.add_argument("--end")
    p.add_argument("--force", action="store_true"); p.set_defaults(fn=cmd_add_youtube)

    p = sub.add_parser("add", help="add one talk by hand (local PDF or slides URL)")
    p.add_argument("--id", required=True); p.add_argument("--venue", required=True)
    p.add_argument("--year", type=int, required=True); p.add_argument("--title", required=True)
    p.add_argument("--kind", default="oral"); p.add_argument("--authors")
    p.add_argument("--pdf"); p.add_argument("--slides-url"); p.add_argument("--video-url")
    p.add_argument("--paper-url"); p.add_argument("--project-url")
    p.set_defaults(fn=cmd_add)

    sub.add_parser("stats").set_defaults(fn=cmd_stats)

    def filters(p):
        p.add_argument("--venue", nargs="*"); p.add_argument("--year", nargs="*", type=int)
        p.add_argument("--kind", nargs="*"); p.add_argument("--contribution", nargs="*")
        p.add_argument("--archetype", nargs="*"); p.add_argument("--topic", nargs="*")
        p.add_argument("--k", type=int, default=8); p.add_argument("--per-talk", type=int, default=1)
        p.add_argument("--json", action="store_true"); p.add_argument("--sheets", action="store_true",
                                                                    help="render a contact sheet per hit")

    p = sub.add_parser("search", help="BM25 search over labeled segments (or --pages)")
    p.add_argument("query", nargs="+"); p.add_argument("--role", nargs="*")
    p.add_argument("--pages", action="store_true"); p.add_argument("--raw", action="store_true")
    filters(p); p.set_defaults(fn=cmd_search)

    p = sub.add_parser("match", help="hybrid (BM25 + embedding) segment matching")
    p.add_argument("query", nargs="+"); p.add_argument("--role", nargs="*")
    filters(p); p.set_defaults(fn=cmd_match)

    p = sub.add_parser("show", help="talk metadata, segments, optional page text")
    p.add_argument("talk_id"); p.add_argument("--pages"); p.add_argument("--text", action="store_true")
    p.add_argument("--max-chars", type=int, default=800); p.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_show)

    p = sub.add_parser("sheet", help="contact sheet image for a deck or page range")
    p.add_argument("talk_id"); p.add_argument("--pages"); p.add_argument("--cols", type=int, default=5)
    p.set_defaults(fn=cmd_sheet)

    p = sub.add_parser("export", help="dump decks for an LLM labeler")
    p.add_argument("--ids", nargs="*"); p.add_argument("--unlabeled", action="store_true")
    p.add_argument("--venue", nargs="*"); p.add_argument("--n", type=int); p.add_argument("--offset", type=int, default=0)
    p.add_argument("--max-chars", type=int, default=700); p.add_argument("--sheets", action="store_true")
    p.add_argument("--out"); p.set_defaults(fn=cmd_export)

    p = sub.add_parser("import-labels", help="import LLM segment labels (validated against paradigm/taxonomy.json)")
    p.add_argument("file"); p.add_argument("--labeler", default="llm:claude")
    p.add_argument("--force", action="store_true")
    p.add_argument("--dry-run", action="store_true", help="validate only, write nothing")
    p.set_defaults(fn=cmd_import_labels)

    p = sub.add_parser("arcs", help="paradigm priors from labeled talks")
    p.add_argument("--venue", nargs="*"); p.add_argument("--contribution", nargs="*")
    p.add_argument("--archetype", nargs="*"); p.add_argument("--topic", nargs="*")
    p.add_argument("--top", type=int, default=8); p.set_defaults(fn=cmd_arcs)

    p = sub.add_parser("embed", help="build segment embeddings (model2vec)")
    p.add_argument("--force", action="store_true"); p.set_defaults(fn=cmd_embed)

    a = ap.parse_args(argv)
    a.fn(a)


if __name__ == "__main__":
    main()
