# Robotics oral-talk sources (CoRL / RSS / ICRA / IROS / Humanoids), checked 2026-11-11

All checks were made from this machine with a generic User-Agent, at most one request per 1.5 s per host,
metadata and subtitle text only (no video downloaded). "Verified" means I fetched it and state what came back.
Everything else is marked UNVERIFIED.

## 0. Headline findings

1. **No robotics venue publishes slide PDFs.** CoRL, RSS, ICRA, IROS have no per-talk slide files and no SlidesLive
   pages. The only source of slides is the recording, i.e. `otk add-youtube` (keyframes + subtitles).
2. **The recordings are good raw material.** I fetched one storyboard sheet (YouTube's own 320x180 thumbnails) from
   CoRL 2025 Day 1, CoRL 2024, RSS 2024, RSS 2025 and RSS 2026: all five are a direct slide feed with a small
   picture-in-picture speaker, not a camera pointed at a screen. Layout differs per venue-year (slide occupies
   roughly 65-100 % of the frame), so a per-venue crop box would improve the pages.
3. **Everything is session-long or day-long video**, not per-talk video (2023-2026). Talks must be cut out.
   YouTube's auto-generated chapters exist on only some videos and are unreliable (see section 5).
4. **The log's dominant failure is not the 429.** `logs/rss-batch*.log`: 62 x `SSL UNEXPECTED_EOF`, 12 x subtitle
   `HTTP 429`, 9 x video `HTTP 403`, 12 x `ffmpeg exited with code 8/183/187`. Causes and fixes in section 5.
5. **yt-dlp here runs without a JavaScript runtime** (`[debug] JS runtimes: none`, warning "YouTube extraction
   without a JS runtime has been deprecated"). It falls back to one limited client. This is the likely reason
   RSS 2023 fails outright and may be behind the 403s.
6. **Several videos have no auto-captions at all** (7 of 11 RSS 2026 parts, CoRL 2025 Day 3, 2 of 12 CoRL 2024
   videos). Those need local speech recognition, which the code does not have.

## 1. CoRL

Channel: "Conference on Robot Learning", `https://www.youtube.com/@ConferenceonRobotLearning`
(channel id `UCXnxdtIKJVUN0I-gKo2Chmg`). Verified by `yt-dlp --flat-playlist` on /videos (202 entries),
/streams (8), /playlists (17).

### CoRL 2025 (Seoul, Sep 27-30) -- best target

- **Oral list: verified.** `https://2025.corl.org/program/main-conference` (HTTP 200, 1.49 MB, static HTML).
  Six oral sessions with title, authors, OpenReview link and a clock time per talk ("Oral Time: 09:00-09:10"):
  Oral 1 Manipulation I (9), Oral 2 Perception (6), Oral 3 Manipulation II (9), Oral 4 Planning & Safety &
  Robustness (6), Oral 5 Locomotion (6), Oral 6 Humanoid & Hardware (6) = **42 orals, 10 minutes each**.
  Cross-check: `https://papers.cool/venue/CoRL.2025?group=Oral` says "Total: 42".
  Six spotlight sessions (about 25-50 papers each, 30-60 minutes per session, so roughly 1 minute per paper) are
  on the same page; not worth harvesting as talks.
  Note: `www.corl.org` now serves the 2026 site, so the `corl.org/program/...` links in the video descriptions
  are stale. Use `2025.corl.org`.
- **Slides: none public.**
- **Recordings: verified, public, no login.** `https://2025.corl.org/attending/virtual-participation` lists three
  day streams, which are still up as VODs:
  - Day 1 `Use5M-nfFlI` (27075 s, 30 auto chapters, English auto-captions present)
  - Day 2 `rh2oxU1MCb0` (29281 s, 16 auto chapters, auto-captions present)
  - Day 3 `9lzFVQoc4Do` (30068 s, 20 auto chapters, **no auto-captions**, also none with `--js-runtimes node`)
- Subtitle fetch verified for Day 1: 2.67 MB VTT, 16481 cues, last cue 07:29:06.
- Talk boundaries verified feasible on Day 1 Oral 1: the chair's hand-off phrases in the transcript
  ("our next speaker", "next up we have the presenter") fall at 272, 804, 1480, 1979, 2564, 3193, 3820 s, about
  10 minutes apart as the program says; two hand-offs (near 4546 and 5058 s) were only caught by auto chapters.
- Video size (from metadata): whole Day 1 at 360p video-only is about 530 MB; 720p is 2.9 GB.

### CoRL 2024 (Munich, Nov 6-9)

- **Oral list: NOT found as a public static page.** `https://2024.corl.org/program/papers` (HTTP 200) only points
  to OpenReview and a Hugging Face space. OpenReview's API now answers anonymous queries with
  `403 ChallengeRequiredError` (verified for `content.venue=CoRL 2023/2024/2025/2026 Oral`); I did not try to get
  around it. `papers.cool/venue/CoRL.2024?group=Oral` returned HTTP 500 twice (the unfiltered page works:
  "Total: 265"). Count is therefore UNVERIFIED; a web search gives "oral acceptance rate 6.6 %" of 264 papers,
  i.e. roughly 17-20 orals. Practical route: read the titles off the title slides and transcript of the six
  session videos, or open the OpenReview "oral" tab in a browser once and save the list.
- **Slides: none public.**
- **Recordings: verified, public.** Playlist "CoRL 2024" (`PL2oxSfYMr6hUdBEN1mBxX0MLJB4_X-vaM`), uploaded
  2024-11-20, 13 videos named by time slot. The descriptions give the content:
  - Oral Session 1 `lkNraxnsGCw` (2791 s), Oral Session 2 in `n3xvEoq2tXg` (6130 s, after an early-career
    keynote), Oral Session 3 in `j2ijgkgARxE` (8373 s, after Keynote 1), Oral Session 4 `k1XsFAJHbJ0` (2353 s),
    Oral Session 5 in `fVfnARH_BQI` (5973 s, after a sponsor talk), Oral Session 6 in `3CBsznvtoew` (8138 s,
    before Keynote 3).
  - Keynotes: `5Yr-E7Cm6J8` (Keynote 2), early-career keynotes in `n3xvEoq2tXg`, `5VXUoytToAM`, `8Wu9nGKMJNg`.
  - Auto-captions present on 10 of the 12 I checked; missing on `0joZwiWUunQ` (welcome + spotlights) and
    `5VXUoytToAM` (early-career keynote 2 + spotlights) -- neither is an oral session.
  - "Chapters" are just 3 coarse markers per video; not usable for per-talk cuts.
- Subtitle fetch verified for `n3xvEoq2tXg`: 726 KB VTT, 4391 cues.

### CoRL 2023 (Atlanta, Nov 6-9)

- **Oral list: verified via third party.** `https://papers.cool/venue/CoRL.2023?group=Oral` -> "Total: 33".
  `https://www.corl2023.org/papers` (HTTP 200) lists all papers with OpenReview links but does not mark orals in
  the static HTML; `/detailed-program` is rendered by JavaScript.
- **Slides: none public.**
- **Recordings: none found.** Nothing from 2023 on the CoRL channel (the 202 videos are 2020, 2021, 2024); the
  conference site has no video or stream link; two YouTube searches and two web searches returned only workshop
  uploads (e.g. the OOD workshop on the Stanford ASL channel). Absence is UNVERIFIED in the strict sense, but I
  would treat CoRL 2023 main-track orals as not harvestable.

### CoRL 2026 (Austin, Nov 9-12) -- in progress today

- **Oral list: not yet public in static form.** `https://2026.corl.org/program/accepted-papers` returns 200 but
  the list is injected by JavaScript (static text is navigation only); `/program` gives hours and logistics and
  refers to a Cvent app. Papers were announced 10/19 per `/announcements`.
- **Recordings: none yet.** No 2026 item on the channel's /videos or /streams as of today, no stream link on the
  site (2025 had a "virtual participation" page; 2026 has none). The 2025 streams stayed up as VODs and the 2024
  recordings were uploaded two weeks after the conference, so **recheck the channel from late November**.
  Everything about 2026 is UNVERIFIED until then.

### Bonus, same channel family (not requested, verified to exist)

- **CoRL 2022**: separate channel "2022 Conference on Robot Learning" -- six videos "CoRL 2022 - Dec 16/17/18 -
  Oral Session 1..6" (3921-4623 s each): `56LzTZfwY2Q`, `gUWDyAJMRGk`, `H4XiJNDBCzA`, `HmvCl_nJc3E`,
  `nMS8IOqZRwo`, `nTz94xUrCtg`. Found by YouTube search; captions not checked.
- **CoRL 2021**: six playlists "2021 Orals Session 1..6" of **individual** talk videos (12-17 minutes each, title
  "Paper title by Authors"), e.g. `PL2oxSfYMr6hVWUJKrp-vrNrVEhvBq9d_N`. Per-talk video means no cutting.
- **CoRL 2020**: 148 individual videos plus playlist "2020 Oral Paper Sessions"
  (`PL2oxSfYMr6hVtZS1ER3jdpYEeh0iLeTb3`). These are pre-recorded pandemic talks: full-frame slides, the easiest
  possible input for the current `add-youtube`.

## 2. RSS

Channel: "Robotics Science and Systems", id `UCeEbAUGjtBlzmqWO5u6VeGg` (already used for 2020-2022; the listing
in `data/rss/channel_videos.json` dated Oct 16 already contains the 2024-2026 videos). RSS is single-track: every
accepted paper gets a short talk (about 6-8 minutes in 2024-2026 judging by chapter spacing).

**Site access problem.** `roboticsconference.org` is unreachable from this machine: curl gives
`TLS connect error ... unexpected eof` on https and "Empty reply" on http; the hostname resolves to `198.18.1.9`,
a fake-IP range, so this is the local proxy, not the site. `proceedings.mlr.press` fails the same way.
The Wayback Machine works: `https://web.archive.org/web/2026id_/https://roboticsconference.org/<year>/program/papers/`
returned 200 for all four years (snapshots from 2025-03 to 2026-11). `www.roboticsproceedings.org` is reachable
directly (rss21 index: 200, 77 KB).

Paper list structure (verified on the archived pages): one table row per paper, numbered **in presentation
order**; 2025 and 2026 rows also carry the session name. Each paper page links only the proceedings PDF
(`roboticsproceedings.org/rss21/pNNN.pdf`) -- no video, no slides.

| Year | Papers (= talks) | Sessions relevant to robot learning | Videos | Auto chapters | Auto-captions |
|---|---|---|---|---|---|
| 2023 (Daegu) | 112 | session names not in the table | 4 day streams, 15315-36069 s | unknown | unknown |
| 2024 (Delft) | 134 | not in the table (see `/2024/program/allsessions/`, not fetched) | 4 day videos | Tue 54, Thu 26, Wed 0, Fri 0 | all 4 present |
| 2025 (Los Angeles) | 163 | VLA Models 10, Scaling Robot Learning 9, Manipulation I/II/III 28, Humanoids 10, Imitation Learning I/II 18, Mobile Manipulation and Locomotion 9 = **84** | 4 day videos | Day 1: 28, Days 2-4: 0 | all 4 present |
| 2026 (Sydney) | 210 | Manipulation 1/2/3 27, World Models & Memory 9, Humanoids 13, Imitation learning 1/2/3 28, VLA Models 9, Datasets and Benchmarks 9, RL 9 = **104** | 11 part videos | none | present on 4, **absent on 7** |

### RSS 2025 -- verified

- Videos (uploaded 2025-07-13): Day 1 `QqK0IKINJEQ` (15366 s; sessions 1 Perception and Navigation, 2 VLA Models,
  3 Scaling Robot Learning), Day 2 `qJgmmudGrY8` (25196 s), Day 3 `b6SVm8zuUcc` (25792 s), Day 4 `74EDmPwbOYc`
  (20969 s). The descriptions list the sessions per day, which matches the paper table's order.
- Day 1 auto chapters line up with the paper order (Session 1 starts at 740 s, talks about 400 s apart, the VLA
  block starts at 6238 s). Days 2-4 have no chapters.
- Subtitle fetch verified for Day 1: 2.06 MB VTT, 12435 cues. Whole Day 1 at 360p video-only is about 186 MB.

### RSS 2024 -- verified

- Videos (uploaded 2024-08-12): Tuesday `AE0iPGlVM30` (25842 s, 54 chapters), Wednesday `OWwMAlcp2bE` (22163 s,
  0 chapters), Thursday `Jh9ZbLRk2Dc` (21993 s, 26 chapters), Friday `WycSJJ_AjKo` (8124 s, 0 chapters).
- Thursday's chapters are the robot-learning block: "Octo generalist policy", "OK-Robot", "Any-point trajectory
  modeling", "Cross-embodiment manipulation", "DrEureka", "Keypoint action tokens"... about 450 s apart.
  Tuesday ends with "Universal Manipulation Interface", "Diffusion-Based Dagger".
- Subtitle fetch verified for Thursday: 2.95 MB VTT, 17319 cues, last cue 06:06:32.

### RSS 2026 -- verified, but captions are missing where it matters

- Videos (uploaded 2026-08-26), with the sessions named in each description:
  - Day 1 Part 1 `dFOBrDymCmQ`: Manipulation 1, World Models & Memory, opening keynote -- **no captions**
  - Day 1 Part 2 `PNU0Uv3U9lE`: Humanoids -- captions
  - Day 2 Part 1 `_BYFs2Dx17Q`: Multi-robot, Localization & Mapping, Manipulation (2) -- **no captions**
  - Day 2 Part 2 `i6Mf_PX-4Nk`: Navigation 1, Imitation Learning 1 -- **no captions**
  - Day 2 Part 3 `oJIhrK1aAac`: Vision-Language Action Models, Datasets and Benchmarks -- **no captions**
  - Day 3 Part 1 `pmi-4JFqZW0`: Control & Dynamics, HRI, Manipulation 3, early-career talk (Pulkit Agrawal) -- captions
  - Day 3 Part 2 `KSxKBbfGVz4`: Navigation 2, Test of Time, Imitation learning 2 -- **no captions**
  - Day 3 Part 3 `_aTK3DmpUAo`: Reinforcement Learning, Modeling and Optimization -- **no captions**
  - Day 4 Part 1 `96ow1SRrpwU`: Perception and Estimation, Planning -- captions
  - Day 4 Part 2 `4hzFycR_15I`: closing keynote (Karen Liu), Robot & Sensor Design -- captions
  - Day 4 Part 3 `K6uwEHbakQk`: Imitation learning 3, awards -- **no captions**
- "No captions" was the same with and without `--js-runtimes node`, so it is YouTube's side. About 80 of the 104
  robot-learning talks sit in caption-less parts; they need local speech recognition (audio-only track, small).
- Subtitle fetch verified for `96ow1SRrpwU`: 1.31 MB VTT, 8305 cues.

### RSS 2023 -- videos exist but yt-dlp cannot open them here

- Playlist "RSS 2023" (`PLG0LjilbrcCYuIfqIkDMR5FndmKIXJsb9`, public) lists Day 1 `hEO2-LY5i0o` (36069 s),
  Day 2 `QXmcu9fVnak` (32833 s), Day 3 `ftQhK75Ri1E` (33249 s), Day 4 `0-WXg0hH5Co` (15315 s). They are on the
  channel's /streams tab, not /videos, which is why the Oct 16 listing lacks them.
- YouTube's oEmbed endpoint returns 200 with the right title for `hEO2-LY5i0o`, so the video exists.
- `yt-dlp -J` fails three times with "This video is not available" (`visionos player response playability
  status: UNPLAYABLE`). With `--js-runtimes node` it also tries the `tv` and `web embedded` clients but then
  stops at "challenge solver script (node) was skipped ... Signature solving failed". The same command works for
  the equally long RSS 2022 day stream `V17vQSZP5Zs` (32275 s, 51 chapters), so length is not the cause.
- Whether a properly set-up yt-dlp (section 5, fix A) opens them is UNVERIFIED. I did not install anything.

## 3. ICRA and IROS

Regular paper talks at ICRA/IROS 2023-2026 are not individually recorded in public (nothing found on the IEEE RAS
channel or by search; the per-paper videos live in the conference app). UNVERIFIED in the strict sense.
Award-finalist sessions: no public recordings found either; only the award *ceremonies* are up.

What is public, on the IEEE Robotics and Automation Society channel (id `UCvmXaE8AFihVzN9rN5de0Dw`, 397 videos,
verified by listing):

| Venue-year | What is there | Relevant to robot learning |
|---|---|---|
| ICRA 2023 | 2 promo/highlight clips only (playlist `PL9Hnb9qlvGkSMe9bSydEsOUl8FB-0laBF`) | nothing |
| ICRA 2024 | 11 keynote/plenary talks, 22-55 min each (playlist `PL9Hnb9qlvGkRMZa0rv3q9oicqsqEshgVn`) | Sami Haddadin `tdIrkY0Fdpc`, Harold Soh `7es5dAIw-s0`, Kensuke Harada `ebTfFsDXvv0`, Rong Xiong `rEX-x1gFTro` |
| ICRA 2025 | 3 plenaries (D'Andrea `vMSSlBGKtCU`, Okamura `PIYyufKvG1E`, Lau `Sn9yxOBM2kU`), about 1 h each | marginal |
| ICRA 2026 | 3 plenaries, 6 keynote sessions (about 85 min, several speakers each), 3 keynote tutorials, 6 panels | "Keynote 5 - Robot Learning & Models" `a9f2rqxACHQ`, "Keynote 4 - Manipulation, Humanoids, Embodied Design" `pwUQ4WhZsKM`, "Keynote Tutorial 3 - Behavior Models and LLMs" `ZmEqiTdOL9Y`, Tutorial 1 `8o1H7OJrPx8` |
| IROS 2023 | 5 plenary/keynote talks about 1 h each (playlist `PL9Hnb9qlvGkSE5lxKKQYl8xJtNDsd1uxi`) | marginal |
| IROS 2024 | nothing found | -- |
| IROS 2025 | **36 individual keynotes, about 14-21 min each** (playlist `PL9Hnb9qlvGkRp6C-7VTCLGcStSUYR6DuJ`) | AI and Robot Learning x3 (`Xrr1yrUOIwQ`, `66zxgx4Qldw`, `I-OIFNZ-30M`), Humanoid Robot Systems x3 (`YgRdDW2swR0`, `uddPTZCs0ok`, `khjUv5Y2tCQ`), Embodied Intelligence x2 (`MQsE5JcSpJI`, `B701YG0JZrM`), Learning and Embodied Control x1 (`FjmVDTc0ALk`) |
| IROS 2026 | welcome, awards ceremony, town hall only so far | nothing yet |

These are invited talks, a different genre from a 10-minute paper oral (longer, programme-level story). Useful
as examples of a keynote arc, not as models for a paper talk. Captions were not checked for these.

## 4. Humanoids

Nothing systematic. Two YouTube searches and one web search for Humanoids 2023/2024/2025 returned one
lab-uploaded plenary (`OxBhXiWbgk8`, "Plenary Talk at IEEE Humanoids 2024 in Nancy", UT Human Centered Robotics
Lab, 1550 s) and two short clips on the IEEE RAS channel. No session recordings, no playlist. Not worth a
harvester. The humanoid content worth having is already in CoRL 2025 Oral 5/6 and the RSS Humanoids sessions.

## 5. The YouTube failures in `logs/rss-batch*.log` and how to avoid them

What the current code does that provokes them (read from `otk/harvest/youtube.py` and the logs):

- Three batch files ran in parallel (`rss-batch0/1/2`), so three yt-dlp processes hit YouTube at once.
- For a session video, **every talk** calls yt-dlp again with `--download-sections`, and every call re-downloads
  the subtitles of the whole video. `--sub-langs en.*,en` matches two tracks (`en` and `en-orig`), so a 10-talk
  session costs 20 caption requests instead of 1. That is the 429.
- A caption error makes yt-dlp exit 1, so the whole talk fails even though captions are optional.
- `--download-sections` makes ffmpeg read the stream over HTTP; on this connection that is where
  `ffmpeg exited with code 8/183/187` and most of the 62 `SSL UNEXPECTED_EOF` come from.
- No JavaScript runtime, so yt-dlp uses a single fallback client (likely source of the 9 video 403s; UNVERIFIED).

Fixes, in order of value:

A. **Give yt-dlp a JS runtime.** Node 24 is already on PATH; yt-dlp only auto-enables deno. Add
   `--js-runtimes node` and install the solver scripts (`pip install -U "yt-dlp[default]"` in `.venv`, which
   brings `yt-dlp-ejs`). Verified: with `--js-runtimes node` the runtime is detected (`JS runtimes: node-24.16.0`)
   and more clients are tried. UNVERIFIED: that the solver package then fixes RSS 2023 and the 403s (I did not
   install anything).
B. **Fetch each video once, cut locally.** Cache by YouTube id: one whole-video download (360p video-only is
   90-550 MB even for an 8-hour day) and one subtitle file, then cut talks with local ffmpeg `-ss/-to`.
   Removes `--download-sections`, the repeated caption requests and the remote-ffmpeg errors together.
   Sizes verified from metadata; the download itself was not run.
C. **Captions: one track, paced, non-fatal.** `--skip-download --write-auto-subs --write-subs --sub-langs en
   --sub-format vtt --sleep-subtitles 3 --sleep-requests 1` as a separate call whose failure is logged, not
   raised. **Verified**: five session videos in a row, 6 s apart, 5/5 succeeded, no 429 (0.7-2.9 MB each).
   I did not deliberately provoke a 429, so the exact threshold is unknown.
D. **Run serially.** One process, a pause of a few seconds between videos. With fix B the whole of
   CoRL 2024 + 2025 + RSS 2024-2026 is 3 + 6 + 4 + 4 + 11 = 28 videos, so there is nothing to parallelise.
E. **Speech recognition fallback** for videos without captions (most of RSS 2026, CoRL 2025 Day 3): download the
   audio-only track and run a local Whisper-class model, write the same VTT. New dependency; not tested.
F. **Do not trust chapters for boundaries.** They are auto-generated: absent on 15 of the 28 target videos,
   coarse on CoRL 2024 (3 per video), and on CoRL 2025 Day 3 the listed chapters stop at 4774 s of a 30068 s
   video. Build boundaries from three signals instead: program order and nominal talk length (from the
   conference page), chair hand-off phrases in the transcript (verified to work on CoRL 2025 Day 1, section 1),
   and title-slide detection in the keyframes. Chapters are a fourth hint where present. This is a new small
   script that writes the `{id, venue, year, title, url, start, end}` JSONL that `otk add-youtube --jsonl`
   already accepts; a person should eyeball the boundaries of one session per venue-year before a full run.
G. **Sharper pages (optional).** Detect slide changes on the 360p file, then take the kept frames from a 720p
   copy of only the sessions you care about (0.4-2.9 GB per video), and crop to the slide region per venue-year.

Separate from YouTube: the local proxy drops TLS to `roboticsconference.org` and `proceedings.mlr.press`.
Either add a proxy rule for them or read the RSS pages through the Wayback `id_` URLs above (note: those come
back gzip-compressed; `otk/fetch.py`'s curl fallback has no `--compressed`).

## 6. Harvest recipe per venue-year (existing code + the changes above)

1. Metadata JSONL: parse the program page (CoRL 2025: `2025.corl.org/program/main-conference`; RSS: archived
   `/<year>/program/papers/`) into `{id, venue, year, kind, title, authors, paper_url, session, order}`.
   Not `harvest-virtual` -- these are not the icml.cc-style platform; a 30-line parser each.
2. Per video: fetch 360p video + captions once (fixes A-C), or run speech recognition (fix E).
3. Segment into talks (fix F), write JSONL, review one session by eye.
4. `bin/otk add-youtube --jsonl <file>` (after fix B so it cuts from the cached file).

Without any code change, what works today: `otk add-youtube` on per-talk videos (CoRL 2020/2021, IROS 2025
keynotes, ICRA 2024 keynotes) run as a single serial batch.

## 7. Ranking: robot-learning talks gained per unit of effort

1. **CoRL 2025** -- 42 orals, all robot learning, 10 minutes each, exact per-talk times on the program page,
   3 videos. Needs fixes B, C, F; Day 3 (Oral 5 Locomotion, Oral 6 Humanoid & Hardware, 12 talks) also needs E.
   Start here: 30 talks with captions for the least work.
2. **RSS 2025** -- 163 talks, 84 in robot-learning sessions, 4 videos, all with captions, paper order known.
   Same pipeline as 1; only Day 1 has chapters, so it is the real test of the segmenter.
3. **RSS 2024** -- 134 talks, 4 videos, all with captions, chapters on the two days that hold most of the
   learning talks (Thursday: Octo, OK-Robot, DrEureka...). Session names still to be fetched.
4. **CoRL 2024** -- roughly 17-20 orals in 6 videos, captions present on all six. Small but pure robot learning;
   the oral title list must be recovered from the videos or a browser visit to OpenReview.
5. **RSS 2026** -- 210 talks, 104 robot-learning, the most recent material, but about 80 of those 104 are in
   caption-less videos, so it is blocked on fix E. Do it right after E exists.
6. **CoRL 2020/2021/2022** (bonus) -- per-talk videos for 2020 (148) and 2021, six session videos for 2022. Zero
   code change for 2020/2021. Older style, but all robot learning.
7. **IROS 2025 keynotes** (9 relevant of 36) and **ICRA 2026 / 2024 keynotes** -- per-talk or per-session videos,
   no code change, but a different genre; take a handful as keynote-arc examples.
8. **RSS 2023** -- 112 talks, blocked until fix A is shown to open the videos.
9. **CoRL 2026** -- nothing published yet; recheck the channel from late November.
10. **CoRL 2023, ICRA/IROS paper talks, Humanoids** -- no public recordings found; skip.
