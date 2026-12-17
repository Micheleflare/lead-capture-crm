# Lead Capture & CRM Integration

![CI](https://github.com/Micheleflare/lead-capture-crm/actions/workflows/ci.yml/badge.svg)
![Python](https://img.shields.io/badge/python-3.10%2B-blue)
![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)

A Flask app for a business-funding website: applicants fill out a short form, and every lead is validated, cleaned, scored, de-duplicated, saved and pushed to a CRM automatically. An admin page shows the pipeline and lets you re-send any lead whose CRM sync failed.

I built it around the problems I see working leads in business financing: half-filled forms, phone numbers in five formats, the same owner applying twice, and leads that never make it into the CRM.

## Features

- **Validation and cleanup.** Names are title-cased, emails lower-cased, phone numbers normalized to `+17185550142`, and amounts like `85k`, `$85,000` or `1.2m` parsed into dollars. Disposable email domains are rejected.
- **Lead scoring (0–100).** Ranks leads by monthly revenue, time in business, whether the amount requested is realistic for the revenue, and product type, so the best leads get called first.
- **Duplicate protection.** The same email or phone number within 30 days links back to the existing lead instead of creating a second one.
- **Spam filter.** A hidden honeypot field catches bots without a CAPTCHA.
- **CRM sync with retries.** Leads are posted as JSON to any webhook (HubSpot workflow, Zapier, Make or your own API). Network errors, 5xx and 429 responses are retried with exponential backoff, while 4xx errors are not. Every attempt is logged.
- **Admin dashboard.** Pipeline totals, filters by sync status, one-click retry and CSV export, behind a password. Exported cells are protected against spreadsheet formula injection.
- **JSON API.** `POST /api/leads` for landing pages and other tools.

## Quick start

```bash
git clone https://github.com/Micheleflare/lead-capture-crm.git
cd lead-capture-crm
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env          # set ADMIN_PASSWORD, and CRM_WEBHOOK_URL if you have one

export $(grep -v '^#' .env | xargs)
flask --app app seed-demo     # optional: 3 sample leads
flask --app app run
```

- Form: http://127.0.0.1:5000
- Admin: http://127.0.0.1:5000/admin (user `admin`, your `ADMIN_PASSWORD`)

Without `CRM_WEBHOOK_URL`, leads are still saved and show as `skipped` until you connect a CRM and press **Retry sync**.

## API

```bash
curl -X POST http://127.0.0.1:5000/api/leads \
  -H "Content-Type: application/json" \
  -d '{"first_name":"Maria","last_name":"Lopez","email":"maria@lopezbakery.com",
       "phone":"718-555-0142","business_name":"Lopez Bakery","monthly_revenue":"85k",
       "years_in_business":4,"amount_requested":"100k","product_interest":"sba","consent":true}'
```

| Response | Meaning |
| --- | --- |
| `201 {"status":"created","lead_id":1,"score":90,"crm_status":"synced"}` | New lead saved and sent |
| `200 {"status":"duplicate","lead_id":1}` | Already have this lead |
| `422 {"error":"validation_failed","fields":{...}}` | Field-level errors |

### Payload sent to the CRM

```json
{
  "external_id": "lead-1",
  "contact": {"first_name": "Maria", "last_name": "Lopez", "email": "...", "phone": "+17185550142"},
  "company": {"name": "Lopez Bakery", "monthly_revenue": 85000, "years_in_business": 4.0},
  "deal": {"product": "SBA loan", "amount_requested": 100000, "lead_score": 90, "source": "website"}
}
```

## Project layout

```
app/
  __init__.py     routes, admin auth, CSV export, demo-data command
  validation.py   cleaning, validation rules, lead scoring
  crm.py          webhook client with retry/backoff
  db.py           SQLite schema and queries
  templates/      form, thank-you and admin pages
tests/            36 tests (validation, CRM retries, routes, admin auth)
```

## Tests

```bash
pytest -q
```

CI runs the suite on Python 3.10 and 3.12 for every push.

## Production notes

Run behind HTTPS with `gunicorn "app:create_app()"`, set a real `SECRET_KEY` and `ADMIN_PASSWORD`, and add CSRF protection (for example Flask-WTF) and rate limiting before taking public traffic.

## Built with

Python, Flask, SQLite, Requests and pytest.

## License

MIT
