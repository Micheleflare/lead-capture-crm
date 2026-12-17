import requests

from app.crm import CRMClient, build_payload

LEAD = {
    "id": 7, "first_name": "Maria", "last_name": "Lopez", "email": "m@x.com", "phone": "+17185550142",
    "business_name": "Lopez Bakery", "monthly_revenue": 85000, "years_in_business": 4.0,
    "amount_requested": 100000, "product_interest": "sba", "score": 90, "source": "website",
    "notes": "", "created_at": "2026-12-17T10:00:00+00:00",
}


class Resp:
    def __init__(self, status, body=None):
        self.status_code, self.body = status, body

    def json(self):
        if self.body is None:
            raise ValueError
        return self.body


class Session:
    def __init__(self, *outcomes):
        self.outcomes, self.calls = list(outcomes), []

    def post(self, url, **kwargs):
        self.calls.append(kwargs)
        out = self.outcomes.pop(0)
        if isinstance(out, Exception):
            raise out
        return out


def client(session, **kw):
    return CRMClient("https://crm.example/hook", "key", session=session, sleep=lambda s: None, **kw)


def test_payload_shape():
    p = build_payload(LEAD)
    assert p["external_id"] == "lead-7"
    assert p["deal"]["product"] == "SBA loan"
    assert p["contact"]["phone"] == "+17185550142"


def test_success_returns_crm_id_and_sends_auth():
    s = Session(Resp(201, {"id": 991}))
    r = client(s).push(LEAD)
    assert (r.ok, r.status, r.crm_id) == (True, "synced", "991")
    assert s.calls[0]["headers"]["Authorization"] == "Bearer key"


def test_retries_server_errors_then_succeeds():
    s = Session(Resp(503), requests.ConnectionError(), Resp(200))
    r = client(s).push(LEAD)
    assert r.ok and len(s.calls) == 3


def test_does_not_retry_client_error():
    s = Session(Resp(400), Resp(200))
    r = client(s).push(LEAD)
    assert not r.ok and r.status == "failed" and len(s.calls) == 1


def test_gives_up_after_max_attempts():
    s = Session(Resp(500), Resp(500))
    r = client(s, max_attempts=2).push(LEAD)
    assert r.status == "failed" and "HTTP 500" in r.detail


def test_skips_without_webhook():
    r = CRMClient(None).push(LEAD)
    assert r.status == "skipped"
