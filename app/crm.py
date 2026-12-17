"""Push validated leads to a CRM over a webhook.

Works with any CRM or automation tool that accepts a JSON POST (HubSpot
workflows, Zapier, Make, a custom endpoint). Retries with exponential
backoff on network errors and 5xx/429 responses; 4xx errors are not retried
because resending the same payload will not fix them.
"""

from __future__ import annotations

import time
from dataclasses import dataclass

import requests

from .validation import PRODUCTS


@dataclass
class SyncResult:
    ok: bool
    status: str  # synced | failed | skipped
    detail: str
    crm_id: str | None = None


def build_payload(lead: dict) -> dict:
    return {
        "external_id": f"lead-{lead['id']}",
        "contact": {
            "first_name": lead["first_name"],
            "last_name": lead["last_name"],
            "email": lead["email"],
            "phone": lead["phone"],
        },
        "company": {
            "name": lead["business_name"],
            "monthly_revenue": lead["monthly_revenue"],
            "years_in_business": lead["years_in_business"],
        },
        "deal": {
            "product": PRODUCTS.get(lead["product_interest"], lead["product_interest"]),
            "amount_requested": lead["amount_requested"],
            "lead_score": lead["score"],
            "source": lead["source"],
            "notes": lead["notes"],
        },
        "created_at": lead["created_at"],
    }


class CRMClient:
    def __init__(
        self,
        webhook_url: str | None,
        api_key: str | None = None,
        max_attempts: int = 3,
        backoff: float = 0.5,
        timeout: float = 10,
        session: requests.Session | None = None,
        sleep=time.sleep,
    ):
        self.webhook_url = webhook_url
        self.api_key = api_key
        self.max_attempts = max_attempts
        self.backoff = backoff
        self.timeout = timeout
        self.session = session or requests.Session()
        self.sleep = sleep

    def push(self, lead: dict) -> SyncResult:
        if not self.webhook_url:
            return SyncResult(False, "skipped", "CRM_WEBHOOK_URL not set")

        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        payload = build_payload(lead)
        last = ""
        for attempt in range(1, self.max_attempts + 1):
            try:
                res = self.session.post(
                    self.webhook_url, json=payload, headers=headers, timeout=self.timeout
                )
            except requests.RequestException as exc:
                last = f"attempt {attempt}: {type(exc).__name__}"
            else:
                if res.status_code < 300:
                    crm_id = None
                    try:
                        body = res.json()
                        crm_id = str(body.get("id") or body.get("crm_id") or "") or None
                    except ValueError:
                        pass
                    return SyncResult(True, "synced", f"HTTP {res.status_code}", crm_id)
                last = f"attempt {attempt}: HTTP {res.status_code}"
                if res.status_code < 500 and res.status_code != 429:
                    break  # client error: retrying won't help
            if attempt < self.max_attempts:
                self.sleep(self.backoff * 2 ** (attempt - 1))
        return SyncResult(False, "failed", last)
