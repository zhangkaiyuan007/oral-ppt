"""otk.deck — the build step of the talk-deck skill: storyboard.json -> deck.pptx -> rendered pages -> gate.

    python -m otk.deck build|render|gate|all <talk_dir>

The look is what real oral decks look like: a lab-template preset (page numbers, footer, logos),
the title-slide anatomy of real orals, label titles, pasted paper figures as large as they fit, method
diagrams drawn for the talk as editable shapes and grown over several pages, builds as duplicated slides.
Identity (authors, affiliations, venue, logos, links) comes from the author: the build refuses
placeholders and missing fields unless the storyboard says "anonymous": true.
The gate measures the rendered deck against the human envelope (paradigm/envelope/envelope.json),
lints the text for AI-generated deck tells (see README.md), and checks deck-level
uniformity (one skeleton, takeaway captions, no ending, emphasis-only builds, nothing drawn for the
talk, tiny pastes) found in blind line-ups. See README.md here.
"""
from pathlib import Path

from .. import ROOT

ENVELOPE = ROOT / "paradigm" / "envelope" / "envelope.json"


def paths(talk_dir: str | Path) -> dict[str, Path]:
    d = Path(talk_dir).resolve()
    return {"dir": d, "storyboard": d / "storyboard.json", "pptx": d / "deck.pptx", "pdf": d / "deck.pdf",
            "pages": d / "pages", "work": d / ".build", "build_log": d / ".build" / "build.json",
            "gate": d / "gate.json"}
