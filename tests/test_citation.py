from app.core.utils import human_date
from app.guardrails.output_guard import sanitize, validate

ALLOWED = {"https://groww.in/mutual-funds/hdfc-mid-cap-fund-direct-growth"}


def _check(answer: str, context: str = "Expense ratio: 0.73%.", url: str = next(iter(ALLOWED))):
    return validate(answer, context=context, citation_url=url, allowed_urls=ALLOWED)


def test_accepts_grounded_answer():
    result = _check("The expense ratio of HDFC Mid Cap Fund is 0.73%.")
    assert result.ok
    assert result.issues == []


def test_trim_to_three_sentences():
    answer = "A. B. C. D. E."
    result = _check(answer)
    assert any("exceeded the sentence limit" in issue for issue in result.issues)
    assert len(result.answer.split(".")) <= 4


def test_rejects_citation_outside_allow_list():
    result = _check(
        "The expense ratio is 0.73%.",
        url="https://example.com/fund",
    )
    assert not result.ok
    assert any("allow-listed" in issue or "whitelisted" in issue for issue in result.issues)


def test_rejects_invented_number():
    result = _check("The expense ratio is 0.12%.")
    assert not result.ok
    assert any("numbers not present" in issue for issue in result.issues)


def test_rejects_advice_language():
    result = _check("You should invest in this fund for 0.73% returns.")
    assert not result.ok
    assert any("advice" in issue for issue in result.issues)


def test_sanitizes_markup():
    assert sanitize("<b>Hello</b> **world**") == "Hello world"


def test_human_date_format():
    assert human_date("2026-12-07T12:19:01Z") == "07 Dec 2026"
    assert human_date(None) is None
