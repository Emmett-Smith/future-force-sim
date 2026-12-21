"""CONOPS slides (cover + Slides 1-3) following scenario/official/Future_Force_CONOPS_Shell.pdf.

* Cover sheet  - competition line, concept title, one-line summary, team fields (placeholders the
  team fills in), submission date and scenario version; right panel "Force at a glance".
* Slide 1      - line-and-block force diagram: HQ box, one column per element group with a box
  per design element (quantity x platform, name, commanding CP, DS/GS, autonomy tag), enablers
  band; fill = crewed (dark) / uncrewed (tan) / autonomous function (gold) as in the shell's
  legend; solid lines = command, dashed stubs = support relationships (DS / GS).
* Slide 2      - concept on the official terrain: the package map p-10 georeferenced
  (x_m = (px - 380) * 86, y_m = (822 - py) * 86), Blue positions labelled in the Slide 1 colours,
  REDFOR avenues, phase lines, planned Blue movements and numbered DP markers (numbers = DSM
  DP #; fill = who decides; gold ring = required decision); side panel with the three phases
  and the map key; timeline strip.
* Slide 3      - decision index (DP #, decision point, who decides; required decisions outlined
  in gold), pointer to the DSM workbook, and a who-decides summary panel.
"""

from __future__ import annotations

import math
import re
from pathlib import Path
from typing import Any

from sim.exports.model import DRAFT_NOTE, GROUPS, MAP_BOX_KM, SubmissionModel
from sim.exports.slides import (
    Dot,
    Image,
    Line,
    Para,
    Rect,
    Slide,
    Text,
    text_height,
    text_width,
)

DARK = "#1c1c1c"
TAN = "#e0d5c0"
GOLD = "#ecb748"
BROWN = "#946e24"
GOLD_LINE = "#a07a2c"
GREY_TXT = "#5a5a5a"
CONNECTOR = "#9a9d9c"
PANEL = "#ffffff"
WHO_FILL = {"Human": DARK, "Human on the loop": BROWN, "Autonomy": GOLD}
WHO_TEXT = {"Human": "#ffffff", "Human on the loop": "#ffffff", "Autonomy": DARK}
KIND_FILL = {"crewed": DARK, "uncrewed": TAN, "autonomous": GOLD}
KIND_TEXT = {"crewed": "#ffffff", "uncrewed": DARK, "autonomous": DARK}
MAP_IMAGE = Path(__file__).resolve().parents[2] / "scenario" / "official" / "maps" / "p-10.png"
MAP_PX0, MAP_PY0, MAP_M_PER_PX = 380.0, 822.0, 86.0
MAP_IMG_CROP = (255, 75, 1395, 822)  # imagery area of p-10 (px): left, top, right, bottom


# --------------------------------------------------------------------------------------
# Common chrome
# --------------------------------------------------------------------------------------


def _chrome(m: SubmissionModel, title: str, subtitle: str, page: int) -> Slide:
    s = Slide()
    s.add(Text(0.62, 0.30, 10.3, 0.62, [Para(title, 25, bold=True, font="serif")]))
    s.add(Text(0.62, 0.88, 8.75, 0.40, [Para(subtitle, 12, color="#2a2a2a", max_lines=1)]))
    s.add(Rect(11.27, 0.50, 1.40, 0.36, fill=DARK, radius=0.18))
    s.add(Text(11.27, 0.50, 1.40, 0.36, [Para("DRAFT", 10.5, bold=True, color="#ffffff", align="center")],
               valign="middle"))
    s.add(Text(9.3, 0.88, 3.4, 0.3, [Para(DRAFT_NOTE, 7, italic=True, color=GREY_TXT, align="right")]))
    s.add(Text(0.62, 6.92, 9.0, 0.3, [Para(f"Future Force: The Autonomous Warfare Challenge · CONOPS · "
                                           f"{m.team} · {DRAFT_NOTE}", 8.5, color="#2a2a2a")]))
    s.add(Text(11.9, 6.92, 0.8, 0.3, [Para(str(page), 9, align="right")]))
    return s


def _panel(s: Slide, x: float, y: float, w: float, h: float, heading: str) -> float:
    s.add(Rect(x, y, w, h, fill=PANEL, line="#e6e1d8", lw=0.75, radius=0.08))
    s.add(Text(x + 0.18, y + 0.14, w - 0.3, 0.3, [Para(heading.upper(), 10, bold=True, color=BROWN)]))
    return y + 0.50


def _money(v: float) -> str:
    return f"${v / 1e9:.2f} B" if v >= 1e9 else f"${v / 1e6:.0f} M"


# --------------------------------------------------------------------------------------
# Cover sheet
# --------------------------------------------------------------------------------------


def cover_slide(m: SubmissionModel) -> Slide:
    s = _chrome(m, "Cover sheet", "Identifies the team and states the concept in one line.", 1)
    x0, y0, w, h = 0.55, 1.45, 8.25, 4.95
    s.add(Rect(x0, y0, w, h, fill=None, line="#8a8a8a", lw=1.0, dash=True, radius=0.08))
    s.add(Text(x0 + 0.22, y0 + 0.18, w - 0.4, 0.3,
               [Para("FUTURE FORCE: THE AUTONOMOUS WARFARE CHALLENGE · 2026", 10.5, bold=True, color=BROWN)]))
    title = Para(m.design_title, 26, bold=True, font="serif", max_lines=2)
    th = text_height([title], w - 0.5)
    s.add(Text(x0 + 0.22, y0 + 0.52, w - 0.4, th + 0.1, [title]))
    summ = Para(m.one_line, 11.5, color="#2a2a2a", max_lines=4)
    sh = text_height([summ], w - 0.5)
    s.add(Text(x0 + 0.22, y0 + 0.62 + th, w - 0.4, sh + 0.1, [summ]))
    ydiv = y0 + 0.78 + th + sh
    s.add(Line(x0 + 0.25, ydiv, x0 + w - 0.25, ydiv, color="#c8c4b6", lw=2.0))
    fields = [
        ("TEAM NAME", m.team, "UNIVERSITY", "[University]"),
        ("FACULTY ADVISOR", "[Name]", "POINT OF CONTACT", "[Name and email]"),
        ("TEAM MEMBERS AND ROLES", "[Name, role] · [Name, role] · [Name, role]", None, None),
        ("SUBMISSION DATE", m.date.strftime("%d %B %Y").lstrip("0"), "SCENARIO VERSION",
         "Official package · from 18 Nov 2026"),
    ]
    yy = ydiv + 0.12
    step = min(0.56, (y0 + h - 0.15 - yy) / len(fields))
    for a, av, b, bv in fields:
        s.add(Text(x0 + 0.22, yy, 3.6, 0.24, [Para(a, 9, bold=True, color=BROWN)]))
        s.add(Text(x0 + 0.22, yy + 0.22, 3.9 if b else 7.6, 0.28, [Para(av, 11, max_lines=1)]))
        if b:
            s.add(Text(x0 + 4.25, yy, 3.6, 0.24, [Para(b, 9, bold=True, color=BROWN)]))
            s.add(Text(x0 + 4.25, yy + 0.22, 3.8, 0.28, [Para(bv, 11, max_lines=1)]))
        yy += step
    # right panel: force at a glance
    px, pw = 9.05, 3.62
    yy = _panel(s, px, 1.45, pw, 4.95, "Force at a glance")
    st = m.stats
    lines = [
        ("Design", f"{m.design_id}"),
        ("Elements", f"{st['elements']} elements in {len(m.groups)} groups, {st['c2_nodes']} C2 nodes"),
        ("Platforms", f"{st['platforms']} ({st['crewed']} crewed, {st['uncrewed']} uncrewed, "
                      f"{st['autonomous']} autonomous incl. munitions)"),
        ("People", f"about {st['personnel']} crew and staff (catalog crews)"),
        ("Cost", f"{_money(st['cost_usd'])} of {_money(st['budget_cap_usd'])} cap (notional catalog costs)"
         if st["budget_cap_usd"] else _money(st["cost_usd"])),
        ("Decisions", f"{st['decisions']} decision points; {st['who']['Human']} human, "
                      f"{st['who']['Human on the loop']} human on the loop, {st['who']['Autonomy']} autonomy"),
        ("Scenario", m.scenario_name),
    ]
    for k, v in lines:
        paras = [Para(k.upper(), 8, bold=True, color=BROWN), Para(v, 10, space_after=4)]
        hh = text_height(paras, pw - 0.4)
        s.add(Text(px + 0.18, yy, pw - 0.3, hh + 0.05, paras))
        yy += hh + 0.06
    s.notes = (f"Cover sheet. Concept: {m.one_line} Team fields in brackets are placeholders for the team. "
               f"{DRAFT_NOTE}.")
    return s


# --------------------------------------------------------------------------------------
# Slide 1: force design
# --------------------------------------------------------------------------------------


def _unit_box(s: Slide, u: Any, x: float, y: float, w: float, h: float, size: float = 6.4) -> None:
    fill, txt = KIND_FILL[u.kind], KIND_TEXT[u.kind]
    line = BROWN if u.kind == "uncrewed" else None
    s.add(Rect(x, y, w, h, fill=fill, line=line, lw=0.75, radius=0.04))
    tags = [t for t in (u.cp, u.relationship if u.relationship in ("DS", "GS") else "", u.tag) if t]
    qty = f"{u.quantity} \u00d7 " if not u.is_c2 else ""
    nl = max(1, int((h - 0.03) / (size * 1.18 / 72.0)))
    cls = re.search(r"\(([^()]*-class)[^()]*\)", u.platform)
    abbr = u.abbr[:1].upper() + u.abbr[1:]
    plat = u.platform if (u.is_c2 or not cls) else f"{abbr} ({cls.group(1)})"
    if not u.is_c2 and text_width(f"{qty}{plat}", size, bold=True) > (w - 0.1) * (2 if nl >= 3 else 1):
        plat = abbr
    head = Para(f"{qty}{plat}", size, bold=True, color=txt, max_lines=1 if nl < 3 else 2)
    # tags first so truncation only ever shortens the name
    sub = Para((" \u00b7 ".join(tags) + " \u00b7 " if tags else "") + u.name, size - 0.3, color=txt,
               max_lines=max(1, nl - (1 if nl < 3 else 2)) if nl > 1 else 1)
    paras = [head, sub] if nl > 1 else [Para(f"{qty}{abbr} \u00b7 {u.name}", size, bold=True, color=txt, max_lines=1)]
    s.add(Text(x + 0.03, y, w - 0.05, h, paras, valign="middle", pad=0.02))


def force_slide(m: SubmissionModel) -> Slide:
    st = m.stats
    s = _chrome(m, "Slide 1 · Force design",
                f"{st['platforms']} platforms and about {st['personnel']} people: who is in the force, how it is "
                "organized, and who commands what.", 2)
    fx, fy, fw, fh = 0.55, 1.42, 12.23, 4.90
    s.add(Rect(fx, fy, fw, fh, fill=None, line="#8a8a8a", lw=1.0, dash=True, radius=0.08))
    hq = next((g for g in m.groups if g.key == "hq"), None)
    cols = [g for g in m.groups if g.key not in ("hq", "enablers")]
    en = next((g for g in m.groups if g.key == "enablers"), None)
    # HQ box
    hx, hy, hw, hh = 6.665 - 2.4, 1.50, 4.8, 0.50
    s.add(Rect(hx, hy, hw, hh, fill=GROUPS["hq"][2], radius=0.06))
    hq_names = " · ".join(u.name for u in (hq.units if hq else []))
    s.add(Text(hx, hy, hw, hh, [Para("Force commander and headquarters", 10.5, bold=True, color="#ffffff",
                                     align="center"),
                                Para(f"{hq_names} · {hq.crew if hq else 0} staff", 7.2, color="#f0f0f0",
                                     align="center", max_lines=1)], valign="middle"))
    # columns
    left, right, gap = 0.85, 12.62, 0.12
    k = max(1, len(cols))
    cw = (right - left - (k - 1) * gap) / k
    bus_y, head_y, head_h = 2.08, 2.16, 0.44
    sub_top, sub_bot = 2.66, 5.34
    centers = [left + i * (cw + gap) + cw / 2 for i in range(k)]
    s.add(Line(6.665, hy + hh, 6.665, bus_y, color=CONNECTOR, lw=1.4))
    if centers:
        s.add(Line(min(centers), bus_y, max(centers), bus_y, color=CONNECTOR, lw=1.4))
    for i, g in enumerate(cols):
        cx = left + i * (cw + gap)
        s.add(Line(centers[i], bus_y, centers[i], head_y, color=CONNECTOR, lw=1.4))
        s.add(Rect(cx, head_y, cw, head_h, fill=g.color, radius=0.05))
        s.add(Text(cx, head_y, cw, head_h, [Para(g.name, 8.4, bold=True, color="#ffffff", align="center",
                                                  max_lines=1),
                                             Para(f"{g.platforms} platforms · {g.crew} people", 7,
                                                  color="#ffffff", align="center")], valign="middle", pad=0.02))
        n = len(g.units)
        bgap = 0.04
        bh = min(0.42, (sub_bot - sub_top - (n - 1) * bgap) / max(1, n))
        spine_x = cx + 0.07
        last_mid = sub_top + (n - 1) * (bh + bgap) + bh / 2
        s.add(Line(spine_x, head_y + head_h, spine_x, last_mid, color=CONNECTOR, lw=1.1))
        for j, u in enumerate(g.units):
            by = sub_top + j * (bh + bgap)
            support = u.relationship in ("DS", "GS")
            s.add(Line(spine_x, by + bh / 2, cx + 0.16, by + bh / 2, color=CONNECTOR if not support else BROWN,
                       lw=1.1, dash=support))
            _unit_box(s, u, cx + 0.16, by, cw - 0.16, bh)
    # enablers band
    if en is not None:
        ey, eh = 5.44, 0.80
        s.add(Rect(left, ey, cw, eh, fill=en.color, radius=0.05))
        s.add(Text(left, ey, cw, eh, [Para("Enablers", 8.6, bold=True, color="#ffffff", align="center"),
                                      Para("network, EW, cyber, sustainment", 6.8, color="#ffffff", align="center"),
                                      Para(f"{en.platforms} platforms · {en.crew} people", 6.8, color="#ffffff",
                                           align="center")], valign="middle", pad=0.02))
        # command line from HQ down the left margin
        s.add(Line(hx, hy + hh / 2, 0.70, hy + hh / 2, color=CONNECTOR, lw=1.4))
        s.add(Line(0.70, hy + hh / 2, 0.70, ey + eh / 2, color=CONNECTOR, lw=1.4))
        s.add(Line(0.70, ey + eh / 2, left, ey + eh / 2, color=CONNECTOR, lw=1.4))
        n = len(en.units)
        rows = 2 if n > 1 else 1
        ncol = math.ceil(n / rows)
        ex0 = left + cw + 0.18
        ew = (right - ex0 - (ncol - 1) * 0.08) / max(1, ncol)
        bh = (eh - 0.06) / rows
        mid = ey + eh / 2
        s.add(Line(left + cw, mid, right - 0.02, mid, color=CONNECTOR, lw=1.1))
        for j, u in enumerate(en.units):
            col, row = divmod(j, rows)
            bx = ex0 + col * (ew + 0.08)
            by = ey + row * (bh + 0.06)
            _unit_box(s, u, bx, by, ew, bh)
    # legend
    ly = 6.44
    s.add(Text(0.55, ly - 0.02, 1.4, 0.3, [Para("Legend:", 9, bold=True)]))
    x = 1.35
    for label, kind in (("Crewed", "crewed"), ("Uncrewed (human in / on the loop)", "uncrewed"),
                        ("Autonomous function (pre-delegated, within ROE)", "autonomous")):
        s.add(Rect(x, ly + 0.04, 0.2, 0.2, fill=KIND_FILL[kind], line=BROWN if kind == "uncrewed" else None,
                   radius=0.03))
        tw = text_width(label, 8.5) + 0.12
        s.add(Text(x + 0.24, ly - 0.01, tw + 0.1, 0.3, [Para(label, 8.5)]))
        x += 0.24 + tw + 0.22
    s.add(Line(x, ly + 0.14, x + 0.4, ly + 0.14, color=CONNECTOR, lw=1.4))
    s.add(Text(x + 0.45, ly - 0.01, 0.9, 0.3, [Para("Command", 8.5)]))
    x += 0.45 + text_width("Command", 8.5) + 0.3
    s.add(Line(x, ly + 0.14, x + 0.4, ly + 0.14, color=BROWN, lw=1.2, dash=True))
    lbl = "Support (DS direct / GS general)"
    s.add(Text(x + 0.45, ly - 0.01, text_width(lbl, 8.5) + 0.2, 0.3, [Para(lbl, 8.5)]))
    s.add(Text(0.55, ly + 0.22, 12.2, 0.26, [Para(
        "Tags: MAIN / TAC / ALT = commanding CP; HITL / HOTL / AUTO = human in the loop / human on the loop / "
        "autonomous within constraints. Quantities from the design; platform classes from the simulator catalog "
        "(representative, notional values).", 7.2, color=GREY_TXT, max_lines=1)]))
    s.notes = "Slide 1 elements (same names and colours as the DSM 'Lists' sheet): " + "; ".join(
        f"{g.name}: " + ", ".join(f"{u.quantity} x {u.platform} ({u.name})" for u in g.units) for g in m.groups)
    return s


# --------------------------------------------------------------------------------------
# Slide 2: concept of operations on the terrain
# --------------------------------------------------------------------------------------


_CO_RE = re.compile(r"^[A-Z] (Co|Coy|Company|Trp|Troop|Bty)\b")


def _unit_label(u: Any) -> str:
    base = u.name.split(" - ")[0]
    if _CO_RE.match(base):
        return f"{base.split(' (')[0]}: {u.quantity} {u.abbr}"
    if u.is_c2:
        return u.abbr
    return f"{u.quantity} {u.abbr}"


def _clusters(m: SubmissionModel) -> list[dict]:
    """Group Blue units by position, merge positions within 2.5 km (deterministic order)."""
    x0, x1, y0, y1 = (v * 1000 for v in MAP_BOX_KM)
    pts: dict[tuple, dict] = {}
    for g in m.groups:
        for u in g.units:
            if u.xy is None:
                continue
            x, y = min(max(u.xy[0], x0 + 800), x1 - 800), min(max(u.xy[1], y0 + 800), y1 - 800)
            key = (u.position_id or f"{x:.0f},{y:.0f}")
            c = pts.setdefault(key, {"xy": (x, y), "units": [], "pos": [u.position_id] if u.position_id else []})
            c["units"].append(u)
    clusters: list[dict] = []
    for key in sorted(pts, key=lambda k: (-len(pts[k]["units"]), str(k))):
        c = pts[key]
        for cl in clusters:
            if math.dist(cl["xy"], c["xy"]) < 2500:
                cl["units"].extend(c["units"])
                cl["pos"].extend(c["pos"])
                break
        else:
            clusters.append({"xy": c["xy"], "units": list(c["units"]), "pos": list(c["pos"])})
    camp = None
    try:
        camp_obj = next(o for o in m.scenario.objectives if o.id == m.scenario.camp_objective)
        camp = tuple(camp_obj.pos)
    except (StopIteration, AttributeError):
        pass
    places = {p.id: p for p in m.scenario.named_positions}
    for cl in clusters:
        if camp is not None and math.dist(cl["xy"], camp) < 2500:
            cl["title"] = "Camp Oland and Port (K2)"
        else:
            pos = [p for p in cl["pos"] if p in places]
            if pos:
                main = max(sorted(set(pos)), key=pos.count)
                nm = places[main].name
                cl["title"] = nm.split(" (")[0] if places[main].kind in ("battle_position", "observation_post",
                                                                          "obstacle_site", "firing_point") else nm
            else:
                cl["title"] = ""
    return clusters


def _label_lines(cl: dict, groups: list) -> list[tuple[str, str]]:
    """(text, colour) lines for a Blue position label: title, then one line per group (<= 4 lines)."""
    lines: list[tuple[str, str]] = []
    present = [g for g in groups if any(u.group == g.key for u in cl["units"])]
    single = len(present) == 1
    for g in present:
        us = [u for u in cl["units"] if u.group == g.key]
        txt = ", ".join(_unit_label(u) for u in us)
        if len(txt) > 34:
            cut = txt[:32].rsplit(", ", 1)[0]
            rest = len(us) - cut.count(", ") - 1
            txt = cut + (f" +{rest}" if rest > 0 else "")
        lines.append((txt if single else f"{g.short}: {txt}", g.color))
    if len(lines) > 6:
        extra = len(lines) - 5
        lines = lines[:5] + [(f"+ {extra} more groups (see Slide 1)", "#444444")]
    return lines


class _Placer:
    """Greedy, deterministic label placement around anchors (display-space overlap test)."""

    def __init__(self, ax, renderer, W: float, H: float):
        self.ax, self.r, self.W, self.H = ax, renderer, W, H
        self.occ: list[tuple[float, float, float, float]] = []

    def block(self, bb: tuple[float, float, float, float]) -> None:
        self.occ.append(bb)

    def _cost(self, bb) -> float:
        out = 0.0
        if bb[0] < 2 or bb[1] < 2 or bb[2] > self.W - 2 or bb[3] > self.H - 2:
            out += 1e7
        for o in self.occ:
            dx = min(bb[2], o[2]) - max(bb[0], o[0])
            dy = min(bb[3], o[3]) - max(bb[1], o[1])
            if dx > 0 and dy > 0:
                out += dx * dy
        return out

    def place(self, make_box, anchor, bbox_kw: dict, arrow_kw: dict | None, dists=(10, 20, 32, 46, 62, 80, 100),
              angles=(45, 135, -45, -135, 0, 180, 90, -90, 20, 160, -20, -160, 65, 115, -65, -115)):
        from matplotlib.offsetbox import AnnotationBbox

        best = None
        for dist in dists:
            for ang in angles:
                dx, dy = dist * math.cos(math.radians(ang)), dist * math.sin(math.radians(ang))
                ab = AnnotationBbox(make_box(), anchor, xybox=(dx, dy), boxcoords="offset points",
                                    box_alignment=(0.0 if dx > 1 else (1.0 if dx < -1 else 0.5),
                                                   0.0 if dy > 1 else (1.0 if dy < -1 else 0.5)),
                                    bboxprops=bbox_kw, arrowprops=arrow_kw, zorder=15, annotation_clip=False)
                self.ax.add_artist(ab)
                ab.update_positions(self.r)
                b = ab.patch.get_window_extent(self.r)
                bb = (b.x0 - 1, b.y0 - 1, b.x1 + 1, b.y1 + 1)
                cost = self._cost(bb)
                if best is None or cost < best[0]:
                    if best is not None:
                        best[1].remove()
                    best = (cost, ab, bb)
                else:
                    ab.remove()
                if cost == 0:
                    self.occ.append(bb)
                    return ab
        self.occ.append(best[2])
        return best[1]


def render_map(m: SubmissionModel, path: str | Path, w_in: float, h_in: float, dpi: int = 300) -> Path:
    """Concept map on the official package map (p-10), georeferenced; returns the PNG path."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.offsetbox import TextArea, VPacker
    from matplotlib.patches import Ellipse, FancyArrowPatch
    from matplotlib.patches import Rectangle as MRect
    from PIL import Image as PILImage

    sc = m.scenario
    x0, x1, y0, y1 = MAP_BOX_KM
    fig = plt.figure(figsize=(w_in, h_in), dpi=dpi)
    ax = fig.add_axes([0, 0, 1, 1])
    lft, t, r, b = MAP_IMG_CROP
    img = PILImage.open(MAP_IMAGE).convert("RGB").crop((lft, t, r, b))
    ext = ((lft - MAP_PX0) * MAP_M_PER_PX / 1000, (r - MAP_PX0) * MAP_M_PER_PX / 1000,
           (MAP_PY0 - b) * MAP_M_PER_PX / 1000, (MAP_PY0 - t) * MAP_M_PER_PX / 1000)
    ax.imshow(img, extent=ext, origin="upper", interpolation="lanczos", zorder=0)
    ax.add_patch(MRect((ext[0], ext[2]), ext[1] - ext[0], ext[3] - ext[2], facecolor="white", alpha=0.30, zorder=1))
    ax.set_xlim(x0, x1)
    ax.set_ylim(y0, y1)
    ax.set_aspect("auto")
    ax.axis("off")
    fs = 6.6
    font = "Arial"
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    W, H = fig.bbox.width, fig.bbox.height
    placer = _Placer(ax, renderer, W, H)

    def block_text(tx) -> None:
        bb = tx.get_window_extent(renderer)
        placer.block((bb.x0 - 2, bb.y0 - 2, bb.x1 + 2, bb.y1 + 2))

    # phase lines
    for pl in sorted(sc.phase_lines, key=lambda p: p.order):
        xs = [p[0] / 1000 for p in pl.points]
        ys = [p[1] / 1000 for p in pl.points]
        ax.plot(xs, ys, color="#111111", lw=1.0, ls=(0, (6, 3)), zorder=3)
    # REDFOR avenues
    coa_split: dict[str, float] = {}
    main_axis = None
    try:
        from sim.core.catalog import get_coas

        coa = get_coas(sc).get(sc.standard_coa)
        if coa is not None:
            coa_split, main_axis = dict(coa.force_split), coa.main_axis
    except Exception:  # noqa: BLE001 - COA only styles the arrows
        pass
    route_labels = []
    for rt in sc.routes:
        if "not in the package" in (rt.description or ""):
            continue
        xs = [p[0] / 1000 for p in rt.points]
        ys = [p[1] / 1000 for p in rt.points]
        if rt.id == main_axis:
            lw, ls, a = 3.2, "solid", 0.95
        elif rt.id in coa_split:
            lw, ls, a = 2.0, "solid", 0.9
        elif rt.kind == "sea":
            lw, ls, a = 1.6, (0, (2, 2)), 0.9
        else:
            lw, ls, a = 1.3, (0, (5, 3)), 0.85
        ax.plot(xs[:-1], ys[:-1], color="#c8102e", lw=lw, ls=ls, alpha=a, zorder=4, solid_capstyle="round")
        ax.add_patch(FancyArrowPatch((xs[-2], ys[-2]), (xs[-1], ys[-1]), arrowstyle="-|>", mutation_scale=8 + lw * 2,
                                     color="#c8102e", lw=lw, alpha=a, zorder=4))
        nm = rt.name.replace(" - Red ", " — REDFOR ").replace("Red main effort", "REDFOR main effort")
        inside = [(px, py) for px, py in zip(xs, ys) if x0 + 1 < px < x1 - 1 and y0 + 1 < py < y1 - 1]
        if inside:
            route_labels.append((inside[min(1, len(inside) - 1)], nm))
    # DP markers (deterministic de-overlap) are blocked before labels are placed
    placed: list[tuple[float, float]] = []
    r_px = 9.0 * dpi / 72.0  # marker radius in pixels (constant on paper)
    for row in m.rows:
        mx, my = row.marker_xy[0] / 1000, row.marker_xy[1] / 1000
        mx, my = min(max(mx, x0 + 1.5), x1 - 1.5), min(max(my, y0 + 1.5), y1 - 1.5)
        k = 0
        while any(math.dist(ax.transData.transform((mx, my)), ax.transData.transform(p)) < 2.4 * r_px
                  for p in placed) and k < 24:
            ang = (k * 47) % 360
            step = 2.4 * r_px
            px_, py_ = ax.transData.transform((mx, my))
            mx, my = ax.transData.inverted().transform((px_ + step * math.cos(math.radians(ang)),
                                                         py_ + step * math.sin(math.radians(ang))))
            mx, my = min(max(mx, x0 + 1.5), x1 - 1.5), min(max(my, y0 + 1.5), y1 - 1.5)
            k += 1
        placed.append((mx, my))
        row.map_xy = (mx, my)
        cpx, cpy = ax.transData.transform((mx, my))
        placer.block((cpx - 1.3 * r_px, cpy - 1.3 * r_px, cpx + 1.3 * r_px, cpy + 1.3 * r_px))
    # phase-line labels: rightmost free spot along each line (after the DP markers are known)
    for pl in sorted(sc.phase_lines, key=lambda p: p.order):
        yl = pl.points[0][1] / 1000
        tx = None
        for k in range(12):
            xr = x1 - 0.3 - 4.0 * k
            tx = ax.text(xr, yl + 0.2, pl.name, ha="right", fontsize=fs, fontfamily=font, fontweight="bold",
                         color="#111111", zorder=6,
                         bbox=dict(boxstyle="round,pad=0.15", fc="white", ec="none", alpha=0.9))
            bb = tx.get_window_extent(renderer)
            if placer._cost((bb.x0 - 2, bb.y0 - 2, bb.x1 + 2, bb.y1 + 2)) == 0 or k == 11:
                break
            tx.remove()
        block_text(tx)
    # objectives (key terrain)
    for o in sc.objectives:
        if o.id not in ("OBJ_CAMP", "OBJ_AIRPORT", sc.camp_objective):
            continue
        ax.plot([o.pos[0] / 1000], [o.pos[1] / 1000], marker="*", ms=11, color="#ffd23f", mec="#1c1c1c", mew=0.8,
                zorder=8)
    # planned Blue movements
    for row in m.rows:
        for (a0, a1, gkey) in row.arrows:
            ax.add_patch(FancyArrowPatch((a0[0] / 1000, a0[1] / 1000), (a1[0] / 1000, a1[1] / 1000),
                                         arrowstyle="-|>", mutation_scale=10, color=m.group_color(gkey), lw=1.6,
                                         ls=(0, (4, 2)), zorder=9, shrinkA=4, shrinkB=8))
    # Blue position squares (blocked so labels do not hide them)
    clusters = _clusters(m)
    for cl in clusters:
        cx, cy = cl["xy"][0] / 1000, cl["xy"][1] / 1000
        cl["anchor"] = (cx, cy)
        ax.add_patch(MRect((cx - 0.4, cy - 0.4), 0.8, 0.8, facecolor="#2f6db5", edgecolor="white", lw=0.8, zorder=10))
        p = ax.transData.transform((cx, cy))
        placer.block((p[0] - 6, p[1] - 6, p[0] + 6, p[1] + 6))
    # REDFOR avenue labels
    for (pt, nm) in route_labels:
        placer.place(lambda nm=nm: TextArea(nm, textprops=dict(fontsize=fs, color="#8b0000", fontweight="bold",
                                                               fontfamily=font)),
                     pt, dict(boxstyle="round,pad=0.2", fc="white", ec="#c8102e", lw=0.5, alpha=0.92), None,
                     dists=(4, 12, 24, 40))
    # Blue position labels (biggest clusters first)
    for cl in sorted(clusters, key=lambda c: (-len(c["units"]), c["title"])):
        lines = _label_lines(cl, m.groups)

        def make(cl=cl, lines=lines):
            ch = []
            if cl["title"]:
                ch.append(TextArea(cl["title"], textprops=dict(fontsize=fs, fontweight="bold", color="#111111",
                                                               fontfamily=font)))
            ch += [TextArea(t, textprops=dict(fontsize=fs, color=c, fontweight="bold", fontfamily=font))
                   for t, c in lines]
            return VPacker(children=ch, align="left", pad=0, sep=0.5)

        placer.place(make, cl["anchor"], dict(boxstyle="round,pad=0.25", fc="white", ec="#9aa5b1", lw=0.5,
                                              alpha=0.93), dict(arrowstyle="-", color="#2f6db5", lw=0.7))
    # DP markers on top
    for row in m.rows:
        mx, my = row.map_xy
        ring = GOLD_LINE if row.required else "#ffffff"
        cpx, cpy = ax.transData.transform((mx, my))
        rx = ax.transData.inverted().transform((cpx + r_px, cpy))[0] - mx
        ry = ax.transData.inverted().transform((cpx, cpy + r_px))[1] - my
        ax.add_patch(Ellipse((mx, my), 2 * rx, 2 * ry, facecolor=WHO_FILL[row.who], edgecolor=ring,
                             lw=2.2 if row.required else 1.0, zorder=20))
        ax.text(mx, my, str(row.dp_no), ha="center", va="center_baseline", fontsize=8.5, fontweight="bold",
                fontfamily=font, color=WHO_TEXT[row.who], zorder=21)
    # scale bar + north arrow + source line
    sx, sy = x1 - 11.5, y0 + 1.0
    ax.plot([sx, sx + 10], [sy, sy], color="#111111", lw=2.5, zorder=12, solid_capstyle="butt")
    ax.text(sx + 5, sy + 0.4, "10 km (scale assumed: 86 m per map pixel)", ha="center", fontsize=5.6, fontfamily=font,
            zorder=12, bbox=dict(boxstyle="round,pad=0.1", fc="white", ec="none", alpha=0.85))
    ax.annotate("N", xy=(x1 - 1.2, y1 - 0.8), xytext=(x1 - 1.2, y1 - 3.2), ha="center", fontsize=8, fontweight="bold",
                arrowprops=dict(arrowstyle="-|>", color="#111111", lw=1.2), zorder=12)
    ax.text(x0 + 0.3, y0 + 0.3, "Base map: Scenario Package p.10 (Enemy SITTEMP; REDFOR symbols as published)",
            fontsize=5.4, fontfamily=font, color="#111111", zorder=12,
            bbox=dict(boxstyle="round,pad=0.1", fc="white", ec="none", alpha=0.85))
    out = Path(path)
    fig.savefig(out, dpi=dpi)
    plt.close(fig)
    return out


def concept_slide(m: SubmissionModel, map_png: str | Path) -> Slide:
    s = _chrome(m, "Slide 2 · Concept of operations",
                "The concept drawn on the official scenario terrain: positions, movements, phases and decision points.", 3)
    mx, my, mw, mh = 0.55, 1.42, 8.45, 4.70
    s.add(Image(mx, my, mw, mh, str(map_png)))
    s.add(Rect(mx, my, mw, mh, fill=None, line="#8a8a8a", lw=1.0, radius=0.0))
    # timeline strip
    ty = 6.22
    s.add(Rect(mx, ty, mw, 0.48, fill=None, line="#d8d2c4", lw=0.8, dash=True, radius=0.06))
    s.add(Text(mx + 0.12, ty, 0.9, 0.48, [Para("Timeline:", 9, bold=True)], valign="middle"))
    x = mx + 0.98
    pw = (mw - 1.1 - 2 * 0.32) / 3
    for i, ph in enumerate(m.phases):
        s.add(Rect(x, ty + 0.08, pw, 0.32, fill=TAN, radius=0.16))
        s.add(Text(x, ty + 0.08, pw, 0.32, [Para(f"Phase {ph.no} · {ph.short or ph.start}", 7.6, align="center",
                                                  max_lines=1)], valign="middle", pad=0.04))
        x += pw
        if i < len(m.phases) - 1:
            s.add(Line(x + 0.05, ty + 0.24, x + 0.27, ty + 0.24, color="#b8b0a0", lw=3.0, arrow=True))
            x += 0.32
    # side panel: phases + key
    px, pw2 = 9.2, 3.58
    yy = _panel(s, px, 1.42, pw2, 5.28, "Concept in three phases")
    for ph in m.phases:
        paras = [Para(f"PHASE {ph.no} · {ph.name}", 8.6, bold=True, color=DARK),
                 Para(ph.start, 7.4, italic=True, color=BROWN),
                 Para(ph.summary, 7.4, color="#2a2a2a", space_after=3, max_lines=4)]
        hh = text_height(paras, pw2 - 0.36)
        s.add(Text(px + 0.16, yy, pw2 - 0.28, hh + 0.04, paras, pad=0.02))
        yy += hh + 0.04
    s.add(Text(px + 0.16, yy + 0.02, pw2 - 0.3, 0.26, [Para("MAP KEY", 8.6, bold=True, color=BROWN)], pad=0.02))
    yy += 0.28
    # group colours in two columns
    gs = [g for g in m.groups]
    half = math.ceil(len(gs) / 2)
    for i, g in enumerate(gs):
        col, row = divmod(i, half)
        gx = px + 0.18 + col * 1.70
        gy = yy + row * 0.17
        s.add(Rect(gx, gy + 0.03, 0.13, 0.13, fill=g.color, radius=0.02))
        s.add(Text(gx + 0.16, gy - 0.01, 1.55, 0.2, [Para(g.short if g.key != "hq" else "HQ / CPs", 7.2,
                                                           max_lines=1)], pad=0.01))
    yy += half * 0.17 + 0.03
    key = [("line", "#c8102e", 3.0, False, "REDFOR main effort / supporting effort"),
           ("line", "#c8102e", 1.3, True, "Other avenue (valley; littoral dotted)"),
           ("line", DARK, 1.0, True, "Phase line (PL)"),
           ("arrow", "#7b4fa0", 1.6, True, "Planned Blue movement (from a DP)")]
    for kind, col, lw, dash, label in key:
        s.add(Line(px + 0.18, yy + 0.1, px + 0.55, yy + 0.1, color=col, lw=lw, dash=dash, arrow=(kind == "arrow")))
        s.add(Text(px + 0.6, yy - 0.01, pw2 - 0.75, 0.22, [Para(label, 7.2, max_lines=1)], pad=0.01))
        yy += 0.18
    x = px + 0.18
    for who in ("Human", "Human on the loop", "Autonomy"):
        s.add(Dot(x + 0.08, yy + 0.11, 0.08, WHO_FILL[who], "", line=None))
        lbl = {"Human on the loop": "On the loop"}.get(who, who)
        s.add(Text(x + 0.19, yy - 0.0, 0.95, 0.22, [Para(lbl, 7.2, max_lines=1)], pad=0.01))
        x += 0.22 + text_width(lbl, 7.2) + 0.18
    yy += 0.21
    s.add(Dot(px + 0.26, yy + 0.11, 0.08, "#ffffff", "", line=GOLD_LINE, lw=2.0))
    s.add(Text(px + 0.4, yy - 0.0, pw2 - 0.5, 0.22, [Para("DP marker: number = DSM DP #, gold ring = required",
                                                         7.2, max_lines=1)], pad=0.01))
    yy += 0.21
    s.add(Dot(px + 0.26, yy + 0.11, 0.07, "#ffd23f", "", line=DARK, lw=0.75))
    s.add(Text(px + 0.4, yy, pw2 - 0.5, 0.22, [Para("Key terrain: Camp Oland / Port (K2), Oland Airport (K1)",
                                                    7.2, max_lines=1)], pad=0.01))
    s.notes = ("Slide 2 DP markers: " + "; ".join(f"{r.dp_no} = {r.name} [{r.who}]" for r in m.rows) +
               ". Phases: " + " ".join(f"Phase {p.no} {p.name} ({p.start}): {p.summary}" for p in m.phases) +
               f" {DRAFT_NOTE}.")
    return s


# --------------------------------------------------------------------------------------
# Slide 3: decision index
# --------------------------------------------------------------------------------------


def decision_slide(m: SubmissionModel) -> Slide:
    s = _chrome(m, "Slide 3 · Decision support",
                "A decision index on the slide, with the full decision support matrix in the Excel workbook.", 4)
    rows = m.rows
    per_col = max(6, math.ceil(len(rows) / 2))
    cw, rh, gapy = 4.15, 0.40 if per_col <= 6 else 0.36, 0.08 if per_col <= 6 else 0.06
    for i, r in enumerate(rows):
        col, k = divmod(i, per_col)
        x = 0.55 + col * (cw + 0.15)
        y = 1.48 + k * (rh + gapy)
        s.add(Rect(x, y, cw, rh, fill="#ffffff", line=GOLD_LINE if r.required else "#e3ded3",
                   lw=1.6 if r.required else 0.8, radius=0.05))
        s.add(Dot(x + 0.22, y + rh / 2, 0.13, WHO_FILL[r.who], str(r.dp_no), WHO_TEXT[r.who], size=9))
        pill_w = 1.18
        s.add(Text(x + 0.42, y, cw - 0.45 - pill_w - 0.1, rh,
                   [Para(r.name, 9.2, bold=r.required, max_lines=2)], valign="middle", pad=0.02))
        s.add(Rect(x + cw - pill_w - 0.08, y + 0.06, pill_w, rh - 0.12, fill=TAN, radius=(rh - 0.12) / 2))
        s.add(Text(x + cw - pill_w - 0.08, y + 0.06, pill_w, rh - 0.12, [Para(r.who, 7.8, align="center")],
                   valign="middle", pad=0.01))
    by = 1.48 + per_col * (rh + gapy) + 0.06
    s.add(Rect(0.55, by, 8.45, 0.62, fill="#ffffff", line=GOLD_LINE, lw=1.4, radius=0.06))
    s.add(Rect(0.68, by + 0.09, 0.46, 0.44, fill=BROWN, radius=0.04))
    s.add(Text(0.68, by + 0.09, 0.46, 0.44, [Para("XLSX", 8.5, bold=True, color="#ffffff", align="center")],
               valign="middle", pad=0.0))
    s.add(Text(1.25, by + 0.04, 7.6, 0.56, [Para(f"Full detail in the workbook: {m.dsm_filename}", 10, bold=True),
                                            Para("If / And / Then, who decides, fallback, and delays for every DP #. "
                                                 "Rows marked PROPOSED are for the team to confirm.", 8.4)],
               valign="middle"))
    ly = by + 0.75
    x = 0.55
    s.add(Rect(x, ly + 0.03, 0.2, 0.2, fill="#ffffff", line=GOLD_LINE, lw=1.4, radius=0.03))
    s.add(Text(x + 0.24, ly - 0.01, 1.5, 0.28, [Para("Required decision", 8.5)]))
    x += 0.24 + text_width("Required decision", 8.5) + 0.25
    for who in ("Human", "Human on the loop", "Autonomy"):
        s.add(Rect(x, ly + 0.03, 0.2, 0.2, fill=WHO_FILL[who], radius=0.03))
        s.add(Text(x + 0.24, ly - 0.01, 1.4, 0.28, [Para(who, 8.5)]))
        x += 0.24 + text_width(who, 8.5) + 0.25
    s.add(Text(x, ly - 0.01, 3.0, 0.28, [Para("· DP # matches the Slide 2 marker", 8.5)]))
    # side panel: who decides
    px, pw = 9.2, 3.58
    yy = _panel(s, px, 1.42, pw, 5.28, "Who decides")
    who = m.stats["who"]
    expl = [
        ("Human", f"{who['Human']} decisions", "A commander or staff officer decides; orders travel over the network. "
         "If the CP is cut off, subordinates execute the default after twice the decision time."),
        ("Human on the loop", f"{who['Human on the loop']} decisions", "The rule is pre-delegated by the commander; "
         "the systems act at machine speed and the commander can veto or reverse."),
        ("Autonomy", f"{who['Autonomy']} decisions", "A system acts on its own within ROE and its assigned area; "
         "lethal autonomy only in the rural engagement area."),
    ]
    for w_, cnt, txt in expl:
        s.add(Dot(px + 0.28, yy + 0.12, 0.09, WHO_FILL[w_]))
        paras = [Para(f"{w_} · {cnt.replace('1 decisions', '1 decision')}", 9, bold=True), Para(txt, 8, color="#2a2a2a", space_after=4)]
        hh = text_height(paras, pw - 0.62)
        s.add(Text(px + 0.44, yy, pw - 0.56, hh + 0.05, paras, pad=0.02))
        yy += hh + 0.1
    req = [r for r in rows if r.required]
    paras = [Para("REQUIRED DECISIONS", 8.6, bold=True, color=BROWN)] + [
        Para(f"{r.dp_no}. {r.name}" + (" (proposed)" if r.proposed else ""), 8.2) for r in req]
    prop = [r for r in rows if r.proposed]
    if prop:
        paras.append(Para(f"{len(prop)} row(s) are PROPOSED from the design (not simulator decision points): "
                          + ", ".join(str(r.dp_no) for r in prop) + ".", 7.6, italic=True, color=GREY_TXT))
    s.add(Text(px + 0.16, yy + 0.05, pw - 0.3, text_height(paras, pw - 0.36) + 0.1, paras, pad=0.02))
    s.notes = "Slide 3 decision index (same as the DSM 'Slide 3 Index' sheet): " + "; ".join(
        f"{r.dp_no} {r.name} - {r.who}{' - Required' if r.required else ''}" for r in rows)
    return s
