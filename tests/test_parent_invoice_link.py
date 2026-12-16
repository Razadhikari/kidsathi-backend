from decimal import Decimal

import pytest

from apps.accounts.models import User
from apps.billing.models import ChildFee, FeeItem, Invoice
from apps.billing.services import cancel_invoice, generate_monthly_invoices
from apps.schools.models import Membership

pytestmark = pytest.mark.django_db


@pytest.fixture
def invoice(school, child):
    item = FeeItem.objects.create(school=school, name="Monthly tuition", amount=Decimal("8500"))
    ChildFee.objects.create(school=school, child=child, fee_item=item)
    generate_monthly_invoices(school=school, bs_year=2083, bs_month=8)
    return Invoice.objects.get()


def test_parent_gets_pdf_link_for_own_invoice(as_user, parent, invoice):
    r = as_user(parent).get(f"/api/v1/my/invoices/{invoice.id}/pdf-link/")
    assert r.status_code == 200
    assert r.data["pdf_url"].startswith("http://testserver/api/v1/public/invoices/")


def test_link_opens_the_public_pdf_route(as_user, parent, invoice, client):
    url = as_user(parent).get(f"/api/v1/my/invoices/{invoice.id}/pdf-link/").data["pdf_url"]
    r = client.get(url.replace("http://testserver", ""))
    assert r.status_code in (200, 503)  # 503 only where the PDF library isn't installed


def test_other_parent_cannot_get_the_link(as_user, school, invoice):
    stranger = User.objects.create_user("9800000088", password="pw-123456", full_name="Other Parent")
    Membership.objects.create(user=stranger, school=school, role=Membership.Role.PARENT)
    r = as_user(stranger).get(f"/api/v1/my/invoices/{invoice.id}/pdf-link/")
    assert r.status_code == 404


def test_cancelled_invoice_has_no_link(as_user, parent, invoice):
    cancel_invoice(invoice)
    r = as_user(parent).get(f"/api/v1/my/invoices/{invoice.id}/pdf-link/")
    assert r.status_code == 404
