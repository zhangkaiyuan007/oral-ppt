# otk.deck — build, render and gate a talk deck

The build step of the talk-deck skill. It turns a storyboard into a PPTX that looks like a real person
made it (the reference is the ~1800 real oral decks in this database, not a design textbook), renders it,
and checks the rendered pages against what real decks measure and against the tells that gave generated
decks away in blind line-ups.

```
.venv/bin/python -m otk.deck build  <talk_dir>   # storyboard.json (+ assets) -> deck.pptx   (+ .build/build.json, .build/measure.pptx)
.venv/bin/python -m otk.deck render <talk_dir>   # deck.pptx -> deck.pdf + pages/p-NN.png   (OnlyOffice x2t, pdftoppm)
.venv/bin/python -m otk.deck gate   <talk_dir>   # measure + lint + uniformity -> report on stdout, gate.json; exit 1 on failure
.venv/bin/python -m otk.deck all    <talk_dir>   # all three
```

Needs `python-pptx`, `qrcode` (installed in `.venv`), poppler (`pdftoppm`, `pdftotext`, `pdftohtml`, `pdfinfo`),
`ffmpeg` (poster frames of videos) and the OnlyOffice converter at `/opt/onlyoffice/desktopeditors/converter/x2t`
(override with `OTK_X2T`, fonts dir with `OTK_X2T_FONTS`). Files: `build.py` (layouts, steps, chrome, drawing),
`template.py` (the author's own template), `diagram.py` (native diagrams), `render.py`, `gate.py` (envelope, lint,
uniformity, defects), `__main__.py`.

## What the planner must get from the author

A deck is caught at once when its identity is invented or left as a slot ('A. TODO', '[TODO] Affiliation',
'Poster [TODO number]', 'CVPR 2027' a year early). None of this can be derived from the paper PDF of a
submission, so the planner asks for it before writing the storyboard:

| item | used on | if the author has none |
|---|---|---|
| author list in talk order, affiliation marks, equal-contribution / corresponding marks | title slide | `"anonymous": true` |
| affiliations (full names as on the paper) | title slide, `{affil}` footer | `"anonymous": true` |
| presenter | title slide ("Presenter: X" or just the name), `{presenter}` footer | leave the field out |
| venue and year, as accepted (`CoRL 2025`), session / poster number, date | title slide, footer, closing | leave the field out |
| institution and lab logos (PNG / SVG export, transparent or white background), the venue logo | title slide, corner logo, closing | `"anonymous": true` |
| project page URL (for the QR), code URL, contact email | closing | the closing is a plain "Thank you!" |
| robot rollout videos (mp4), one per task or condition, and which run is the failure case | full / video / grid slides | stills with `video_todo` (listed as a TODO) |
| photos of the setup, the robot, the team; head shots if the lab uses them | title, setup, closing | none: do not use stock pictures |
| the author's own template (lab / school `.pptx` / `.potx`, or a past deck): colours, fonts, title style, footer, logo | `style.template` (see "The author's template") | ask first; only without one pick the closest preset and say which |

Rule: **a missing item is asked for, never invented and never left as a placeholder.** The builder enforces it:

- `build` refuses a deck whose title slide lacks author names, affiliations, a venue with a year, or any logo,
  whose closing slide has no link, QR, poster number or email, or whose identity fields hold a placeholder
  (`TODO`, `TBD`, `XXX`, `[...]`, `[project page]`, `[Affiliation 1]`, `A. Author`, `your name`). It lists
  everything missing at once, together with every asset file that does not exist.
- A venue year later than the current year is refused unless the storyboard sets `"venue_confirmed": true`
  (the author confirmed the acceptance).
- `"anonymous": true` at the top of the storyboard means the talk really has no names, logos or links (a
  submission under review, an internal talk). Names are then removed everywhere, even when the storyboard
  still holds them: the title slide's `authors` (with their affiliation, equal-contribution and corresponding
  marks), `affiliations`, `equal`, `presenter`, `headshots` and institution `logos`; the closing slide's
  `headshots`, `logos` and `email`; the footer's `{presenter}` and `{affil}`, also when top-level `meta` sets
  them. The build warns with the list of what it dropped, and names any text still on a slide that holds an
  author's or an institution's name: a full name in any form the storyboard gives it (a dict, a plain string, the
  presenter, a head shot's name), a name word in a URL or address (a project page under a personal account), an
  affiliation or its distinctive words ('Tongji', 'Jiao Tong'; not 'University'). Everything the deck shows is
  read: the slides' text, what build steps draw (a mark's label, a diagram node's swapped label), and the footer
  (top-level `meta`, such as a `short` title "Alice's StreamFormer" printed on every page, and `style.footer`). It
  also names what the speaker notes still say, since the notes travel with the pptx. Such text is reported, not removed: rewrite it. The
  document properties never carry a name on an anonymous talk (author and last-modified-by empty; on any deck
  python-pptx's own 'Steve Canny' / 'generated using python-pptx' and a template's company are gone). One part
  of a name on its own is a name too: a given name or surname as a capitalised word in any script ('Thanks to
  Carol for the setup', 'Data collected by Émilie', 'Zhang et al. 2024', 'Li and Ma 2024': a self-citation gives
  the authors away). A part that is also an English word (in the English word list of OnlyOffice's hunspell
  dictionary, with -s / -ed / -ing / -er endings; `OTK_WORDS` names another list) counts only where an English
  word would not be capitalised, not at the start of a line or sentence and not in a line set in title case ('Hang
  the mug', 'Grant the gripper more force', 'Results on Long Horizons' are not reported; 'Thanks to Carol' and 'We
  thank Rose for the robot' are). The commonest ones ('Rose', 'Mark', 'Grace', 'Will') follow the same rule;
  two-letter ones ('He', 'Ma', 'Li' when also a word) count only in a citation ('X et al.', 'X 2024', 'X and Y
  2024'). An institution's initials as a capitalised word ('CMU' for Carnegie Mellon University, an acronym the
  affiliation gives in brackets) are reported too. The title slide shows what real talks without names
  show: the title, the venue line if any, and a teaser if given, centred; no "Anonymous submission" (the build
  refuses that text). The closing slide is a plain "Thank you!" in the middle of the page, or the links / QR the
  talk does have. On an author's template, its own chrome (logo, footer line) stays and the build warns that it
  may name the institution.
- Placeholders anywhere else in the slides are a build warning and a gate failure (b).

## What gave the generated decks away

Two decks built with the first version of this builder (`test-deck-A`, `test-deck-B`) were put
in blind line-ups with five real orals each. All three judges picked the generated deck both times.
Their reasons, sorted by where they come from:

| tell | source | what the builder does now |
|---|---|---|
| bare title slide: no authors ("Anonymous submission"), no logos, venue in tiny grey | builder + plan | title anatomy of real orals (logos top-left or bottom row, venue logo top-right, authors with affiliation marks, affiliations, presenter / venue / date, head shots); the build refuses missing names, affiliations, venue or logos (asset intake above) |
| every slide the same skeleton: title top-left, one centred asset, a sentence under it | builder defaults + plan | `grid`, `pair` with labels, bullets beside or above a figure, `outline`, pasted tables; gate (d) fails a deck where > 70 % of content slides are that skeleton or fewer than 3-4 slide kinds are used |
| no page numbers, footer, logos or citation footers | builder | presets with page numbers, running footer, corner logo, title rule or banner; `cite` puts a small reference line at the bottom |
| page numbers out of step with the slides | builder | the title slide is page 1; one numbering convention (see "Page numbers") |
| a one-line takeaway caption under every figure | plan (builder made it easy) | gate (d) fails when > 40 % of figure slides carry a sentence |
| clever titles, coined labels in quotes, slogan takeaways that mirror the titles | plan | lint (b) catches quoted coinages; the rest is in the Planning rules below |
| builds by duplicating the whole slide with `?` placeholder cells; a step nobody can see | builder | table builds by row, column or cell; `swap` replaces a picture in place; gate (d) fails a step that changes < 0.2 % of the page |
| freshly re-plotted charts in one palette, re-typeset tables | plan | `{"pdf", "page", "bbox"}` pastes a region of the paper PDF at 300 dpi with the paper's own fonts |
| no thank-you / QR / link ending | builder + plan | `closing` with poster number, links, QR codes made from a URL, logos, head shots; gate (d) fails a deck that ends without one |
| figure labels in a different font from the slide text | plan | paste the paper's figure as it is; mixed fonts from pasted figures read as human, home-made labels in a second font do not |

The gate itself used to push toward sameness: share metrics failed on one page out of 13, and
`signature_top_share` read photo texture as text. Both are fixed (see the gate below).

The rebuilt decks were caught again in round 2 (3/3 judges each, `workflow-result.json` key `round2`):

| tell | what the builder / gate does now |
|---|---|
| no visual made for the talk: every visual a paper crop or a paper table, while human decks draw their own method diagram and grow it over several pages | `diagram` layout: boxes, tokens, thumbnails, icons and arrows as editable shapes, revealed node by node; gate (d) fails a deck of 8+ content slides with no drawn visual |
| builds that only duplicate a slide to add a red box around "ours" | `highlight` that moves from element to element, table `highlight` by row / column / cell, `veil` that greys the rest of a paste; gate (d) fails more than 2 emphasis-only steps per deck |
| '[TODO]' slots, 'CVPR 2027', 'n/15' over 18 pages, '2/15' twice | asset intake rules above (build refuses); placeholder lint; page numbers by one documented convention, checked by the gate |
| paper meta-captions ('Fig. 1 of the paper', 'Table III') | lint (b) fails them |
| a paper table pasted tiny on an empty slide | gate (d) fails a paste under 14 pt on < 30 % of an otherwise empty slide; native tables keep their size and wrap headers, small ones are set at body size |
| every caption a terse fragment and every title 1-2 words | lint (b) fails > 80 % of titles at <= 2 words (real decks: median 3, 53 % <= 3, 6 % >= 8) as it fails long titles |

## Conventions seen in real robot / vision orals

From contact sheets of 20+ decks (icml2026-oral-71077,
iclr2023-oral-12568, iclr2026-oral-10010292, iclr2025-oral-31780, iclr2023-oral-12529, iclr2024-oral-19732,
iclr2025-oral-31769, eccv2024-oral-139, iccv2025-oral-2921, eccv2024-oral-868, cvpr2026-oral-40393,
cvpr2025-oral-35335):

- Title slide: institution logos (top-left row or bottom row), venue logo top-right, paper title, authors with
  superscript affiliation marks and `*` equal contribution, affiliations line, often "Presenter: X" and the venue
  / date; sometimes a row of round head shots or a teaser. A project-page QR on the title slide is common.
- Every content slide carries the template: a small page number (often `n/N`), and in about half the decks a
  running footer (venue | short title | page, or presenter | title | institution) or a coloured title banner,
  and a small venue or lab logo in a top corner.
- Titles are labels ("Motivation", "Method", "Results (ScanNet dataset)", "Our Approach"), repeated across a run
  of slides, with an occasional question ("Is intensity constancy the perfect assumption?"). Some decks put a
  plain subtitle line under the title ("Representing scenes as triplanes.").
- Paper figures and tables are pasted as they are, with the paper's serif fonts, small; captions are plain
  fragments ("18 tasks", "Simulated" / "Real", "Comparison", "Failure cases", "Table III"; some real decks keep
  the last kind, but judges read it as a deck assembled from the paper, so the lint fails it) or one plain
  factual sentence ("Data collection: 32 distinct objects in the same environment"). Borrowed figures carry a small
  credit "(RT-1: Brohan et al 2022)". Some decks have a reference block under a rule at the foot.
- Builds: the same slide repeated with one more element, a highlighted box, or everything else greyed out; a
  recurring outline / "Two Goals" slide with the current item highlighted.
- Robot decks: full-screen videos between sections, grids of 4-8 rollout stills or task photos with short labels,
  `0/6` vs `5/6` under two grids.
- Endings: "Thank you!" / "Q&A" / "Thanks for your attention!" with a QR code, project URL, GitHub, poster number,
  email or head shots; sometimes the title slide again. A summary or takeaways slide comes before it, as plain
  bullets.

## The look (presets and style)

A deck picks a lab-template look with `"style": {"preset": ...}` and may override any field:

| preset | look |
|---|---|
| `plain` | white, dark bold title top-left, small page number bottom-right (the default; the build warns when no preset is chosen) |
| `rule` | navy title with a rule under it, footer `venue | short title | n/N` |
| `banner` | coloured title bar and footer bar with presenter / short title / institution |
| `purple` | purple title bar `#660874`, thin footer `venue | short title | n/N`, no footer bar |
| `dark` | black background, light text |
| `lab` | Calibri, blue titles, footer `presenter | short title | n/N` |
| `serif` | Times-style regular-weight navy titles over a sans body |
| `center` | centred regular-weight titles (with a `corner_logo`, a title that fits on one line clear of the logo keeps the full width; a longer one narrows on both sides by the logo's width, so it stays centred) |

Style fields: `font`, `font_cjk`, `title_font`, `title_bold`, `title_align`, `title_color`, `title_rule`,
`title_bar`, `title_bar_text`, `text`, `muted`, `dim`, `accent`, `bg`, sizes (`title_pt` 36, `body_pt` 24,
`sub_pt` 20, `caption_pt` 18, `small_pt` 14, `cite_pt` 10, `big_pt` 40, `number_pt` 66, `table_pt` 20,
`diagram_pt` 16), `diagram_edge` (arrow colour), `page_numbers`, `page_format` (`"{n}"`, `"{n}/{N}"`),
`page_count` (`"pages"` / `"slides"`, below), `footer` (`{"left", "center", "right"}` with placeholders
`{venue} {short} {title} {presenter} {affil} {n} {N}`), `footer_bar` (colour), `corner_logo` (media on every
content slide). Placeholders come from the title slide; override them with top-level `"meta": {"short": ...}`.

With a `title_bar` the bar is 0.95 in high (taller when the title wraps to a second line) and the content starts
0.2 in under it at any `title_pt`; nothing sits on the bar. The gate measures the deck against its own
background colour (`bg`, written to `.build/build.json`), so a title bar plus a `footer_bar` (the `banner`
preset) is measured as two coloured bars on a white page, not as a coloured page.

### The author's template

The skill asks every author first whether they have a template of their own; the deck then follows it, and the
presets are only for authors without one. `"style": {"template": "tpl/lab.potx"}` (a path in the talk dir; `.pptx`,
`.potx`, `.ppsx`; a `.ppt` / `.key` must be saved as `.pptx` first) builds the deck on that file. Two kinds come in,
and the builder tells them apart itself (the build log and a build warning say which it took):

| kind | what it is | what is taken from it |
|---|---|---|
| **master** | a real template: the look lives in the slide master and layouts (`.potx`, or a deck whose slides use placeholders) | the file itself is the base: its example slides are dropped, its slide size, masters, layouts and theme are kept; the title slide is added from its title layout (paper title in the centre-title placeholder), titled slides from its title-only layout (title in the layout's title placeholder, which keeps its font, size, colour, alignment and position), untitled slides from its blank layout; master / layout backgrounds, bands, logos and rules show as they are; its slide-number placeholder carries the page number and its footer placeholder its text; theme fonts become the deck's fonts (major for titles, minor for the body), the title style's colour the title colour, `tx1` the text colour, the theme's `accent1` the accent when it stands out on the page (contrast >= 4.5); when >= 60 % of the file's own titled slides set their titles another way than the master (centred title placeholders, or centred 44 pt text boxes at the top of slides without one), that alignment wins |
| **slides** | a past deck whose chrome is drawn on each slide (bars, rules, logo, footer line, page number at the same place on most slides; the master is blank) | the shapes that recur at one position on at least half of the content slides (slides 2..n) are copied onto every content slide, with the slide background of the slide that shows most of them; the recurring text box with the largest type is the title slot (each title is written into a copy of it, so it keeps font, size, colour, weight and position); a recurring number equal to the slide index is the page number (zero padding kept); recurring text that differs from slide to slide besides the title (a section kicker) and all example content are dropped; the body font and text colour are the most common ones of the non-chrome text; the title slide takes the first slide's background and its shapes (bars, logo, the institution line that also recurs on the content slides), without its example text, whose largest box is the paper title's slot; a thin rule drawn between two lines of that example text (a short gold rule under the subtitle) is kept and drawn between the same lines of ours (after the authors when it sits under the template's second line), with the template's spacing; the thin rule right under the content title slot is left out on slides without a title |

How the content is fitted to it:

- The content area is what the chrome leaves free: chrome in the top 40 % of the page pushes the content down
  (under a band, a logo row, the rule under the title), chrome in the bottom 30 % pulls the bottom up (footer
  line, page number), side strips narrow it; the side margin follows the template's title. Every shape of the
  master and the content layout counts (text boxes the master draws, pictures, its footer and number slots).
  Content never sits on the template's chrome: bullets (and outline items) are laid by their measured heights;
  a stack taller than the free area first closes its gaps (to 40 %), and one still too tall is a build defect
  ("bullets do not fit the content area": split the slide), never text run over a footer; a title longer than the slot grows the box the way the slot is anchored (a bottom-
  anchored title grows upward) and the build warns, since it can reach the template's rule.
- On the title slide the paper title sits in the template's title slot at its size, the authors, affiliations
  and venue line under it in the same column and alignment, the institution logos in a row at the foot of the
  free area, the venue logo in a free top corner. A rule a `master` layout draws right below the title slot stays
  between title and authors; the rules of a `slides` template's first slide go between the lines they separate
  there (see the table). When the block is taller than the free area it moves up, then its spacing closes up
  (to a third), and only then the build warns. On a dark title slide the text takes the colour of the
  template's own subtitle text.
- A slide without a title (a figure on its own, a statement, the closing without links) keeps the template's
  chrome but not a rule that belongs to the title slot, and its content starts under the remaining chrome. A
  title band drawn by a `master` template stays (it is on every slide of the master, as in real decks).
- A dark template (light text on a dark master) keeps diagram labels readable: words inside a filled box take
  the deck's text colour only when it reads on the box's fill (contrast >= 4.5), otherwise dark or white ink;
  the default arrow colour is the text colour, softened, when dark grey would vanish on the page.
- The template wins over `style.preset` and over the storyboard's own look fields that it defines (fonts, title
  size / colour / weight / alignment, text colour, background; the preset's title bar, title rule, footer and
  footer bar are off). What it does not define keeps the defaults or the storyboard's values (the accent of a
  `slides` template, sizes of body text, captions, tables). A table wider than a template's narrower content
  area (4:3, side strips) at `table_pt` steps down to the largest size from 19 to 16 pt that fits (build warning;
  set the table's `pt` to choose); `col_w` in inches is scaled to the narrower area. Still too wide at 16 pt is
  the usual defect. `corner_logo` is dropped when the template carries
  a logo of its own (build warning); otherwise it is drawn and titles keep clear of its actual extent: a title
  whose words (as wrapped in the template's title slot, at its alignment) end left of the logo keeps the full
  slot; else, when the template's title shrinks on overflow (`normAutofit`, as in the Office masters), it is set
  one autofit step smaller (90 %) if that clears the logo without more lines; else only the logo's side of the
  slot is cut back, a centred line moving left by no more than it must; when that cut would wrap the title to
  more lines and the template autofits, the 90 % step together with the cut is tried first (a one-line title
  next to the logo stays on one line at 90 %). Whether the cut wraps the title is decided with the widths the
  renderer sets (`rendered_lines`: the metric font's widths, Carlito 1 % wider, no wrapping margin), so a title
  that the render keeps on one line at full size stays at full size and the deck's titles keep one size
  ('Giving the box at test time' in Georgia beside the logo, `verify3/darkmaster` p11, `verify5/r5-logo` p2);
  only a title that really wraps there is set at 90 % (`template-tests/office43` p12-14). Our page number is drawn only when the
  template has no slot for one, and then left of any chrome of the template's in the bottom-right corner.
- The gate keeps working unchanged: chrome copied from the template is named `tpl_*` and, like the footer and
  page number, is not counted as the author's text by the lint. It is still checked for overlaps with the
  content, and so is the text the template's slide master and layout draw (a lab name in a corner, read from the
  master as `tpl_master_*`): our text over it fails. Two pieces of the template's own chrome over each other (its
  slide-number placeholder on its lab name) are how the template is drawn: a gate warning, not a failure; the envelope is measured against each page's own background (the template's title slide may be dark
  while the content slides are light), so a dark title slide or a footer band does not fail `white` or the
  layout metrics.

Limits: only the first slide master is used, and only one content layout (title-only) for every titled slide;
placeholders other than the title (body, picture) are not filled. In a `slides` template, chrome that varies a
little in position between slides (more than ~0.08 in), group shapes that differ in content, and decorations
that appear on fewer than half the content slides are not taken; chrome in the middle of the page (not at the
top, bottom or a side) is copied but does not shrink the content area. Fonts are measured with a metric file
of the same width class: Arial, Calibri, Times New Roman and their aliases with their metric-compatible faces,
Verdana / Tahoma / Century Gothic with DejaVu Sans (Bitstream Vera's widths follow Verdana's), Georgia / Cambria /
Palatino / Garamond with Noto Serif; any other face with the wider of Arial and the face fontconfig substitutes
(the build says which faces it has no file for). The renders here come from OnlyOffice, which substitutes faces
it does not have by its own rules (Georgia came out as 'Noto Serif Georgian', which drew '!' as an arrow): a
wrong glyph in a render of a font the machine lacks is the renderer's, not the deck's; check it in PowerPoint. Dark institution logos are placed as they are on a dark title background (ask for a white version). Only the
alignment of titles is read from a `master` file's own slides, not their size or colour.
The narrower content area of a template can make a wide table fail at 20 pt (the build defect says by how much):
set the table's `pt` or drop a column.

### Page numbers

Real PDF decks number builds in one of two ways, and the build follows one of them for the whole deck:

- `"page_count": "pages"` (default): every rendered page counts, build states included, and `{N}` is the page
  count. This is what a PDF exported from PowerPoint with builds as duplicated slides shows, the common case
  (79 of 101 numbered real PDF decks in a count made while building this; not re-measured since).
- `"page_count": "slides"`: build states share their slide's number and `{N}` is the number of distinct slides
  (Beamer overlays: `3/4` on three pages in a row).

The title slide is page 1 and carries no number; `full` slides carry none either. The gate reads every rendered
page number and fails a deck whose numbers fit neither convention (a counter from the plan, such as `2/15` twice
over 18 pages).

Text boxes are sized to their text (metric-compatible fonts: Liberation Sans for Arial, Carlito for Calibri,
Liberation Serif for Times New Roman; wider faces with a face of their width, see the template limits). Text is never shrunk to fit; too much text overflows and the gate fails it.

Images keep their aspect ratio and are scaled to the largest box that fits. A raster is shown at most 2x its
native size at 144 dpi (`"upscale": 3` on the media allows more, for photos); the build warns instead. A paste
from the paper PDF is rendered at 300 dpi and never capped, and the build warns when the paper's own text in it
would show below ~9 pt.

## storyboard.json

```json
{
  "minutes": 12,
  "style": {"preset": "rule", "corner_logo": "assets/venue.png"},
  "slides": [
    {"layout": "title", "title": "Imagined Rollouts Make Small Demonstration Sets Go Further",
     "authors": [{"name": "A. Author", "aff": [1], "mark": "*"}, {"name": "B. Author", "aff": [1, 2]}],
     "affiliations": ["Some University", "Some Lab"], "equal": "*equal contribution",
     "presenter": "Speaker: A. Author", "venue": "ICLR 2026", "logos": ["assets/uni.png", "assets/lab.png"],
     "venue_logo": "assets/iclr.png", "notes": "Hi, I'm A."},

    {"layout": "outline", "items": ["Problem", "Method", "Real robot"], "current": 0},

    {"layout": "full", "video": "assets/rollout.mp4", "notes": "Five demos, plain behaviour cloning."},

    {"layout": "figure", "title": "Method", "image": {"pdf": "assets/paper.pdf", "page": 3, "bbox": [50, 48, 562, 164]},
     "steps": [{"mark": {"box": [0.47, 0.12, 0.25, 0.52], "label": "new"}, "notes": "The only new part."}]},

    {"layout": "bullets", "title": "Related work", "bullets": ["World models", ["Dreamer, IRIS"], "Data augmentation"],
     "image": "assets/teaser.png", "cite": "Hafner et al. 2023; Micheli et al. 2023"},

    {"layout": "grid", "title": "Tasks", "cols": 3,
     "items": [{"image": "assets/t1.jpg", "caption": "Pick"}, {"image": "assets/t2.jpg", "caption": "Stack"},
               {"image": "assets/t3.jpg", "caption": "Pour"}]},

    {"layout": "table", "title": "Real robot", "groups": [["", 1], ["Success", 2]],
     "rows": [["Method", "Pick", "Stack"], ["BC", "30%", "10%"], ["Ours", "80%", "55%"]],
     "steps": [{"show": "row2"}, {"mark": {"cells": [2, 1, 2, 2]}}]},

    {"layout": "figure", "title": "Rollouts", "image": "assets/stills.png", "video_todo": "rollout clip"},

    {"layout": "bullets", "title": "Limitations", "bullets": ["Trained per scene", "Contact-rich tasks still fail"]},

    {"layout": "closing", "title": "Thank you!", "poster": "Poster #90", "links": ["example.org/imagined-rollouts"],
     "qr": [{"qr": "https://example.org/imagined-rollouts", "label": "Project page"}]}
  ]
}
```

`minutes` is the talk length (the gate checks pages per minute). Asset paths are relative to the talk dir.

### Media

A media value is a path, or a dict:

| key | meaning |
|---|---|
| `src` | image or video file (`.mp4/.mov/.m4v` is a video: embedded, poster frame from `poster` or the first frame) |
| `pdf`, `page`, `bbox` | paste a region of a PDF page (the paper) at 300 dpi (`dpi` to change); `bbox` in points `[x0, y0, x1, y1]` from the top-left, or in page fractions when all values are <= 1; a `src` ending in `.pdf` is the whole first page. The words inside the crop go into `.build/measure.pptx`, so the gate measures a paste the way a PDF with a vector paste measures. The crop the builder uses is `.build/paste-<pdf>-p<page>-<hash>.png`, and next to it `.lines.txt` lists its text lines with their `y` and `x` span in fractions of the crop: the coordinates `box` marks take. The build warns when the bbox takes in 'Figure N.', 'Paper ID' or line numbers |
| `qr` | a URL; the QR code is generated |
| `crop` | `[l, t, r, b]` fractions cut from each side |
| `credit` | one small line at the slide foot ("Image: X et al."), for borrowed pictures |
| `upscale` | allow more than 2x upscaling of a small raster |
| `border` | thin grey outline |
| `round` | cut to a circle (head shots) |

### Layouts

| layout | fields | element names (for steps) |
|---|---|---|
| `title` | `title`, `authors` (str, or list of str / `{name, aff: [1, 2], mark}`; a name never breaks across lines and the box grows with the wrapped line), `affiliations` (str or list), `equal`, `presenter`, `venue`, `date`, `logos` (sized by visual area: a round seal and a wide wordmark look equally heavy), `logos_at` (`top`/`bottom`), `venue_logo`, `headshots` (`[{image, name}]`), `image` (teaser), `align` | `paper_title`, `authors`, `affiliations`, `venue`, `image`, `logo1`.., `venue_logo`, `head1`.. |
| `figure` | `title`, `subtitle`, `image` / `video` / `media`, `caption` (small, under it), `lines` (0-3, body size), `side: "right"/"left"` puts the lines beside the figure (`text_w`, `side_bullets`; a figure wider than 2.2:1 keeps its width and the lines go under it), `valign: "top"` | `title`, `image`, `caption`, `l1`.. |
| `video` | same as `figure` with a `video` | same |
| `full` | `image` / `video` (media dicts with `crop` work), no title, fills the slide; `overlay`: one line on a dark box; `video_todo` | `image`, `overlay` |
| `pair` | `title`, `items`: two `{image or video, label (above), caption (below)}` at one common height; two wide items are stacked when that shows them larger (`arrange: "row"/"column"` forces it). Each picture is shown as large as the row allows: a small raster stops at its 2x cap and the other one takes the width it leaves; when a common height would leave over 30 % of the height empty (a near-square screenshot beside a wide photo strip), the narrower picture stands up to 1.5x taller than the other if that shows more; the two pictures hang from one top line with both labels on one line right above them, each caption right under its own picture, and the whole block (labels, pictures, captions; or the stacked column) is centred vertically in the content area, so empty height is shared above and below; `"heights": "equal"` keeps one height (except for a picture at its cap) | `left`, `right`, `left_label`, `left_caption`, .. |
| `grid` | `title`, `items`: 2-12 `{image or video, label, caption}`, `cols` (default: the largest cells), `gap`, `lines` (their room is taken first, so they stay above the footer); a label may wrap to two lines over narrow cells and its height is reserved; each row reserves the height its tallest caption wraps to, so a 3-line caption never runs over the next row's pictures; when the pictures are narrower than their columns and a caption would wrap further under them, the columns spread over the full width and each caption takes its column; a row without labels or captions reserves no room for them | `g1`.., `g1_label`, `g1_caption`, `l1`.. |
| `statement` | `text`: one sentence or question, large, nothing else | `statement` |
| `section` | `text`: one word or short phrase | `section` |
| `outline` | `items`, `title` (default "Outline"), `current` (0-based: that item bold, the others grey; repeat it as a section slide) | `o1`.. |
| `number` | `title`, `numbers`: 1-3 `{value, label}` | `n1`, `n1_label`, .. |
| `bullets` | `title`, `subtitle`, `bullets` (a string is a bullet; a list right after it holds its sub-bullets; or `{text, sub}`), `image` (right, or below when wide; `image_at`, `text_w` as a fraction of the width) | `b1`, `b1_1`.., `image` |
| `table` | `title`, `rows` (first row = header; `\n` breaks a cell), `groups` (`[[label, span], ..]` header over columns, with a trimmed rule under each label), `highlight` (`{"row": i}` / `{"col": j}` / `{"cell": [i, j]}`, 0-based in `rows`), `pt` (this table's size), `col_w` (inches, `null` = auto), `valign: "top"`, `lines` | `table`, `row1`.., `col1`.., `cell1_2`.. |
| `diagram` | `title`, `diagram` (spec below), `bullets` or `lines` above it (or beside it with `text_at: "left"`, `text_w`), `caption`, `reveal: "ghost"` (hidden parts drawn faint instead of absent) | node ids, `<id>_<k>` tokens, edge ids, group ids |
| `closing` | `title` (default "Thank you!"), `lines`, `poster`, `links`, `email`, `qr` (media with `label`), `logos`, `headshots`, `image`; the QR codes and the text lines form one centred group, logos / head shots in a row under it; with none of these the thanks line sits alone in the middle | `line1`.., `poster1`, `link1`.., `email1`, `qr1`, `qr1_label`.., `logo1`.. |

Every content slide also takes `cite` (str or list: small reference line(s) at the foot, as real decks credit
borrowed figures and quotes), `notes` (speaker script, into the slide notes) and `video_todo` (a description:
the stills on this slide stand in for a video that will replace them; the page is measured as a video page and
the build lists it as a TODO). Any text may mark a few words as `**accent**`, and `^{1,2}` / `^1` is a superscript.

**Tables** are set at a readable size and never shrunk to fit: the text keeps `table_pt` (or `pt`), long cells
wrap so their columns get narrower (every long header goes to two lines before any goes to three), and a
table that is still wider than the slide is a build defect (drop columns or split it); it is then drawn at the
largest size that fits, so the page does not show words broken in the middle while the gate fails it. A tall
table moves up so the lines under it stay on the page. A small table (it fits
at body size in two lines per cell, under 60 % of the content height) is set at `body_pt` instead of sitting
as a small block on an empty slide. Cells are measured bold, so a highlighted row never wraps. Rows not yet
revealed at the bottom are left out, so the closing rule sits under the last visible row.

### Diagrams (made for the talk)

Every human deck in the round-2 line-ups had at least one visual its authors drew for the talk; the generated
decks had none. What they draw (contact sheets of iccv2025-oral-2901 p5-p10, iclr2025-oral-31780 p8-p11,
iclr2024-oral-19778 p8-p13, icml2026-oral-71077 p20-p29, iclr2026-oral-10010292 p2-p12): plain rounded boxes in a light tint of one Office colour with a darker outline of the same hue,
two or three colours per diagram, short labels at 14-18 pt inside, thin dark arrows, a row of small square
tokens, frame thumbnails inside or under a box, a dashed outline around a sub-module with a small label above
it, coloured words with an arrow between them, an emoji-like icon (fire = trainable, snowflake = frozen, a
robot, a thinking face). Builds grow the diagram: tokens appear one by one with an arrow moving along, a box
turns from grey to colour, the rest greys out, or later parts wait as faint ghosts. The `diagram` layout draws
exactly that, as editable PowerPoint shapes (arrows glued to their boxes), in the deck's font:

```json
{"layout": "diagram", "title": "Architecture", "bullets": ["Lifting an image encoder to a streaming video backbone"],
 "diagram": {
   "nodes": [
     {"id": "img", "at": [0, 1], "size": [2, 1.8], "text": "Image\nEncoder", "color": "orange"},
     {"id": "txt", "right_of": "img", "gap": 0.6, "text": "Text\nEncoder", "color": "blue"},
     {"id": "vid", "right_of": "txt", "gap": 2.4, "text": "Video\nEncoder", "color": "orange"},
     {"id": "tok", "below": "vid", "gap": 0.8, "n": 6, "size": [4, 0.5], "colors": ["dark"]},
     {"id": "cam", "below": "img", "gap": 0.5, "image": "assets/frame.jpg", "size": [2, 1.2], "text": "Camera"},
     {"id": "hot", "at": [6.6, 0.4], "icon": "fire", "size": [0.4, 0.4]}
   ],
   "edges": [["img", "txt"], {"from": "txt", "to": "vid", "id": "lift", "label": "lift"},
             {"from": "above", "to": "tok_1", "id": "ptr", "color": "red"}],
   "groups": [{"id": "pre", "nodes": ["img", "txt"], "label": "i) pre-trained encoder"}]},
 "steps": [{"show": ["vid", "lift", "hot"]}, {"show": ["tok", "ptr"]},
           {"recolor": {"tok_1": "pink"}, "spotlight": ["vid", "tok"]},
           {"swap": {"vid": "StreamFormer"}, "highlight": "vid"}]}
```

- Positions are grid cells (square; the cell size is fitted to the space, at most `unit` = 1.1 in): `at: [col,
  row]` with `size: [w, h]` (default 2 x 1), or `right_of` / `left_of` / `below` / `above` another node with
  `gap` (cells, default 1) and `dx` / `dy`; a relative node is centred on its reference and takes its size.
- `shape`: `round` (default), `box`, `circle`, `trap` (encoder trapezoid, `dir`), `text` (words, no outline; with
  `color` the words take that hue). `n` makes a token row (`colors` per token, `dots`: index of a "..."). `image`
  is a thumbnail (with `shape: round/box` it sits inside a coloured box, label under it). `icon`: fire, snow,
  check, cross, gear, doc, db, cloud, bolt, star, smile, person, robot, camera. `fill`: `light` (default),
  `none`, `solid`; `dashed`; `bold`; `pt`; `text_at`: `in` / `below` / `above`. Node text takes `**accent**`
  (`"finds the bottle\n**60-70%**"`): accent-coloured bold, plain bold in the run's colour while the node is
  dimmed or a ghost.
- Colours: orange, blue, green, yellow, red, pink, purple, teal, grey, dark, white, or `#RRGGBB` (the fill is its
  80 % tint), or names added in `colors`.
- `edges`: `[from, to]` or `{from, to, id, label, dashed, bend, head: end/start/both/none, color, width,
  from_side, to_side}`; `from` may be a point `[col, row]` or `above` / `below` / `left` / `right` (a short
  pointer arrow onto the node). Two boxes that share a band of height get a straight arrow through it; `bend`
  draws an elbow. An edge that leaves or enters a node on the side of its `below` / `above` label starts or ends
  at the label's outer edge, not on the picture (that end is then not glued). Gaps are in cells while labels and
  arrows need inches, so when the cells shrink (a tall diagram under a `margin`) the layout opens the gap: every
  node from the next node's row (column) on moves down (right) until a label fits between two nodes and an
  arrow between linked nodes keeps at least 0.15 in after its 0.04 in clearance at each end; the cells then
  shrink to fit the taller diagram. If an arrow would still point backwards or be too short (nodes placed
  overlapping, say), it runs from the node's own edge beside the label's words (build warning), or, with no room
  beside them, across the label (a build defect, "diagram edge crosses a label"); one still reversed or shorter
  than 0.15 in is not drawn at all and is a build defect ("diagram edge reversed or too short", saying how far it
  points backwards or how much room its ends have). The gate fails both. An elbow (`bend`) is routed round
  what lies between its ends: every pair of sides is tried, with one or two right angles and the middle run in the
  middle or just past a node or label, and the path that runs through no other node, no label (of a node, a group
  or another arrow) and not back through its own two nodes wins (fewest crossings of other arrows, an arrowhead away from other arrowheads, the
  default sides, then the shortest); `from_side` / `to_side` pin a side. An elbow with no free path is drawn on
  its default sides and is the same defect ("diagram edge crosses a label"). An elbow's `label` goes beside one of
  its runs (above a horizontal run, right of a vertical one; the longest run's middle first, then along it and on
  the other side) where it is clear of every node, label and other arrow and of the elbow's own other runs; a path
  whose label finds such a spot wins over one whose label does not. With no spot on any free path the label sits
  over the longest run and it is a build defect ("diagram edge label over a node") that the gate fails. An edge is named `<from>-<to>` unless
  it has an `id`.
- `groups`: `{id, nodes, label, color, dashed (default true), fill, pad}`: a rounded outline around nodes and
  their `below` / `above` labels (`pad` 0.15 in clear of both), with a small label above. Hiding a group hides
  its nodes; an edge hides with either end.
- `margin`: inches kept free above and below the diagram (a number, or `[top, bottom]`; default 0) when a tall
  diagram should not reach up to the title or down to the footer; the cells shrink to fit.
- A word is never broken in the middle. Words inside a box, a circle, a `text` node or a `trap` that need more
  room than the node has (a template with a narrower content area shrinks the cells; a long sentence; one word,
  'synchronisation', wider than the node) make the node bigger: wider into free room left or right when a word
  is wider than the text room, taller into free room below it, above it or on both sides; a circle grows its
  diameter about its middle. Other nodes, their `below` / `above` labels over the whole width of the words (often
  wider than the picture) and the arrow room to a linked node stay clear. Words too tall for a box with no room
  above and below are first tried one point smaller (not visible, and the box stays in line with its column);
  then the box grows wider into the free room at its sides (a side with nothing beside it as far as the drawing
  area allows), as little as holds the words, before they are set smaller still. They step down a point at a
  time to 12 pt (build warning); still too big, with no room round the node, is a build defect ("diagram label
  does not fit its node", saying whether a word is too wide or the words too tall) that the gate fails. A
  hyphenated word may break after its hyphen ('Open-' / 'vocabulary'), as renderers break it, and is measured
  that way. A circle holds its words in its inscribed rectangle (0.71 of its width and height). A trapezoid
  pointing right or left holds its words in the height of its narrow end, one pointing up or down in the width
  of its narrow end.
- The build warns when nodes overlap, a node covers another node's `below` / `above` label, or a node reaches into
  a group it is not in.
- Words inside a filled box are set in the deck's text colour when it reads on the fill, else in dark or white
  ink (a light-text deck keeps dark words on pale boxes); the default arrow colour is dark grey, or the softened
  text colour on a dark page (`diagram_edge` sets it).
- Keep it small: 4-10 nodes, short labels from the paper's own terms, two or three colours. Redraw the
  paper's method figure in this form when the talk explains the method; paste the paper's figure as it is for
  results.

### Build steps

A slide's `steps` are extra visual states, each rendered as a duplicated slide (the way real PDFs show builds).
The first state is the slide itself; each step adds one state:

- `"show": "b2"` or a list: these elements are hidden in all earlier states and appear here (positions never
  move). On a table, `row4`, `col3` or `cell4_3` reveal rows, columns or cells: no placeholder cells needed. On a
  diagram, node ids, tokens (`tok_3`), edges and groups. `"hide"` removes elements again (an arrow that moves on).
  With slide-level `"reveal": "ghost"` hidden diagram parts and table cells are drawn faint instead of absent.
- `"highlight": "vid"` or a list: these elements in the accent colour (outline / text / picture border), in this
  state only, so a highlight walks from element to element. On a table `{"row": i}`, `{"col": j}` or
  `{"cell": [i, j]}`: bold accent text on a pale band.
- `"recolor": {"tok_1": "pink"}`: a diagram element takes another colour from this state on (a token filled in,
  a box turning from grey to colour).
- `"spotlight": "right"` or a list: every other element except the title is dimmed (text to light grey,
  pictures to 25 % opacity, diagram parts to pale tints) in this state only.
- `"swap": {"image": "assets/after.png"}`: from this state on, the named picture is replaced in place (fitted
  into the same box): the same scene before and after, a second rollout. On a diagram node the value is a new
  label (a string) or `{"text", "image", "color", "icon"}`.
- `"mark": {...}` or a list: drawn from this state on (cumulative). Coordinates are fractions of the media
  element named by `on` (default: the slide's first media; `"on": "slide"` for slide fractions):
  `"box": [x, y, w, h]`, `"arrow": [x0, y0, x1, y1]`, `"cells": [r0, c0, r1, c1]` (a box around table cells),
  `"find": "Ours"` (a box around the text line of a paste, or the table row, that contains it; it snaps
  half-way between text lines, never through glyphs: where lines overlap in height, as the rows beside a multirow
  cell do, the edge goes in the strip between them, and when there is none that line joins the box, so a veil on
  'full-body' clears the whole multirow group; `"span": "line"` / `"word"` for a tighter box), `"label": "text"`. A label goes
  to the nearest free spot next to the box, then on a white tag that covers none of the paste's words; the build
  warns when it lands far from its box. `"at": [x, y]` places it, `"tag": true` forces the tag.
  `"veil": true` (with `box` or `find`) instead greys out the rest of the picture, the part inside left at full
  strength, for this state only: how real decks walk through the rows of a pasted table.
- `"notes"`: script for this state, added to the slide's notes.

Slide-level `"marks": [...]` are drawn from the first state on.

Mark geometry is checked at build time: a box edge that runs through the words of a paste ("mark crosses
text"; the glyph core for an outline, any part above the descenders for a veil, where half a word turns grey) or a
label tag over them is a build defect and fails the gate (c), on the page of the build state that shows it.

A step that only adds a box or a first highlight on an otherwise unchanged slide is "emphasis only"; the gate
allows two per deck. Steps that reveal, swap, recolor, veil or move a highlight on are builds.

## The gate

Run on the rendered deck (`deck.pdf` + `pages/`), not on the storyboard. It prints a report, writes `gate.json`
and exits 1 when anything fails. Each failure names the page, the storyboard slide and step (from
`.build/build.json`) and a fix class.

**Fixes to the look are subtractive: delete an element, shorten text, enlarge the focal element, split or merge
slides. Fixes to density may restore real content: paste the paper's own figure or table, add the citation of a
borrowed figure, merge slides. Adding a box, band, label, callout, icon or decoration is never a fix.**

(a) **Human envelope.** `otk.measure` on the rendered pages and the text layer of `.build/measure.pdf` (the
deck with the words of pasted paper figures behind them); pages that show a video, or carry `video_todo`, are
measured as video pages. The page background is each page's `bg` from the build log (`measure(..., bg=[...])`;
on an author's template the title slide's own background, the content background elsewhere;
real decks are measured with the default, the most common flat colour on the page edge). Every deck-level metric that `paradigm/envelope/envelope.json` has for PDF decks must
lie in the human p5..p95. A share over n pages passes when moving one page in or out would put it inside (`+1`
in the report: at 13 pages one page is 0.077). `signature_top_share` is reported, not failed (it reads photo
texture as text); layout variety is checked in (d). Key metrics are always listed (`words`, `words_cv`,
`words_over_40_share`, `sparse_share`, `text_area`, `layout_iou`, `largest_figure.max`, `font_sizes`), the
others only when outside. A deck under 8 pages is reported, not failed. Aim for p50 on the key ones.

(b) **Text lint** on the text of `deck.pptx` (titles known by shape name), for the AI-generated deck tells
above and from the blind line-ups. A title held across build steps counts once; the paper
title is not a title.

| check | fails when |
|---|---|
| title length | mean > 7 words, or > 25 % of titles have >= 8 words (CJK: 1.6 characters = 1 word) |
| titles uniformly terse | 6+ titles and > 80 % of them have <= 2 words (real decks: median 3 words, 53 % <= 3, 6 % >= 8) |
| unfilled placeholder | `TODO`, `TBD`, `FIXME`, `XXX`, `[...]`, `[ ]`, a bracketed description without digits (`[project page]`), `[Affiliation 1]`, `your name`, `lorem ipsum`, `A. Author`, in any text (citations like `[12]`, `[Brohan et al. 2022]` and tokens like `[CLS]` are fine) |
| paper meta-caption | a title, line or caption that says where in the paper a picture came from: `of the paper`, `from our paper`, `Fig. 2(b)`, `Figure 3`, `Table III`, `Tab. 2` (a borrowed figure gets a `cite`; the paper's own figure needs nothing) |
| antithesis / aphorism | `, not `, `rather than`, `≠`, `而非`, `而不是`, `不是…而是` in any text; `;` / `；` in a title |
| coined label in quotes | a quoted phrase of <= 3 words inside a longer line or as a title (`The "Frozen Map" approach`); quotes for real prompts and cited sentences are fine |
| label-prefix micro-headings | more than one `Label: explanation` line on a slide (a `Label:` followed by >= 3 words; numbers and arrows are not words, so `Dual-arm: 30% to 93%` is fine; sub-bullets and a gloss after names, `VIMA, Interleave-VLA: image crops of the object`, are not micro-headings, `Key idea: ...` is) |
| separator glue | more than 2 of `·`, `—`, `→`, `;`, `；`, `--` on one slide |
| paper precision | a number with 3+ decimals or a bracketed interval (`[0.81, 0.97]`) anywhere, tables included |
| forced enumeration | a count in a title (`three findings`, `三个发现`); circled or zero-padded ordinals (`①`, `01`) anywhere |
| claim said twice | a body line of >= 4 words shares >= 50 % of the title's content words (titles with >= 3 content words, a hyphenated compound such as `text-only` being one word; question titles and table cells exempt) |

(c) **Rendering defects**, from the PDF text layer matched to the pptx text boxes: text outside its box, text off
the slide, rendered text of two boxes overlapping (glyph cores, so a 66 pt number over its label is not a hit;
small type, a page number on a lab name, is one when half of it is covered), a picture reaching past the slide
edge. Also failed here: page numbers that follow neither convention (see
"Page numbers") and the build-time defects (a mark box edge through the words of a paste, a mark label over
them, a table too wide at a readable size, a diagram edge reversed or shorter than 0.15 in, a diagram edge
across a label or an elbow with no free path, an elbow label with no spot clear of the nodes, a diagram label that
does not fit its node, bullets or outline items taller than the content area).

(d) **Deck uniformity**, from the build log and the pages:

| check | fails when |
|---|---|
| one skeleton | > 70 % of content slides are a title + one centred figure or table (+ lines) |
| too few slide kinds | fewer than 4 kinds of content slide (3 for decks under 10 content slides); bullets beside a figure counts as its own kind |
| takeaway captions | > 40 % of figure slides (and at least 3) carry a sentence: a line of >= 5 words or a caption of >= 7 |
| no ending | the last slide is not `closing` and carries no link, QR, poster number or contact |
| invisible build step | a step changes < 0.2 % of the page |
| emphasis-only builds | more than 2 steps in the deck only add a box or a first highlight on an otherwise unchanged slide (a highlight that moves on, a reveal, a swap, a recolor or a veil is a build) |
| nothing made for the talk | 8+ content slides and not one drawn visual (`diagram`) |
| tiny paste on an empty slide | a paper paste shown at < 14 pt over < 30 % of a figure or table slide with no lines or bullets |
| pace | pages per minute outside 1.2-4 (when `minutes` is given) |

Build warnings (a raster capped, pasted text below ~9 pt, a paste bbox that takes in 'Figure N.' or line numbers,
stills standing in for a video, placeholder text, more than 6 bullets, more than 3 lines under a figure, a figure
squeezed under half the content height, a table with more than ~6 data rows, a mark label far from its box,
overlapping diagram nodes, no preset chosen) are reported but do not fail.

## Planning rules

For the person (or model) writing the storyboard. First make the deck look like a person made it; only then
improve the logic. The reference is what real orals do, including label titles, pasted paper figures and a few
bullet slides, not a design-textbook ideal.

### Structure

1. Take the paper's identity seriously: real author names with affiliation marks, affiliations, the venue,
   institution and venue logos, all from the author (see "What the planner must get from the author"). If they
   are missing, ask; never invent them, never leave a placeholder, never write "Anonymous submission". A talk
   that really has no names sets `"anonymous": true`.
2. Pick a template look (`preset`) and keep it: page numbers, a footer or a corner logo. A deck without any
   template chrome reads as generated.
3. Vary the slide kinds the way the content varies: a grid of task photos or rollouts, a pair (baseline vs ours),
   bullets beside a figure, a pasted table, an outline or section slide, a full-screen video. Several results
   slides in a row may share one layout and one label title; that is normal.
4. Paste the paper's figures and tables from the PDF (`{"pdf", "page", "bbox"}`), with the paper's own fonts and
   bold "ours" row. Do not re-plot charts or re-typeset tables unless the slide needs a subset the paper does not
   show, and then keep the paper's colours. A deck where every chart is freshly plotted in one palette reads as
   generated.
5. Credit borrowed figures and quotes with a small `cite` ("RT-1: Brohan et al. 2022"). A slide that quotes
   papers needs the citation on the slide.
6. Builds reveal real elements: the parts of a diagram one by one, tokens filling in, rows of a table
   (`show: row4`), the next picture (`swap`), a highlight that moves from column to column, everything else
   greyed out (`spotlight`, `veil`). A step that only draws a red box around "ours" is at most an occasional
   thing (twice per deck). Never placeholder `?` cells, never a step nobody can see.
11. Draw at least the method for the talk: redraw the paper's method figure as a `diagram` (4-10 nodes, the
    paper's terms, two or three colours, a thumbnail or token row where the paper has one) and grow it over
    3-6 pages. Results stay pasted from the paper.
12. Paste only what you talk about: crop a paper table to the rows and columns the slide is about so it fills the
    slide, or retype those as a native `table`; never a full paper table at 10 pt on an empty slide.
7. Robot and vision talks show the robot: rollout videos (or stills marked `video_todo` until the clips exist),
   a grid of the tasks, `0/6` vs `5/6` under two grids.
8. Some slides carry more text than others: a related-work or method slide with 4-6 bullets and sub-bullets is
   normal. A deck where every slide holds one figure and one line is the generated look in the other direction.
9. End on a closing slide: "Thank you!" / "Questions?" with the project link, a QR code, poster number or contact.
   Takeaways, if any, come on their own slide before it as plain bullets.
10. Pages: about 1.5-3 per minute of talk, build steps included. Give `minutes`.

### Wording

1. Titles are mostly labels, as in real decks: "Method", "Results", "Real robot", "Ablation: prompt format",
   "Limitations", but not all of them two words: real titles have a median of 3 words, and many are plain
   descriptions ("Memory as context tokens", "Results (ScanNet dataset)", "Recovering Cameras is a Pre-requisite
   for 3D Vision"). A question title now and then is fine. No clever or rhetorical titles ("What if we just
   point?", "Locate vs. act"), no puns on the paper title.
2. No aphoristic captions. A figure carries no line, a plain fragment ("Results on LIBERO", "Ours", "18 tasks",
   "Success rate (%)"), or one plain factual sentence about what is shown ("Data collection: 32 objects, 120
   demonstrations each"); not every caption a fragment either. Never the paper's numbering ("Table III", "Fig. 1
   of the paper"). The interpretation ("the policy lifts whatever is nearest the mask") belongs in the speaker
   notes; the speaker says it.
3. No coined labels or quoted nicknames ("Spatial Amnesia", the "Frozen Map" approach, a map that "breathes").
   Name things with the paper's own terms. Quotes are for real prompts, instructions and cited sentences.
4. No slogan takeaways. Summary bullets say what was done and found in plain words, and do not echo the slide
   titles one to one. Fragments are fine ("Simulation only", "Several hundred more demos").
5. No parallel triads of equal cards (Challenge / Method / Effect; Hierarchical / Dynamic / Aligned), no taglines
   under the title ("Bridging the gap between ..."), no metaphor headings ("The Brain:").
6. Numbers as the paper reports them, rounded for the slide (`92.5`, `25%`), not dramatised (no giant KPI tiles
   unless the number is the talk's point).
7. Notes carry the script: what the speaker says on that page, including everything cut from the slide.

## What the test decks showed

- With the first version, both test decks were caught by 3/3 judges. The causes are listed at the top of this file.
- Rebuilding the same two talks with the features above and the planning rules (title anatomy, a preset, an outline,
  pasted paper figures and tables, a task grid, table row builds, a swap build, citations, a closing slide with QR)
  passes the gate: `test-deck-A` 19 pages, 50/50 envelope metrics; `test-deck-B` 16 pages, 50/50. The old storyboards now fail
  (d) on exactly the tells the judges named.
- Pasting from the paper PDF matters for the envelope too: the same `test-deck-B` with PNG exports of the method
  figures and tables fails `text_area` and `ink.max` (no text layer); pasted from the PDF it passes.
- `text_h_median.min` fails for any deck where no page is denser than body text: real decks have at least one page
  (a table, a pasted paper result) at <= 20 pt.
- The real deck neurips2025-oral-115716 (pastel cards with icons, coined labels, KPI tiles) was flagged as AI by
  every judge: those patterns read as generated no matter who made them.
- Round 2: both rebuilt decks passed the gate of the time and were still caught 3/3 (tells in the second table at
  the top). Run through the current builder unchanged, the `test-deck-A` storyboard is refused (five placeholder fields
  and 'CVPR 2027', all listed at once) and the `test-deck-B` storyboard builds but fails the gate on 'Table III', on
  having no drawn visual, and on the tiny Table I paste; its page numbers now read n/18 over 18 pages.
- Mark placement on PDF pastes: the paste and its word boxes agree ("Ours" row of `test-deck-B` Table I at y
  0.81-0.91 of the crop in both); the round-2 misplacement came from measuring a different crop. Use `find`, or
  read the coordinates from `.lines.txt`.
- OnlyOffice renders an open freeform's line black and drops its arrowhead, and a merged table cell's border
  under its first column only; elbow arrows are therefore drawn as straight segments and group rules as lines.
  A semi-transparent white overlay renders grey there, so `veil` cuts the picture instead.
- OnlyOffice also draws the theme's shadow (the autoshape's `p:style` effectRef) under an empty `effectLst`: the
  white sheet under a veiled paste showed a grey hairline along its bottom edge, so that sheet carries no
  `p:style`. The thin shadow under diagram boxes and the title bar in the renders is the same effect; PowerPoint
  draws neither.

## Known limits

What the builder does not handle yet (found during verification passes):

- **Envelope after a fix.** A 4:3 template deck passed the envelope only because a wrapped two-line title
  made page 14 its inkiest page (`ink.max` 0.277 against p5 0.2725). With the logo-side autofit (titles on pages
  12-14 now on one line at 90 %) its densest page has 0.255 and the deck fails `ink.max`. Those titles really
  wrap at full size beside the logo (8.26-8.51 in of Calibri, 1 % wider in the render, for 7.75 in of room;
  the old two-line render shows it), so the 90 % step is the fix the template's autofit asks for, not an
  over-eager one; the deck's content on a
  4:3 page is sparse (a diagram capped by the width, 2 in empty under it). The fix belongs to the storyboard
  (denser pages, a paste), not to the builder; the fixture was left as it is.
- **Diagram nodes that grow** do so one at a time into the room left at that moment, so a row of nodes with long
  words ends up ragged (some taller upward, one wider to the left, `v5-fit` p3); nothing evens out a row, and the
  arrows between them stay straight through their common band.
- **Elbow runs** keep 0.05 in from nodes they pass (`v5-elbow` p5 runs that close under 'Buffer'); the label is
  checked against nodes, labels and arrows, the run itself only against crossing them. Straight edges' labels sit
  at the arrow's middle without a check.
- **Title slots that grow**: a title longer than the template's slot (three lines on a 4:3 master next to a corner
  logo, `v5-logo` p5) grows the way the slot is anchored and can leave the slide (gate: text off slide); the build
  only warns. The autofit step is tried only to keep the line count of the uncut slot, not to bring a third line
  back to two.
- **Stacks other than bullets and outline items** (a figure's `lines`, a closing slide's lines, the title slide's
  block beyond its own close-up) are not checked against the free area at build time; the gate still catches
  overlaps and text off the slide.
- **Anonymous names** are a build warning, not a gate failure. A name part used as a capitalised word inside a
  title-case line is not reported, nor a two-letter part outside a citation; initials are formed from every word
  of the affiliation except 'of', 'and', 'for', 'the', 'at', 'in', 'de' ('Carnegie Mellon University' gives CMU,
  'University of California, Berkeley' gives UCB, not 'UC Berkeley').
- The grid on a template with a side strip is centred on the slide, not on the free area (`v5-grid`), and
  pictures shrink a lot under three-line captions at 20 pt.

