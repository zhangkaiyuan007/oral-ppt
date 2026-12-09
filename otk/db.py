"""SQLite schema and helpers. One file: data/oral.db."""
import json
import sqlite3
import time

from . import DATA, DB_PATH

SCHEMA = """
CREATE TABLE IF NOT EXISTS talks (
    id            TEXT PRIMARY KEY,          -- e.g. icml2024-oral-35440
    venue         TEXT NOT NULL,             -- icml | iclr | neurips | cvpr | iccv | eccv | corl | rss | iros | icra ...
    year          INTEGER NOT NULL,
    kind          TEXT NOT NULL DEFAULT 'oral',  -- oral | spotlight | award | keynote | poster
    title         TEXT NOT NULL,
    authors       TEXT,                      -- ' ⋅ '-joined
    session       TEXT,
    abstract      TEXT,
    page_url      TEXT,                      -- the venue page we harvested from
    paper_url     TEXT,
    project_url   TEXT,
    slides_url    TEXT,
    video_url     TEXT,
    slideslive_id TEXT,
    youtube_id    TEXT,
    source_id     TEXT,                      -- id in sources.yaml
    n_pages       INTEGER DEFAULT 0,
    has_slides    INTEGER DEFAULT 0,
    has_transcript INTEGER DEFAULT 0,
    topics        TEXT,                      -- JSON list, filled by the labeler
    harvested_at  TEXT
);
CREATE INDEX IF NOT EXISTS talks_venue_year ON talks(venue, year);

CREATE TABLE IF NOT EXISTS pages (
    talk_id   TEXT NOT NULL REFERENCES talks(id) ON DELETE CASCADE,
    page_no   INTEGER NOT NULL,              -- 1-based
    headline  TEXT,                          -- first meaningful line (slide title guess)
    text      TEXT,
    n_chars   INTEGER,
    thumb     TEXT,                          -- path relative to data/
    spoken    TEXT,                          -- transcript while this slide was shown (SlidesLive decks)
    t_start   REAL,                          -- seconds into the talk video when this slide appears
    PRIMARY KEY (talk_id, page_no)
);

-- One row per rhetorical "paragraph" of a deck: a contiguous run of slides with one role.
CREATE TABLE IF NOT EXISTS segments (
    id         INTEGER PRIMARY KEY,
    talk_id    TEXT NOT NULL REFERENCES talks(id) ON DELETE CASCADE,
    seg_no     INTEGER NOT NULL,
    role       TEXT NOT NULL,                -- see paradigm/roles.md
    page_start INTEGER NOT NULL,
    page_end   INTEGER NOT NULL,
    headline   TEXT,                         -- the claim this segment makes, one line
    summary    TEXT,                         -- what is shown/said, 1-3 sentences
    devices    TEXT,                         -- JSON list of presentation devices (see paradigm/devices.md)
    text       TEXT,                         -- concatenated page text
    labeler    TEXT NOT NULL,                -- heuristic | llm:<model>
    UNIQUE (talk_id, seg_no, labeler)
);
CREATE INDEX IF NOT EXISTS segments_role ON segments(role);

-- Talk-level paradigm: archetype + the ordered role arc.
CREATE TABLE IF NOT EXISTS profiles (
    talk_id    TEXT PRIMARY KEY REFERENCES talks(id) ON DELETE CASCADE,
    contribution TEXT,                       -- method | system | benchmark | analysis | theory | dataset ...
    archetype  TEXT,                         -- talk-level narrative archetype (paradigm/archetypes.md)
    arc        TEXT,                         -- JSON list of roles in order
    hook       TEXT,                         -- how the talk opens, one line
    takeaway   TEXT,                         -- the one sentence the audience should leave with
    labeler    TEXT NOT NULL,
    n_slides   INTEGER,                      -- distinct slides, build chains counted once
    contribution2 TEXT,                      -- optional secondary contribution
    archetype2 TEXT                          -- optional secondary archetype
);

CREATE TABLE IF NOT EXISTS transcripts (
    talk_id   TEXT NOT NULL REFERENCES talks(id) ON DELETE CASCADE,
    start_sec REAL, end_sec REAL,
    text      TEXT,
    source    TEXT                           -- slideslive | youtube | ...
);
CREATE INDEX IF NOT EXISTS transcripts_talk ON transcripts(talk_id);

CREATE VIRTUAL TABLE IF NOT EXISTS pages_fts USING fts5(
    talk_id UNINDEXED, page_no UNINDEXED, title, headline, text, spoken,
    tokenize = 'porter unicode61');
CREATE VIRTUAL TABLE IF NOT EXISTS segments_fts USING fts5(
    seg_id UNINDEXED, talk_id UNINDEXED, role UNINDEXED, title, headline, summary, text,
    tokenize = 'porter unicode61');
"""


def connect() -> sqlite3.Connection:
    DATA.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DB_PATH, timeout=60)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA busy_timeout = 60000")
    con.execute("PRAGMA foreign_keys = ON")
    con.execute("PRAGMA journal_mode = WAL")
    _migrate(con)
    con.executescript(SCHEMA)
    return con


def _migrate(con: sqlite3.Connection) -> None:
    cols = {r[1] for r in con.execute("PRAGMA table_info(pages)")}
    if cols and "spoken" not in cols:
        con.execute("ALTER TABLE pages ADD COLUMN spoken TEXT")
        con.execute("ALTER TABLE pages ADD COLUMN t_start REAL")
    prof = {r[1] for r in con.execute("PRAGMA table_info(profiles)")}
    for col in ("visual", "narrative", "exemplars"):          # quality scores were dropped: we describe, not rate
        if col in prof:
            con.execute(f"ALTER TABLE profiles DROP COLUMN {col}")
    for col, typ in (("n_slides", "INTEGER"), ("contribution2", "TEXT"), ("archetype2", "TEXT")):
        if prof and col not in prof:
            con.execute(f"ALTER TABLE profiles ADD COLUMN {col} {typ}")
    fts = {r[1] for r in con.execute("PRAGMA table_info(pages_fts)")}
    if fts and "spoken" not in fts:
        con.execute("DROP TABLE pages_fts")
        con.executescript(SCHEMA)
        con.execute("INSERT INTO pages_fts (talk_id, page_no, title, headline, text, spoken)"
                    " SELECT p.talk_id, p.page_no, t.title, p.headline, p.text, p.spoken"
                    " FROM pages p JOIN talks t ON t.id = p.talk_id")
    con.commit()


def now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S")


TALK_COLS = ("id venue year kind title authors session abstract page_url paper_url project_url "
             "slides_url video_url slideslive_id youtube_id source_id harvested_at").split()


def upsert_talk(con: sqlite3.Connection, talk: dict) -> None:
    """Insert or update talk metadata; never clobbers derived columns (n_pages, topics...)."""
    row = {k: talk.get(k) for k in TALK_COLS}
    row["harvested_at"] = row["harvested_at"] or now()
    cols = ",".join(row)
    qs = ",".join("?" * len(row))
    upd = ",".join(f"{k}=COALESCE(excluded.{k},{k})" for k in row if k != "id")
    con.execute(f"INSERT INTO talks ({cols}) VALUES ({qs}) ON CONFLICT(id) DO UPDATE SET {upd}",
                list(row.values()))


def replace_segments(con: sqlite3.Connection, talk_id: str, segs: list[dict], labeler: str) -> None:
    """Replace this labeler's segments for a talk and refresh segments_fts for the talk."""
    con.execute("DELETE FROM segments WHERE talk_id=? AND labeler=?", (talk_id, labeler))
    pages = {r["page_no"]: ((r["text"] or "") + ("\n[spoken] " + r["spoken"] if r["spoken"] else "")).strip()
             for r in con.execute("SELECT page_no, text, spoken FROM pages WHERE talk_id=?", (talk_id,))}
    for i, s in enumerate(segs, 1):
        a, b = int(s["page_start"]), int(s["page_end"])
        text = "\n".join(pages.get(p, "") for p in range(a, b + 1))
        con.execute(
            "INSERT INTO segments (talk_id, seg_no, role, page_start, page_end, headline, summary, devices, text, labeler)"
            " VALUES (?,?,?,?,?,?,?,?,?,?)",
            (talk_id, i, s["role"], a, b, s.get("headline"), s.get("summary"),
             json.dumps(s.get("devices") or [], ensure_ascii=False), text, labeler))
    refresh_segments_fts(con, talk_id)


def best_labeler(con: sqlite3.Connection, talk_id: str) -> str | None:
    """LLM labels win over heuristic ones."""
    rows = [r["labeler"] for r in con.execute(
        "SELECT DISTINCT labeler FROM segments WHERE talk_id=?", (talk_id,))]
    llm = sorted(l for l in rows if l.startswith("llm"))
    if llm:
        return llm[-1]
    return "heuristic" if "heuristic" in rows else None


def refresh_segments_fts(con: sqlite3.Connection, talk_id: str) -> None:
    con.execute("DELETE FROM segments_fts WHERE talk_id=?", (talk_id,))
    lab = best_labeler(con, talk_id)
    if not lab:
        return
    con.execute(
        "INSERT INTO segments_fts (seg_id, talk_id, role, title, headline, summary, text)"
        " SELECT s.id, s.talk_id, s.role, t.title, s.headline, s.summary, s.text"
        " FROM segments s JOIN talks t ON t.id = s.talk_id WHERE s.talk_id=? AND s.labeler=?",
        (talk_id, lab))
