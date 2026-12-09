# Labeling a deck

You label one oral-talk deck at a time. The vocabulary is fixed: every `role`, device, `archetype` and `contribution`
name must come from `paradigm/taxonomy.json` (definitions are in that file — read it first).

## What to look at

1. `bin/otk show <talk_id> --text --max-chars 100000` (the default cuts long speech) — slide text per page and, where recorded, what the speaker said on that page.
2. `bin/otk sheet <talk_id> --pages a-b` in chunks of at most 12 pages, then Read each JPG. Look at **every** page:
   devices are visual and cannot be judged from text.

Pages are *visual states*, not slides: a slide built up over 4 clicks is 4 pages. Decks from video recordings are keyframes
(`[video clip]` and `[camera …]` placeholder pages, empty page text, speech in `spoken`); recording chrome (banner, speaker
inset) is not the author's design. When a placeholder label and the image disagree, the image wins. `n_slides` for such decks
is the number of distinct slides visible in the keyframes.
Known data defects: on some SlidesLive decks the speech runs one or two pages ahead of the slide it is attached to (match
speech to the slide it describes); speech after the talk's closing slide, often all attached to the last page, is Q&A and
does not change that page's role; blank or black trailing pages are `non_content`.

## Segments

Cut the deck into segments: contiguous page runs that do one rhetorical job. Cover p1…pN with no gaps or overlaps.

- **Role = function, judged by what the speaker is doing**, not by the slide title or the topic. A slide titled
  "Experiments" that shows the task videos to explain the setting is `setup`. Order of evidence: the speaker's main
  sentence, then the slide title, then the layout. Decks with no recorded speech are judged from title and layout.
- **One slide, two jobs** (very common): take the job that the speaker's main sentence asserts (the title if there is no
  speech); if still tied, the slide belongs with the segment it *completes* rather than the one it starts. A keyframe that
  covers a long stretch of speech doing several jobs takes the job the speaker spends longest on.
- **Split a run of the same role when the claim changes**: the slide title changes and the headline sentence would have to
  change (each method component, each finding is its own segment).
- **A build chain is never split, and its role is the role of its final state.** This rule wins over every other one.
- **Transition pages** (a title-only page that is not a section divider) attach to the segment they lead into. Use
  `signpost` for agenda/outline/section-divider slides (also when the divider names the idea), `question` only when the
  question has its own slide that is not the last click of a build.
- Pairs that are easy to confuse:
  - `context` vs `gap`: neutral description is `context`; it becomes `gap` at the first "but / however / cannot".
  - `gap` vs `motivating_evidence`: listing or citing drawbacks, or showing a baseline fail on an instance, is `gap`;
    the authors' own measurement/analysis that establishes the premise is `motivating_evidence`.
  - `insight` vs `method`: no notation, no architecture → `insight`; once a module or equation is being explained → `method`.
  - `example` vs `qualitative` vs `demo`: used to explain → `example`; shown to prove quality by eye → `qualitative`;
    the system running as video → `demo`.
  - `results` vs `ablation` vs `analysis`: against external baselines or across conditions → `results`; our own components
    removed/swapped → `ablation`; why it works / what it learned → `analysis`.
  - `overview` vs `method`: the whole pipeline at one zoom → `overview`, also when it is built up stage by stage on one
    diagram; as soon as one part gets its own slide → `method`.
  - `method` vs `theory`: a statement labelled theorem/proposition/guarantee on the slide → `theory`; otherwise `method`.
  - `qualitative` vs `analysis`: output samples → `qualitative`; a visualisation of a property of outputs or internals → `analysis`.
  - `results` vs `extension`: a new setting measured with the same metrics → `results`; a capability or deliverable outside
    the main claim → `extension`.
  - `context` vs `question`: a list of tasks/problems addressed → `context`; a question or requirement list as main content → `question`.
  - `recap` vs `outlook` vs `closing`: any slide with summary content → `recap`; a pure thanks/QR/logo page → `closing`.
  - Preliminaries or a formal problem statement inside the method section are still `context`.
  - A method slide that ends with its own small result stays `method`.
  - Venue bumpers, camera-only frames, bibliography → `non_content`; appendix after the closing → `backup`.
- `headline`: the one claim the segment lands, as a full sentence in English ("Prior VLAs drop below 20% under a 15° camera shift"),
  not a topic ("robustness").
- `summary`: 1–3 sentences on what is shown and said.
- `devices`: only devices clearly visible in this segment, usually 0–3.

## Deck level

- `contribution`: the primary one, by what the talk spends most pages establishing. Tie-breaks: `system` only when
  integration or hardware is the claim (a learning algorithm run on a robot is `method`); an artifact whose purpose is
  evaluating others' work is `benchmark_dataset`; a title or takeaway that states a finding rather than naming a method is
  `empirical_study`. Put a second one in `contribution_secondary` if the talk gives it comparable time (optional).
- `archetype`: what organises the BODY of the talk — ordering only, independent of `contribution` (a theory paper can be
  `problem_gap_fix`). The opening goes in `hook`, it does not decide the archetype. `paper_order` when the slides carry an
  outline or section headers named after paper sections, or when nothing else organises them; `problem_gap_fix` only when
  one named obstacle is set up and the method is introduced as its removal. Optional `archetype_secondary`.
- `hook`: how the talk opens, one line. `takeaway`: the one sentence the audience should leave with.
- `topics`: 3–6 lowercase keywords for the research area (e.g. "robot manipulation", "imitation learning", "diffusion", "3d reconstruction").
- `n_slides`: number of distinct slides, counting each build chain once.

Do not rate or judge the deck. The database records what people actually do, including pasted paper figures, topic-label
titles and bullet slides; describe them with the same neutral care as anything else.

## Output

```json
{"decks": [{
  "talk_id": "icml2024-oral-35440",
  "contribution": "method", "archetype": "problem_gap_fix",
  "hook": "…", "takeaway": "…", "topics": ["…"],
  "n_slides": 19,
  "segments": [
    {"page_start": 1, "page_end": 1, "role": "title", "headline": "…", "summary": "…", "devices": ["teaser_on_title"]},
    {"page_start": 2, "page_end": 4, "role": "gap", "headline": "…", "summary": "…", "devices": ["side_by_side"]}
  ]
}]}
```

Import with `bin/otk import-labels <file> --labeler llm:<model>`; fix every `REJECT` and re-run until none remain.
