"""python -m otk.deck build|render|gate|all <talk_dir>"""
import argparse
import sys

from . import paths


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m otk.deck", description="storyboard.json -> deck.pptx -> pages -> gate")
    ap.add_argument("command", choices=["build", "render", "gate", "all"])
    ap.add_argument("talk_dir")
    a = ap.parse_args(argv)
    p = paths(a.talk_dir)
    if a.command in ("build", "all"):
        from .build import build
        log = build(p["dir"])
        print(f"built {p['pptx']} ({len(log['pages'])} pages)")
        for w in log["warnings"]:
            print(f"  warn: {w}")
    if a.command in ("render", "all"):
        from .render import render
        pages = render(p["dir"])
        print(f"rendered {p['pdf']} and {len(pages)} pages in {p['pages']}")
    if a.command in ("gate", "all"):
        from .gate import gate, report
        res = gate(p["dir"])
        print(report(res))
        print(f"wrote {p['gate']}")
        return 0 if res["pass"] else 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
