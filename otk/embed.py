"""Segment embeddings (model2vec static embeddings, CPU, no torch) + hybrid retrieval.

Embeddings cover the best-labeler segments only. Text embedded = role + headline + summary + slide text.
Hybrid = reciprocal-rank fusion of BM25 (segments_fts) and cosine similarity.
"""
import json

import numpy as np

from . import DATA
from .db import best_labeler
from .search import _filters, search_segments

MODEL = "minishlab/potion-retrieval-32M"  # English retrieval-tuned; write match queries in English
EMB = DATA / "emb"
_model = None


def _load():
    global _model
    if _model is None:
        from model2vec import StaticModel
        _model = StaticModel.from_pretrained(MODEL)
    return _model


def _seg_rows(con):
    rows = []
    for (tid,) in con.execute("SELECT DISTINCT talk_id FROM segments"):
        lab = best_labeler(con, tid)
        rows += con.execute("SELECT id, role, headline, summary, text FROM segments WHERE talk_id=? AND labeler=?",
                            (tid, lab)).fetchall()
    return rows


def build(force: bool = False) -> str:
    from .db import connect
    con = connect()
    rows = _seg_rows(con)
    EMB.mkdir(parents=True, exist_ok=True)
    ids_path, vec_path = EMB / "segment_ids.json", EMB / "segments.npy"
    old_ids, old_vec = [], None
    if ids_path.exists() and vec_path.exists() and not force:
        old_ids = json.loads(ids_path.read_text())
        old_vec = np.load(vec_path)
    have = {i: n for n, i in enumerate(old_ids)}
    todo = [r for r in rows if r["id"] not in have]
    keep = [r["id"] for r in rows if r["id"] in have]
    vecs = [old_vec[[have[i] for i in keep]]] if keep else []
    if todo:
        texts = [f"{r['role']}: {r['headline'] or ''}. {r['summary'] or ''}\n{(r['text'] or '')[:1500]}" for r in todo]
        v = _load().encode(texts, show_progress_bar=False)
        vecs.append(v)
    ids = keep + [r["id"] for r in todo]
    mat = np.concatenate(vecs) if vecs else np.zeros((0, 1))
    if len(ids):
        mat = mat / np.maximum(np.linalg.norm(mat, axis=1, keepdims=True), 1e-9)
    np.save(vec_path, mat.astype(np.float32))
    ids_path.write_text(json.dumps(ids))
    return f"embedded {len(ids)} segments ({len(todo)} new) with {MODEL}"


def hybrid(con, query: str, *, roles=None, k: int = 8, per_talk: int = 1, rrf_k: int = 60, **filt) -> list[dict]:
    ids_path, vec_path = EMB / "segment_ids.json", EMB / "segments.npy"
    if not ids_path.exists():
        raise SystemExit("no embeddings yet: run `otk embed`")
    ids = json.loads(ids_path.read_text())
    mat = np.load(vec_path)
    # candidate set under filters
    where, params = _filters(filt)
    role_sql = f" AND s.role IN ({','.join('?' * len(roles))})" if roles else ""
    allowed = {r[0] for r in con.execute(
        f"SELECT s.id FROM segments s JOIN talks t ON t.id=s.talk_id LEFT JOIN profiles p ON p.talk_id=s.talk_id"
        f" WHERE 1=1 {role_sql} {where}", (roles or []) + params)}
    q = _load().encode([query])[0]
    q = q / max(np.linalg.norm(q), 1e-9)
    sims = mat @ q
    order = [i for i in np.argsort(-sims) if ids[i] in allowed][:300]
    dense_rank = {ids[i]: r for r, i in enumerate(order)}
    dense_sim = {ids[i]: float(sims[i]) for i in order}
    lex = search_segments(con, query, roles=roles, k=300, per_talk=10 ** 6, **filt)
    lex_rank = {r["seg_id"]: n for n, r in enumerate(lex)}
    fused = {}
    for sid in set(dense_rank) | set(lex_rank):
        fused[sid] = sum(1.0 / (rrf_k + rk[sid]) for rk in (dense_rank, lex_rank) if sid in rk)
    out, per = [], {}
    for sid in sorted(fused, key=fused.get, reverse=True):
        r = con.execute("""SELECT s.id seg_id, s.talk_id, s.seg_no, s.role, s.page_start, s.page_end, s.headline,
                                  s.summary, s.devices, t.title, t.venue, t.year, t.kind, t.slides_url, t.video_url,
                                  p.contribution, p.archetype
                           FROM segments s JOIN talks t ON t.id=s.talk_id LEFT JOIN profiles p ON p.talk_id=s.talk_id
                           WHERE s.id=?""", (sid,)).fetchone()
        if per.get(r["talk_id"], 0) >= per_talk:
            continue
        per[r["talk_id"]] = per.get(r["talk_id"], 0) + 1
        d = dict(r)
        d["devices"] = json.loads(d["devices"] or "[]")
        d["rrf"] = fused[sid]
        d["cos"] = dense_sim.get(sid)
        out.append(d)
        if len(out) >= k:
            break
    return out
