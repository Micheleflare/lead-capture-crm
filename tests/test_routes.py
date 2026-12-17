import base64

from app.crm import SyncResult

AUTH = {"Authorization": "Basic " + base64.b64encode(b"admin:secret").decode()}


def test_form_page(client):
    res = client.get("/")
    assert res.status_code == 200 and b"Check my options" in res.data


def test_form_submit_creates_and_syncs(client, crm, lead):
    res = client.post("/apply", data=lead)
    assert res.status_code == 302 and res.headers["Location"].endswith("/thanks")
    assert crm.pushed and crm.pushed[0]["email"] == "maria@lopezbakery.com"


def test_form_errors_rerender_with_values(client, lead):
    lead["email"] = "bad"
    res = client.post("/apply", data=lead)
    assert res.status_code == 422
    assert b"Enter a valid email address." in res.data and b"Lopez Bakery" in res.data


def test_api_create_and_duplicate(client, lead):
    first = client.post("/api/leads", json=lead)
    assert first.status_code == 201 and first.get_json()["crm_status"] == "synced"
    lead["email"] = "other@lopezbakery.com"  # same phone number
    second = client.post("/api/leads", json=lead)
    assert second.get_json() == {"status": "duplicate", "lead_id": first.get_json()["lead_id"]}


def test_api_validation_error(client):
    res = client.post("/api/leads", json={"first_name": "A"})
    assert res.status_code == 422 and "email" in res.get_json()["fields"]


def test_api_rejects_non_object(client):
    assert client.post("/api/leads", json=[1, 2]).status_code == 400


def test_spam_is_silently_accepted(client, crm, lead):
    lead["website"] = "spam"
    assert client.post("/api/leads", json=lead).status_code == 202
    assert crm.pushed == []


def test_admin_requires_login(client):
    assert client.get("/admin").status_code == 401
    bad = {"Authorization": "Basic " + base64.b64encode(b"admin:wrong").decode()}
    assert client.get("/admin", headers=bad).status_code == 401


def test_admin_lists_and_exports(client, lead):
    client.post("/api/leads", json=lead)
    page = client.get("/admin", headers=AUTH)
    assert page.status_code == 200 and b"Lopez Bakery" in page.data
    csv = client.get("/admin/leads.csv", headers=AUTH)
    assert csv.mimetype == "text/csv" and b"maria@lopezbakery.com" in csv.data


def test_csv_neutralizes_formulas(client, lead):
    lead["notes"] = "=HYPERLINK(\"http://evil\")"
    client.post("/api/leads", json=lead)
    csv = client.get("/admin/leads.csv", headers=AUTH).data.decode()
    assert "'=HYPERLINK" in csv


def test_failed_sync_can_be_retried(client, crm, lead):
    crm.result = SyncResult(False, "failed", "HTTP 500")
    lead_id = client.post("/api/leads", json=lead).get_json()["lead_id"]
    assert b"failed" in client.get("/admin?status=failed", headers=AUTH).data
    crm.result = SyncResult(True, "synced", "HTTP 200", "crm-9")
    res = client.post(f"/admin/leads/{lead_id}/retry", headers=AUTH, follow_redirects=True)
    assert b"synced" in res.data


def test_bad_status_filter(client):
    assert client.get("/admin?status=bogus", headers=AUTH).status_code == 400
