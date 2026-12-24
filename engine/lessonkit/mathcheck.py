"""Checks that the lesson's claims are true before anything is drawn.

Expressions come from a model, so they are never passed to eval or sympify.
A small reader builds them from an allowed list of operations.
Run as a module, it reads JSON on stdin, so a slow expression can be timed out.
"""

from __future__ import annotations

import ast
import json
import operator
import random
import sys

import sympy as sp

FUNCTIONS = {
    "sin": sp.sin, "cos": sp.cos, "tan": sp.tan, "asin": sp.asin, "acos": sp.acos,
    "atan": sp.atan, "atan2": sp.atan2, "sqrt": sp.sqrt, "exp": sp.exp, "log": sp.log,
    "abs": sp.Abs, "diff": sp.diff, "limit": sp.limit,
    "integrate": lambda f, x, *ends: sp.integrate(f, (x, *ends) if ends else x),
    "at": lambda f, x, value: f.subs(x, value),
}  # fmt: skip
CONSTANTS = {"pi": sp.pi, "e": sp.E, "oo": sp.oo}
_BINARY = {
    ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
}  # fmt: skip
SAMPLES = 40
TOLERANCE = 1e-8


class ExpressionError(ValueError):
    pass


def read(text: str) -> sp.Expr:
    try:
        tree = ast.parse(text.strip(), mode="eval")
    except SyntaxError as error:
        raise ExpressionError(f"cannot read {text!r}: {error.msg}") from None
    return sp.sympify(_build(tree.body))


def _build(node: ast.AST) -> sp.Basic:
    if isinstance(node, ast.Constant) and type(node.value) in (int, float):
        return sp.nsimplify(node.value) if isinstance(node.value, float) else sp.Integer(node.value)
    if isinstance(node, ast.Name):
        if node.id in FUNCTIONS:
            raise ExpressionError(f"{node.id} needs brackets")
        return CONSTANTS.get(node.id, sp.Symbol(node.id, real=True))
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        return -_build(node.operand)
    if isinstance(node, ast.BinOp):
        left, right = _build(node.left), _build(node.right)
        if isinstance(node.op, ast.Pow):
            if right.is_number and abs(right) > 100:
                raise ExpressionError("powers above 100 are not allowed")
            return left**right
        if type(node.op) in _BINARY:
            return _BINARY[type(node.op)](left, right)
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and not node.keywords:
        if node.func.id not in FUNCTIONS:
            raise ExpressionError(f"unknown function {node.func.id!r}; use {', '.join(FUNCTIONS)}")
        try:
            return FUNCTIONS[node.func.id](*[_build(a) for a in node.args])
        except (TypeError, ValueError) as error:
            raise ExpressionError(f"bad call to {node.func.id}: {error}") from None
    raise ExpressionError(f"{ast.unparse(node)!r} is not allowed; use ** for powers and * for products")


def value(text: str) -> float:
    expression = read(text)
    if expression.free_symbols:
        raise ExpressionError(f"{text!r} must be a number, but it contains {_names(expression)}")
    return _number(expression)


def _names(expression: sp.Expr) -> str:
    return ", ".join(sorted(s.name for s in expression.free_symbols))


def _number(expression: sp.Expr) -> float:
    result = complex(expression.evalf(20))
    if abs(result.imag) > TOLERANCE or result != result or abs(result) == float("inf"):
        raise ExpressionError(f"{expression} is not a finite real number")
    return result.real


def check(lhs: str, rhs: str, where: dict[str, tuple[float, float]]) -> str | None:
    """Return None if the two sides agree, or a sentence saying how they differ."""
    if "".join(lhs.split()) == "".join(rhs.split()):
        return "both sides are the same text, so this checks nothing"
    left, right = read(lhs), read(rhs)
    symbols = sorted(left.free_symbols | right.free_symbols, key=lambda s: s.name)
    missing = [s.name for s in symbols if s.name not in where]
    if missing:
        return f"give a range in `where` for {', '.join(missing)}"
    source = random.Random(0)
    tested = 0
    for _ in range(SAMPLES if symbols else 1):
        point = {s: sp.Float(source.uniform(*where[s.name]), 20) for s in symbols}
        try:
            a, b = _number(left.subs(point)), _number(right.subs(point))
        except (ExpressionError, TypeError):
            continue
        tested += 1
        if abs(a - b) > TOLERANCE * max(1.0, abs(a), abs(b)):
            at = ", ".join(f"{s.name}={float(v):.3g}" for s, v in point.items())
            found = f"{lhs} = {a:.6g} but {rhs} = {b:.6g}" + (f" at {at}" if at else "")
            return f"{found}. The left side is really {_plainly(left)}"
    if tested < (SAMPLES // 2 if symbols else 1):
        return "the two sides could not be evaluated over the given ranges"
    return None


def _plainly(expression: sp.Expr) -> str:
    """The shortest correct form of an expression, in the syntax plans use, to correct a wrong one."""
    simple = sp.simplify(expression)
    return min((str(f) for f in (simple, sp.expand(simple), sp.factor(simple))), key=len)


def main() -> None:
    request = json.load(sys.stdin)
    problems, expected = [], {}
    for item in request["math"]:
        try:
            problem = check(item["lhs"], item["rhs"], item["where"])
        except ExpressionError as error:
            problem = str(error)
        if problem:
            problems.append({"claim": item["claim"], "problem": problem})
    for item in request["measurements"]:
        try:
            expected[item["name"]] = value(item["expected"])
        except ExpressionError as error:
            problems.append({"claim": f"expected value of {item['name']}", "problem": str(error)})
    json.dump({"problems": problems, "expected": expected}, sys.stdout)


if __name__ == "__main__":
    main()
