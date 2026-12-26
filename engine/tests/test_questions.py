import pytest

from lessonkit.questions import same_as


@pytest.mark.parametrize(
    ("one", "other"),
    [
        ("What is a derivative?", "what a derivative is"),
        ("What's torque?", "Please explain torque!"),
        ("I want to understand torque", "Torque"),
        ("Why do perpendicular slopes multiply to \u22121?", "why perpendicular slopes multiply to -1"),
        ("How do I find the slope?", "How to find a slope"),
        ("The area of x\u00b2", "area of x^2"),
        ("a right-angled triangle", "Right angled triangle"),
        ("टॉर्क क्या है?", " टॉर्क  क्या है"),
        ("What is i?", "what is i"),
    ],
)
def test_the_same_question_in_other_words(one, other):
    assert same_as(one) == same_as(other)


@pytest.mark.parametrize(
    ("one", "other"),
    [
        ("what is g", "what is G"),
        ("slopes multiply to -1", "slopes multiply to 1"),
        ("why is sine bigger than cosine", "why is cosine bigger than sine"),
        ("why does it turn", "how does it turn"),
        ("is torque a vector", "what is a torque vector"),
        ("motion with friction", "motion without friction"),
        ("v = u + a t", "v = u + t"),
        ("x-1", "x 1"),
        ("a 0.3 m spanner", "a 3 m spanner"),
        ("what is 5!", "what is 5"),
        ("x\u00b2", "x2"),
        ("कि", "की"),  # The vowel signs count.
    ],
)
def test_questions_that_only_look_alike(one, other):
    assert same_as(one) != same_as(other)
