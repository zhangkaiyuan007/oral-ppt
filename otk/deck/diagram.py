"""Native diagrams: a method figure redrawn for the talk as editable PowerPoint shapes.

What real decks draw for themselves (iccv2025-oral-2901 p5-p10, iclr2025-oral-31780 p8-p11,
iclr2024-oral-19778 p8-p13, icml2026-oral-71077 p20-p29, iclr2026-oral-10010292): plain rounded
boxes in a light tint of one Office colour with a darker outline of the same hue, short labels
(14-18 pt) inside, thin dark arrows, a row of small square tokens, thumbnails or a frame strip
inside or under a box, a dashed rounded outline around a sub-module with a small label above, an
emoji-like icon (fire = trainable, snowflake = frozen). Two or three colours per diagram. Builds
grow the diagram: tokens appear one by one, a box turns from grey to colour, an arrow moves along,
the rest greys out, or later parts wait as faint ghosts.

Spec (all positions in grid cells; a cell is square):

    "diagram": {
      "grid": [12, 5],                      # optional: cols, rows (default: the extent of the nodes)
      "pt": 16, "unit": 1.1,                # label size; max cell size in inches
      "colors": {"enc": "#C55A11"},         # optional extra named colours (outline hue)
      "nodes": [
        {"id": "img", "at": [0, 2], "size": [2, 1], "text": "Image\\nEncoder", "color": "orange"},
        {"id": "txt", "right_of": "img", "gap": 0.5, "text": "Text\\nEncoder", "color": "blue"},
        {"id": "tok", "below": "img", "n": 8, "size": [6, 0.5], "colors": ["pink", "pink", "dark"]},
        {"id": "cam", "at": [9, 0], "image": "assets/frame.jpg", "size": [2, 1.5], "text": "Camera"},
        {"id": "hot", "at": [3, 1], "icon": "fire", "size": [0.5, 0.5]},
        {"id": "note", "at": [8, 4], "shape": "text", "text": "frozen", "size": [2, 0.5]}
      ],
      "edges": [["img", "txt"], {"from": "txt", "to": "tok_3", "label": "query", "dashed": true}],
      "groups": [{"id": "bb", "nodes": ["img", "txt"], "label": "ii) streaming backbone"}]
    }

Node shapes: round (default), box, circle, trap (encoder trapezoid; "dir": right/left/up/down),
text (a label, no outline; with "color" the words take that hue), tokens ("n" squares, "colors" one or per token, "dots": index of a
"..."), image (a picture; with "shape": "round" or "box" it sits inside a coloured box), icon
(fire, snow, check, cross, gear, doc, db, cloud, bolt, star, smile, person, robot, camera).
"fill": "light" (default) | "none" | "solid"; "dashed"; "bold"; "text_at": "in" | "below" | "above".
Element names for steps: node ids, tokens "<id>_<k>" (1-based), edges "<from>-<to>" or their
"id", groups by id (hiding a group hides its nodes; an edge hides with either end).
"""
import math
import re

from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Inches, Pt
from lxml import etree

# Office theme hues: (light fill, outline). The fills are the 80 % tints PowerPoint offers in its
# colour picker; real decks use these, two or three per diagram.
PALETTE = {
    "orange": ("#FBE5D6", "#C55A11"), "blue": ("#DEEBF7", "#2E75B6"), "green": ("#E2F0D9", "#548235"),
    "yellow": ("#FFF2CC", "#BF9000"), "red": ("#F8D7D3", "#C0392B"), "pink": ("#F4DDE8", "#C0587E"),
    "purple": ("#E4DFEC", "#7030A0"), "teal": ("#DAEFEF", "#2E8B8B"), "grey": ("#EDEDED", "#7F7F7F"),
    "dark": ("#6E6E6E", "#6E6E6E"), "white": ("#FFFFFF", "#7F7F7F"),
}
ICONS = {"fire", "snow", "check", "cross", "gear", "doc", "db", "cloud", "bolt", "star", "smile", "person",
         "robot", "camera"}
EDGE_COLOR = "#404040"
_ID = re.compile(r"^[A-Za-z][A-Za-z0-9\-]*$")


# ---------------------------------------------------------------- colours

def _hex(c: str) -> tuple:
    c = c.lstrip("#")
    return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))


def mix(a: str, b: str, t: float) -> str:
    """a moved a fraction t toward b."""
    x, y = _hex(a), _hex(b)
    return "#" + "".join(f"{round(p + (q - p) * t):02X}" for p, q in zip(x, y))


def colors(name, extra: dict | None = None) -> tuple:
    """(fill, line) for a palette name or a hex outline colour."""
    extra = extra or {}
    if name in extra:
        name = extra[name]
    if name in PALETTE:
        return PALETTE[name]
    if isinstance(name, str) and re.fullmatch(r"#?[0-9A-Fa-f]{6}", name):
        h = "#" + name.lstrip("#").upper()
        return mix(h, "#FFFFFF", 0.8), h
    raise SystemExit(f"diagram: unknown colour {name!r}; one of {', '.join(PALETTE)} or #RRGGBB")


# ---------------------------------------------------------------- layout

def _resolve(nodes: list, where: str) -> dict:
    """Node id -> [c, r, w, h] in cells, from "at" or a relative placement."""
    pos = {}
    for n in nodes:
        nid = n.get("id")
        if not nid or not _ID.match(str(nid)):
            raise SystemExit(f"{where}: diagram node needs an id of letters, digits and '-' (no '_'): {n}")
        if nid in pos:
            raise SystemExit(f"{where}: diagram node id {nid!r} used twice")
        rel = next((k for k in ("right_of", "left_of", "below", "above") if n.get(k)), None)
        if rel:
            ref = n[rel]
            if ref not in pos:
                raise SystemExit(f"{where}: node {nid!r} is placed {rel} {ref!r}, which is not defined before it")
            rc, rr, rw, rh = pos[ref]
            w, h = n.get("size") or ([rw, rh] if not n.get("n") else [rw, 0.5])
            g = float(n.get("gap", 1))
            if rel == "right_of":
                c, r = rc + rw + g, rr + (rh - h) / 2
            elif rel == "left_of":
                c, r = rc - g - w, rr + (rh - h) / 2
            elif rel == "below":
                c, r = rc + (rw - w) / 2, rr + rh + g
            else:
                c, r = rc + (rw - w) / 2, rr - g - h
            if n.get("dx") or n.get("dy"):
                c, r = c + float(n.get("dx", 0)), r + float(n.get("dy", 0))
        elif "at" in n:
            c, r = n["at"]
            w, h = n.get("size") or ([2, 1] if not n.get("n") else [4, 0.5])
        else:
            raise SystemExit(f"{where}: node {nid!r} needs \"at\": [col, row] or right_of / left_of / below / above")
        pos[nid] = [float(c), float(r), float(w), float(h)]
    return pos


def _kind(n: dict) -> str:
    if n.get("n"):
        return "tokens"
    if n.get("icon"):
        if n["icon"] not in ICONS:
            raise SystemExit(f"diagram: unknown icon {n['icon']!r}; one of {', '.join(sorted(ICONS))}")
        return "icon"
    if n.get("image") and n.get("shape") not in ("round", "box"):
        return "image"
    return n.get("shape", "round")


def lay_diagram(s, st, cx, area: tuple, B) -> list:
    """Items of a diagram fitted into area (x, y, w, h inches). B is the build module."""
    spec = s["diagram"]
    where = s["_where"]
    nodes = spec.get("nodes", [])
    if not nodes:
        raise SystemExit(f"{where}: diagram has no nodes")
    pos = _resolve(nodes, where)
    extra = spec.get("colors", {})
    pt = float(spec.get("pt", st.get("diagram_pt", 16)))
    lab_pt = pt - 2
    # extent in cells
    c0 = min(p[0] for p in pos.values())
    r0 = min(p[1] for p in pos.values())
    if spec.get("grid"):
        c0, r0 = min(c0, 0), min(r0, 0)
        cols, rows = spec["grid"]
        cols, rows = max(cols, max(p[0] + p[2] for p in pos.values()) - c0), max(rows, max(p[1] + p[3] for p in pos.values()) - r0)
    else:
        cols = max(p[0] + p[2] for p in pos.values()) - c0
        rows = max(p[1] + p[3] for p in pos.values()) - r0
    ax, ay, aw, ah = area
    mg = spec.get("margin", 0)
    mt, mb = (float(mg), float(mg)) if isinstance(mg, (int, float)) else map(float, mg)
    ay, ah = ay + mt, ah - mt - mb
    umax = float(spec.get("unit", 1.1))
    u = min(umax, aw / cols, ah / rows)
    groups = spec.get("groups", [])
    member = {}
    for g in groups:
        if not _ID.match(str(g.get("id", ""))):
            raise SystemExit(f"{where}: diagram group needs an id of letters, digits and '-': {g}")
        for nid in g["nodes"]:
            if nid not in pos:
                raise SystemExit(f"{where}: group {g['id']!r} names unknown node {nid!r}")
            member.setdefault(nid, []).append(g["id"])

    linked = set()
    for e in spec.get("edges", []):
        f, t = (e[0], e[1]) if isinstance(e, (list, tuple)) else (e.get("from"), e.get("to"))
        if isinstance(f, str) and isinstance(t, str):
            linked |= {(f, t), (t, f)}
    labelled, lab_w = {}, {}
    for n in nodes:
        kind = _kind(n)
        at = n.get("text_at", "below" if kind in ("image", "icon") else "in")
        if n.get("text") and at in ("below", "above") and kind != "tokens":
            labelled[n["id"]] = (at, B.text_h(len(str(n["text"]).split("\n")), lab_pt))
            # the words are centred on the node and may be wider than it
            lab_w[n["id"]] = max(B.width_in(ln, lab_pt) for ln in str(n["text"]).split("\n")) + 0.04

    def _make_room(R):
        """Gaps are given in cells, labels and arrows need inches: when the cells shrink (a tall
        diagram with a margin) a label under a node reaches into the next node and the arrow
        between them shrinks to nothing or points backwards. Open the gap instead: every node from
        the next node's row (column) on moves by what is missing, so an arrow keeps at least
        MIN_EDGE plus its clearance and a label never sits under the next node."""
        for _ in range(4 * len(R) + 4):
            best = None
            for a_id, (ax_, ay_, aw_, ah_) in R.items():
                for b_id, (bx_, by_, bw_, bh_) in R.items():
                    if b_id == a_id:
                        continue
                    edge = (a_id, b_id) in linked
                    if min(ax_ + aw_, bx_ + bw_) - max(ax_, bx_) > 0.02 and by_ >= ay_ + ah_ - 1e-6:
                        # b below a: a's label below, b's label above take room in between
                        lab = sum(lh + 0.04 for nid_, want in ((a_id, "below"), (b_id, "above"))
                                  for at, lh in [labelled.get(nid_, (None, 0))] if at == want)
                        if not edge and not lab:
                            continue
                        need = lab + (MIN_EDGE + 0.14 if edge else 0.06)
                        gap_ = by_ - (ay_ + ah_)
                        cand = ("y", by_, need - gap_)
                    elif edge and min(ay_ + ah_, by_ + bh_) - max(ay_, by_) > 0.02 and bx_ >= ax_ + aw_ - 1e-6:
                        gap_ = bx_ - (ax_ + aw_)
                        cand = ("x", bx_, MIN_EDGE + 0.14 - gap_)
                    else:
                        continue
                    if cand[2] > 1e-3 and (best is None or (cand[0], cand[1]) < (best[0], best[1])):
                        best = cand
            if best is None:
                return
            axis, cut, d = best
            for k_, (x_, y_, w_, h_) in list(R.items()):
                if axis == "y" and y_ >= cut - 1e-6:
                    R[k_] = (x_, y_ + d, w_, h_)
                elif axis == "x" and x_ >= cut - 1e-6:
                    R[k_] = (x_ + d, y_, w_, h_)

    def _fit_labels(R):
        """Words inside a node that need more room than the node has (a narrower template, a long
        sentence in a text node, a word wider than the node) would spill over its outline or be
        broken in the middle by the renderer. A word is never broken: the node grows to hold the
        words, wider into free room left or right when a word is wider than the node's text room,
        taller into free room below, above or on both sides (a circle grows its diameter); other
        nodes, their labels and the arrow room to a linked node stay clear. With no room the words
        step down a point at a time to the deck's small size; still too big is a defect. Returns
        {node id: pt} for nodes set smaller."""
        out = {}
        p_min = min(12.0, float(st.get("small_pt", 14)))
        for n in nodes:
            nid, kind = n["id"], _kind(n)
            text = str(n.get("text") or "")
            at = n.get("text_at", "below" if kind in ("image", "icon") else "in")
            if not text or at != "in" or kind in ("tokens", "icon", "image") or n.get("image"):
                continue
            x, y, w, h = R[nid]
            dirn = n.get("dir", "right")
            bold = n.get("bold", False)
            p0 = float(n.get("pt", pt))
            need = lambda p, ww, hh: label_need(text, p, bold, kind, ww, hh, dirn, B)
            words_ok = lambda p, ww, hh: words_fit(text, p, bold, kind, ww, hh, dirn, B)
            room = lambda ww, hh: _text_room(kind, ww, hh, dirn)[1]
            if need(p0, w, h) <= room(w, h) + 0.02 and words_ok(p0, w, h):
                continue
            # free room round the node: other nodes, and their labels over their whole width (a
            # label under a picture is often wider than the picture)
            obs = []
            for oid, (ox, oy, ow, oh) in R.items():
                if oid == nid:
                    continue
                obs.append((oid, ox, oy, ow, oh))
                at_o, lh = labelled.get(oid, (None, 0))
                if at_o in ("below", "above"):
                    lw_ = max(ow, lab_w[oid])
                    obs.append((oid, ox + ow / 2 - lw_ / 2, oy + oh + 0.04 if at_o == "below" else oy - lh - 0.04,
                                lw_, lh))

            def free(x, y, w, h):
                """(left, right, up, down) free room beside the box (x, y, w, h)."""
                left = right = up = down = math.inf
                for oid, ox, oy, ow, oh in obs:
                    clear = MIN_EDGE + 0.14 if (nid, oid) in linked else 0.08
                    if min(x + w, ox + ow) - max(x, ox) > 0.02:
                        if oy >= y + h - 1e-6:
                            down = min(down, oy - (y + h) - clear)
                        elif oy + oh <= y + 1e-6:
                            up = min(up, y - (oy + oh) - clear)
                    if min(y + h, oy + oh) - max(y, oy) > 0.02:
                        if ox >= x + w - 1e-6:
                            right = min(right, ox - (x + w) - clear)
                        elif ox + ow <= x + 1e-6:
                            left = min(left, x - (ox + ow) - clear)
                return left, right, up, down

            def place(lo, hi, d):
                """How much of a growth d goes to the low side (left / up), or None: about the
                middle with room on both sides, else on the free side, else split."""
                if hi >= d and lo >= d:
                    return d / 2
                if hi >= d:
                    return 0.0
                if lo >= d:
                    return d
                if max(0, lo) + max(0, hi) >= d:
                    return min(max(0, lo), d)
                return None

            left, right, up, down = free(x, y, w, h)
            # a side with nothing beside it is open as far as the diagram may grow before its cells
            # have to shrink (the drawing area's width)
            bx0 = min(v[0] for v in R.values())
            bx1 = max(v[0] + v[2] for v in R.values())
            slack = max(0.0, aw - (bx1 - bx0)) / 2
            left_ = min(left, x - bx0 + slack)
            right_ = min(right, bx1 + slack - (x + w))
            sizes = [p0] + [p0 - k for k in range(1, 12) if p0 - k >= p_min - 1e-6]
            if kind == "circle":
                for p in sizes:
                    # the diameter that holds the words, grown about the middle where there is room
                    D = w
                    while D <= w + 6 and not (words_ok(p, D, D) and need(p, D, D) <= room(D, D) + 0.02):
                        D += 0.02
                    if D > w + 6:
                        continue
                    if D - w <= 0.02:
                        R[nid] = (x, y, w, h)
                    else:
                        ax_ = place(left, right, D - w)
                        ay_ = place(up, down, D - h)
                        if ax_ is None or ay_ is None:
                            continue
                        R[nid] = (x - ax_, y - ay_, D, D)
                    if p != p0:
                        out[nid] = p
                    break
                continue

            def at_width(p, W, lo, hi):
                """The node at width W (grown into the side room lo / hi) and as much taller as its
                words need at p, or None when the sides or the room above / below do not allow it."""
                ax_ = 0.0 if W - w <= 1e-6 else place(lo, hi, W - w)
                if ax_ is None:
                    return None
                x2 = x - ax_
                _, _, up2, down2 = free(x2, y, W, h) if W != w else (left, right, up, down)
                d = _height_for(kind, W, h, need(p, W, h), dirn) - h if need(p, W, h) > room(W, h) + 0.02 else 0
                if d <= 0.02:
                    return (x2, y, W, h)
                ay_ = place(up2, down2, d)
                return None if ay_ is None else (x2, y - ay_, W, h + d)

            def attempt(p, wider):
                """The node's box at p: as wide as its longest word needs (its own width when the
                words fit it) and taller; with wider, also wider into free room at its sides (a
                wider node needs less height). None when there is no room for that."""
                W = w
                while W <= w + 8 and not words_ok(p, W, h):
                    W += 0.02
                if W > w + 8:
                    return None
                got = at_width(p, W, left, right)
                span = w + max(0, left_) + max(0, right_)
                while wider and got is None and W < span - 1e-6:
                    W = min(W + 0.02, span)
                    got = at_width(p, W, left_, right_)
                return got

            # taller first; a node that would have to grow wider (out of line with its column) is set
            # one point smaller instead when that is enough (not visible); else it grows wider into
            # the room at its sides before its words are set smaller still
            order = [(p, False) for p in sizes[:2]]
            order += [(p, wd) for p in sizes for wd in (False, True) if (p, wd) not in order]
            for p, wd in order:
                got = attempt(p, wd)
                if got is not None:
                    R[nid] = got
                    if p != p0:
                        out[nid] = p
                    break
        return out

    def build(u):
        R = {nid: tuple(v for v in ((pos[nid][0] - c0) * u, (pos[nid][1] - r0) * u, pos[nid][2] * u, pos[nid][3] * u))
             for nid in pos}
        _make_room(R)
        fit_pt = _fit_labels(R)
        out_groups, out_nodes, out_edges = [], [], []
        misfit.clear()
        shrunk.clear()
        L = {}                              # node id -> its label box (text_at below / above)
        LT = {}                             # node id -> width of its label's longest line
        for n in nodes:
            nid = n["id"]
            x, y, w, h = R[nid]
            kind = _kind(n)
            fill, line = colors(n.get("color", "grey" if kind == "tokens" else "blue"), extra)
            d = {"shape": kind, "text": n.get("text", ""), "pt": fit_pt.get(nid, float(n.get("pt", pt))), "fc": fill, "lc": line,
                 "fill": n.get("fill", "none" if kind == "text" else "light"), "dashed": n.get("dashed", False),
                 "bold": n.get("bold", False), "of": member.get(nid, []), "color_name": n.get("color"),
                 "dir": n.get("dir", "right"), "extra": extra, "align": n.get("align", "center")}
            if kind == "icon":
                d["icon"] = n["icon"]
            if n.get("image"):
                d["media"] = cx.media(n["image"], where)
            if kind == "tokens":
                k = int(n["n"])
                cl = n.get("colors") or [n.get("color", "pink")]
                cl = cl if isinstance(cl, list) else [cl]
                dots = n.get("dots")
                # one slot per token across the node's width, the token centred in its slot, so a
                # token row lines up with a row of frames or boxes laid over the same span
                slot = w / k
                sz = min(h, 0.62 * slot)
                for j in range(k):
                    xx = x + j * slot + (slot - sz) / 2
                    if dots is not None and j == int(dots):
                        t = B.text_item(f"{nid}_dots", "…", xx - 0.1, y, sz + 0.2, d["pt"], align="center")
                        t.box = (xx - 0.1, y + (h - t.box[3]) / 2, sz + 0.2, t.box[3])
                        t.data["of"] = [nid] + d["of"]
                        out_nodes.append(t)
                    else:
                        tf, tl = colors(cl[j % len(cl)] if j < len(cl) or len(cl) == 1 else cl[-1], extra)
                        out_nodes.append(B.Item("shape", f"{nid}_{j + 1}", (xx, y + (h - sz) / 2, sz, sz),
                                                {**d, "shape": "round", "fc": tf, "lc": tl, "text": "",
                                                 "of": [nid] + d["of"], "radius": 0.22 * sz,
                                                 "color_name": cl[j % len(cl)] if j < len(cl) or len(cl) == 1 else cl[-1]}))
                for it in out_nodes:
                    if it.name.startswith(f"{nid}_"):
                        R[it.name] = it.box
            else:
                text_at = n.get("text_at", "below" if kind in ("image", "icon") else "in")
                d["text_at"] = text_at
                out_nodes.append(B.Item("shape", nid, (x, y, w, h), d))
                if d["text"] and text_at != "in":
                    tw = max(w, B.width_in(d["text"].split("\n")[0], lab_pt) + 0.15)
                    t = B.text_item(f"{nid}_label", d["text"], x + (w - tw) / 2, 0, tw, lab_pt, align="center")
                    t.box = (t.box[0], y + h + 0.04 if text_at == "below" else y - t.box[3] - 0.04, tw, t.box[3])
                    t.data["of"] = [nid] + d["of"]
                    out_nodes.append(t)
                    L[nid] = t.box
                    LT[nid] = max(B.width_in(ln, lab_pt) for ln in d["text"].split("\n"))
                elif d["text"] and d.get("media") is None:
                    inner, room = _text_room(kind, w, h, d["dir"])
                    nl = sum(len(B.wrap(p, d["pt"], inner, d["bold"])) for p in d["text"].split("\n"))
                    if not words_fit(d["text"], d["pt"], d["bold"], kind, w, h, d["dir"], B):
                        misfit[nid] = ("w", longest_word(d["text"], d["pt"], d["bold"], B), inner * B.WRAP_SAFETY, d["pt"])
                    elif label_need(d["text"], d["pt"], d["bold"], kind, w, h, d["dir"], B) > room + 0.02:
                        misfit[nid] = ("h", label_need(d["text"], d["pt"], d["bold"], kind, w, h, d["dir"], B), room, d["pt"])
                    elif nid in fit_pt:
                        shrunk[nid] = (d["pt"], float(n.get("pt", pt)))
        # a node with its label under or over it, as one box: group outlines go round the labels
        # and an arrow leaving or entering on the label's side starts at the label, not through it
        E = {}
        for nid, r in R.items():
            if nid in L:
                lb = L[nid]
                x0, y0 = min(r[0], lb[0]), min(r[1], lb[1])
                E[nid] = (x0, y0, max(r[0] + r[2], lb[0] + lb[2]) - x0, max(r[1] + r[3], lb[1] + lb[3]) - y0)
            else:
                E[nid] = r
        # groups (behind)
        for g in groups:
            pad = float(g.get("pad", 0.15))
            bx = [E[n] for n in g["nodes"]]
            x0 = min(b[0] for b in bx) - pad
            y0 = min(b[1] for b in bx) - pad
            x1 = max(b[0] + b[2] for b in bx) + pad
            y1 = max(b[1] + b[3] for b in bx) + pad
            fill, line = colors(g.get("color", "grey"), extra)
            out_groups.append(B.Item("shape", g["id"], (x0, y0, x1 - x0, y1 - y0),
                                     {"shape": "round", "fill": "light" if g.get("fill") else "none", "fc": fill,
                                      "lc": line, "dashed": g.get("dashed", True), "text": "", "pt": pt,
                                      "of": member.get(g["id"], []), "group": True, "radius": 0.18}))
            if g.get("label"):
                lab = B.text_item(f"{g['id']}_label", g["label"], x0, 0, max(x1 - x0, B.width_in(g["label"], lab_pt) + 0.1),
                                  lab_pt, color="text")
                lab.box = (x0 if g.get("label_at", "left") == "left" else x0 + (x1 - x0 - lab.box[2]) / 2,
                           y0 - lab.box[3] - 0.04, lab.box[2], lab.box[3])
                lab.data["of"] = [g["id"]]
                out_groups.append(lab)
        # edges
        for k, e in enumerate(spec.get("edges", [])):
            e = {"from": e[0], "to": e[1]} if isinstance(e, (list, tuple)) else dict(e)
            name = e.get("id") or f"{e['from'] if isinstance(e['from'], str) else 'p'}-{e['to'] if isinstance(e['to'], str) else 'p'}"
            ends = []
            pts = []
            POINTER = {"above": (0, -1), "below": (0, 1), "left": (-1, 0), "right": (1, 0)}
            if isinstance(e["from"], str) and e["from"] in POINTER and e["from"] not in R:
                # a pointer arrow: a short arrow onto the target from one side ("from": "above")
                tr = R[e["to"]] if e["to"] in R else None
                if tr is None:
                    raise SystemExit(f"{where}: edge {name!r} names unknown node {e['to']!r}")
                dx, dy = POINTER[e["from"]]
                ln = float(e.get("length", 0.6)) * u
                cxp, cyp = tr[0] + tr[2] / 2 + dx * (tr[2] / 2 + ln), tr[1] + tr[3] / 2 + dy * (tr[3] / 2 + ln)
                e["from"] = [cxp / u + c0, cyp / u + r0]
                e.setdefault("to_side", {"above": "top", "below": "bottom", "left": "left", "right": "right"}[
                    next(k for k, v in POINTER.items() if v == (dx, dy))])
            for key in ("from", "to"):
                v = e[key]
                if isinstance(v, str):
                    if v not in R:
                        raise SystemExit(f"{where}: edge {name!r} names unknown node {v!r}")
                    ends.append(v)
                    pts.append(("node", R[v], E[v]))
                else:
                    pts.append(("pt", ((v[0] - c0) * u, (v[1] - r0) * u), None))
            (ka, a, ea), (kb, b, eb) = pts
            ca = (a[0] + a[2] / 2, a[1] + a[3] / 2) if ka == "node" else a
            cb = (b[0] + b[2] / 2, b[1] + b[3] / 2) if kb == "node" else b
            horiz = abs(cb[0] - ca[0]) >= abs(cb[1] - ca[1])
            side = lambda r, sd: {"right": (r[0] + r[2], r[1] + r[3] / 2), "left": (r[0], r[1] + r[3] / 2),
                                  "top": (r[0] + r[2] / 2, r[1]), "bottom": (r[0] + r[2] / 2, r[1] + r[3])}[sd]
            if horiz:
                sa, sb = ("right", "left") if cb[0] >= ca[0] else ("left", "right")
            else:
                sa, sb = ("bottom", "top") if cb[1] >= ca[1] else ("top", "bottom")
            sa, sb = e.get("from_side", sa), e.get("to_side", sb)
            # on the side where a node has its label, the arrow ends at the label's outer edge
            past = lambda r, ex, sd: (r[0] + r[2] / 2, ex[1] + ex[3]) if sd == "bottom" else \
                (r[0] + r[2] / 2, ex[1]) if sd == "top" else side(r, sd)
            p0 = past(a, ea, sa) if ka == "node" else a
            p1 = past(b, eb, sb) if kb == "node" else b
            # an end moved onto a label is not glued to the node (the glue point is the node's edge)
            on_lab = [k == "node" and ((sd == "bottom" and ex[1] + ex[3] > r[1] + r[3] + 1e-6) or
                                       (sd == "top" and ex[1] < r[1] - 1e-6))
                      for k, r, ex, sd in ((ka, a, ea, sa), (kb, b, eb, sb))]
            # two boxes that share a band of height (or width) get a straight arrow through the
            # middle of that band, as a person drags it, not a slant between their centres
            if ka == kb == "node" and not e.get("bend") and {sa, sb} == {"left", "right"}:
                lo, hi = max(a[1], b[1]), min(a[1] + a[3], b[1] + b[3])
                if hi - lo > 0.15 * u:
                    p0, p1 = (p0[0], (lo + hi) / 2), (p1[0], (lo + hi) / 2)
            elif ka == kb == "node" and not e.get("bend") and {sa, sb} == {"top", "bottom"}:
                lo, hi = max(a[0], b[0]), min(a[0] + a[2], b[0] + b[2])
                if hi - lo > 0.15 * u:
                    p0, p1 = ((lo + hi) / 2, p0[1]), ((lo + hi) / 2, p1[1])
            # when the cells shrink (a tall diagram with a margin) a label under a node can reach
            # past the next node's top, and an arrow from the label's outer edge would point
            # backwards: such an end starts (or ends) at the node's own edge instead
            DIRV = {"right": (1, 0), "left": (-1, 0), "bottom": (0, 1), "top": (0, -1)}
            dv = DIRV[sa] if ka == "node" else tuple(-v for v in DIRV[sb]) if kb == "node" else None
            run = lambda q0, q1: (q1[0] - q0[0]) * dv[0] + (q1[1] - q0[1]) * dv[1] if dv else math.hypot(q1[0] - q0[0], q1[1] - q0[1])
            rerouted = crosses = False
            if run(p0, p1) < MIN_EDGE + 0.08 and any(on_lab):
                rerouted = True
                if on_lab[0]:
                    p0, on_lab[0] = (p0[0], side(a, sa)[1]), False
                if on_lab[1]:
                    p1, on_lab[1] = (p1[0], side(b, sb)[1]), False
                # run the arrow beside the label's words, inside both boxes' common span, so its
                # head does not land in the glyphs; with no room there it crosses them (a defect)
                lab_ids = []
                for v, sd in ((e["from"], sa), (e["to"], sb)):
                    if isinstance(v, str) and v in L:
                        below = L[v][1] > R[v][1]
                        if (sd == "bottom" and below) or (sd == "top" and not below):
                            lab_ids.append(v)
                if ka == kb == "node":
                    lo_, hi_ = max(a[0], b[0]) + 0.08, min(a[0] + a[2], b[0] + b[2]) - 0.08
                else:
                    r_ = a if ka == "node" else b
                    lo_, hi_ = r_[0] + 0.08, r_[0] + r_[2] - 0.08
                blocked = [(L[v][0] + L[v][2] / 2 - LT[v] / 2 - 0.1, L[v][0] + L[v][2] / 2 + LT[v] / 2 + 0.1)
                           for v in lab_ids]
                spots = [x_ for x_ in (lo_, hi_) if lo_ <= hi_ and not any(l_ <= x_ <= r2 for l_, r2 in blocked)]
                if not lab_ids:
                    pass
                elif spots and {sa, sb} <= {"top", "bottom"}:
                    xs = min(spots, key=lambda x_: abs(x_ - (p0[0] + p1[0]) / 2))
                    p0, p1 = (xs, p0[1]), (xs, p1[1])
                    on_lab = [True, True]           # off the glue points: left unglued
                else:
                    crosses = True
            gap = 0.04
            raw = run(p0, p1)
            short = raw - 2 * gap
            if ka == "node":
                p0 = _toward(p0, p1, gap) if sa in ("right", "left", "top", "bottom") else p0
            if kb == "node":
                p1 = _toward(p1, p0, gap)
            ec = colors(e["color"], extra)[1] if e.get("color") else edge_color(st)
            out_edges.append(B.Item("edge", name, (p0[0], p0[1], p1[0], p1[1]),
                                    {"ends": ends, "dashed": e.get("dashed", False), "head": e.get("head", "end"),
                                     "bend": e.get("bend", False), "lc": ec, "width": float(e.get("width", 1.5)),
                                     "of": [], "run": short, "raw": raw, "rerouted": rerouted, "crosses": crosses,
                                     "cxn": [(ends[0] if ka == "node" and not on_lab[0] else None, sa),
                                                       (e["to"] if kb == "node" and not on_lab[1] else None, sb)]}))
            if e.get("label"):
                mx, my = (p0[0] + p1[0]) / 2, (p0[1] + p1[1]) / 2
                lw = B.width_in(e["label"], lab_pt) + 0.15
                t = B.text_item(f"{name}_label", e["label"], 0, 0, lw, lab_pt, align="center")
                if abs(p1[0] - p0[0]) >= abs(p1[1] - p0[1]):
                    t.box = (mx - lw / 2, my - t.box[3] - 0.03, lw, t.box[3])
                else:
                    t.box = (mx + 0.08, my - t.box[3] / 2, lw, t.box[3])
                    t.data["align"] = "left"
                t.data["of"] = [name]
                t.data["edge_label"] = ends
                out_edges.append(t)
            if e.get("bend"):
                out_edges[-1 if not e.get("label") else -2].data["_route"] = {
                    "ends": ((ka, a, ea, e["from"]), (kb, b, eb, e["to"])), "sides": (sa, sb),
                    "fixed": (e.get("from_side"), e.get("to_side")), "label": out_edges[-1] if e.get("label") else None}
        # elbows: routed round the nodes and labels in their way (an elbow from its default sides
        # ran through a picture and between the words of its label)
        owner = lambda it: it.name if it.name in pos else next(iter(it.data.get("of") or []), None)
        obst = [(owner(it), it.box) for it in out_nodes
                if it.kind == "text" or (it.kind == "shape" and not it.data.get("group"))]
        obst += [(None, it.box) for it in out_groups if it.kind == "text"]
        for it in out_edges:
            r_ = it.data.pop("_route", None)
            if r_ is None:
                continue
            others = [o for o in out_edges if o.kind == "edge" and o is not it]
            # the labels of the other arrows are in the way too (an elbow ran through 'visual
            # tokens' on the arrow it crossed); those of elbows routed before are at their place
            lab_obst = [(None, o.box) for o in out_edges if o.kind == "text" and o is not r_["label"]]
            pts, ok, spot = _route_elbow(r_, obst + lab_obst, others)
            it.data["pts"] = pts
            it.box = (pts[0][0], pts[0][1], pts[-1][0], pts[-1][1])
            it.data["sides"] = _sides_of(pts)
            last = math.hypot(pts[-1][0] - pts[-2][0], pts[-1][1] - pts[-2][1])
            it.data["run"] = it.data["raw"] = last
            if not ok:
                it.data["crosses"] = "elbow"
            lab = r_["label"]
            if lab is not None and spot is not None:
                lab.box, lab.data["align"] = spot
            elif lab is not None:          # no free spot: on the longest segment, and a defect
                lab.data["blocked"] = True
                it.data["label_blocked"] = lab.data["paras"][0]
                k = max(range(len(pts) - 1), key=lambda k: math.hypot(pts[k + 1][0] - pts[k][0], pts[k + 1][1] - pts[k][1]))
                (sx, sy), (tx, ty) = pts[k], pts[k + 1]
                mx, my, lw = (sx + tx) / 2, (sy + ty) / 2, lab.box[2]
                if abs(tx - sx) >= abs(ty - sy):
                    lab.box = (mx - lw / 2, my - lab.box[3] - 0.03, lw, lab.box[3])
                    lab.data["align"] = "center"
                else:
                    lab.box = (mx + 0.08, my - lab.box[3] / 2, lw, lab.box[3])
                    lab.data["align"] = "left"
        return out_groups + out_nodes + out_edges

    misfit, shrunk = {}, {}
    items = build(u)
    for _ in range(6):                      # shrink the cell until labels and group frames fit
        bx = _bbox(items)
        f = min(1.0, aw / (bx[2] - bx[0]), ah / (bx[3] - bx[1]))
        if f >= 0.995:
            break
        u *= f * 0.98
        items = build(u)
    p_min = min(12.0, float(st.get("small_pt", 14)))
    for nid, (ax_, need_, h_, p_) in misfit.items():
        txt = str(next(n for n in nodes if n["id"] == nid).get("text", "")).replace("\n", " ")
        what = (f"needs {need_:.2f} in of height at {p_:g} pt but the node has {h_:.2f} in for words" if ax_ == "h" else
                f"has a word {need_:.2f} in wide at {p_:g} pt but the node has {h_:.2f} in across for words (a word is "
                f"never broken)")
        cx.defect(where, "diagram label does not fit its node",
                  f"node {nid!r}: '{txt[:40]}' {what}, with no free room round it to grow into (nor at {p_min:g} pt)",
                  "shorten the label, widen the node (size), or move its neighbours away")
    for nid, (p_, p0_) in shrunk.items():
        cx.warn(where, f"diagram node {nid!r}: label set at {p_:g} pt instead of {p0_:g} pt to fit the node "
                       f"(no room to make the node taller): shorten it or widen the node")
    drop = set()
    for it in items:
        if it.kind != "edge":
            continue
        run_, raw = it.data.get("run", 1), it.data.get("raw", 1)
        if it.data.get("label_blocked") and run_ >= MIN_EDGE and it.data.get("crosses") != "elbow":
            cx.defect(where, "diagram edge label over a node",
                      f"the label '{it.data['label_blocked'][:40]}' of elbow edge {it.name!r} finds no spot beside its "
                      f"runs clear of the nodes, the other labels and arrows: it is drawn on its longest run, touching or "
                      f"over them",
                      "shorten the label, move the nodes so the elbow has a free run, or drop the label")
        if run_ < MIN_EDGE:
            # never drawn: a reversed or stub arrow reads as a mistake; the gate fails the slide
            drop.add(it.name)
            what = (f"would point backwards (its start lies {-raw:.2f} in past its end)" if raw < 0 else
                    f"has only {raw:.2f} in between its ends, {max(0.0, run_):.2f} in of arrow after the 0.04 in "
                    f"clearance at each end")
            cx.defect(where, "diagram edge reversed or too short",
                      f"edge {it.name!r} {what}; at least {MIN_EDGE} in is needed, so it is left out",
                      "move the nodes apart (gap), drop the margin, or put the label beside the node (text_at)")
        elif it.data.get("crosses") == "elbow":
            cx.defect(where, "diagram edge crosses a label",
                      f"elbow edge {it.name!r} finds no path of up to three straight runs round the nodes and labels "
                      f"between its ends: it runs through a node or a label",
                      "move the nodes so a path is free, give it from_side / to_side, or draw it straight (no bend)")
        elif it.data.get("crosses"):
            cx.defect(where, "diagram edge crosses a label",
                      f"edge {it.name!r} runs from the node's edge across its label (the label reaches past the next "
                      f"node and there is no room beside the words)",
                      "give the nodes a larger gap, a smaller margin, or put the label beside the node (text_at)")
        elif it.data.get("rerouted"):
            cx.warn(where, f"diagram edge {it.name!r} starts at the node's edge and runs beside its label: the label "
                           f"reaches past the next node (give the nodes a larger gap, or a smaller margin)")
    if drop:
        items = [it for it in items if not (it.kind == "edge" and it.name in drop)
                 and not (it.name.endswith("_label") and it.name[:-6] in drop)]
    solid = [it for it in items if it.kind == "shape" and not it.data.get("group")
             and it.data["shape"] not in ("icon", "text")]
    for i, a in enumerate(solid):
        for b in solid[i + 1:]:
            w = min(a.box[0] + a.box[2], b.box[0] + b.box[2]) - max(a.box[0], b.box[0])
            h = min(a.box[1] + a.box[3], b.box[1] + b.box[3]) - max(a.box[1], b.box[1])
            if w > 0.02 and h > 0.02 and w * h > 0.05 * min(a.box[2] * a.box[3], b.box[2] * b.box[3]):
                cx.warn(where, f"diagram nodes {a.name!r} and {b.name!r} overlap: move one (at / gap)")
    for t in (it for it in items if it.kind == "text" and it.name.endswith("_label") and it.name[:-6] in pos):
        nid = t.name[:-6]
        tw = max(B.width_in(ln, t.data["pt"]) for ln in t.data["paras"][0].split("\n")) + 0.04
        lab = (t.box[0] + (t.box[2] - tw) / 2, t.box[1], tw, t.box[3])
        for b in solid:
            if b.name == nid or nid in (b.data.get("of") or []):
                continue
            w = min(lab[0] + lab[2], b.box[0] + b.box[2]) - max(lab[0], b.box[0])
            h = min(lab[1] + lab[3], b.box[1] + b.box[3]) - max(lab[1], b.box[1])
            if w > 0.02 and h > 0.03:
                cx.warn(where, f"diagram node {b.name!r} covers the label of {nid!r} ({h:.2f} in of it): give the nodes "
                               f"a larger gap or a smaller margin")
    for g in (it for it in items if it.data.get("group")):
        for b in solid:
            if g.name in (b.data.get("of") or []):
                continue
            w = min(g.box[0] + g.box[2], b.box[0] + b.box[2]) - max(g.box[0], b.box[0])
            h = min(g.box[1] + g.box[3], b.box[1] + b.box[3]) - max(g.box[1], b.box[1])
            if w > 0.02 and h > 0.02:
                cx.warn(where, f"diagram node {b.name!r} reaches into group {g.name!r} it is not part of")
    bx = _bbox(items)
    dx = ax + (aw - (bx[2] - bx[0])) / 2 - bx[0]
    dy = ay + (ah - (bx[3] - bx[1])) / 2 * (0.4 if s.get("valign") == "top" else 1) - bx[1]
    for it in items:
        x, y, w, h = it.box
        it.box = (x + dx, y + dy, w + dx, h + dy) if it.kind == "edge" else (x + dx, y + dy, w, h)
        if it.data.get("pts"):
            it.data["pts"] = [(q[0] + dx, q[1] + dy) for q in it.data["pts"]]
    return items


MIN_EDGE = 0.15                 # inches: a shorter arrow is no arrow
_DIRV = {"right": (1, 0), "left": (-1, 0), "bottom": (0, 1), "top": (0, -1)}
TRAP_ADJ = 0.18                 # the trapezoid's slant: each narrow corner is cut by this x its shorter side


def _text_room(kind: str, w: float, h: float, dirn: str = "right") -> tuple:
    """(width, height) the words inside a node may take. A trapezoid pointing right or left is
    drawn rotated with its words in an upright box over it: they must fit the height of its narrow
    end; one pointing up or down holds them in the width of its narrow end."""
    if kind == "circle":
        # an ellipse sets its words in the inscribed rectangle (0.707 of each axis), less the
        # 0.05 / 0.02 in insets of the text frame
        return w * 0.7071 - 0.1, h * 0.7071 - 0.04
    if kind == "trap":
        cut = 2 * TRAP_ADJ * min(w, h)
        if dirn in ("right", "left"):
            return w - 0.12, h - cut
        return w - cut - 0.12, h
    return w - 0.12, h


def _parts(word: str) -> list:
    """The pieces a line may break a word into: only after its hyphens ('Open-' 'vocabulary')."""
    return re.findall(r"[^-]+-*|-+", word) or [word]


def longest_word(text: str, p: float, bold: bool, B) -> float:
    """Width of the widest piece of a word that no line break may split (a word, or the part of a
    hyphenated word up to its hyphen): renderers break a wider one in the middle of its letters."""
    return max((B.width_in(q, p, bold) for ln in text.split("\n") for wd in ln.split() for q in _parts(wd)),
               default=0.0)


def words_fit(text, p, bold, kind, w, h, dirn, B) -> bool:
    """Every word of a node's label fits the width of its text room at p pt (no word broken)."""
    return longest_word(text, p, bold, B) <= _text_room(kind, w, h, dirn)[0] * B.WRAP_SAFETY + 1e-6


def label_need(text, p, bold, kind, w, h, dirn, B) -> float:
    """Height the words of a node's label take at p pt, wrapped in its text room. A hyphenated word
    wider than the room breaks after a hyphen, as the renderer breaks it."""
    inner = _text_room(kind, w, h, dirn)[0]
    lim = inner * B.WRAP_SAFETY
    split = lambda ln: " ".join(" ".join(_parts(wd)) if "-" in wd and B.width_in(wd, p, bold) > lim else wd
                                for wd in ln.split(" "))
    return B.text_h(sum(len(B.wrap(split(q), p, inner, bold)) for q in text.split("\n")), p) + 0.06


def _height_for(kind: str, w: float, h: float, need: float, dirn: str = "right") -> float:
    """The node height whose text room holds need inches of words (at least h)."""
    if kind == "circle":
        return max(h, (need + 0.04) / 0.7071)
    if kind == "trap" and dirn in ("right", "left"):
        k = 2 * TRAP_ADJ
        h2 = need / (1 - k)                 # while the height is the shorter side
        if h2 > w:
            h2 = need + k * w
        return max(h, h2)
    return max(h, need)


def _end_point(kind, r, ex, sd):
    """Where an edge leaves / enters a node on side sd: the side's middle, or the outer edge of
    the node's label on the side the label is on; 0.04 in clear of it."""
    if kind != "node":
        return r
    if sd == "bottom":
        q = (r[0] + r[2] / 2, max(r[1] + r[3], ex[1] + ex[3]))
    elif sd == "top":
        q = (r[0] + r[2] / 2, min(r[1], ex[1]))
    elif sd == "right":
        q = (r[0] + r[2], r[1] + r[3] / 2)
    else:
        q = (r[0], r[1] + r[3] / 2)
    dv = _DIRV[sd]
    return (q[0] + dv[0] * 0.04, q[1] + dv[1] * 0.04)


def _seg_hits(p, q, box, pad=0.05) -> bool:
    """An axis-parallel segment p-q runs through box (x, y, w, h) grown by pad."""
    x0, x1 = sorted((p[0], q[0]))
    y0, y1 = sorted((p[1], q[1]))
    return x1 > box[0] - pad and x0 < box[0] + box[2] + pad and y1 > box[1] - pad and y0 < box[1] + box[3] + pad


def _segs(it):
    if it.data.get("pts"):
        return list(zip(it.data["pts"], it.data["pts"][1:]))
    x0, y0, x1, y1 = it.box
    return [((x0, y0), (x1, y1))]


def _cross(p, q, a, b) -> bool:
    """Two segments cross (proper intersection)."""
    def o(u, v, w):
        return (v[0] - u[0]) * (w[1] - u[1]) - (v[1] - u[1]) * (w[0] - u[0])
    return o(p, q, a) * o(p, q, b) < 0 and o(a, b, p) * o(a, b, q) < 0


def _sides_of(pts):
    """Start and end sides of a polyline (the way it leaves its first point, the side of the end
    node it enters)."""
    def sd(a, b):
        dx, dy = b[0] - a[0], b[1] - a[1]
        return ("right" if dx > 0 else "left") if abs(dx) >= abs(dy) else ("bottom" if dy > 0 else "top")
    flip = {"right": "left", "left": "right", "top": "bottom", "bottom": "top"}
    return sd(pts[0], pts[1]), flip[sd(pts[-2], pts[-1])]


def _label_spot(P, lw, lh, blocks, segs_other):
    """Where an elbow's label goes: beside one of its runs (above a horizontal one, right of a
    vertical one first; the longest run and its middle first, then along it and on the other
    side), clear of every block (nodes, labels), of other arrows and of the elbow's own other runs.
    Returns (box, align) or None."""
    own = list(zip(P, P[1:]))
    order = sorted(range(len(own)), key=lambda k: -math.hypot(own[k][1][0] - own[k][0][0], own[k][1][1] - own[k][0][1]))
    for k in order:
        (sx, sy), (tx, ty) = own[k]
        horiz = abs(tx - sx) >= abs(ty - sy)
        for f in (0.5, 0.35, 0.65, 0.2, 0.8):
            mx, my = sx + (tx - sx) * f, sy + (ty - sy) * f
            if horiz:
                cands = [((mx - lw / 2, my - lh - 0.03, lw, lh), "center"), ((mx - lw / 2, my + 0.03, lw, lh), "center")]
            else:
                cands = [((mx + 0.08, my - lh / 2, lw, lh), "left"), ((mx - 0.08 - lw, my - lh / 2, lw, lh), "right")]
            for box, al in cands:
                # the text box carries 0.075 in of slack on each side of the words
                core = (box[0] + 0.06, box[1], box[2] - 0.12, box[3])
                if any(_seg_hits((o[0], o[1]), (o[0] + o[2], o[1] + o[3]), core, 0.03) for o in blocks):
                    continue
                if any(_seg_hits(p, q, core, 0.02) for p, q in segs_other):
                    continue
                if any(_seg_hits(p, q, core, 0.01) for j, (p, q) in enumerate(own) if j != k):
                    continue
                return box, al
    return None


def _route_elbow(r, obst, others):
    """An orthogonal path with one or two right angles from one end to the other that runs
    through no node and no label: every pair of sides is tried, with the middle run of a
    two-bend path in the middle or just past any obstacle's edge. The path may touch its own end
    nodes (and their labels) only on its first and last run. Prefers few crossings of other
    arrows, an end away from other arrowheads, the default sides, then the shortest path.
    With a label, a path where the label finds a free spot beside a run (see _label_spot) wins
    over one where it does not. obst: [(owner node id, box)]. Returns (points, found, label spot
    or None)."""
    (ka, a, ea, fa), (kb, b, eb, fb) = r["ends"]
    lab = r.get("label")
    sa0, sb0 = r["sides"]
    fixa, fixb = r["fixed"]
    SIDES = ("right", "left", "bottom", "top")
    H = ("left", "right")
    own_a = [bx for o, bx in obst if ka == "node" and o == fa]
    own_b = [bx for o, bx in obst if kb == "node" and o == fb]
    blocks = [bx for o, bx in obst if not ((ka == "node" and o == fa) or (kb == "node" and o == fb))]
    ends_other = [q for o in others for q in (o.box[:2], o.box[2:])]
    seg_other = [sg for o in others for sg in _segs(o)]
    allb = blocks + own_a + own_b
    xs = sorted({v for o in allb for v in (o[0] - 0.15, o[0] + o[2] + 0.15)})
    ys = sorted({v for o in allb for v in (o[1] - 0.15, o[1] + o[3] + 0.15)})
    best, fallback = None, None
    for sa in ([fixa] if fixa else SIDES):
        for sb in ([fixb] if fixb else SIDES):
            q0 = _end_point(ka, a, ea, sa)
            q1 = _end_point(kb, b, eb, sb)
            da, db = _DIRV[sa], _DIRV[sb]
            paths = []
            if (sa in H) != (sb in H):
                paths.append([q0, (q1[0], q0[1]) if sa in H else (q0[0], q1[1]), q1])
            elif sa in H:
                for mx in [(q0[0] + q1[0]) / 2, q0[0] + da[0] * 0.25, q1[0] + db[0] * 0.25] + xs:
                    paths.append([q0, (mx, q0[1]), (mx, q1[1]), q1])
            else:
                for my in [(q0[1] + q1[1]) / 2, q0[1] + da[1] * 0.25, q1[1] + db[1] * 0.25] + ys:
                    paths.append([q0, (q0[0], my), (q1[0], my), q1])
            for P in paths:
                # leave along the start side, arrive against the end side with a head of >= 0.2 in
                first = (P[1][0] - P[0][0]) * da[0] + (P[1][1] - P[0][1]) * da[1]
                last = -((P[-1][0] - P[-2][0]) * db[0] + (P[-1][1] - P[-2][1]) * db[1])
                if (ka == "node" and first < 0.1) or last < MIN_EDGE + 0.05:
                    continue
                P = [p for k, p in enumerate(P) if k == 0 or math.hypot(p[0] - P[k - 1][0], p[1] - P[k - 1][1]) > 1e-6]
                segs = list(zip(P, P[1:]))
                ok = not any(_seg_hits(p, q, o) for p, q in segs for o in blocks) and \
                    not any(_seg_hits(p, q, o, -0.01) for p, q in segs[1:] for o in own_a) and \
                    not any(_seg_hits(p, q, o, -0.01) for p, q in segs[:-1] for o in own_b)
                if sa == sa0 and sb == sb0 and fallback is None:
                    fallback = P
                if not ok:
                    continue
                length = sum(math.hypot(q[0] - p[0], q[1] - p[1]) for p, q in segs)
                spot = _label_spot(P, lab.box[2], lab.box[3], allb, seg_other) if lab is not None else None
                cost = (10 * (lab is not None and spot is None) + sum(_cross(p, q, s0, s1) for p, q in segs for s0, s1 in seg_other) * 2
                        + sum(math.hypot(P[-1][0] - e[0], P[-1][1] - e[1]) < 0.25 for e in ends_other) * 3
                        + (sa != sa0) * 0.5 + (sb != sb0) * 0.5 + 0.3 * (len(P) - 2) + length)
                if best is None or cost < best[0]:
                    best = (cost, P, spot)
    if best:
        return best[1], True, best[2]
    if fallback is None:
        q0, q1 = _end_point(ka, a, ea, sa0), _end_point(kb, b, eb, sb0)
        fallback = [q0, (q1[0], q0[1]), q1] if sa0 in H else [q0, (q0[0], q1[1]), q1]
    return fallback, False, None


def _toward(p, q, d):
    dx, dy = q[0] - p[0], q[1] - p[1]
    n = math.hypot(dx, dy) or 1
    return (p[0] + dx / n * d, p[1] + dy / n * d)


def _bbox(items):
    xs, ys = [], []
    for it in items:
        if it.kind == "edge":
            xs += [it.box[0], it.box[2]] + [q[0] for q in it.data.get("pts") or []]
            ys += [it.box[1], it.box[3]] + [q[1] for q in it.data.get("pts") or []]
        else:
            xs += [it.box[0], it.box[0] + it.box[2]]
            ys += [it.box[1], it.box[1] + it.box[3]]
    return min(xs), min(ys), max(xs), max(ys)


def names(items) -> set:
    out = set()
    for it in items:
        out.add(it.name)
        out |= set(it.data.get("of", []) or [])
    return out


# ---------------------------------------------------------------- drawing

def _rgb(h):
    return RGBColor.from_string(h.lstrip("#"))


def _style_line(shp, color, width, dashed):
    shp.line.color.rgb = _rgb(color)
    shp.line.width = Pt(width)
    if dashed:
        ln = shp.line._get_or_add_ln()
        etree.SubElement(ln, qn("a:prstDash")).set("val", "dash")


def contrast(a: str, b: str) -> float:
    """WCAG contrast ratio of two '#RRGGBB' colours (1 to 21)."""
    def rl(h):
        c = [v / 255 for v in _hex(h)]
        c = [v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4 for v in c]
        return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]
    x, y = sorted((rl(a), rl(b)), reverse=True)
    return (x + 0.05) / (y + 0.05)


INK_DARK, INK_LIGHT = "#262626", "#FFFFFF"


def ink_on(fill: str, prefer: str) -> str:
    """Text colour for words set on a fill: the deck's text colour when it reads there (contrast
    >= 4.5), else dark or white ink, whichever reads better. A light-text deck (a dark template)
    keeps dark words on the pale tints of its diagram boxes."""
    if contrast(prefer, fill) >= 4.5:
        return prefer
    return max((INK_DARK, INK_LIGHT), key=lambda c: contrast(c, fill))


def edge_color(st: dict) -> str:
    """Default arrow colour: dark grey, or the deck's text colour softened on a dark page."""
    c = st.get("diagram_edge") or EDGE_COLOR
    if contrast(c, st["bg"]) < 3:
        c = mix(st["text"], st["bg"], 0.2)
    return c


def _apply_mode(d: dict, st: dict, mode: str) -> tuple:
    """fill, line, text colour, line width for a drawing mode: normal, dim, ghost, hl."""
    bg, txt = st["bg"], st["text"]
    fc, lc = d["fc"], d["lc"]
    if d.get("fill") == "solid":
        fc = lc
    on_fill = d.get("shape") != "text" and d.get("fill") != "none"
    # words inside a filled box read against the fill, not the page
    tc = ink_on(fc, txt) if on_fill else txt
    if d.get("shape") == "text" and d.get("color_name"):
        tc = lc                             # a coloured word on the slide ("Action: θ" in blue)
        if contrast(tc, bg) < 3:
            tc = mix(tc, txt, 0.5)
    lw = 1.25
    if mode == "dim":
        fc, lc = mix(fc, bg, 0.75), mix(lc, bg, 0.7)
        tc = mix(ink_on(fc, txt), fc, 0.55) if on_fill else st["dim"]
    elif mode == "ghost":
        fc, lc = mix(fc, bg, 0.88), mix(lc, bg, 0.85)
        tc = mix(ink_on(fc, txt), fc, 0.85) if on_fill else mix(tc, bg, 0.85)
    elif mode == "hl":
        lc, lw = st["accent"], 2.75
    return fc, lc, tc, lw


def _text_in(shp, text, pt, color, st, bold, B, align="center", accent=True):
    tf = shp.text_frame
    tf.word_wrap = True
    tf.margin_left = tf.margin_right = Inches(0.05)
    tf.margin_top = tf.margin_bottom = Inches(0.02)
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    for k, ln in enumerate(text.split("\n")):
        p = tf.paragraphs[0] if k == 0 else tf.add_paragraph()
        p.alignment = {"left": PP_ALIGN.LEFT, "center": PP_ALIGN.CENTER}[align]
        B._run(p, ln, pt, bold, color, st, accent=accent)


def draw_node(slide, it, st, mode, B):
    d = it.data
    x, y, w, h = it.box
    fc, lc, tc, lw = _apply_mode(d, st, mode)
    kind = d["shape"]
    shapes = slide.shapes
    if kind == "icon":
        return _icon(slide, it, d["icon"], (x, y, w, h), mode, st)
    if kind == "image":
        B.draw_media(slide, B.Item("media", it.name, B.fit(d["media"]["px"], it.box), d["media"]),
                     mode in ("dim", "ghost"), st)
        pic = slide.shapes[-1]
        if mode == "ghost":
            _alpha(pic, 12)
        if mode == "hl" or d.get("border"):
            pic.line.color.rgb = _rgb(st["accent"] if mode == "hl" else lc)
            pic.line.width = Pt(2.75 if mode == "hl" else 0.75)
        return pic
    prst = {"round": MSO_SHAPE.ROUNDED_RECTANGLE, "box": MSO_SHAPE.RECTANGLE, "circle": MSO_SHAPE.OVAL,
            "trap": MSO_SHAPE.TRAPEZOID, "text": MSO_SHAPE.RECTANGLE}[kind]
    rot = 0
    if kind == "trap":                      # wide end toward the input: "right" narrows to the right
        rot = {"up": 0, "down": 180, "right": 90, "left": 270}[d.get("dir", "right")]
        if rot in (90, 270):
            x, y, w, h = x + (w - h) / 2, y + (h - w) / 2, h, w
    shp = shapes.add_shape(prst, Inches(x), Inches(y), Inches(w), Inches(h))
    shp.name = it.name
    shp.shadow.inherit = False
    if rot:
        shp.rotation = rot
    if kind == "round":
        r = d.get("radius", 0.1)
        shp.adjustments[0] = min(0.5, r / max(0.01, min(w, h)))
    if kind == "trap":
        shp.adjustments[0] = 0.18
    if kind == "text" or d.get("fill") == "none":
        shp.fill.background()
    else:
        shp.fill.solid()
        shp.fill.fore_color.rgb = _rgb(fc)
    if kind == "text":
        shp.line.fill.background()
    else:
        _style_line(shp, lc, lw, d.get("dashed"))
    if d.get("media") is not None:          # thumbnail inside a coloured box
        pad = 0.08
        th = B.text_h(1, d["pt"]) + 0.04 if d.get("text") else 0
        m = d["media"]
        r = B.fit(m["px"], (x + pad, y + pad, w - 2 * pad, h - 2 * pad - th))
        B.draw_media(slide, B.Item("media", f"{it.name}_img", r, m), mode in ("dim", "ghost"), st)
        if mode == "ghost":
            _alpha(slide.shapes[-1], 12)
        if d.get("text"):
            t = shapes.add_textbox(Inches(x), Inches(y + h - th - pad / 2), Inches(w), Inches(th))
            t.name = f"{it.name}_text"
            _text_in(t, d["text"], d["pt"], tc, st, d.get("bold") or mode == "hl", B, accent=mode not in ("dim", "ghost"))
        return shp
    if d.get("text") and d.get("text_at", "in") == "in":
        if rot:                             # text of a rotated trapezoid stays upright: its own box
            t = shapes.add_textbox(*(Inches(v) for v in it.box))
            t.name = f"{it.name}_text"
            _text_in(t, d["text"], d["pt"], tc, st, d.get("bold") or mode == "hl", B, accent=mode not in ("dim", "ghost"))
        else:
            _text_in(shp, d["text"], d["pt"], tc, st, d.get("bold") or mode == "hl", B, d.get("align", "center"),
                     accent=mode not in ("dim", "ghost"))
    return shp


def _alpha(pic, pct):
    blip = pic._element.find(".//" + qn("a:blip"))
    if blip is not None:
        for fx in blip.findall(qn("a:alphaModFix")):
            blip.remove(fx)
        fx = etree.Element(qn("a:alphaModFix"))
        fx.set("amt", str(pct * 1000))
        blip.insert(0, fx)


def draw_edge(slide, it, st, mode, shape_ids: dict):
    d = it.data
    x0, y0, x1, y1 = it.box
    lc = d["lc"]
    w = d["width"]
    if mode == "dim":
        lc = mix(lc, st["bg"], 0.7)
    elif mode == "ghost":
        lc = mix(lc, st["bg"], 0.85)
    elif mode == "hl":
        lc, w = st["accent"], w + 1
    if d.get("bend"):
        # an elbow: out of the start side, one or two right angles, into the end side (the route
        # the layout found round the nodes in its way, when it has one)
        sa, sb = (sd for _, sd in d["cxn"])
        H = ("left", "right")
        if d.get("pts"):
            pts = [tuple(q) for q in d["pts"]]
        elif sa in H and sb not in H:
            pts = [(x0, y0), (x1, y0), (x1, y1)]
        elif sa not in H and sb in H:
            pts = [(x0, y0), (x0, y1), (x1, y1)]
        elif sa in H:
            mx = (x0 + x1) / 2
            pts = [(x0, y0), (mx, y0), (mx, y1), (x1, y1)]
        else:
            my = (y0 + y1) / 2
            pts = [(x0, y0), (x0, my), (x1, my), (x1, y1)]
        # straight segments, the last one carrying the head (OnlyOffice draws an open freeform's
        # line black and drops its arrowhead)
        for k in range(len(pts) - 2):
            seg = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, *(Inches(v) for v in (*pts[k], *pts[k + 1])))
            seg.name = it.name
            seg.line.color.rgb = _rgb(lc)
            seg.line.width = Pt(w)
            if d.get("dashed"):
                etree.SubElement(seg.line._get_or_add_ln(), qn("a:prstDash")).set("val", "dash")
            if k == 0 and d.get("head", "end") in ("both", "start"):
                etree.SubElement(seg.line._get_or_add_ln(), qn("a:headEnd")).set("type", "triangle")
        c = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, *(Inches(v) for v in (*pts[-2], *pts[-1])))
        shape_ids = {}                       # segments are not glued
        d = {**d, "head": {"both": "end", "start": None}.get(d.get("head", "end"), d.get("head", "end"))}
    else:
        c = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(x0), Inches(y0), Inches(x1), Inches(y1))
    c.name = it.name
    c.line.color.rgb = _rgb(lc)
    c.line.width = Pt(w)
    ln = c.line._get_or_add_ln()
    if d.get("dashed"):
        etree.SubElement(ln, qn("a:prstDash")).set("val", "dash")
    head = d.get("head", "end")
    if head in ("both", "start"):
        e = etree.SubElement(ln, qn("a:headEnd"))
        e.set("type", "triangle")
    if head in ("both", "end"):
        e = etree.SubElement(ln, qn("a:tailEnd"))
        e.set("type", "triangle")
    # glue the ends to their boxes so the diagram stays connected when someone edits it
    idx = {"top": 0, "left": 1, "bottom": 2, "right": 3}
    for k, (nid, sd) in enumerate(d.get("cxn", [])):
        shp = shape_ids.get(nid)
        if shp is None:
            continue
        cNv = c._element.find(".//" + qn("p:cNvCxnSpPr"))
        if cNv is None:
            continue
        el = etree.SubElement(cNv, qn("a:stCxn" if k == 0 else "a:endCxn"))
        el.set("id", str(shp.shape_id))
        el.set("idx", str(idx[sd]))
    return c


# ---------------------------------------------------------------- icons (vector, editable)

def _catmull(pts, n=6):
    out = []
    m = len(pts)
    for i in range(m):
        p0, p1, p2, p3 = pts[i - 1], pts[i], pts[(i + 1) % m], pts[(i + 2) % m]
        for k in range(n):
            t = k / n
            t2, t3 = t * t, t * t * t
            out.append(tuple(0.5 * (2 * p1[j] + (-p0[j] + p2[j]) * t + (2 * p0[j] - 5 * p1[j] + 4 * p2[j] - p3[j]) * t2
                                    + (-p0[j] + 3 * p1[j] - 3 * p2[j] + p3[j]) * t3) for j in (0, 1)))
    return out


_FLAME = [(0.50, 0.00), (0.66, 0.22), (0.84, 0.42), (0.88, 0.66), (0.76, 0.88), (0.50, 0.98), (0.24, 0.88),
          (0.12, 0.66), (0.18, 0.42), (0.30, 0.52), (0.34, 0.30)]
_FLAME_IN = [(0.52, 0.42), (0.64, 0.60), (0.68, 0.78), (0.52, 0.92), (0.36, 0.80), (0.40, 0.62)]


def _poly(slide, pts, box, fill, line=None, closed=True, width=1.0, name=""):
    x, y, s = box
    sc = 10000
    ff = slide.shapes.build_freeform(Inches(x + pts[0][0] * s), Inches(y + pts[0][1] * s), scale=1.0)
    ff.add_line_segments([(Inches(x + px * s), Inches(y + py * s)) for px, py in pts[1:]], close=closed)
    shp = ff.convert_to_shape()
    shp.name = name
    shp.shadow.inherit = False
    if fill:
        shp.fill.solid()
        shp.fill.fore_color.rgb = _rgb(fill)
    else:
        shp.fill.background()
    if line:
        shp.line.color.rgb = _rgb(line)
        shp.line.width = Pt(width)
    else:
        shp.line.fill.background()
    _ = sc
    return shp


def _icon(slide, it, icon, box, mode, st):
    x, y, w, h = box
    s = min(w, h)
    x, y = x + (w - s) / 2, y + (h - s) / 2
    B = (x, y, s)
    f = (lambda c: mix(c, st["bg"], 0.75)) if mode == "dim" else (lambda c: mix(c, st["bg"], 0.88)) if mode == "ghost" else (lambda c: c)
    nm = it.name
    first = None

    def add(prst, bx, fill, line=None, width=1.0, adj=None):
        bx_ = (x + bx[0] * s, y + bx[1] * s, bx[2] * s, bx[3] * s)
        shp = slide.shapes.add_shape(prst, *(Inches(v) for v in bx_))
        shp.shadow.inherit = False
        shp.name = nm
        if fill:
            shp.fill.solid()
            shp.fill.fore_color.rgb = _rgb(f(fill))
        else:
            shp.fill.background()
        if line:
            shp.line.color.rgb = _rgb(f(line))
            shp.line.width = Pt(width)
        else:
            shp.line.fill.background()
        if adj is not None:
            shp.adjustments[0] = adj
        return shp

    def seg(a, b, color, width):
        c = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(x + a[0] * s), Inches(y + a[1] * s),
                                       Inches(x + b[0] * s), Inches(y + b[1] * s))
        c.line.color.rgb = _rgb(f(color))
        c.line.width = Pt(width)
        c.name = nm
        return c

    if icon == "fire":
        first = _poly(slide, _catmull(_FLAME), B, f("#F4772E"), name=nm)
        _poly(slide, _catmull(_FLAME_IN), B, f("#FFC93C"), name=nm)
    elif icon == "snow":
        col, wd = "#5B9BD5", max(1.0, s * 7)
        for a in range(0, 360, 60):     # six arms, each with a small V near its tip
            r = math.radians(a)
            tip = (0.5 + 0.46 * math.cos(r), 0.5 - 0.46 * math.sin(r))
            c = seg((0.5, 0.5), tip, col, wd)
            first = first or c
            b = (0.5 + 0.3 * math.cos(r), 0.5 - 0.3 * math.sin(r))
            for da in (-45, 45):
                rr = r + math.radians(da)
                seg(b, (b[0] + 0.14 * math.cos(rr), b[1] - 0.14 * math.sin(rr)), col, wd * 0.8)
    elif icon == "check":
        first = _poly(slide, [(0.12, 0.55), (0.40, 0.82), (0.88, 0.20)], B, None, f("#3A8F3A"), closed=False,
                      width=max(2.0, s * 14), name=nm)
    elif icon == "cross":
        first = seg((0.18, 0.18), (0.82, 0.82), "#C0392B", max(2.0, s * 14))
        seg((0.82, 0.18), (0.18, 0.82), "#C0392B", max(2.0, s * 14))
    elif icon == "gear":
        first = add(MSO_SHAPE.GEAR_6, (0.05, 0.05, 0.9, 0.9), "#8C8C8C")
    elif icon == "doc":
        first = add(MSO_SHAPE.FLOWCHART_DOCUMENT, (0.18, 0.08, 0.64, 0.84), "#FFFFFF", "#595959", 1.25)
        for k in range(3):
            seg((0.3, 0.3 + 0.14 * k), (0.7, 0.3 + 0.14 * k), "#8C8C8C", 1.0)
    elif icon == "db":
        first = add(MSO_SHAPE.CAN, (0.18, 0.06, 0.64, 0.88), "#DEEBF7", "#2E75B6", 1.25)
    elif icon == "cloud":
        first = add(MSO_SHAPE.CLOUD, (0.04, 0.2, 0.92, 0.62), "#DEEBF7", "#2E75B6", 1.25)
    elif icon == "bolt":
        first = add(MSO_SHAPE.LIGHTNING_BOLT, (0.15, 0.05, 0.7, 0.9), "#FFC93C", "#BF9000", 0.75)
    elif icon == "star":
        first = add(MSO_SHAPE.STAR_5_POINT, (0.05, 0.05, 0.9, 0.9), "#FFC93C", "#BF9000", 0.75)
    elif icon == "smile":
        first = add(MSO_SHAPE.SMILEY_FACE, (0.05, 0.05, 0.9, 0.9), "#FFD966", "#BF9000", 0.75)
    elif icon == "person":
        first = add(MSO_SHAPE.OVAL, (0.34, 0.06, 0.32, 0.32), "#8C8C8C")
        add(MSO_SHAPE.ROUND_2_SAME_RECTANGLE, (0.2, 0.42, 0.6, 0.52), "#8C8C8C", adj=0.45)
    elif icon == "robot":
        seg((0.5, 0.06), (0.5, 0.2), "#595959", max(1.0, s * 5))
        first = add(MSO_SHAPE.OVAL, (0.44, 0.02, 0.12, 0.12), "#C0392B")
        add(MSO_SHAPE.ROUNDED_RECTANGLE, (0.16, 0.2, 0.68, 0.52), "#BFBFBF", "#595959", 1.0, adj=0.2)
        add(MSO_SHAPE.OVAL, (0.3, 0.36, 0.12, 0.12), "#2E75B6")
        add(MSO_SHAPE.OVAL, (0.58, 0.36, 0.12, 0.12), "#2E75B6")
        add(MSO_SHAPE.RECTANGLE, (0.32, 0.76, 0.36, 0.2), "#8C8C8C")
    elif icon == "camera":
        first = add(MSO_SHAPE.ROUNDED_RECTANGLE, (0.06, 0.28, 0.88, 0.56), "#595959", adj=0.15)
        add(MSO_SHAPE.RECTANGLE, (0.34, 0.18, 0.3, 0.12), "#595959")
        add(MSO_SHAPE.OVAL, (0.34, 0.38, 0.32, 0.32), "#BFBFBF", "#FFFFFF", 1.5)
    if mode == "hl":
        add(MSO_SHAPE.ROUNDED_RECTANGLE, (-0.08, -0.08, 1.16, 1.16), None, st["accent"], 2.75, adj=0.15)
    return first
