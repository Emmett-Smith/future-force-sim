"""Tiny two-backend slide drawing kit used by the CONOPS export.

A slide is a list of primitives in slide inches (16:9, 13.333 x 7.5 in, origin top-left):
``Rect``, ``Text``, ``Line``, ``Dot`` (circle with a label) and ``Image``. The same list is
rendered (a) as native, editable python-pptx shapes and (b) as a matplotlib PNG, so the deck and
the PNGs always match. Text is wrapped once with real font metrics (matplotlib TextToPath) and the
explicit line breaks are written to both backends.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

SLIDE_W, SLIDE_H = 13.333, 7.5
FAMILY = {"sans": "Arial", "serif": "Times New Roman"}
LINE_SPACING = 1.18


# --------------------------------------------------------------------------------------
# Primitives
# --------------------------------------------------------------------------------------


@dataclass
class Para:
    text: str
    size: float = 10.0
    bold: bool = False
    italic: bool = False
    color: str = "#1c1c1c"
    font: str = "sans"
    align: str = "left"  # left | center | right
    space_after: float = 0.0  # points
    max_lines: int | None = None


@dataclass
class Rect:
    x: float
    y: float
    w: float
    h: float
    fill: str | None = None
    line: str | None = None
    lw: float = 0.75  # points
    dash: bool = False
    radius: float = 0.0  # inches


@dataclass
class Text:
    x: float
    y: float
    w: float
    h: float
    paras: list[Para]
    valign: str = "top"  # top | middle | bottom
    pad: float = 0.03  # inches


@dataclass
class Line:
    x1: float
    y1: float
    x2: float
    y2: float
    color: str = "#b8bbba"
    lw: float = 1.25
    dash: bool = False
    arrow: bool = False


@dataclass
class Dot:
    cx: float
    cy: float
    r: float
    fill: str
    label: str = ""
    label_color: str = "#ffffff"
    size: float = 9.0
    line: str | None = None
    lw: float = 0.0


@dataclass
class Image:
    x: float
    y: float
    w: float
    h: float
    path: str


@dataclass
class Slide:
    shapes: list = field(default_factory=list)
    notes: str = ""
    bg: str = "#f5f3ef"

    def add(self, *s) -> None:
        self.shapes.extend(s)


# --------------------------------------------------------------------------------------
# Text metrics
# --------------------------------------------------------------------------------------


@lru_cache(maxsize=64)
def _fp(font: str, size: float, bold: bool, italic: bool):
    from matplotlib.font_manager import FontProperties

    return FontProperties(family=FAMILY.get(font, font), weight="bold" if bold else "normal",
                          style="italic" if italic else "normal", size=size)


@lru_cache(maxsize=1)
def _t2p():
    from matplotlib.textpath import TextToPath

    return TextToPath()


@lru_cache(maxsize=20000)
def text_width(s: str, size: float, bold: bool = False, italic: bool = False, font: str = "sans") -> float:
    """Width of ``s`` in inches."""
    if not s:
        return 0.0
    w, _h, _d = _t2p().get_text_width_height_descent(s, _fp(font, size, bold, italic), ismath=False)
    return w / 72.0


def wrap(p: Para, width: float) -> list[str]:
    """Greedy word wrap of a paragraph to ``width`` inches (honours explicit newlines and max_lines)."""
    width = width * 0.97  # safety margin so PowerPoint does not re-wrap our explicit lines
    out: list[str] = []
    for chunk in p.text.split("\n"):
        words = chunk.split(" ")
        cur = ""
        for wd in words:
            cand = wd if not cur else cur + " " + wd
            if text_width(cand, p.size, p.bold, p.italic, p.font) <= width or not cur:
                cur = cand
            else:
                out.append(cur)
                cur = wd
        out.append(cur)
    if p.max_lines and len(out) > p.max_lines:
        out = out[: p.max_lines]
        last = out[-1]
        while last and text_width(last + "…", p.size, p.bold, p.italic, p.font) > width:
            last = last[:-1]
        out[-1] = last.rstrip(" ,;·-") + "…"
    return out


def line_h(size: float) -> float:
    return size * LINE_SPACING / 72.0


def para_height(p: Para, width: float) -> float:
    return len(wrap(p, width)) * line_h(p.size) + p.space_after / 72.0


def text_height(paras: list[Para], width: float) -> float:
    return sum(para_height(p, width) for p in paras)


# --------------------------------------------------------------------------------------
# matplotlib backend
# --------------------------------------------------------------------------------------


def render_png(slide: Slide, path: str | Path, dpi: int = 192) -> Path:
    """Render a slide to PNG (dpi 192 -> 2560 x 1440 px, i.e. 2x a 1280 x 720 slide)."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Circle, FancyArrowPatch, FancyBboxPatch
    from matplotlib.patches import Rectangle as MRect
    from PIL import Image as PILImage

    fig = plt.figure(figsize=(SLIDE_W, SLIDE_H), dpi=dpi)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, SLIDE_W)
    ax.set_ylim(SLIDE_H, 0)
    ax.axis("off")
    ax.add_patch(MRect((0, 0), SLIDE_W, SLIDE_H, facecolor=slide.bg, edgecolor="none", zorder=0))
    z = 1
    for s in slide.shapes:
        z += 1
        if isinstance(s, Rect):
            ls = (0, (4, 3)) if s.dash else "solid"
            kw = dict(facecolor=s.fill or "none", edgecolor=s.line or "none", linewidth=s.lw if s.line else 0,
                      linestyle=ls, zorder=z)
            if s.radius > 0:
                ax.add_patch(FancyBboxPatch((s.x, s.y), s.w, s.h, boxstyle=f"round,pad=0,rounding_size={s.radius}",
                                            mutation_aspect=1, **kw))
            else:
                ax.add_patch(MRect((s.x, s.y), s.w, s.h, **kw))
        elif isinstance(s, Line):
            ls = (0, (4, 3)) if s.dash else "solid"
            if s.arrow:
                ax.add_patch(FancyArrowPatch((s.x1, s.y1), (s.x2, s.y2), arrowstyle="-|>", mutation_scale=9,
                                             color=s.color, linewidth=s.lw, linestyle=ls, zorder=z))
            else:
                ax.plot([s.x1, s.x2], [s.y1, s.y2], color=s.color, linewidth=s.lw, linestyle=ls, zorder=z,
                        solid_capstyle="butt")
        elif isinstance(s, Dot):
            ax.add_patch(Circle((s.cx, s.cy), s.r, facecolor=s.fill, edgecolor=s.line or "none",
                                linewidth=s.lw if s.line else 0, zorder=z))
            if s.label:
                ax.text(s.cx, s.cy, s.label, ha="center", va="center_baseline", fontsize=s.size,
                        fontfamily=FAMILY["sans"], fontweight="bold", color=s.label_color, zorder=z + 1,
                        parse_math=False)
        elif isinstance(s, Image):
            im = PILImage.open(s.path)
            ax.imshow(im, extent=(s.x, s.x + s.w, s.y + s.h, s.y), zorder=z, interpolation="lanczos")
            ax.set_xlim(0, SLIDE_W)
            ax.set_ylim(SLIDE_H, 0)
        elif isinstance(s, Text):
            _draw_text(ax, s, z)
    out = Path(path)
    fig.savefig(out, dpi=dpi)
    plt.close(fig)
    return out


def _draw_text(ax, t: Text, z: int) -> None:
    width = t.w - 2 * t.pad
    total = text_height(t.paras, width)
    if t.valign == "middle":
        y = t.y + (t.h - total) / 2.0
    elif t.valign == "bottom":
        y = t.y + t.h - t.pad - total
    else:
        y = t.y + t.pad
    for p in t.paras:
        lh = line_h(p.size)
        for ln in wrap(p, width):
            if p.align == "center":
                x, ha = t.x + t.w / 2.0, "center"
            elif p.align == "right":
                x, ha = t.x + t.w - t.pad, "right"
            else:
                x, ha = t.x + t.pad, "left"
            # baseline at ~80% of the line box
            ax.text(x, y + lh * 0.80, ln, ha=ha, va="baseline", fontsize=p.size, fontfamily=FAMILY.get(p.font, p.font),
                    fontweight="bold" if p.bold else "normal", fontstyle="italic" if p.italic else "normal",
                    color=p.color, zorder=z, parse_math=False)
            y += lh
        y += p.space_after / 72.0


# --------------------------------------------------------------------------------------
# python-pptx backend
# --------------------------------------------------------------------------------------


def _rgb(hexs: str):
    from pptx.dml.color import RGBColor

    return RGBColor.from_string(hexs.lstrip("#").upper())


def _arrow_end(line_shape) -> None:
    from pptx.oxml.ns import qn

    ln = line_shape.line._get_or_add_ln()
    for old in ln.findall(qn("a:tailEnd")):
        ln.remove(old)
    tail = ln.makeelement(qn("a:tailEnd"), {"type": "triangle", "w": "med", "len": "med"})
    ln.append(tail)


def add_to_pptx(prs, slide: Slide) -> None:
    from pptx.enum.dml import MSO_LINE_DASH_STYLE
    from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
    from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
    from pptx.util import Emu, Inches, Pt

    s = prs.slides.add_slide(prs.slide_layouts[6])  # blank
    bg = s.background.fill
    bg.solid()
    bg.fore_color.rgb = _rgb(slide.bg)
    shapes = s.shapes

    def style_line(obj, color, lw, dash):
        if color:
            obj.line.color.rgb = _rgb(color)
            obj.line.width = Pt(lw)
            if dash:
                obj.line.dash_style = MSO_LINE_DASH_STYLE.DASH
        else:
            obj.line.fill.background()

    for sh in slide.shapes:
        if isinstance(sh, Rect):
            kind = MSO_SHAPE.ROUNDED_RECTANGLE if sh.radius > 0 else MSO_SHAPE.RECTANGLE
            r = shapes.add_shape(kind, Inches(sh.x), Inches(sh.y), Inches(sh.w), Inches(sh.h))
            if sh.radius > 0:
                r.adjustments[0] = min(0.5, sh.radius / max(1e-6, min(sh.w, sh.h)))
            if sh.fill:
                r.fill.solid()
                r.fill.fore_color.rgb = _rgb(sh.fill)
            else:
                r.fill.background()
            style_line(r, sh.line, sh.lw, sh.dash)
            r.shadow.inherit = False
            r.text_frame.text = ""
        elif isinstance(sh, Line):
            c = shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(sh.x1), Inches(sh.y1), Inches(sh.x2), Inches(sh.y2))
            style_line(c, sh.color, sh.lw, sh.dash)
            if sh.arrow:
                _arrow_end(c)
        elif isinstance(sh, Dot):
            d = shapes.add_shape(MSO_SHAPE.OVAL, Inches(sh.cx - sh.r), Inches(sh.cy - sh.r), Inches(2 * sh.r),
                                 Inches(2 * sh.r))
            d.fill.solid()
            d.fill.fore_color.rgb = _rgb(sh.fill)
            style_line(d, sh.line, sh.lw, False)
            d.shadow.inherit = False
            tf = d.text_frame
            tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = Emu(0)
            tf.vertical_anchor = MSO_ANCHOR.MIDDLE
            p = tf.paragraphs[0]
            p.alignment = PP_ALIGN.CENTER
            run = p.add_run()
            run.text = sh.label
            run.font.size = Pt(sh.size)
            run.font.bold = True
            run.font.name = FAMILY["sans"]
            run.font.color.rgb = _rgb(sh.label_color)
        elif isinstance(sh, Image):
            shapes.add_picture(str(sh.path), Inches(sh.x), Inches(sh.y), Inches(sh.w), Inches(sh.h))
        elif isinstance(sh, Text):
            tb = shapes.add_textbox(Inches(sh.x), Inches(sh.y), Inches(sh.w), Inches(sh.h))
            tf = tb.text_frame
            tf.word_wrap = True
            tf.auto_size = None
            m = Inches(sh.pad)
            tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = m
            tf.vertical_anchor = {"top": MSO_ANCHOR.TOP, "middle": MSO_ANCHOR.MIDDLE,
                                  "bottom": MSO_ANCHOR.BOTTOM}[sh.valign]
            width = sh.w - 2 * sh.pad
            for i, p in enumerate(sh.paras):
                para = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
                para.alignment = {"left": PP_ALIGN.LEFT, "center": PP_ALIGN.CENTER, "right": PP_ALIGN.RIGHT}[p.align]
                para.line_spacing = Pt(p.size * LINE_SPACING)
                if p.space_after:
                    para.space_after = Pt(p.space_after)
                lines = wrap(p, width)
                for j, ln in enumerate(lines):
                    if j:
                        para.add_line_break()
                    run = para.add_run()
                    run.text = ln
                    f = run.font
                    f.size = Pt(p.size)
                    f.bold = p.bold
                    f.italic = p.italic
                    f.name = FAMILY.get(p.font, p.font)
                    f.color.rgb = _rgb(p.color)
    if slide.notes:
        s.notes_slide.notes_text_frame.text = slide.notes


def write_pptx(slides: list[Slide], path: str | Path) -> Path:
    from pptx import Presentation
    from pptx.util import Inches

    prs = Presentation()
    prs.slide_width = Inches(SLIDE_W)
    prs.slide_height = Inches(SLIDE_H)
    for sl in slides:
        add_to_pptx(prs, sl)
    out = Path(path)
    prs.save(out)
    return out
