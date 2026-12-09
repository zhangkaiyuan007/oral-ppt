"""Lexical retrieval over segments / pages (SQLite FTS5, BM25)."""
import json
import re

STOP = set("""a an the of for to in on and or with by from as at is are be this that we our you
it its into via using use based new towards toward how what why when can do does not""".split())


def fts_query(text: str, raw: bool = False) -> str:
    """Free text -> OR-of-terms FTS5 query (quoted to dodge FTS syntax)."""
    if raw:
        return text
    toks = [t for t in re.findall(r"[A-Za-z][A-Za-z0-9\-]+|\d+", text.lower()) if t not in STOP]
    toks = list(dict.fromkeys(toks))
    return " OR ".join(f'"{t}"' for t in toks) if toks else '""'


def _filters(args: dict, alias: str = "t") -> tuple[str, list]:
    where, params = [], []
    for col in ("venue", "year", "kind"):
        vals = args.get(col)
        if vals:
            where.append(f"{alias}.{col} IN ({','.join('?' * len(vals))})")
            params += vals
    if args.get("contribution"):
        where.append(f"p.contribution IN ({','.join('?' * len(args['contribution']))})")
        params += args["contribution"]
    if args.get("archetype"):
        where.append(f"p.archetype IN ({','.join('?' * len(args['archetype']))})")
        params += args["archetype"]
    if args.get("topic"):
        for tp in args["topic"]:
            where.append(f"LOWER({alias}.topics) LIKE ?")
            params.append(f"%{tp.lower()}%")
    return (" AND " + " AND ".join(where)) if where else "", params


def search_segments(con, query: str, *, roles=None, k: int = 10, per_talk: int = 1, raw=False, **filt) -> list[dict]:
    where, params = _filters(filt)
    role_sql = ""
    if roles:
        role_sql = f" AND f.role IN ({','.join('?' * len(roles))})"
    sql = f"""
      SELECT f.seg_id, bm25(segments_fts, 0,0,0, 1.0, 3.0, 2.0, 1.0) AS score,
             s.talk_id, s.seg_no, s.role, s.page_start, s.page_end, s.headline, s.summary, s.devices,
             t.title, t.venue, t.year, t.kind, t.slides_url, t.video_url, p.contribution, p.archetype
      FROM segments_fts f
      JOIN segments s ON s.id = f.seg_id
      JOIN talks t ON t.id = s.talk_id
      LEFT JOIN profiles p ON p.talk_id = s.talk_id
      WHERE segments_fts MATCH ? {role_sql} {where}
      ORDER BY score LIMIT ?"""
    rows = con.execute(sql, [fts_query(query, raw)] + (roles or []) + params + [k * 8]).fetchall()
    out, per = [], {}
    for r in rows:
        if per.get(r["talk_id"], 0) >= per_talk:
            continue
        per[r["talk_id"]] = per.get(r["talk_id"], 0) + 1
        d = dict(r)
        d["devices"] = json.loads(d["devices"] or "[]")
        out.append(d)
        if len(out) >= k:
            break
    return out


def search_pages(con, query: str, *, k: int = 10, per_talk: int = 1, raw=False, **filt) -> list[dict]:
    where, params = _filters(filt)
    sql = f"""
      SELECT f.talk_id, f.page_no, bm25(pages_fts, 0,0, 0.5, 3.0, 1.0, 0.7) AS score,
             pg.headline, substr(pg.text,1,400) AS snippet, pg.thumb,
             t.title, t.venue, t.year, t.kind, p.contribution, p.archetype
      FROM pages_fts f
      JOIN pages pg ON pg.talk_id = f.talk_id AND pg.page_no = f.page_no
      JOIN talks t ON t.id = f.talk_id
      LEFT JOIN profiles p ON p.talk_id = f.talk_id
      WHERE pages_fts MATCH ? {where}
      ORDER BY score LIMIT ?"""
    rows = con.execute(sql, [fts_query(query, raw)] + params + [k * 8]).fetchall()
    out, per = [], {}
    for r in rows:
        if per.get(r["talk_id"], 0) >= per_talk:
            continue
        per[r["talk_id"]] = per.get(r["talk_id"], 0) + 1
        out.append(dict(r))
        if len(out) >= k:
            break
    return out
