# Vision oral-talk sources: CVPR / ICCV / ECCV / 3DV (checked 2026-11-11)

All statements marked **[V]** were verified by a real fetch today (what was fetched is stated).
**[U]** = unverified / inferred. Nothing was downloaded except HTML/JSON index pages; PDFs/PNGs were
HEAD-checked only; YouTube was queried for metadata only (no video download).

## 0. Three findings that change the harvest plan

1. **Every CVF/ECVA virtual site has a public "Events with Videos" index** at
   `{base}/Conferences/{year}/Videos` [V for cvpr 2023-2026, iccv 2025, eccv 2024/2026]. It lists
   exactly which sessions / orals / posters carry a video. This is the authoritative answer to
   "are recordings public".
2. **Live oral-session recordings ARE public for ICCV 2025 (12 sessions) and CVPR 2026 (24 sessions)**:
   each `/virtual/{year}/session/{id}` page embeds an unlisted YouTube video on the channel
   "ComputerVisionFoundation Videos" (1080p, ~75-80 min, English auto-captions present), and the same
   page lists the per-talk time slots. No login. [V] They are *unlisted*, so they do not show up in
   the channel's playlists - that is why a channel search finds nothing after CVPR 2023.
   CVPR 2024 and CVPR 2025 have **no** oral recordings at all (session pages have no video; Videos
   index lists 0-1 sessions). [V]
3. **A public JSON index exists per venue-year**:
   `{base}/static/virtual/data/{venue}-{year}-orals-posters.json` (11-15 MB, no login) [V]. It lists
   every oral and poster with `eventmedia` (Slides PDF uri, Poster PNG file, a "YouTube" flag - the
   YouTube id itself is only in the poster HTML page). It shows the current harvester misses decks:
   on CVPR 2024/2025, ICCV 2025 and ECCV 2024 the **oral page does not link to its poster page**, so
   `virtual_site.fetch_event`'s poster fallback never fires (verified from data/cache: 0 of 449 oral
   pages in those four venue-years contain a `/virtual/{y}/poster/{id}` href; CVPR 2026 pages do).
   Authors mostly upload slides + the 5-min video on the *poster* event.

## 1. Per venue-year catalogue

Counts for "oral papers with X" come from joining Oral rows to their Poster row inside the JSON index
(by `related_events_ids` where present, otherwise by normalised title).

| venue-year | orals | slides PDF (oral or paired poster) | author video (YouTube, on poster page) | live oral recording | login |
|---|---|---|---|---|---|
| CVPR 2023 | 0 orals; 12 award candidates + 223 highlights marked (site says 235) | award 5/12, highlights 104/217; all posters 1081/2359 | award 11/12, highlights 212/217; all 2280/2359 | award-candidate talks only: 2 blocks inside public livestream `sO-dZk714ys` | none |
| CVPR 2024 | 90 | 13/90 (DB has 7) | 68/90 | none | none |
| CVPR 2025 | 95 | 10/95 (DB has 8) | 22/95 | none | none |
| CVPR 2026 | 141 | 9/141 in DB (+ poster-level unknown, JSON paginated) | 74/141 (already in DB as youtube_id) | **24/24 oral sessions, public** | none |
| ICCV 2023 | 152 | none public | CVF YouTube playlist "ICCV23" (5-min videos; 82/152 orals title-matched) | "Live Platform" (imagina) for registered participants only | live: yes |
| ICCV 2025 | 64 | 14/64 (DB has 13) | 27/64 | **12/12 oral sessions, public** | none |
| ECCV 2024 | 200 | 45/200 (DB has 34) | 93/200 | SlidesLive per-talk recording for 189/200, **login-gated** on slideslive.com | SlidesLive: yes |
| ECCV 2026 | 28 orals + 135 spotlights (not in DB) | orals 6/28, spotlights 15/135 | orals 22/28, spotlights 111/135 (public YouTube, ~10 min pre-recorded) | 5 oral + 9 spotlight session recordings, **"Registration Required"** (site: for 3 months after the conference) | sessions: yes |
| 3DV 2024-2026 | ~21 orals in 2025 [U, papercopilot via search] | not found | not found | not found | [U] |

### CVPR 2023
- Oral list: there were no orals. `cvpr.thecvf.com/virtual/2023/events/oral` -> "Orals 0 Events" [V];
  JSON index has 2359 rows, all `Poster`, `decision: Accept` (no highlight flag) [V].
  Highlights/award candidates are marked only on `cvpr.thecvf.com/Conferences/2023/AcceptedPapers`
  as `<img title="Highlight">` (223 rows) / `<img title="Award Candidate">` (12 rows) [V, 3.7 MB page].
- Slides: `/media/cvpr-2023/Slides/{id}.pdf`, e.g. `.../Slides/21779.pdf` -> HTTP 200, application/pdf,
  2.8 MB [V]. 1081 posters have one (141 of them match an embodied/robot/driving keyword filter).
- Video: poster page embeds author video, e.g. poster 21779 -> `youtube-nocookie.com/embed/V92Ji3rAApM`
  (public, 7:58, auto-captions) [V].
- Live: `/virtual/2023/award/23316` embeds `youtube-nocookie.com/embed/sO-dZk714ys?start=23619&end=26799`
  (CVF livestream "CVPR 2023", 7:37:05, public playlist "CVPR2023") [V page + playlist listing;
  the THU block /award/23317 not fetched - U]. Playlist "CVPR 2023 Highlights Fast Forward" = 6
  videos of 29-48 min (1-min teasers, low value) [V listing].
- Harvest: needs a new listing source (JSON index instead of `/events/oral`), filter to the 235
  highlight/award titles, then existing PDF ingest. ~109 decks.

### CVPR 2024
- Oral list: `/virtual/2024/events/oral` (90, in DB) [V via log]; JSON: 90 Oral + 2716 Poster,
  `decision` = "Accept: Oral" / "Accept: Poster (Highlight)" (324) / "Accept: Poster";
  orals carry `related_events_ids` -> poster id [V].
- Slides: 7 on oral pages (in DB) + 6 more on paired poster pages. Poster-level: 229 decks total;
  highlight+oral rows with slides: 36.
- Video: poster page 30529 (Florence-2) -> `youtube-nocookie.com/embed/cOlyA00K1ec`: unlisted, 5:05,
  uploader = an author, auto-captions [V]. Poster PNG `/media/PosterPDFs/CVPR%202024/30529.png` 200,
  5 MB [V]. 68/90 orals have such a video.
- Live oral recordings: none. `/virtual/2024/session/32093` and `/32091` (oral sessions) contain no
  video embed; Videos index lists 1 session (Art Program panel), 1616 posters [V].
- CVF YouTube channel: newest uploads are CVPR 2024 *workshop* recordings; no oral videos [V, first
  40 uploads listed].

### CVPR 2025
- Oral list: `/virtual/2025/events/oral` (95, in DB); JSON: 95 Oral + 2871 Poster, `decision` null,
  no `related_events_ids` -> pair by title [V].
- Slides: 8 (DB) + 2 via poster. Poster-level 287 decks (64 embodied-keyword).
- Video: poster 34244 embeds `V4luyrOhKfA` [V page] but yt-dlp says "This video is not available"
  [V] - see dead-link note in section 2. Only 22/95 orals have a video flag.
- Live: none. Sessions 35393, 35388 have no embed; Videos index: 0 sessions, 772 posters [V].
- Weakest year: ~10 decks + <=22 short videos for 95 orals.

### CVPR 2026
- Oral list: in DB (141). JSON static file is only the first page (200 of 5163 rows; `next` points to
  `/api/miniconf/events?...` which returns 403 without login) [V] -> keep using the HTML listing.
- Slides: 9/141. Author video: 74/141 poster pages embed YouTube (ids already in DB); poster PNG 114/133.
- **Live: all 24 oral sessions** `/virtual/2026/session/40406` ... `40429` listed on
  `/Conferences/2026/Videos` [V]. Fetched 4 session pages (40410, 40416, 40422, 40427): each embeds
  one `youtube-nocookie.com/embed/{id}` (e.g. 40422 -> `AsIp1AWOKco`, "CVPR 2026 Oral Session 5A
  Dynamic Perception", 1:18:42, unlisted, channel ComputerVisionFoundation Videos, auto-captions;
  40410 -> `89jso-uEXxA`, 1:19:58, 1080p) [V]. Some pages also embed a second full-day room stream
  (`youtube.com/embed/tjn2MW0d8K8?feature=share`, 6:40:45, channel "Pres Tech") - ignore it, take the
  `youtube-nocookie` one. Page lists slots, e.g. "9:00 - 9:12 MDT <title>" with `/virtual/2026/oral/{id}` links [V].
- Sessions of interest: 4B Embodied & Agentic Intelligence (40419), 5C Geometry and Robotics (40424),
  3B Spatial Understanding, 4C Spatial Reasoning, 5A Dynamic Perception.

### ICCV 2023
- Oral list: `https://iccv2023.thecvf.com/main.conference.program-107.php` - 7 oral tables, 152 rows
  (session, title, authors, paper id) [V, parsed]. `iccv.thecvf.com/virtual/2023/...` is 404 [V]
  (this is the traceback in logs/harvest-iccv-2023.log); no JSON index (404) [V].
- Slides: no public source found.
- Video: CVF YouTube playlist "ICCV23" `PL_bDvITUYucBgrpgcQ0eVJt4h7GrUI2PS`, 1535 entries / 852
  unique titles, ~5-min author videos on the CVF channel (sample `TpfMt4h9tl0`, 4:56, unlisted,
  auto-captions) [V]. 82 of 152 oral titles match a playlist title.
- Live: "Live Platform" at `app.imagina.com/iccv-2023`, "for registered participants" [V page text;
  whether replays still exist U].
- Harvest: jsonl of (oral title -> playlist video id), then `otk add-youtube --jsonl`. 82 talks, 5-min each.

### ICCV 2025
- Oral list: in DB (64); JSON 64 Oral + 2701 Poster, `decision` oral/highlight(263)/poster, no
  related ids -> title pairing [V].
- Slides: 13 (DB) + 1; `/media/iccv-2025/Slides/2881.pdf` -> 200, 3.1 MB [V]. Poster-level 327 decks
  (68 embodied-keyword; 34 on highlight/oral rows).
- **Live: all 12 oral sessions** `/virtual/2025/session/2861`-`2872` on `/Conferences/2025/Videos` [V].
  2861 -> `youtube.com/embed/TNx7gvO1aEg` "ICCV 2025 Oral Session 1A - Multi Modal Learning", 1:14:38;
  2871 -> `4jS-x-cGZww` "Oral Session 6A Physical Scene Perception", 1:27:01; both unlisted, CVF
  channel, 1080p, auto-captions [V]. Slots on page: "Tue 21 Oct. 9:00 - 9:15 HST <title>".

### ECCV 2024
- Oral list: in DB (200). JSON 200 Oral + 2387 Poster, title pairing [V].
- Slides: 34 (DB) + 11 via poster = 45; `/media/eccv-2024/Slides/1408_2HrcB0C.pdf` -> 200, 6.5 MB [V].
  Poster-level 278 decks.
- Recording: 189/200 oral pages embed SlidesLive (`presentationId: '39023471'`), session pages too
  (`/virtual/2024/session/88` -> `39023339`) [V]. `https://slideslive.com/39023471` returns the title
  ("ECCV 2024 Oral 1B ... 11:37") but a "Log in to continue" wall and no player token [V] - this is
  the 189x "no player token" in logs/harvest-slideslive.log. Whether the embed on eccv.ecva.net plays
  anonymously (via SlidesLive's `/embed/init` handshake with the ECCV origin) was **not tested**: the
  attempt was blocked by this session's permission classifier as access circumvention. [U] Needs the
  owner's decision (check in a browser: does the video play on the ECCV oral page when logged out?).
- Author video: 93/200 orals have a YouTube video on the poster page (62 of them have no slides PDF).

### ECCV 2026 (Sep 2026; not in DB)
- Oral list: `eccv.ecva.net/virtual/2026/events/oral` -> 28 ids [V]; spotlights are a separate kind
  `/virtual/2026/spotlight/{id}` (135) [V from JSON]. JSON complete (2997 rows), orals have
  `related_events_ids`.
- Slides: orals 6/28, spotlights 15/135; `/media/eccv-2026/Slides/4784.pdf` -> 200, 2.4 MB [V].
  Poster-level 243 decks.
- Video: oral page 6170 embeds `youtube-nocookie.com/embed/G5eb-OrK9AU` directly (public, 10:26,
  author channel, auto-captions) [V] -> existing `parse_event` already captures it. Videos index:
  22 orals, 111 spotlights, 2009 posters with video.
- Live: session pages 6165 and 6203 return "Registration Required - You must be logged in" [V].
  Videos index text: "Registration is required to watch them for a period of 3 months" -> should open
  around mid-December 2026 [U].
- Spotlight Session "Embodied AI, Robotics & Autonomous Driving" (session 6188) is directly on topic.

### 3DV
- `3dvconf.github.io` could not be fetched from this machine (TLS "unexpected eof" for every
  github.io host, also via WebFetch). Everything here is from search snippets: single-track orals,
  accepted-papers page with an oral/poster schedule at `3dvconf.github.io/{year}/accepted-papers`,
  3DV 2025 ~21 orals. No official recordings, livestream archive or slides found by two searches. [U]
- Verdict: low yield (about 20-25 orals/year, no media) - skip unless recordings turn up.

### Not found anywhere
- Underline: no CVPR/ICCV/ECCV/3DV content seen in any page or search [U - absence only].
- CVF YouTube public playlists: newest are "ICCV23", "CVPR2023", "WACV24" [V].

## 2. Is the 5-minute author video / poster a usable substitute for the live oral?

- Video: partly. It is a narrated slide deck recorded by the authors (CVPR/ICCV ~5 min; ECCV 2026
  ~10 min). Same visual language as the oral deck, but compressed: 6-12 slides, little motivation
  build-up, no Q&A. Good for slide design/teaser/results layouts; weaker for narrative arc of a
  12-15 min oral. The existing `otk add-youtube` keyframe + subtitle path works on them unchanged.
- Dead links: of 13 author-video ids probed with yt-dlp (metadata only), 8 resolved and 5 returned
  "This video is not available/unavailable" (cause not determined - deleted, private or
  region-blocked) [V]. Expect to lose roughly a third.
- Slides PDF in the "Slides" slot: this is the best non-live artefact; ingest path already exists.
- Poster PNG: not a substitute for slides (single dense sheet); skip.
- Where a live session recording exists (ICCV 2025, CVPR 2026, CVPR 2023 award candidates), prefer it.

## 3. How to harvest (existing code + the small changes needed)

A. **Session recordings -> per-talk pseudo-decks** (ICCV 2025: 64 talks, CVPR 2026: 141 talks)
   - New ~60-line step (e.g. `otk/harvest/sessions.py`): fetch `{base}/Conferences/{year}/Videos`,
     collect `/virtual/{year}/session/{id}` links titled "Oral ..."; on each session page take the
     `youtube(-nocookie).com/embed/{id}` on the CVF channel (skip `?feature=share` room streams) and
     the slot list (`H:MM - H:MM TZ` followed by a `/virtual/{year}/oral/{id}` link). Emit the jsonl
     that `otk add-youtube --jsonl` already accepts: `{id: "<venue><year>-oral-<id>", url, start, end}`
     with start/end = slot time minus first slot time. Talk ids match the rows already in the DB.
   - Offsets are schedule-based, not measured (video length ~= session length, e.g. 1:18:42 for a
     75-min session) [U]. Pad each cut by 1-2 min and trim on the title slide, or align on caption cues.
   - Change in `youtube.py`: `fetch()` runs yt-dlp once per *talk* and re-requests subtitles every
     time - that is what triggers HTTP 429. Download each session video + its VTT **once** (cache by
     video id), then cut talks locally with ffmpeg. 36 videos instead of 205 requests. Add
     `--sleep-requests 2 --sleep-subtitles 5` to the yt-dlp call.
   - `add_youtube` must not overwrite a talk that already has a slides PDF deck (22 of them); store
     transcript only, as slideslive.py does.
B. **Poster-page fallback via the JSON index** (CVPR 2024/2025, ICCV 2025, ECCV 2024; +20 PDFs, +170 author videos)
   - In `virtual_site.harvest`: load `{base}/static/virtual/data/{venue}-{year}-orals-posters.json`
     once, map oral -> poster by `related_events_ids` or normalised title, and pass the poster path to
     `fetch_event` when the oral page has no poster href. No other change: `parse_event` already reads
     `/media/.../Slides/*.pdf` and `youtube-nocookie.com/embed/{id}` from poster pages.
   - Then `otk add-youtube --jsonl` for talks with `youtube_id` and `n_pages = 0`.
C. **ECCV 2026**: `bin/otk harvest-virtual eccv 2026` and `... --kind spotlight` should work as is
   (listing verified for oral; spotlight listing URL `/events/spotlight` not fetched - U). Then B/author
   videos via add-youtube. Re-check session recordings after mid-December 2026.
D. **Highlights with slide PDFs** (not orals, but real decks from top-10% papers): needs a
   `--kind poster --decision highlight` style filter driven by the JSON index (CVPR 2024: `decision`
   contains "Highlight"; ICCV 2025: `decision == "highlight"`; CVPR 2023: titles from the
   AcceptedPapers page). Slides uri is in the JSON, so no per-page fetch is needed.
E. **ECCV 2024 SlidesLive**: blocked on the login question above. If the owner has/creates a free
   SlidesLive account and the talks play when logged in, `slideslive.player_meta` needs a session
   cookie; otherwise fall back to B for ECCV 2024.
F. **ICCV 2023**: build jsonl by matching the 152 program titles to the "ICCV23" playlist (82 hits),
   run add-youtube. Lowest quality per talk (5-min videos, 2023).

## 4. Fetch log (what was requested)

cvpr.thecvf.com ~25 pages/HEADs, iccv.thecvf.com 6, eccv.ecva.net 10, iccv2023.thecvf.com 3,
slideslive.com 3, YouTube via yt-dlp: 5 playlist/channel listings + 24 single-video metadata lookups.
All spaced >= 1.6 s per host (YouTube >= 4 s). No video, PDF or image bodies downloaded.
