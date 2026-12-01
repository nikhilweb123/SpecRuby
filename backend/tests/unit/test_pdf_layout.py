"""PDF text-layer clean-up: CAD symbol fonts and tolerances set on two lines. All examples are made up."""

import pytest

from ai.extract import Line, decode_symbols, join_lone_symbols, join_stacked_tolerances
from ai.parse import parse_span
from ai.types import TextSpan

ACROSS, DOWN, UP = (1.0, 0.0), (0.0, 1.0), (0.0, -1.0)


@pytest.mark.parametrize("font", ["AIGDT", "ABCDEF+AIGDT", "aigdt"])
def test_symbol_font_characters_are_decoded(font):
    assert decode_symbols("n", font) == "\u00d8"
    assert decode_symbols("`0,2", font) == "\u00b10,2"


def test_ordinary_text_is_never_changed():
    for font in ("ISOCPEUR", "Verdana", "", "AIGDTX"):
        assert decode_symbols("noted `x`", font) == "noted `x`"


def test_unconfirmed_symbol_characters_are_left_alone():
    assert decode_symbols("/", "AIGDT") == "/"


def joined(lines):
    return [(ln.text, ln.kind == "stacked_tolerance") for ln in join_stacked_tolerances(lines)]


def test_vertical_stack_is_joined():
    lines = [Line("72 0.0", (500, 100, 522, 137), DOWN), Line("-0.2", (493, 113, 508, 137), DOWN)]
    assert joined(lines) == [("72 0.0 / -0.2", True)]


def test_horizontal_stack_is_joined():
    lines = [Line("72 +0.3", (100, 200, 140, 215), ACROSS), Line("-0.1", (118, 211, 140, 226), ACROSS)]
    assert joined(lines) == [("72 +0.3 / -0.1", True)]


@pytest.mark.parametrize(
    "lower",
    [
        Line("-0.2", (300, 113, 315, 137), DOWN),  # far away across the text
        Line("-0.2", (493, 400, 508, 424), DOWN),  # far away along the text
        Line("-0.2", (493, 113, 508, 137), ACROSS),  # reads in another direction
        Line("-0.2", (500, 113, 522, 137), DOWN),  # printed on top of the line, not beside it
    ],
)
def test_unrelated_numbers_are_not_joined(lower):
    lines = [Line("72 0.0", (500, 100, 522, 137), DOWN), lower]
    assert [flag for _, flag in joined(lines)] == [False, False]


def test_ambiguous_neighbours_are_not_joined():
    lines = [
        Line("72 0.0", (500, 100, 522, 137), DOWN),
        Line("-0.2", (493, 113, 508, 137), DOWN),
        Line("-0.4", (515, 113, 529, 137), DOWN),
    ]
    assert not any(flag for _, flag in joined(lines))


def span(text, kind):
    return TextSpan(text, 1, (0.1, 0.1, 0.2, 0.12), 1.0, "pdf_text", kind)


def test_a_joined_tolerance_is_read_and_flagged_for_review():
    (v,) = parse_span(span("72 0,0 / -0,2", "stacked_tolerance"))
    assert (v.nominal_value, v.upper_tol, v.lower_tol) == ("72", "0.0", "-0.2")
    assert v.inferred and v.confidence <= 0.8


def test_the_same_text_not_joined_by_position_is_not_read():
    assert parse_span(span("72 0.0 / -0.2", "text")) == []


# ── Upper limit set apart as "+" and a number ────────────────────────────────
def split_upper(plus=Line("+", (294, 126, 307, 132), UP), value=Line("0,2", (294, 110, 307, 123), UP)):
    return [Line("72- 0,0", (300, 108, 319, 150), UP), value, plus]


def test_split_upper_limit_is_joined():
    assert joined(split_upper()) == [("72 +0,2 / - 0,0", True)]
    (v,) = parse_span(span("72 +0,2 / - 0,0", "stacked_tolerance"))
    assert (v.nominal_value, v.upper_tol, v.lower_tol) == ("72", "0.2", "-0.0")


@pytest.mark.parametrize(
    "lines",
    [
        [Line("58-62", (300, 108, 319, 150), UP)],  # a range, with no "+" beside it
        [Line("72- 0,0", (300, 108, 319, 150), UP), Line("0,2", (294, 110, 307, 123), UP)],  # no "+"
        split_upper(plus=Line("+", (200, 126, 213, 132), UP)),  # "+" somewhere else
        split_upper(value=Line("0,2", (200, 110, 213, 123), UP)),  # number somewhere else
        split_upper(plus=Line("+", (294, 100, 307, 106), UP)),  # "+" after the number, not before it
    ],
)
def test_split_upper_limit_needs_every_piece_in_place(lines):
    assert not any(flag for _, flag in joined(lines))


# ── A diameter sign placed apart from its number ─────────────────────────────
SIGN = "\u00d8"


def texts(lines):
    return [(ln.text, ln.kind) for ln in join_lone_symbols(lines)]


@pytest.mark.parametrize(
    ("sign", "number"),
    [
        (Line(SIGN, (100, 200, 111, 219), ACROSS), Line("22 H9", (111, 202, 150, 217), ACROSS)),
        (Line(SIGN, (300, 400, 320, 411), UP), Line("14", (303, 387, 318, 400), UP)),  # reads upwards
    ],
)
def test_sign_joins_the_number_that_follows_it(sign, number):
    assert texts([sign, number]) == [(SIGN + number.text, "joined_symbol")]


@pytest.mark.parametrize(
    "number",
    [
        Line("22", (60, 202, 99, 217), ACROSS),  # before the sign
        Line("22", (130, 202, 150, 217), ACROSS),  # too far after it
        Line("22", (111, 225, 150, 240), ACROSS),  # on another line
        Line("22", (111, 202, 126, 241), UP),  # reads in another direction
        Line("NOTE 2", (111, 202, 150, 217), ACROSS),  # not a size
    ],
)
def test_sign_does_not_take_unrelated_text(number):
    assert [kind for _, kind in texts([Line(SIGN, (100, 200, 111, 219), ACROSS), number])] == ["text", "text"]


def test_two_signs_cannot_share_one_number():
    sign = Line(SIGN, (100, 200, 111, 219), ACROSS)
    lines = [sign, sign, Line("22", (111, 202, 150, 217), ACROSS)]
    assert all(kind == "text" for _, kind in texts(lines))


def test_a_joined_diameter_is_flagged_for_review():
    (v,) = parse_span(span(SIGN + "22 H9", "joined_symbol"))
    assert (v.characteristic_type, v.nominal_value, v.fit_code) == ("diameter", "22", "H9")
    assert v.inferred and v.confidence <= 0.85
