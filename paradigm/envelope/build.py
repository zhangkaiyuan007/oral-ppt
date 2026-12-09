"""Human envelope: run otk.measure over every real deck and summarise each metric's distribution.
Usage: .venv/bin/python paradigm/envelope/build.py   (writes decks.jsonl and envelope.json next to this file)"""
import json, sqlite3, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).parent
ROOT = HERE.parent.parent
PY = ROOT / ".venv/bin/python"


def one(tid):
    try:
        out = subprocess.run([PY, "-m", "otk.measure", tid, "--json"], cwd=ROOT, capture_output=True, text=True, timeout=300)
        return tid, json.loads(out.stdout)["deck"]
    except Exception as e:  # noqa
        return tid, None


def flat(d, pre=""):
    for k, v in d.items():
        if isinstance(v, dict):
            if "median" in v:
                yield pre + k, v["median"]
                yield pre + k + ".max", v["max"]
                yield pre + k + ".min", v["min"]
        elif isinstance(v, (int, float)) and not isinstance(v, bool):
            yield pre + k, v


def main():
    con = sqlite3.connect(ROOT / "data/oral.db")
    rows = con.execute("SELECT id, venue FROM talks WHERE has_slides=1 AND venue!='rss' AND n_pages>=8").fetchall()
    done = {}
    cache = HERE / "decks.jsonl"
    if cache.exists():
        done = {json.loads(l)["id"]: json.loads(l) for l in cache.read_text().splitlines()}
    todo = [r[0] for r in rows if r[0] not in done]
    with ThreadPoolExecutor(10) as ex, cache.open("a") as f:
        for i, (tid, deck) in enumerate(ex.map(one, todo)):
            if deck:
                kind = "pdf" if (ROOT / "data/decks" / tid / "slides.pdf").exists() else "images"
                rec = {"id": tid, "kind": kind, **dict(flat(deck))}
                done[tid] = rec
                f.write(json.dumps(rec) + "\n"); f.flush()
            if i % 100 == 0:
                print(i, len(todo), file=sys.stderr, flush=True)
    env = {}
    for kind in ("pdf", "images"):
        recs = [r for r in done.values() if r["kind"] == kind]
        if kind == "pdf":  # text metrics need a text layer on most pages
            recs_text = [r for r in recs if r.get("words") is not None]
        keys = sorted({k for r in recs for k in r if k not in ("id", "kind")})
        env[kind] = {"n": len(recs)}
        for k in keys:
            vals = sorted(r[k] for r in recs if r.get(k) is not None)
            if len(vals) < 30:
                continue
            q = lambda p: vals[min(len(vals) - 1, int(p * len(vals)))]
            env[kind][k] = {"n": len(vals), "p5": q(.05), "p25": q(.25), "p50": q(.5), "p75": q(.75), "p95": q(.95)}
    (HERE / "envelope.json").write_text(json.dumps(env, indent=1))
    print(json.dumps({k: v["n"] for k, v in env.items()}))


if __name__ == "__main__":
    main()
