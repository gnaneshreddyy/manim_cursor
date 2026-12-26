"""Reads scene code without running it: only known names, no file or system access.

This keeps honest mistakes and casual misuse out. It is not a security
boundary. Code from strangers must also run in a container with no network.
"""

from __future__ import annotations

import ast
import builtins
import difflib
import math as _math

import numpy as np

import lessonkit
from lessonkit.stage import LessonScene

from .issues import Issue

ALLOWED_BUILTINS = {
    "abs", "bool", "dict", "enumerate", "filter", "float", "int", "len", "list", "map", "max",
    "min", "range", "reversed", "round", "set", "sorted", "str", "sum", "super", "tuple", "zip",
}  # fmt: skip
ALLOWED_NUMPY = {
    "abs", "arange", "arccos", "arcsin", "arctan", "arctan2", "array", "clip", "cos", "cross",
    "cumsum", "deg2rad", "degrees", "diff", "dot", "exp", "floor", "ceil", "hypot", "interp",
    "linspace", "log", "max", "mean", "min", "mod", "ones", "pi", "rad2deg",
    "radians", "sign", "sin", "sqrt", "sum", "tan", "zeros",
}  # fmt: skip
ALLOWED_LINALG = {"det", "inv", "norm", "solve"}
_BANNED_ATTRIBUTES = {
    "renderer", "camera", "file_writer", "format", "format_map", "spec", "faults", "measured",
    "timeline", "named", "keyframe_dir", "room", "add_sound", "tofile", "dump", "save_image",
}  # fmt: skip
_IMPORTS = "Use only: from lessonkit import *, import numpy as np, import math"


def _closest(name: str, options: set[str]) -> str:
    match = difflib.get_close_matches(name, options, n=1)
    return f" Did you mean {match[0]!r}?" if match else ""


def check_code(source: str) -> list[Issue]:
    try:
        tree = ast.parse(source)
    except SyntaxError as error:
        return [Issue("code", "syntax_error", error.msg, line=error.lineno)]
    checker = _Checker(tree)
    checker.visit(tree)
    checker.check_scene_class(tree)
    return checker.issues


class _Checker(ast.NodeVisitor):
    def __init__(self, tree: ast.AST) -> None:
        self.issues: list[Issue] = []
        self.known = set(lessonkit.__all__) | ALLOWED_BUILTINS | {"np", "math"}
        self.on_self = set(dir(LessonScene))
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
                self.known.add(node.name)
                self.on_self.add(node.name)
            elif isinstance(node, ast.arg):
                self.known.add(node.arg)
            elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
                self.known.add(node.id)
            elif isinstance(node, ast.Attribute) and isinstance(node.ctx, ast.Store):
                self.on_self.add(node.attr)

    def add(self, code: str, message: str, node: ast.AST) -> None:
        self.issues.append(Issue("code", code, message, line=getattr(node, "lineno", None)))

    def visit_Import(self, node: ast.Import) -> None:
        for alias in node.names:
            if (alias.name, alias.asname) not in {("numpy", "np"), ("math", None)}:
                self.add("import_not_allowed", f"import {alias.name} is not allowed. {_IMPORTS}", node)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        if node.module != "lessonkit" or node.level:
            self.add("import_not_allowed", f"from {node.module} import is not allowed. {_IMPORTS}", node)
            return
        for alias in node.names:
            if alias.name != "*" and alias.name not in lessonkit.__all__:
                self.add("unknown_name", f"lessonkit has no {alias.name!r}", node)

    def visit_Name(self, node: ast.Name) -> None:
        if isinstance(node.ctx, ast.Load) and node.id not in self.known:
            if hasattr(builtins, node.id):
                self.add("builtin_not_allowed", f"{node.id} is not allowed in scene code", node)
            else:
                hint = _closest(node.id, self.known)
                self.add("unknown_name", f"{node.id!r} does not exist in lessonkit.{hint}", node)

    def visit_Attribute(self, node: ast.Attribute) -> None:
        name = node.attr
        base = node.value.id if isinstance(node.value, ast.Name) else None
        if name.startswith("_") and not (name == "__init__" and isinstance(node.value, ast.Call)):
            self.add("private_attribute", f".{name} is private and not allowed", node)
        elif name in _BANNED_ATTRIBUTES:
            self.add("attribute_not_allowed", f".{name} is not allowed in scene code", node)
        elif ast.unparse(node.value) == "np.linalg":
            if name not in ALLOWED_LINALG:
                self.add("unknown_name", f"np.linalg.{name} is not available", node)
            return
        elif base == "np" and name == "linalg":
            self.add("unknown_name", "use np.linalg only as np.linalg.norm(...) and similar", node)
        elif base == "np" and (name not in ALLOWED_NUMPY or not hasattr(np, name)):
            self.add("unknown_name", f"np.{name} is not available", node)
        elif base == "math" and not hasattr(_math, name):
            self.add("unknown_name", f"math.{name} does not exist", node)
        elif base == "self" and name not in self.on_self:
            hint = _closest(name, {n for n in self.on_self if not n.startswith("_")})
            self.add("unknown_method", f"self.{name} does not exist on LessonScene.{hint}", node)
        self.generic_visit(node)

    def check_scene_class(self, tree: ast.Module) -> None:
        scenes = [
            node
            for node in tree.body
            if isinstance(node, ast.ClassDef)
            and any(isinstance(b, ast.Name) and b.id == "LessonScene" for b in node.bases)
        ]
        if len(scenes) != 1:
            self.add("scene_class", f"expected exactly one LessonScene class, found {len(scenes)}", tree)
            return
        methods = {n.name for n in scenes[0].body if isinstance(n, ast.FunctionDef)}
        if "construct" not in methods:
            self.add("scene_class", "the scene class needs a construct method", scenes[0])
        taken = sorted(methods & set(dir(LessonScene)) - {"construct"})
        if taken:
            self.add("scene_class", f"rename {', '.join(taken)}: LessonScene already uses it", scenes[0])
