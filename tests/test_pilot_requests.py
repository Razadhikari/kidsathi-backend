import pytest

from apps.accounts import sms
from apps.schools.models import PilotRequest

pytestmark = pytest.mark.django_db

URL = "/api/v1/public/pilot-requests/"


def book(api, **extra):
    body = {
        "school_name": "Little Stars Montessori",
        "contact_name": "Gita Rai",
        "role": "principal",
        "phone_number": "9801234567",
        "province": "Koshi",
        "district": "Jhapa",
        "municipality": "Birtamod Municipality",
        "ward": 5,
        "children_count": 45,
        "start_month": "Baisakh 2084",
        "message": "We want to try attendance and the parent app.",
        **extra,
    }
    return api.post(URL, body, format="json")


@pytest.fixture(autouse=True)
def _clear_outbox():
    sms.outbox.clear()


def test_school_can_book_a_pilot_without_login(api):
    res = book(api)
    assert res.status_code == 201
    req = PilotRequest.objects.get()
    assert req.school_name == "Little Stars Montessori"
    assert req.phone_number == "+9779801234567"  # normalised
    assert req.status == PilotRequest.Status.NEW
    assert req.language == "en"
    assert (req.province, req.municipality, req.ward) == ("Koshi", "Birtamod Municipality", 5)


def test_school_gets_a_thank_you_sms_in_its_language(api):
    book(api, language="ne")
    assert len(sms.outbox) == 1
    assert sms.outbox[0]["to"] == "+9779801234567"
    assert "धन्यवाद" in sms.outbox[0]["text"]


def test_team_is_notified_when_phone_is_set(api, settings):
    settings.PILOT_NOTIFY_PHONE = "+9779806014328"
    book(api)
    to = [m["to"] for m in sms.outbox]
    assert "+9779806014328" in to
    assert any("Little Stars" in m["text"] for m in sms.outbox if m["to"] == "+9779806014328")


@pytest.mark.parametrize(
    "field,value",
    [
        ("school_name", ""),
        ("contact_name", ""),
        ("district", ""),
        ("phone_number", "12345"),
        ("children_count", 0),
        ("ward", 0),
        ("ward", 34),
    ],
)
def test_bad_or_missing_fields_are_rejected(api, field, value):
    res = book(api, **{field: value})
    assert res.status_code == 400
    assert field in res.data
    assert PilotRequest.objects.count() == 0


def test_unknown_language_falls_back_to_english(api):
    book(api, language="de")
    assert PilotRequest.objects.get().language == "en"


def test_key_is_required_when_configured(api, settings):
    settings.PILOT_API_KEY = "secret-key"
    assert book(api).status_code == 403
    res = api.post(
        URL,
        {
            "school_name": "A",
            "contact_name": "B",
            "phone_number": "9801234567",
            "district": "Jhapa",
        },
        format="json",
        HTTP_X_PILOT_KEY="secret-key",
    )
    assert res.status_code == 201


def test_rate_limited(api):
    codes = [book(api, phone_number=f"98012345{i:02d}").status_code for i in range(6)]
    assert codes[:5] == [201] * 5
    assert codes[5] == 429
