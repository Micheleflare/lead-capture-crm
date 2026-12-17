import pytest

from app.validation import normalize_phone, parse_money, score_lead, validate_lead


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("(718) 555-0142", "+17185550142"),
        ("1-718-555-0142", "+17185550142"),
        ("718.555.0142", "+17185550142"),
        ("555-0142", None),
        ("(018) 555-0142", None),
        ("", None),
    ],
)
def test_normalize_phone(raw, expected):
    assert normalize_phone(raw) == expected


@pytest.mark.parametrize(
    "raw,expected",
    [("$85,000", 85000), ("85k", 85000), ("1.2m", 1200000), ("", None), ("abc", -1), ("-5", -1)],
)
def test_parse_money(raw, expected):
    assert parse_money(raw) == expected


def test_valid_lead_is_normalized(lead):
    result = validate_lead(lead)
    assert result.ok, result.errors
    d = result.data
    assert (d["first_name"], d["last_name"]) == ("Maria", "Lopez")
    assert d["email"] == "maria@lopezbakery.com"
    assert d["phone"] == "+17185550142"
    assert d["monthly_revenue"] == 85000 and d["amount_requested"] == 100000


def test_missing_and_bad_fields(lead):
    lead.update(email="nope", phone="123", first_name="", monthly_revenue="lots", consent=None)
    errors = validate_lead(lead).errors
    assert set(errors) >= {"email", "phone", "first_name", "monthly_revenue", "consent"}


def test_disposable_email_rejected(lead):
    lead["email"] = "x@mailinator.com"
    assert "email" in validate_lead(lead).errors


def test_unknown_product_rejected(lead):
    lead["product_interest"] = "crypto"
    assert "product_interest" in validate_lead(lead).errors


def test_honeypot_marks_spam(lead):
    lead["website"] = "http://spam.example"
    result = validate_lead(lead)
    assert result.is_spam and not result.ok


def test_score_rewards_strong_profile(lead):
    strong = validate_lead(lead).data
    weak = dict(strong, monthly_revenue=5000, years_in_business=0.5, amount_requested=500000,
                product_interest="other")
    assert score_lead(strong) >= 90
    assert score_lead(weak) <= 30
