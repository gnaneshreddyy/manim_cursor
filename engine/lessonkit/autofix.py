"""Repairs simple faults in scene code by rule, so that no model has to be asked.

`tidy` rewrites slips that have only one sensible meaning, such as `gap=` for `buff=`. `nudge` moves labels that
the checker found in the way of something. The result is checked like any other code, so a repair that does not
help is thrown away.
"""

from __future__ import annotations

import ast
import re

import lessonkit
from lessonkit.stage import LessonScene

# Manim's colours that a lesson does not have. Its shades, such as BLUE_B, become the plain colour. BLACK is
# missing on purpose: on this background it could hide something.
_COLOURS = {
    "TEAL": "#5CD0B3", "GOLD": "#F0AC5F", "PINK": "#F48FB1", "MAROON": "#E08A9B", "LIGHT_PINK": "#F8BBD0",
}  # fmt: skip
_PLAIN = {
    "PURE_RED": "RED", "PURE_GREEN": "GREEN", "PURE_BLUE": "BLUE", "DARK_BLUE": "BLUE",
    "LIGHTER_GRAY": "GRAY", "LIGHT_GRAY": "GRAY", "DARK_GRAY": "GRAY", "DARKER_GRAY": "GRAY",
    "LIGHTER_GREY": "GRAY", "LIGHT_GREY": "GRAY", "DARK_GREY": "GRAY", "DARKER_GREY": "GRAY",
}  # fmt: skip
_SPACING = {"gap", "spacing", "padding", "margin"}
_TAKES_BUFF = {"next_to", "arrange", "arrange_in_grid", "to_edge", "to_corner"}
_NAMES_IT = {"show", "show_side", "name", "swap"}


def _colour(name: str) -> str | None:
    base = re.sub(r"_[A-E]$", "", name)
    if base != name and base in lessonkit.__all__:
        return base
    return _PLAIN.get(name) or (f'"{_COLOURS[base]}"' if base in _COLOURS else None)


def _is_self(node: ast.AST) -> bool:
    return isinstance(node, ast.Name) and node.id == "self"


def tidy(code: str) -> tuple[str, list[str]]:
    """The code with its plain slips put right, and what was changed."""
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return code, []
    nodes = list(ast.walk(tree))
    stored = {n.id for n in nodes if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)}
    on_self = set(dir(LessonScene)) - {"named"}
    on_self |= {n.attr for n in nodes if isinstance(n, ast.Attribute) and isinstance(n.ctx, ast.Store)}
    on_self |= {n.name for n in nodes if isinstance(n, ast.FunctionDef)}
    calls = [n for n in nodes if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)]
    shown = {"title"} | {
        c.args[0].value
        for c in calls
        if _is_self(c.func.value) and c.func.attr in _NAMES_IT and c.args and isinstance(c.args[0], ast.Constant)
    }
    lines = code.encode().splitlines(keepends=True)
    starts = [0]
    for line in lines:
        starts.append(starts[-1] + len(line))
    edits: list[tuple[int, int, str]] = []
    done: list[str] = []

    def change(node: ast.AST, new: str, note: str, length: int | None = None) -> None:
        begin = starts[node.lineno - 1] + node.col_offset
        end = begin + length if length else starts[node.end_lineno - 1] + node.end_col_offset
        edits.append((begin, end, new))
        done.append(f"line {node.lineno}: {note}")

    for node in nodes:
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
            if node.id not in lessonkit.__all__ and node.id not in stored and (new := _colour(node.id)):
                change(node, new, f"{node.id} is now {new}")
        elif isinstance(node, ast.Subscript) and isinstance(node.value, ast.Attribute) and _is_self(node.value.value):
            key = node.slice.value if isinstance(node.slice, ast.Constant) else None
            if key in shown and node.value.attr not in on_self and isinstance(node.ctx, ast.Load):
                change(node, f'self.shown("{key}")', f"self.{node.value.attr}[...] is now self.shown(...)")
        elif isinstance(node, ast.Attribute) and _is_self(node.value) and isinstance(node.ctx, ast.Load):
            if node.attr in shown and node.attr not in on_self:
                change(node, f'self.shown("{node.attr}")', f"self.{node.attr} is now self.shown(...)")
        elif isinstance(node, ast.ImportFrom) and node.module == "manim" and "from lessonkit import *" in code:
            change(node, "pass", "the extra Manim import is gone")
    for call in calls:
        if call.func.attr == "hide" and not _is_self(call.func.value) and not call.args and not call.keywords:
            begin = starts[call.func.value.end_lineno - 1] + call.func.value.end_col_offset
            edits.append((begin, starts[call.end_lineno - 1] + call.end_col_offset, ".set_opacity(0)"))
            done.append(f"line {call.lineno}: .hide() is now .set_opacity(0)")
        name, given = call.func.attr, {k.arg for k in call.keywords}
        right, wrong = ("buff", _SPACING) if name in _TAKES_BUFF else ("gap", {"buff", "spacing"})
        if (name in _TAKES_BUFF or (name == "show_side" and _is_self(call.func.value))) and right not in given:
            for keyword in call.keywords:
                if keyword.arg in wrong:
                    change(keyword, right, f"{keyword.arg}= is now {right}=", len(keyword.arg))
                    break

    raw = code.encode()
    for begin, end, new in sorted(edits, reverse=True):
        raw = raw[:begin] + new.encode() + raw[end:]
    return raw.decode(), done


_NOTE = "  # Labels moved to clear space: (object, text) to (right, up, size)."


def nudge(code: str, moves: list[dict]) -> str:
    """The code with these labels moved. Moves from an earlier round are added to."""
    tree = ast.parse(code)
    scene = next(
        n for n in tree.body if isinstance(n, ast.ClassDef) and any(getattr(b, "id", "") == "LessonScene" for b in n.bases)
    )
    lines = code.splitlines(keepends=True)
    old = next(
        (n for n in scene.body if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "nudges"), None
    )
    nudges = dict(ast.literal_eval(old.value)) if old else {}
    for move in moves:
        key = (move["object"], move["text"])
        right, up, size = nudges.get(key, (0.0, 0.0, 1.0))
        nudges[key] = (round(right + move["right"], 3), round(up + move["up"], 3), round(size * move["size"], 3))
    first = scene.body[0]
    line = f"{' ' * first.col_offset}nudges = {nudges!r}{_NOTE}\n"
    if old:
        lines[old.lineno - 1 : old.end_lineno] = [line]
    else:
        lines.insert(first.lineno - 1, line)
    return "".join(lines)
