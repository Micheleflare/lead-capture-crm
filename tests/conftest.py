import pytest

from app import create_app
from app.crm import SyncResult


class FakeCRM:
    """Records pushes instead of calling a real webhook."""

    def __init__(self, result: SyncResult | None = None):
        self.result = result or SyncResult(True, "synced", "HTTP 200", "crm-1")
        self.pushed = []

    def push(self, lead):
        self.pushed.append(lead)
        return self.result


@pytest.fixture
def crm():
    return FakeCRM()


@pytest.fixture
def app(tmp_path, crm):
    return create_app(
        {
            "TESTING": True,
            "DATABASE": str(tmp_path / "test.db"),
            "ADMIN_PASSWORD": "secret",
            "CRM_CLIENT": crm,
            "SECRET_KEY": "test",
        }
    )


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def lead():
    return {
        "first_name": "maria",
        "last_name": "LOPEZ",
        "email": "Maria@LopezBakery.com",
        "phone": "(718) 555-0142",
        "business_name": "Lopez Bakery",
        "monthly_revenue": "85k",
        "years_in_business": "4",
        "amount_requested": "$100,000",
        "product_interest": "sba",
        "consent": "on",
    }
