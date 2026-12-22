from datetime import date, timedelta

import pytest

from apps.accounts import sms
from apps.core.nepali_date import bs_month_start
from apps.finance.models import Expense, ExpenseCategory
from apps.finance.services import fiscal_months, fiscal_year_of

pytestmark = pytest.mark.django_db

MANGSIR = {"bs_year": 2083, "bs_month": 8}


def mangsir(day):
    """An AD date inside Mangsir 2083 (in the past, so allowed for expenses)."""
    return (bs_month_start(2083, 8) + timedelta(days=day - 1)).isoformat()


def bill_and_pay(api, child, amount="5000", method="cash", paid_on=None):
    """Tuition 8,500 for Mangsir 2083, then a payment against it."""
    item = api.post("/api/v1/fee-items/", {"name": "Monthly tuition", "amount": "8500"}, format="json").data["id"]
    api.post("/api/v1/child-fees/", {"child": str(child.id), "fee_item": item}, format="json")
    api.post("/api/v1/invoices/generate/", MANGSIR, format="json")
    inv = api.get("/api/v1/invoices/").data["results"][0]
    r = api.post(
        f"/api/v1/invoices/{inv['id']}/payments/",
        {"amount": amount, "method": method, "paid_on": paid_on or mangsir(5)},
        format="json",
    )
    assert r.status_code == 201, r.content
    return inv


def category(api, name="Rent"):
    cats = api.get("/api/v1/expense-categories/").data
    return next(c["id"] for c in cats if c["name"] == name)


def spend(api, amount, name="Rent", **extra):
    body = {"category": category(api, name), "amount": amount, "spent_on": mangsir(10), **extra}
    r = api.post("/api/v1/expenses/", body, format="json")
    assert r.status_code == 201, r.content
    return r


# --- Categories -----------------------------------------------------------------


def test_school_gets_starter_categories_once(as_user, admin_user, school):
    api = as_user(admin_user, school)
    first = api.get("/api/v1/expense-categories/").data
    assert {"Salaries", "Rent", "Other"} <= {c["name"] for c in first}
    assert next(c for c in first if c["name"] == "Salaries")["name_ne"] == "तलब"
    api.get("/api/v1/expense-categories/")
    assert ExpenseCategory.objects.filter(school=school).count() == len(first)


def test_duplicate_category_name_is_refused(as_user, admin_user, school):
    api = as_user(admin_user, school)
    api.get("/api/v1/expense-categories/")
    r = api.post("/api/v1/expense-categories/", {"name": "rent"}, format="json")
    assert r.status_code == 400


def test_category_with_expenses_cannot_be_deleted(as_user, admin_user, school):
    api = as_user(admin_user, school)
    spend(api, "20000")
    r = api.delete(f"/api/v1/expense-categories/{category(api)}/")
    assert r.status_code == 400
    assert "Turn it off" in r.data["detail"]


# --- Expenses ---------------------------------------------------------------------


def test_record_expense(as_user, admin_user, school):
    api = as_user(admin_user, school)
    r = spend(api, "25000", paid_to="Ram Landlord", method="bank", reference="CHQ-77")
    assert r.data["category_name"] == "Rent"
    assert r.data["method_label"] == "Bank transfer"
    assert r.data["recorded_by_name"] == "Asha Admin"
    assert r.data["spent_on_bs_display"].startswith("2083-08-")


def test_expense_can_be_entered_with_nepali_date(as_user, admin_user, school):
    api = as_user(admin_user, school)
    body = {"category": category(api, "Salaries"), "amount": "15000", "spent_on_bs": "२०८३-०८-१५"}
    r = api.post("/api/v1/expenses/", body, format="json")
    assert r.status_code == 201, r.content
    assert r.data["spent_on_bs_display"] == "2083-08-15"


def test_expense_rules(as_user, admin_user, school, other_school):
    api = as_user(admin_user, school)
    rent = category(api)
    future = (date.today() + timedelta(days=30)).isoformat()
    assert api.post("/api/v1/expenses/", {"category": rent, "amount": "0"}, format="json").status_code == 400
    assert (
        api.post("/api/v1/expenses/", {"category": rent, "amount": "10", "spent_on": future}, format="json").status_code
        == 400
    )
    foreign = ExpenseCategory.objects.create(school=other_school, name="Rent")
    r = api.post("/api/v1/expenses/", {"category": str(foreign.id), "amount": "10"}, format="json")
    assert r.status_code == 400


def test_expenses_filtered_by_nepali_month(as_user, admin_user, school):
    api = as_user(admin_user, school)
    spend(api, "1000")
    spend(api, "2000", spent_on=(bs_month_start(2083, 7) + timedelta(days=1)).isoformat())  # Kartik
    r = api.get("/api/v1/expenses/", MANGSIR)
    assert [e["amount"] for e in r.data["results"]] == ["1000.00"]


def test_teachers_and_parents_cannot_see_finance(as_user, teacher, parent, school):
    for user in (teacher, parent):
        api = as_user(user, school)
        for url in (
            "/api/v1/expenses/",
            "/api/v1/expense-categories/",
            "/api/v1/finance/summary/",
            "/api/v1/finance/dues/",
        ):
            assert api.get(url).status_code == 403, url


def test_other_schools_expenses_are_invisible(as_user, admin_user, school, other_school):
    cat = ExpenseCategory.objects.create(school=other_school, name="Rent")
    Expense.objects.create(school=other_school, category=cat, amount="999", spent_on=mangsir(3))
    api = as_user(admin_user, school)
    assert api.get("/api/v1/expenses/").data["results"] == []


# --- Reports ------------------------------------------------------------------------


def test_month_summary(as_user, admin_user, school, child):
    api = as_user(admin_user, school)
    bill_and_pay(api, child, "5000", "cash")
    spend(api, "3000", "Rent")
    spend(api, "500", "Learning materials")

    r = api.get("/api/v1/finance/summary/", MANGSIR)
    assert r.status_code == 200, r.content
    d = r.data
    assert d["period"] == "Mangsir 2083"
    assert (d["income"], d["expenses"], d["net"]) == ("5000.00", "3500.00", "1500.00")
    assert d["income_by_method"] == [{"method": "cash", "label": "Cash", "amount": "5000.00"}]
    assert [c["name"] for c in d["expenses_by_category"]] == ["Rent", "Learning materials"]
    assert (d["billed"], d["billed_collected"], d["outstanding_dues"]) == ("8500.00", "5000.00", "3500.00")


def test_payment_counts_in_the_month_it_was_paid(as_user, admin_user, school, child):
    api = as_user(admin_user, school)
    bill_and_pay(
        api, child, "8500", paid_on=(bs_month_start(2083, 7) + timedelta(days=2)).isoformat()
    )  # paid in Kartik
    assert api.get("/api/v1/finance/summary/", MANGSIR).data["income"] == "0.00"
    assert api.get("/api/v1/finance/summary/", {"bs_year": 2083, "bs_month": 7}).data["income"] == "8500.00"


def test_bad_month_is_refused(as_user, admin_user, school):
    api = as_user(admin_user, school)
    assert api.get("/api/v1/finance/summary/", {"bs_year": 2083, "bs_month": 13}).status_code == 400


def test_fiscal_year_runs_shrawan_to_asar():
    assert fiscal_months(2083)[0] == (2083, 4)
    assert fiscal_months(2083)[-1] == (2084, 3)
    assert fiscal_year_of(2083, 8) == 2083
    assert fiscal_year_of(2084, 2) == 2083


def test_year_report(as_user, admin_user, school, child):
    api = as_user(admin_user, school)
    bill_and_pay(api, child, "5000")
    spend(api, "2000")
    r = api.get("/api/v1/finance/year/", {"fiscal_year": 2083})
    assert r.status_code == 200, r.content
    assert r.data["label"] == "2083/84"
    assert len(r.data["months"]) == 12
    assert r.data["months"][0]["period"] == "Shrawan 2083"
    mangsir_row = next(m for m in r.data["months"] if m["bs_month"] == 8)
    assert (mangsir_row["income"], mangsir_row["expenses"], mangsir_row["net"]) == ("5000.00", "2000.00", "3000.00")
    assert (r.data["income"], r.data["expenses"], r.data["net"]) == ("5000.00", "2000.00", "3000.00")


# --- Dues and reminders --------------------------------------------------------------


def test_dues_list(as_user, admin_user, school, child):
    api = as_user(admin_user, school)
    bill_and_pay(api, child, "5000")
    r = api.get("/api/v1/finance/dues/")
    assert r.status_code == 200
    assert r.data["total_due"] == "3500.00"
    row = r.data["children"][0]
    assert (row["child_name"], row["total_due"], row["months"]) == ("Aarav", "3500.00", 1)
    assert row["guardian_phone"].endswith("9800000003")
    assert row["invoices"][0]["period"] == "Mangsir 2083"


def test_fully_paid_child_has_no_dues(as_user, admin_user, school, child):
    api = as_user(admin_user, school)
    bill_and_pay(api, child, "8500")
    assert api.get("/api/v1/finance/dues/").data == {"total_due": "0.00", "children": []}


def test_fee_reminder_sms_once_a_day(as_user, admin_user, school, child, parent):
    api = as_user(admin_user, school)
    bill_and_pay(api, child, "5000")
    r = api.post("/api/v1/finance/dues/remind/", {"children": [str(child.id)]}, format="json")
    assert r.status_code == 200, r.content
    assert r.data["sent"] == 1
    assert len(sms.outbox) == 1
    assert sms.outbox[0]["to"] == parent.phone_number
    assert "3,500.00" in sms.outbox[0]["text"]

    again = api.post("/api/v1/finance/dues/remind/", {"children": [str(child.id)]}, format="json")
    assert again.data["sent"] == 0
    assert again.data["skipped"][0]["reason"] == "reminded_today"
    assert len(sms.outbox) == 1


def test_reminder_skips_children_without_dues(as_user, admin_user, school, child):
    api = as_user(admin_user, school)
    r = api.post("/api/v1/finance/dues/remind/", {"children": [str(child.id)]}, format="json")
    assert r.data["sent"] == 0
    assert r.data["skipped"][0]["reason"] == "no_dues"
    assert sms.outbox == []
