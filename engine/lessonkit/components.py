"""Text, graphs and small props that look the same in every lesson."""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence

import numpy as np
from manim import (
    DOWN,
    LEFT,
    RIGHT,
    UP,
    Axes,
    BackgroundRectangle,
    Brace,
    Circle,
    DecimalNumber,
    Line,
    Mobject,
    NumberLine,
    Polygon,
    RoundedRectangle,
    Typst,
    VGroup,
)

BACKGROUND = "#10151C"
INK = "#ECEFF4"
MUTED = "#8A94A6"
BLUE = "#58C4DD"
YELLOW = "#FFD166"
GREEN = "#7BD88F"
RED = "#FF7A6B"
PURPLE = "#B79CED"
ORANGE = "#FFA45C"
WHITE, GRAY, GREY = INK, MUTED, MUTED  # Names a scene may expect from Manim.

# The maths fonts hold Devanagari letters but cannot join them, so those go to a font that can.
_DEVANAGARI = ", ".join(
    f'(name: "{name}", covers: regex("[\\u{{0900}}-\\u{{097F}}]"))'
    for name in ("Nirmala UI", "Noto Sans Devanagari", "Mangal", "Kohinoor Devanagari")
)
_FONTS = (
    f'#set text(font: ({_DEVANAGARI}, "New Computer Modern"))\n'
    f'#show math.equation: set text(font: ({_DEVANAGARI}, "New Computer Modern Math"))'
)


def _quote(text: str) -> str:
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


_SHORT_WORDS = {"as", "at", "by", "if", "is", "of", "on", "so", "to", "up"}


def _typeset(make: Callable[[str], Typst], source: str, written: str) -> Typst:
    """Typeset a formula, quoting plain words that were left bare, such as `slope = rise / run`.

    `written` is the text as the scene gave it. A command in it that Typst does not know is not a plain word.
    """
    from typst import TypstError

    for _ in range(12):
        try:
            return make(source)
        except TypstError as error:
            unknown = re.fullmatch(r"unknown variable: ([^\W\d_]+)", str(error).strip())
            if unknown and re.search(rf"\\{unknown[1]}(?![A-Za-z])", written.translate(_EATEN)):
                raise ValueError(f"\\{unknown[1]} is LaTeX; use Typst, or put a word in quotes") from error
            fixed = _spell_out(source, unknown[1]) if unknown else source
            if fixed == source:
                raise
            source = fixed
    raise ValueError(f"too many bare words in the formula {source!r}; put words in quotes")


def _spell_out(source: str, word: str) -> str:
    """Quote a word, or space out two letters, since `mv` means m times v. Quoted text and labels stay.

    A LaTeX name without its backslash, such as `F cdot r`, becomes the symbol.
    """

    def replace(match: re.Match) -> str:
        if not match["bare"]:
            return match[0]
        index = match.start() and source[match.start() - 1] in "_^"
        if word in _SURELY_LATEX or (word in _LATEX_UNLESS_INDEX and source[match.start() - 1 : match.start()] != "_"):
            return f" {_TYPST_NAMES[word]} "
        product = len(word) == 2 and word.lower() not in _SHORT_WORDS and not index
        return " ".join(word) if product else f'"{word}"'

    quoted, label = r'"(?:[^"\\]|\\.)*"', r":\s*[\w-]+\s*\}\}"
    return re.sub(rf"{quoted}|{label}|(?<![^\W_])(?<![.#])(?P<bare>{word})(?![^\W_])", replace, source)


# "\tau" in Python is a tab and then "au". These letters put the name back together.
_EATEN = str.maketrans({"\t": "\\t", "\r": "\\r", "\b": "\\b", "\a": "\\a", "\f": "\\f", "\v": "\\v"})
_TYPST_NAMES = {
    "cdot": "dot", "le": "<=", "leq": "<=", "ge": ">=", "geq": ">=", "neq": "!=", "ne": "!=", "pm": "plus.minus",
    "circ": "compose", "to": "->", "rightarrow": "->", "infty": "infinity", "int": "integral", "varphi": "phi.alt",
    "left": "", "right": "", "quad": "quad", "propto": "prop", "perp": "perp",
    "cdots": "dots.c", "ldots": "dots.h", "mp": "minus.plus", "sim": "tilde.op", "simeq": "tilde.eq",
    "cong": "tilde.equiv", "oint": "integral.cont", "prod": "product", "leftarrow": "<-", "Rightarrow": "=>",
    "Leftarrow": "arrow.l.double", "leftrightarrow": "<->", "implies": "==>", "iff": "<==>", "uparrow": "arrow.t",
    "downarrow": "arrow.b", "notin": "in.not", "cup": "union", "cap": "inter", "ll": "<<", "gg": ">>",
    "qquad": "wide", "hbar": "planck", "varepsilon": "epsilon", "vartheta": "theta.alt", "varrho": "rho.alt",
}  # fmt: skip
# These mean the symbol even without the backslash. The rest, such as `le` or `cup`, could be letters or a word.
_SURELY_LATEX = {
    "cdot", "cdots", "ldots", "leq", "geq", "neq", "simeq", "propto", "infty", "oint", "hbar", "notin", "qquad",
    "rightarrow", "leftarrow", "Rightarrow", "Leftarrow", "leftrightarrow", "uparrow", "downarrow",
    "varphi", "varepsilon", "vartheta", "varrho",
}  # fmt: skip
_LATEX_UNLESS_INDEX = {"circ", "int", "prod", "sim"}  # But F_int is an internal force.


# LaTeX commands that take braces, and what Typst calls them. None is for plain text.
_BRACED = {
    "frac": "frac", "dfrac": "frac", "tfrac": "frac", "sqrt": "sqrt", "vec": "arrow", "hat": "hat",
    "text": None, "textbf": None, "textit": None, "mathrm": None, "operatorname": None,
}  # fmt: skip
_COMMAND = re.compile(rf"\\({'|'.join(_BRACED)})(?=\s*\{{)")


def _group(maths: str, at: int) -> int:
    """Where the braces that open at or after `at` close, or -1."""
    depth = 0
    for i in range(at, len(maths)):
        depth += {"{": 1, "}": -1}.get(maths[i], 0)
        if depth == 0 and not maths[i].isspace():
            return i if maths[i] == "}" else -1
    return -1


def _unbrace(maths: str) -> str:
    """Rewrite commands with braces, such as \\frac{a}{b}, and grouped powers, such as x^{2 n}."""
    while match := _COMMAND.search(maths):
        end, inside, new = match.end(), [], _BRACED[match[1]]
        for _ in range(2 if new == "frac" else 1):
            close = _group(maths, end)
            if close < 0:
                raise ValueError(f"the braces after \\{match[1]} do not match; use Typst, such as frac(a, b)")
            inside.append(maths[end:close].strip()[1:].strip())
            end = close + 1
        typst = f"{new}({', '.join(inside)})" if new else _quote(inside[0])
        maths = f"{maths[: match.start()]} {typst} {maths[end:]}"
    return re.sub(r"([_^])\{(?!\{)([^{}]*)\}", r"\1(\2)", maths)


def _from_latex(maths: str) -> str:
    """Accept common LaTeX, such as \\tau. Without this it can end up as stray letters on screen."""

    def name(match: re.Match) -> str:
        if match[2]:
            raise ValueError(f"\\{match[1]} is LaTeX; use Typst, such as frac(a, b), sqrt(x) or \"some text\"")
        return f" {_TYPST_NAMES.get(match[1], match[1])} "

    pieces = re.split(r'("(?:[^"\\]|\\.)*")', _unbrace(maths.translate(_EATEN)))  # Quoted text is left alone.
    pieces[::2] = [re.sub(r"\\([A-Za-z]+)(\s*\{)?", name, p) for p in pieces[::2]]
    return "".join(pieces)


def words(text: str, size: float = 32, color: str = INK) -> Typst:
    """Plain text. Put maths between dollar signs, in Typst syntax: words("speed $v = r omega$")."""
    lines = []
    for line in text.split("\n"):
        parts = line.split("$")
        if len(parts) % 2 == 0:
            raise ValueError(f"unbalanced $ in {line!r}")
        parts[1::2] = [f"${_from_latex(maths).strip()}$" for maths in parts[1::2]]
        parts[::2] = [f"#{_quote(plain)}" if plain else "" for plain in parts[::2]]
        lines.append("".join(parts))
    mob = _typeset(
        lambda source: Typst(source, font_size=size, color=color, typst_preamble=_FONTS),
        " \\ ".join(lines),
        text,
    )
    mob.source_text = text
    return mob


def formula(expression: str, size: float = 40, color: str = INK, colors: dict[str, str] | None = None) -> Typst:
    """A formula in Typst syntax (not LaTeX): formula("y = frac(1, 2) x^2").

    To colour or animate a part, name it after a colon: formula("{{ r omega : speed }} = 6",
    colors={"speed": BLUE}), then use .select("speed").
    """
    from manim import MathTypst

    written, expression = expression, _from_latex(expression)
    for label in colors or {}:  # Names are often written first, so accept that order too.
        first = rf"\{{\{{\s*{re.escape(label)}\s*:\s*((?:(?!\}}\}}).)+?)\s*\}}\}}"
        if not re.search(rf":\s*{re.escape(label)}\s*\}}\}}", expression):
            expression = re.sub(first, lambda m, label=label: f"{{{{ {m[1]} : {label} }}}}", expression)
    parts = {label: [label] for label in colors or {}}
    if "{{" not in expression:  # Nothing is named, so colour the symbols wherever they appear.
        for number, label in enumerate(parts):
            names = parts[label] = []

            def mark(match: re.Match, names: list[str] = names, number: int = number) -> str:
                names.append(f"part{number}n{len(names)}")
                return f"{{{{ {match[0]} : {names[-1]} }}}}"

            bare = rf"(?<![\w.]){re.escape(label)}(?![\w])(?![^{{]*\}}\}})"
            expression = re.sub(bare, mark, expression)
            if not names:
                raise ValueError(f"cannot colour {label!r}: it is not in the formula {expression!r}")
    mob = _typeset(
        lambda source: MathTypst(source, font_size=size, color=color, typst_preamble=_FONTS), expression, written
    )
    mob.source_text = expression
    for label, names in parts.items():
        for name in names:
            mob.select(name).set_color(colors[label])
    return mob


def backed(text: Typst) -> VGroup:
    """Put a dark plate behind text so that it stays readable on top of lines."""
    plate = BackgroundRectangle(text, color=BACKGROUND, fill_opacity=0.85, buff=0.08)
    text.backed = True
    group = VGroup(plate, text)
    group.together = True  # When one is moved, so is the other.
    return group


def live_number(
    value: Callable[[], float], decimals: int = 1, size: float = 40, color: str = INK
) -> DecimalNumber:
    """A number that follows `value()` on every frame."""
    from manim import MathTypst

    number = DecimalNumber(
        value(), num_decimal_places=decimals, mob_class=MathTypst, font_size=size, color=color
    )
    number.add_updater(lambda m: m.set_value(value()))
    return number


def readout(
    label: str, value: Callable[[], float], decimals: int = 1, size: float = 40, color: str = INK
) -> VGroup:
    """A labelled number that updates itself: readout("h =", lambda: h.get_value(), decimals=2)."""
    name = formula(label, size, color)
    # Typeset the label with a digit after it, to learn where a digit belongs.
    model = formula(f"{label} 1", size, color).family_members_with_points()
    first = name.family_members_with_points()[0]
    number = live_number(value, decimals, size, color)
    rise = model[-1].get_bottom()[1] - model[0].get_bottom()[1]
    number.next_to(name, RIGHT, buff=max(0.12, model[-1].get_left()[0] - model[-2].get_right()[0]))
    number.shift((first.get_bottom()[1] + rise - number.get_bottom()[1]) * UP)
    group = VGroup(name, number)
    group.together = True
    return group


def graph(
    x_range: Sequence[float],
    y_range: Sequence[float],
    x_label: str = "x",
    y_label: str = "y",
    width: float = 7.0,
    height: float = 4.9,
    equal: bool = False,
    numbers: bool = True,
) -> Axes:
    """Axes with maths labels. Ranges are [min, max, step]. Pass "" to leave a label out.

    `equal=True` draws one x unit as long as one y unit, which geometry needs for
    circles and right angles to look right. Use .c2p(x, y) for points and
    .plot(f, x_range=[a, b]) for curves.
    """
    from manim import MathTypst

    if equal:
        unit = min(width / (x_range[1] - x_range[0]), height / (y_range[1] - y_range[0]))
        width, height = unit * (x_range[1] - x_range[0]), unit * (y_range[1] - y_range[0])
    axes = Axes(
        x_range=list(x_range),
        y_range=list(y_range),
        x_length=width,
        y_length=height,
        axis_config={
            "color": MUTED,
            "stroke_width": 2,
            "include_tip": False,
            "include_numbers": numbers,
            "font_size": 24,
            "label_constructor": MathTypst,
            "decimal_number_config": {"color": MUTED, "num_decimal_places": _decimals(x_range[0], x_range[2], y_range[0], y_range[2])},
        },
    )
    for label, axis, side in ((x_label, axes.x_axis, RIGHT), (y_label, axes.y_axis, UP)):
        if label:
            axes.add(formula(label, size=30, color=MUTED).next_to(axis.get_end(), side, buff=0.15))
    return axes


def line_on(axes: Axes, x: float, y: float, slope: float, color: str = YELLOW, **style) -> Line:
    """The straight line through (x, y) with this slope, cut off at the edges of the graph."""
    x_low, x_high = axes.x_range[0], axes.x_range[1]
    y_low, y_high = axes.y_range[0], axes.y_range[1]
    ends = [x_low, x_high]
    if slope:
        ends += [x + (edge - y) / slope for edge in (y_low, y_high)]
    slack = 1e-6
    inside = [
        e
        for e in ends
        if x_low - slack <= e <= x_high + slack and y_low - slack <= y + slope * (e - x) <= y_high + slack
    ]
    if len(inside) < 2 or max(inside) - min(inside) < slack:
        raise ValueError(f"the line through ({x}, {y}) with slope {slope} misses the graph")
    start, end = (axes.c2p(e, y + slope * (e - x)) for e in (min(inside), max(inside)))
    return Line(start, end, color=color, **{"z_index": -1, **style})


def region(axes: Axes, corners: Sequence[Sequence[float]], color: str = BLUE, opacity: float = 0.5) -> Polygon:
    """A filled polygon given by its corners in axis units: region(ax, [(0, 0), (4, 0), (4, 2)])."""
    points = [axes.c2p(*corner) for corner in corners]
    return Polygon(*points, color=color, fill_color=color, fill_opacity=opacity, stroke_width=2)


def track(end: float, step: float, unit: str = "m", width: float = 7.0) -> NumberLine:
    """A straight road marked from 0 to `end`. Use .n2p(x) to place things on it."""
    from manim import MathTypst

    line = NumberLine(
        x_range=[0, end, step],
        length=width,
        color=MUTED,
        stroke_width=2,
        include_numbers=True,
        font_size=24,
        label_constructor=MathTypst,
        decimal_number_config={"color": MUTED, "num_decimal_places": _decimals(step)},
    )
    line.add(words(unit, size=24, color=MUTED).next_to(line.numbers[-1], RIGHT, buff=0.1))
    return line


def _decimals(*starts_and_steps: float) -> int:
    return 0 if all(float(v).is_integer() for v in starts_and_steps) else 1


def brace(mob: Mobject, label: Mobject, side: np.ndarray = DOWN, color: str = MUTED) -> VGroup:
    """A curly brace along one side of `mob`, with a label. `side` is UP, DOWN, LEFT or RIGHT."""
    curly = Brace(mob, direction=side, color=color, buff=0.1)
    label.next_to(curly, side, buff=0.12)
    return VGroup(curly, label)


def car(color: str = BLUE, width: float = 0.9) -> VGroup:
    """A small side-view car facing right."""
    body = RoundedRectangle(width=1.0, height=0.24, corner_radius=0.08)
    cabin = RoundedRectangle(width=0.52, height=0.24, corner_radius=0.09).next_to(body, UP, buff=-0.06)
    shell = VGroup(cabin, body).set_fill(color, 1).set_stroke(width=0)
    wheels = VGroup(
        *[
            Circle(radius=0.1, color=INK, stroke_width=2, fill_color=BACKGROUND, fill_opacity=1).move_to(
                body.get_bottom() + x * RIGHT
            )
            for x in (-0.28, 0.28)
        ]
    )
    return VGroup(shell, wheels).scale_to_fit_width(width)
