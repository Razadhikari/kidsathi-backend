"""School finance: monthly overview, fiscal-year report, dues and fee reminders.

Income = fee payments received (billing.Payment, by the date they were paid).
Expenses = finance.Expense, by the date the money was spent.
Both are grouped by Nepali (BS) month. Nepal's fiscal year runs Shrawan → Asar.
"""

from collections import defaultdict
from datetime import timedelta
from decimal import Decimal

from django.core.cache import cache
from django.db.models import DecimalField, F, Sum
from django.db.models.functions import Coalesce
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.accounts.sms import send_sms
from apps.billing.models import Invoice, Payment
from apps.billing.services import npr
from apps.children.models import Child
from apps.core.nepali_date import BS_MONTHS_EN, BS_MONTHS_NE, bs_month_start, bs_period, to_bs
from apps.finance.models import Expense, ExpenseCategory
from apps.notifications.models import Notification
from apps.notifications.services import notify

ZERO = Decimal("0")
FISCAL_START_MONTH = 4  # Shrawan
OPEN = [Invoice.Status.UNPAID, Invoice.Status.PARTIAL]
REMINDER_GAP_SECONDS = 20 * 60 * 60  # one fee reminder per child per day at most

DEFAULT_CATEGORIES = [
    ("Salaries", "तलब"),
    ("Rent", "घर भाडा"),
    ("Electricity & water", "बिजुली र पानी"),
    ("Internet & phone", "इन्टरनेट र फोन"),
    ("Learning materials", "सिकाइ सामग्री"),
    ("Food & snacks", "खाजा"),
    ("Transport & fuel", "यातायात र इन्धन"),
    ("Repairs & maintenance", "मर्मत सम्भार"),
    ("Events & programs", "कार्यक्रम"),
    ("Taxes & fees", "कर तथा दस्तुर"),
    ("Other", "अन्य"),
]


def money(value) -> str:
    return f"{(value or ZERO):.2f}"


def _sum(qs, expr="amount"):
    return qs.aggregate(t=Coalesce(Sum(expr), ZERO, output_field=DecimalField()))["t"]


def ensure_default_categories(school) -> None:
    """Give a school the starter expense categories the first time it opens Finance."""
    if not ExpenseCategory.objects.filter(school=school).exists():
        ExpenseCategory.objects.bulk_create(
            [ExpenseCategory(school=school, name=n, name_ne=ne) for n, ne in DEFAULT_CATEGORIES],
            ignore_conflicts=True,
        )


# --- Nepali months ------------------------------------------------------------


def next_bs_month(year: int, month: int) -> tuple[int, int]:
    return (year + 1, 1) if month == 12 else (year, month + 1)


def bs_month_range(year: int, month: int):
    """First and last AD date of a BS month."""
    if not 1 <= month <= 12:
        raise ValidationError({"bs_month": "Month must be 1–12."})
    try:
        start = bs_month_start(year, month)
        end = bs_month_start(*next_bs_month(year, month)) - timedelta(days=1)
    except (ValueError, OverflowError, KeyError, IndexError):
        raise ValidationError({"bs_year": "That Nepali month is outside the supported range."}) from None
    return start, end


def fiscal_year_of(year: int, month: int) -> int:
    """Fiscal year 2083/84 starts Shrawan 2083 → returns 2083 for Shrawan 2083 … Asar 2084."""
    return year if month >= FISCAL_START_MONTH else year - 1


def fiscal_months(fy: int) -> list[tuple[int, int]]:
    return [(fy, m) for m in range(FISCAL_START_MONTH, 13)] + [(fy + 1, m) for m in range(1, FISCAL_START_MONTH)]


def _period(year, month):
    return {
        "bs_year": year,
        "bs_month": month,
        "period": bs_period(year, month),
        "period_ne": bs_period(year, month, "ne"),
    }


# --- Reports --------------------------------------------------------------------


def outstanding_dues(school) -> Decimal:
    return _sum(Invoice.objects.filter(school=school, status__in=OPEN), F("total") - F("amount_paid"))


def month_summary(school, year: int, month: int) -> dict:
    start, end = bs_month_range(year, month)
    payments = Payment.objects.filter(school=school, paid_on__range=(start, end))
    expenses = Expense.objects.filter(school=school, spent_on__range=(start, end))
    method_labels = dict(Payment.Method.choices)

    by_method = [
        {
            "method": row["method"],
            "label": method_labels.get(row["method"], row["method"]),
            "amount": money(row["amount"]),
        }
        for row in payments.values("method").annotate(amount=Sum("amount")).order_by("-amount")
    ]
    by_category = [
        {
            "category": str(row["category_id"]),
            "name": row["category__name"],
            "name_ne": row["category__name_ne"],
            "amount": money(row["amount"]),
        }
        for row in expenses.values("category_id", "category__name", "category__name_ne")
        .annotate(amount=Sum("amount"))
        .order_by("-amount")
    ]
    month_bills = Invoice.objects.filter(school=school, bs_year=year, bs_month=month).exclude(
        status=Invoice.Status.CANCELLED
    )
    income, spent = _sum(payments), _sum(expenses)
    return {
        **_period(year, month),
        "from": start.isoformat(),
        "to": end.isoformat(),
        "income": money(income),
        "income_by_method": by_method,
        "payments_count": payments.count(),
        "expenses": money(spent),
        "expenses_by_category": by_category,
        "expenses_count": expenses.count(),
        "net": money(income - spent),
        "billed": money(_sum(month_bills, "total")),
        "billed_collected": money(_sum(month_bills, "amount_paid")),
        "outstanding_dues": money(outstanding_dues(school)),
    }


def year_report(school, fy: int) -> dict:
    """Income vs expenses for each month of fiscal year fy/fy+1 (Shrawan → Asar)."""
    months, total_in, total_out = [], ZERO, ZERO
    for year, month in fiscal_months(fy):
        start, end = bs_month_range(year, month)
        income = _sum(Payment.objects.filter(school=school, paid_on__range=(start, end)))
        spent = _sum(Expense.objects.filter(school=school, spent_on__range=(start, end)))
        total_in, total_out = total_in + income, total_out + spent
        months.append(
            {
                **_period(year, month),
                "month_name": BS_MONTHS_EN[month - 1],
                "month_name_ne": BS_MONTHS_NE[month - 1],
                "income": money(income),
                "expenses": money(spent),
                "net": money(income - spent),
            }
        )
    return {
        "fiscal_year": fy,
        "label": f"{fy}/{str(fy + 1)[-2:]}",
        "months": months,
        "income": money(total_in),
        "expenses": money(total_out),
        "net": money(total_in - total_out),
    }


# --- Dues -------------------------------------------------------------------------


def _guardian(child):
    links = sorted(child.guardian_links.all(), key=lambda g: not g.is_primary)
    return links[0].user if links else None


def dues_by_child(school, classroom_id=None) -> dict:
    """Children who still owe fees, biggest amount first."""
    qs = (
        Invoice.objects.filter(school=school, status__in=OPEN)
        .select_related("child", "child__classroom")
        .prefetch_related("child__guardian_links__user")
        .order_by("bs_year", "bs_month")
    )
    if classroom_id:
        qs = qs.filter(child__classroom_id=classroom_id)
    today = timezone.localdate()
    grouped = defaultdict(list)
    for inv in qs:
        grouped[inv.child].append(inv)

    rows = []
    for child, invoices in grouped.items():
        guardian = _guardian(child)
        total = sum((i.balance for i in invoices), ZERO)
        rows.append(
            {
                "child": str(child.id),
                "child_name": str(child),
                "child_name_ne": child.full_name_ne,
                "classroom": child.classroom.name if child.classroom_id else "",
                "guardian_name": guardian.full_name if guardian else "",
                "guardian_phone": guardian.phone_number if guardian else "",
                "total_due": money(total),
                "months": len(invoices),
                "oldest_period": bs_period(invoices[0].bs_year, invoices[0].bs_month),
                "overdue_since": next((to_bs(i.due_date) for i in invoices if i.due_date < today), None),
                "invoices": [
                    {
                        "id": str(i.id),
                        "number": i.number,
                        "period": bs_period(i.bs_year, i.bs_month),
                        "period_ne": bs_period(i.bs_year, i.bs_month, "ne"),
                        "balance": money(i.balance),
                        "due_date": i.due_date.isoformat(),
                        "overdue": i.due_date < today,
                    }
                    for i in invoices
                ],
                "_total": total,
            }
        )
    rows.sort(key=lambda r: r.pop("_total"), reverse=True)
    return {"total_due": money(sum((Decimal(r["total_due"]) for r in rows), ZERO)), "children": rows}


def reminder_text(*, school, child, total, periods, lang) -> str:
    if lang == "ne":
        school_name = school.name_ne or school.name
        child_name = child.full_name_ne or str(child)
        return (
            f"आदरणीय अभिभावक, {school_name} मा {child_name} को शुल्क रु. {npr(total)} बाँकी छ ({periods})। "
            "कृपया छिटो भुक्तानी गरिदिनुहोला। धन्यवाद।"
        )
    return (
        f"Dear parent, {child}'s school fees of NPR {npr(total)} ({periods}) are unpaid at {school.name}. "
        "Please pay at your earliest convenience. Thank you."
    )


def send_fee_reminders(school, child_ids) -> dict:
    """SMS the main guardian of each child with dues. At most one reminder per child per day."""
    dues = {row["child"]: row for row in dues_by_child(school)["children"]}
    sent, skipped = [], []
    children = Child.objects.filter(school=school, id__in=child_ids).prefetch_related("guardian_links__user")
    for child in children:
        row = dues.get(str(child.id))
        guardian = _guardian(child)
        key = f"fee-reminder:{child.id}"
        if row is None:
            skipped.append({"child": str(child.id), "child_name": str(child), "reason": "no_dues"})
        elif guardian is None:
            skipped.append({"child": str(child.id), "child_name": str(child), "reason": "no_guardian"})
        elif cache.get(key):
            skipped.append({"child": str(child.id), "child_name": str(child), "reason": "reminded_today"})
        else:
            lang = guardian.preferred_language
            periods = ", ".join(i["period_ne" if lang == "ne" else "period"] for i in row["invoices"])
            send_sms(
                guardian.phone_number,
                reminder_text(
                    school=school,
                    child=child,
                    total=Decimal(row["total_due"]),
                    periods=periods,
                    lang=lang,
                ),
            )
            cache.set(key, True, REMINDER_GAP_SECONDS)
            notify(
                [guardian],
                kind=Notification.Kind.FEE_REMINDER,
                key=f"fee-reminder:{child.id}:{timezone.localdate().isoformat()}",
                title=f"Fees unpaid for {child.display_name}: NPR {npr(Decimal(row['total_due']))}",
                title_ne=f"{child.full_name_ne or child.display_name} को शुल्क बाँकी: रु. {npr(Decimal(row['total_due']))}",
                body=periods,
                target="fees",
                school=school,
                child=child,
            )
            sent.append({"child": str(child.id), "child_name": str(child)})
    return {"sent": len(sent), "sent_to": sent, "skipped": skipped}
