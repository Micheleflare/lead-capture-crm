"""Clean and validate incoming lead data.

Every lead passes through `validate_lead` before it touches the database, so
the CRM only ever receives normalized, complete records.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

EMAIL = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")
DISPOSABLE_DOMAINS = {"mailinator.com", "tempmail.com", "10minutemail.com", "guerrillamail.com"}

PRODUCTS = {
    "working_capital": "Working capital",
    "sba": "SBA loan",
    "line_of_credit": "Line of credit",
    "equipment": "Equipment financing",
    "real_estate": "Commercial real estate",
    "other": "Other / not sure",
}

REQUIRED = ("first_name", "last_name", "email", "phone", "business_name")


@dataclass
class ValidationResult:
    data: dict = field(default_factory=dict)
    errors: dict[str, str] = field(default_factory=dict)
    is_spam: bool = False

    @property
    def ok(self) -> bool:
        return not self.errors and not self.is_spam


def normalize_phone(raw: str) -> str | None:
    """Return a US phone number in E.164 form (+15551234567), or None."""
    digits = re.sub(r"\D", "", raw or "")
    if len(digits) == 11 and digits.startswith("1"):
        digits = digits[1:]
    if len(digits) != 10 or digits[0] in "01" or digits[3] in "01":
        return None
    return "+1" + digits


def parse_money(raw) -> int | None:
    """Parse '$85,000', '85k' or '1.2m' into whole dollars."""
    if raw is None or str(raw).strip() == "":
        return None
    text = str(raw).strip().lower().replace(",", "").replace("$", "")
    mult = 1
    if text.endswith("k"):
        mult, text = 1_000, text[:-1]
    elif text.endswith("m"):
        mult, text = 1_000_000, text[:-1]
    try:
        value = float(text) * mult
    except ValueError:
        return -1
    return int(round(value)) if value >= 0 else -1


def _clean(value) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()


def validate_lead(form: dict) -> ValidationResult:
    result = ValidationResult()

    # Bots fill every field; real people never see this one.
    if _clean(form.get("website")):
        result.is_spam = True
        return result

    data = {k: _clean(form.get(k)) for k in REQUIRED}
    for key in REQUIRED:
        if not data[key]:
            result.errors[key] = "This field is required."

    for key in ("first_name", "last_name"):
        if data[key]:
            if len(data[key]) > 60 or not re.fullmatch(r"[A-Za-zÀ-ÿ' .-]+", data[key]):
                result.errors[key] = "Use letters only."
            else:
                data[key] = data[key].title() if data[key].islower() or data[key].isupper() else data[key]

    if data["email"]:
        email = data["email"].lower()
        if not EMAIL.match(email):
            result.errors["email"] = "Enter a valid email address."
        elif email.split("@")[1] in DISPOSABLE_DOMAINS:
            result.errors["email"] = "Please use a permanent email address."
        data["email"] = email

    if data["phone"]:
        phone = normalize_phone(data["phone"])
        if phone is None:
            result.errors["phone"] = "Enter a valid 10-digit US phone number."
        else:
            data["phone"] = phone

    if len(data["business_name"]) > 120:
        result.errors["business_name"] = "Business name is too long."

    for key in ("monthly_revenue", "amount_requested"):
        value = parse_money(form.get(key))
        if value == -1:
            result.errors[key] = "Enter an amount like 85000 or 85k."
        elif value is not None and value > 1_000_000_000:
            result.errors[key] = "That amount looks too large."
        data[key] = value if value not in (None, -1) else None

    years = _clean(form.get("years_in_business"))
    if years:
        try:
            data["years_in_business"] = float(years)
            if not 0 <= data["years_in_business"] <= 150:
                raise ValueError
        except ValueError:
            result.errors["years_in_business"] = "Enter years as a number."
            data["years_in_business"] = None
    else:
        data["years_in_business"] = None

    product = _clean(form.get("product_interest")) or "other"
    if product not in PRODUCTS:
        result.errors["product_interest"] = "Choose a product from the list."
    data["product_interest"] = product

    data["source"] = _clean(form.get("source"))[:60] or "website"
    data["notes"] = _clean(form.get("notes"))[:1000]
    if form.get("consent") not in ("on", "true", True, "1", 1):
        result.errors["consent"] = "Please agree to be contacted."

    result.data = data
    return result


def score_lead(data: dict) -> int:
    """Rough 0-100 fit score so the hottest leads get called first."""
    score = 20
    revenue = data.get("monthly_revenue") or 0
    years = data.get("years_in_business") or 0
    amount = data.get("amount_requested") or 0
    if revenue >= 100_000:
        score += 35
    elif revenue >= 30_000:
        score += 25
    elif revenue >= 10_000:
        score += 10
    if years >= 2:
        score += 20
    elif years >= 1:
        score += 10
    if revenue and amount and amount <= revenue * 1.5:
        score += 15  # request is realistic for the revenue
    if data.get("product_interest") in ("sba", "line_of_credit", "real_estate"):
        score += 10
    return min(score, 100)
