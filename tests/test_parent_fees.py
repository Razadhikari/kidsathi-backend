from datetime import timedelta

import pytest

from apps.core.nepali_date import bs_month_start

pytestmark = pytest.mark.django_db


def test_parent_sees_nepali_due_and_payment_dates(as_user, admin_user, parent, school, child):
    api = as_user(admin_user, school)
    item = api.post("/api/v1/fee-items/", {"name": "Monthly tuition", "amount": "8500"}, format="json").data["id"]
    api.post("/api/v1/child-fees/", {"child": str(child.id), "fee_item": item}, format="json")
    api.post("/api/v1/invoices/generate/", {"bs_year": 2083, "bs_month": 8}, format="json")
    inv = api.get("/api/v1/invoices/").data["results"][0]
    paid_on = (bs_month_start(2083, 8) + timedelta(days=4)).isoformat()  # Mangsir 5
    api.post(
        f"/api/v1/invoices/{inv['id']}/payments/",
        {"amount": "3000", "method": "esewa", "paid_on": paid_on},
        format="json",
    )

    mine = as_user(parent).get("/api/v1/my/invoices/").data
    assert len(mine) == 1
    assert mine[0]["due_date_bs"].startswith("2083-08-")
    assert mine[0]["payments"][0]["paid_on_bs"] == "2083-08-05"
    assert mine[0]["payments"][0]["method"] == "esewa"
    assert mine[0]["balance"] == "5500.00"
