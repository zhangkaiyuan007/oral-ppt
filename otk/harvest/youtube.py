"""YouTube talk -> pseudo-deck: low-res video + English subtitles; slides found as runs of stable
frames, embedded video clips recorded as one frame, transcript cut per slide.

For venues that only publish recordings (RSS / CoRL / IROS / ICRA / CVPR session videos).
A session video needs --start/--end (e.g. from its YouTube chapters) to cut out one talk.
"""
import re
import subprocess
from pathlib import Path

from .. import DECKS, ROOT
from ..db import connect, upsert_talk
from ..ingest import ingest_images
from .slideslive import parse_vtt

YTDLP = str(ROOT / ".venv" / "bin" / "yt-dlp")
STABLE_DIFF = 2.0   # mean abs grey diff (0-255, 128x72) between consecutive seconds that still counts as "same slide"
MIN_STABLE = 3      # a slide must stay up at least this many seconds
VIDEO_SEC = 4       # an unstable stretch at least this long is recorded as an embedded video clip
DUP_DIFF = 3.0      # consecutive slide frames closer than this are merged (keep the later, fuller one)
CAMERA_FLAT = 0.30  # share of flat 8x8 blocks below which a frame is a camera shot, not a slide


def _hms(t: str | None) -> float | None:
    if not t:
        return None
    sec = 0.0
    for x in str(t).split(":"):
        sec = sec * 60 + float(x)
    return sec


def fetch(url: str, workdir: Path, start: float | None, end: float | None) -> tuple[Path, Path | None]:
    workdir.mkdir(parents=True, exist_ok=True)
    video = workdir / "video.mp4"
    cmd = [YTDLP, "-q", "--no-warnings", "-f", "bv*[height<=480][ext=mp4]+ba[ext=m4a]/b[height<=480]/b",
           "--merge-output-format", "mp4", "-o", str(workdir / "video.%(ext)s"),
           "--write-subs", "--write-auto-subs", "--sub-langs", "en.*,en", "--sub-format", "vtt"]
    if start is not None or end is not None:
        cmd += ["--download-sections", f"*{start or 0}-{end if end is not None else 'inf'}", "--force-keyframes-at-cuts"]
    if not video.exists():
        subprocess.run(cmd + [url], check=True, timeout=7200)
    subs = sorted(workdir.glob("video*.vtt"))
    return video, (subs[0] if subs else None)


def keyframes(video: Path, outdir: Path) -> list[tuple[float, Path, str]]:
    """Slides = runs of >= MIN_STABLE seconds in which consecutive 1-fps frames barely change
    (works with picture-in-picture layouts, where global scene-cut scores stay tiny). The last frame
    of a run is kept (builds complete). Unstable stretches >= VIDEO_SEC become one 'video clip' frame.
    Consecutive camera shots collapse to one frame. Returns [(start_sec, jpg, 'slide'|'video'|'camera')]."""
    import numpy as np
    outdir.mkdir(parents=True, exist_ok=True)
    for f in outdir.glob("*.jpg"):
        f.unlink()
    w, h = 128, 72
    raw = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-i", str(video), "-vf",
                          f"fps=1,scale={w}:{h}", "-f", "rawvideo", "-pix_fmt", "gray", "-"],
                         capture_output=True, timeout=7200).stdout
    fr = np.frombuffer(raw, np.uint8).reshape(-1, h, w).astype(np.float32)
    if len(fr) < 2:
        return []
    d = np.abs(np.diff(fr, axis=0)).mean(axis=(1, 2))
    stable = np.concatenate([[True], d < STABLE_DIFF])
    runs, i = [], 0
    while i < len(fr):
        j = i
        while j + 1 < len(fr) and stable[j + 1]:
            j += 1
        runs.append((i, j))
        i = j + 1
    picks, last_end = [], -1          # (start, representative frame index, is_video)
    for a, b in runs:
        if b - a + 1 >= MIN_STABLE:
            if a - last_end - 1 >= VIDEO_SEC:
                picks.append((last_end + 1, (last_end + 1 + a) // 2, True))
            picks.append((a, b, False))
            last_end = b
    merged = []
    for p in picks:
        if merged and not p[2] and not merged[-1][2] and np.abs(fr[merged[-1][1]] - fr[p[1]]).mean() < DUP_DIFF:
            merged[-1] = (merged[-1][0], p[1], False)
        else:
            merged.append(p)
    # camera shots (speaker, audience, Q&A) have little flat area; a run of them is kept as one frame
    def flatness(img):
        blocks = img.reshape(9, 8, 16, 8).transpose(0, 2, 1, 3).reshape(9, 16, 64)
        return float((blocks.std(axis=2) < 3).mean())
    tagged = []
    for start, rep, is_video in merged:
        kind = "camera" if flatness(fr[rep]) < CAMERA_FLAT else ("video" if is_video else "slide")
        if kind == "camera" and tagged and tagged[-1][2] == "camera":
            continue
        tagged.append((start, rep, kind))
    out = []
    for n, (start, rep, kind) in enumerate(tagged, 1):
        jpg = outdir / f"f-{n:04d}.jpg"
        subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-ss", f"{rep + 0.5:.2f}", "-i", str(video),
                        "-frames:v", "1", "-vf", "scale=960:-2", "-q:v", "3", str(jpg)], check=True, timeout=600)
        out.append((float(start), jpg, kind))
    return out


def add_youtube(talk: dict, url: str, *, start: str | None = None, end: str | None = None, log=print) -> int:
    talk_id = talk["id"]
    work = DECKS / talk_id / "yt"
    s, e = _hms(start), _hms(end)
    video, vtt = fetch(url, work, s, e)
    frames = keyframes(video, work / "frames")
    if not frames:
        raise RuntimeError("no keyframes extracted")
    cues = parse_vtt(vtt.read_text(errors="replace")) if vtt else []
    if s is not None or e is not None:     # yt-dlp fetches subtitles for the whole video: cut and re-zero them
        lo, hi = s or 0.0, e if e is not None else float("inf")
        cues = [(a - lo, b - lo, t) for a, b, t in cues if lo <= a < hi]
    # auto-subs repeat rolling lines; keep only text not already in the previous cue
    clean, prev = [], ""
    for a, b, t in cues:
        if t != prev and not prev.endswith(t):
            clean.append((a, b, t[len(prev):].strip() if t.startswith(prev) else t))
        prev = t
    bounds = [t for t, _, _ in frames] + [float("inf")]
    spoken = [" ".join(t for a, b, t in clean if bounds[i] - 0.5 <= a < bounds[i + 1]) for i in range(len(frames))]
    yid = re.search(r"(?:v=|youtu\.be/)([\w-]{11})", url)
    con = connect()
    upsert_talk(con, {**talk, "video_url": url + (f"&t={int(s)}" if s and "watch?" in url else ""),
                      "youtube_id": yid.group(1) if yid else None,
                      "source_id": talk.get("source_id") or "youtube"})
    con.commit()
    offset = s or 0.0
    n = ingest_images(talk_id, [p for _, p, _ in frames], [{"video": "[video clip]", "camera": "[camera: speaker / audience / Q&A]"}.get(k, "") for _, _, k in frames],
                      spoken=spoken, t_start=[offset + t for t, _, _ in frames], con=con)
    if clean:
        con.execute("DELETE FROM transcripts WHERE talk_id=?", (talk_id,))
        con.executemany("INSERT INTO transcripts (talk_id, start_sec, end_sec, text, source) VALUES (?,?,?,?,?)",
                        [(talk_id, offset + a, offset + b, t, "youtube") for a, b, t in clean])
    con.commit()
    con.close()
    log(f"{talk_id}: {n} slides from {url} ({len(clean)} subtitle cues)")
    return n
