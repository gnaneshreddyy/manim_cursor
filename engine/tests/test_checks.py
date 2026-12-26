import pytest
from cases import SPEC
from pydantic import ValidationError

from lessonkit import check, mathcheck
from lessonkit.cli import seconds_from
from lessonkit.components import _spell_out, formula, words
from lessonkit.languages import written_in
from lessonkit.spec import SceneSpec
from lessonkit.static_check import check_code


@pytest.mark.parametrize(
    ("lhs", "rhs", "where", "agrees"),
    [
        ("diff(x**3, x)", "3*x**2", {"x": (-2, 2)}, True),
        ("diff(x**3, x)", "3*x", {"x": (-2, 2)}, False),
        ("sin(2*t)", "2*sin(t)*cos(t)", {"t": (0, 6)}, True),
        ("integrate(3 + 2*t, t, 0, 4)", "28", {}, True),
        ("sqrt(x**2)", "x", {"x": (-2, 2)}, False),
        ("x + 1", "x + 1", {"x": (0, 1)}, False),  # says nothing
        ("x + 1", "1 + x", {}, False),  # no range given
        ("log(x)", "log(x) + 0", {"x": (-2, -1)}, False),  # never a real number
    ],
)
def test_claims(lhs, rhs, where, agrees):
    assert (mathcheck.check(lhs, rhs, where) is None) == agrees


def test_a_wrong_claim_is_answered_with_the_right_one():
    message = mathcheck.check("((1 + h)**3 - 1)/h", "3 + 3*h", {"h": (0.1, 1)})
    assert "really h**2 + 3*h + 3" in message


@pytest.mark.parametrize("text", ["__import__('os')", "x.real", "[1, 2]", "2**9999", "f(x)", "x if x else 1"])
def test_expressions_outside_the_allowed_list_are_refused(text):
    with pytest.raises(mathcheck.ExpressionError):
        mathcheck.read(text)


def test_false_claim_in_a_plan_is_reported():
    wrong = SPEC.model_copy(deep=True)
    wrong.math[0].rhs = "3"
    issues, expected = check.check_math(wrong)
    assert [i.code for i in issues] == ["false_claim"]
    assert expected == {"slope": 2.0}


GOOD = "from lessonkit import *\nclass A(LessonScene):\n    def construct(self):\n        {}\n"


@pytest.mark.parametrize(
    "line",
    [
        "import os",
        "from manim import *",
        "open('x')",
        "eval('1')",
        "getattr(self, 'x')",
        "().__class__",
        "self.renderer",
        "'{0.x}'.format(self)",
        "np.load('x')",
        "np.linalg.linalg",
        "rate_functions.np",
        "self.shwo('a', 1)",
        "Circel()",
    ],
)
def test_code_outside_the_library_is_refused(line):
    assert check_code("import numpy as np\n" + GOOD.format(line))


def test_ordinary_code_is_accepted():
    line = "v = np.linalg.norm(np.array([3, 4])); self.show('a', formula(f'{v}'))"
    assert check_code("import numpy as np\n" + GOOD.format(line)) == []


def test_scene_process_does_not_receive_keys(monkeypatch):
    monkeypatch.setenv("LLM_API_KEY", "placeholder")
    monkeypatch.setenv("HF_KEY", "placeholder")
    assert not {"LLM_API_KEY", "HF_KEY"} & set(check._environment())


def test_checker_will_not_delete_a_folder_it_did_not_make(tmp_path):
    (tmp_path / "notes.txt").write_text("mine")
    with pytest.raises(FileExistsError):
        check.check_scene(SPEC, "", tmp_path)
    assert (tmp_path / "notes.txt").exists()


def test_a_scene_that_never_rendered_can_be_checked_again(tmp_path):
    for _ in range(2):
        assert [i.code for i in check.check_scene(SPEC, "def (", tmp_path / "out").issues] == ["syntax_error"]


def test_plan_must_refer_to_real_beats():
    data = SPEC.model_dump()
    data["measurements"][0]["beat"] = "nine"
    with pytest.raises(ValidationError, match="unknown beat"):
        SceneSpec.model_validate(data)


def test_timestamps():
    assert seconds_from("1:05") == 65 and seconds_from("30") == 30


@pytest.mark.parametrize(
    ("source", "word", "fixed"),
    [
        ("slope = rise / run", "rise", 'slope = "rise" / run'),
        ("p = mv", "mv", "p = m v"),
        ("v_rim + F_ab", "rim", 'v_"rim" + F_ab'),
        ("v_rim + F_ab", "ab", 'v_rim + F_"ab"'),
        ("x = 1 is it", "is", 'x = 1 "is" it'),
        ('"rise" + rise', "rise", '"rise" + "rise"'),
        ("{{ rise : rise }} = 2", "rise", '{{ "rise" : rise }} = 2'),
        ("arise", "rise", "arise"),
    ],
)
def test_bare_words_in_formulas_are_quoted(source, word, fixed):
    assert _spell_out(source, word) == fixed


def test_a_formula_with_bare_words_is_typeset():
    assert len(formula("slope = rise / run").submobjects) > 5
    assert len(words("the $rise$ over $run$").submobjects) > 5
    with pytest.raises(Exception, match="unclosed"):
        formula("frac(1, 2")


def test_unnamed_symbols_are_coloured_wherever_they_appear():
    plain, coloured = formula("F_1 r = F_1 + r"), formula("F_1 r = F_1 + r", colors={"F_1": "#FF7A6B", "r": "#58C4DD"})
    assert len(plain.family_members_with_points()) == len(coloured.family_members_with_points())
    colours = [m.get_color().to_hex() for m in coloured.family_members_with_points()]
    assert colours.count("#FF7A6B") == 4 and colours.count("#58C4DD") == 2
    with pytest.raises(ValueError, match="not in the formula"):
        formula("x + 1", colors={"y": "#FF7A6B"})


def test_a_formula_part_can_be_named_before_or_after_the_colon():
    for text in ("{{ cos theta : c }} = frac(3, 5)", "{{c : cos theta}} = frac(3, 5)"):
        assert len(formula(text, colors={"c": "#58C4DD"}).select("c")) > 1


def test_latex_symbol_names_are_understood():
    right = len(formula("tau = r times F").family_members_with_points())
    for latex in (r"\tau = r \times F", "\tau = r \times F"):  # The second holds tabs, a common slip.
        assert len(formula(latex).family_members_with_points()) == right
    assert len(words("$\tau$").family_members_with_points()) == 1


@pytest.mark.parametrize(
    ("latex", "typst"),
    [
        (r"\text{बल} = 10 \text{ N}", '"बल" = 10 "N"'),
        (r"\frac{1}{2} m v^{2}", "frac(1, 2) m v^2"),
        (r"\sqrt{\frac{a}{b}}", "sqrt(frac(a, b))"),
        ("\frac{a}{b} \text{x}", 'frac(a, b) "x"'),  # Python has already turned \f and \t into other characters.
        ("{{ x^{2} : p }} = 4", "{{ x^2 : p }} = 4"),
        ("tau = F cdot (3 r_1)", "tau = F dot.op (3 r_1)"),  # The backslash is often forgotten.
        ("theta = 90^circ", "theta = 90^compose"),
        ("F_int cdot r", 'F_"int" dot.op r'),
        (r"a \Rightarrow b \ldots", "a => b dots.h"),
    ],
)
def test_common_latex_is_understood(latex, typst):
    one, other = (formula(text).family_members_with_points() for text in (latex, typst))
    assert len(one) == len(other)
    assert max(abs(a.width - b.width) for a, b in zip(one, other, strict=True)) < 0.01


@pytest.mark.parametrize("latex", [r"\frac{1}", r"\frac{1}{2", r"\begin{matrix}", r"\overline{x}", r"a \nonsense b"])
def test_other_latex_is_refused_with_a_reason(latex):
    with pytest.raises(ValueError, match="use Typst"):
        formula(latex)


def test_words_in_other_languages_can_be_typeset():
    assert formula("aceleración = 3").submobjects
    joined, apart = words("क्ष").family_members_with_points(), words("क ष").family_members_with_points()
    assert len(joined) <= len(apart)


def test_hindi_must_be_written_in_its_own_script():
    assert written_in("इस रेखा का ढलान 2 है, और x तीन है।", "hi")
    assert not written_in("Is rekha ka dhalan 2 hai", "hi")
    assert written_in("La pendiente es 2", "es")
