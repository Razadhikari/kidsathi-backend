"""Parent app: child profile, consents and the class parent list."""

from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers
from rest_framework.exceptions import ValidationError
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.children.models import Child, ChildConsent, ChildGuardian, ConsentItem
from apps.children.photo import delete_child_photo, photo_response, save_child_photo
from apps.children.serializers import ParentChildSerializer
from apps.core.nepali_date import to_bs
from apps.core.permissions import STAFF_ROLES, school_roles
from apps.core.tenancy import get_request_school

DEFAULT_CONSENTS = [
    (
        "photos_app",
        "Photos in the KidSathi app",
        "KidSathi एपमा फोटो",
        "My child may appear in photos the school shares with parents of the class in this app.",
        "विद्यालयले यो एपमा कक्षाका अभिभावकसँग बाँड्ने फोटोमा मेरो बच्चा देखिन सक्छ।",
    ),
    (
        "social_media",
        "Photos on the school's website and social media",
        "विद्यालयको वेबसाइट र सामाजिक सञ्जालमा फोटो",
        "The school may post photos where my child can be seen on its website, Facebook or similar.",
        "विद्यालयले मेरो बच्चा देखिने फोटो आफ्नो वेबसाइट, फेसबुक आदिमा राख्न सक्छ।",
    ),
    (
        "trips",
        "Short trips outside school",
        "विद्यालय बाहिर छोटो भ्रमण",
        "My child may join walks and short trips (park, library, visits) with the teachers.",
        "मेरो बच्चा शिक्षकसँग नजिकैको पार्क, पुस्तकालय वा छोटो भ्रमणमा जान सक्छ।",
    ),
    (
        "first_aid",
        "First aid and emergency care",
        "प्राथमिक उपचार र आपतकालीन सेवा",
        "If the school can't reach me, staff may give first aid and take my child to a doctor or hospital.",
        "मलाई सम्पर्क गर्न नसकेमा कर्मचारीले प्राथमिक उपचार दिन र बच्चालाई डाक्टर वा अस्पताल लैजान सक्छन्।",
    ),
]

PHOTOS_APP = "photos_app"


def ensure_consent_items(school) -> None:
    """Give a school the starter consent questions the first time they are needed."""
    if ConsentItem.objects.filter(school=school).exists():
        return
    ConsentItem.objects.bulk_create(
        [
            ConsentItem(school=school, code=code, title=t, title_ne=tne, description=d, description_ne=dne, order=i)
            for i, (code, t, tne, d, dne) in enumerate(DEFAULT_CONSENTS)
        ],
        ignore_conflicts=True,
    )


def my_child(request, child_id):
    """The child and my guardian link. Anyone who isn't this child's guardian gets 404."""
    link = get_object_or_404(
        ChildGuardian.objects.select_related("child__school", "child__classroom"),
        child_id=child_id,
        user=request.user,
        child__is_active=True,
        child__school__is_active=True,
    )
    return link.child, link


def usual_sleep_minutes(child):
    """Average nap length over the last 30 days with a recorded wake-up time, or None."""
    from datetime import datetime, timedelta

    from apps.daily.models import CareLog

    since = timezone.localdate() - timedelta(days=30)
    naps = CareLog.objects.filter(child=child, kind="nap", date__gte=since, end_time__isnull=False)
    minutes = [
        (datetime.combine(n.date, n.end_time) - datetime.combine(n.date, n.time)).seconds // 60
        for n in naps
        if n.end_time > n.time
    ]
    return round(sum(minutes) / len(minutes)) if minutes else None


def _person(user):
    return {"name": user.full_name, "phone": user.phone_number}


class ChildProfileView(APIView):
    @extend_schema(responses={200: None})
    def get(self, request, child_id):
        """My child's profile: class, teachers, family members who may pick up, school contact."""
        child, _ = my_child(request, child_id)
        school = child.school
        classroom = child.classroom
        guardians = child.guardian_links.select_related("user").order_by("-is_primary", "created_at")
        return Response(
            {
                "child": ParentChildSerializer(child).data,
                "enrolled_on_bs": to_bs(child.enrolled_on),
                "expected_end_bs": to_bs(child.expected_end_date),
                "sleep_minutes": usual_sleep_minutes(child),
                "classroom": {"name": classroom.name, "age_group": classroom.age_group} if classroom else None,
                "teachers": [{"name": g.full_name} for g in (classroom.guides.all() if classroom else [])],
                "guardians": [
                    {
                        **_person(g.user),
                        "relation": g.relation,
                        "relation_label": g.get_relation_display(),
                        "is_primary": g.is_primary,
                        "can_pickup": g.can_pickup,
                        "is_me": g.user_id == request.user.id,
                    }
                    for g in guardians
                ],
                "school": {
                    "name": school.name,
                    "name_ne": school.name_ne,
                    "phone": school.phone,
                    "email": school.email,
                    "address": school.address,
                    "district": school.district,
                },
            }
        )


# --- Consents -------------------------------------------------------------------------


def consent_rows(child):
    ensure_consent_items(child.school)
    answers = {a.item_id: a for a in ChildConsent.objects.filter(child=child).select_related("answered_by")}
    rows = []
    for item in ConsentItem.objects.filter(school=child.school, is_active=True):
        a = answers.get(item.id)
        rows.append(
            {
                "id": str(item.id),
                "code": item.code,
                "title": item.title,
                "title_ne": item.title_ne,
                "description": item.description,
                "description_ne": item.description_ne,
                "given": a.given if a else None,
                "answered_by": a.answered_by.full_name if a and a.answered_by else "",
                "answered_at": a.answered_at.isoformat() if a else None,
            }
        )
    return rows


class AnswerSerializer(serializers.Serializer):
    given = serializers.BooleanField()


class ConsentsView(APIView):
    @extend_schema(responses={200: None})
    def get(self, request, child_id):
        """The school's consent questions and my child's answers (given: true / false / null = not answered)."""
        child, _ = my_child(request, child_id)
        return Response(consent_rows(child))


class ConsentAnswerView(APIView):
    @extend_schema(request=AnswerSerializer, responses={200: None})
    def put(self, request, child_id, item_id):
        """Give or withdraw one consent. Either guardian may change it at any time."""
        child, _ = my_child(request, child_id)
        item = get_object_or_404(ConsentItem, pk=item_id, school=child.school, is_active=True)
        s = AnswerSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        given = s.validated_data["given"]
        ChildConsent.objects.update_or_create(
            child=child,
            item=item,
            defaults={"given": given, "answered_by": request.user, "answered_at": timezone.now()},
        )
        if item.code == PHOTOS_APP and child.photo_consent != given:
            child.photo_consent = given  # the photo-sharing rule reads this flag
            child.save(update_fields=["photo_consent", "updated_at"])
        return Response(consent_rows(child))


StaffRead = school_roles(read=STAFF_ROLES, write=set())


class ConsentOverviewView(APIView):
    """Staff: every child's consent answers, so teachers know who may join a trip or be photographed."""

    permission_classes = [StaffRead]
    uses_school_header = True

    @extend_schema(parameters=[OpenApiParameter("classroom", str)], responses={200: None})
    def get(self, request):
        school = get_request_school(request)[0]
        ensure_consent_items(school)
        items = list(ConsentItem.objects.filter(school=school, is_active=True))
        children = Child.objects.filter(school=school, is_active=True).select_related("classroom")
        if request.query_params.get("classroom"):
            children = children.filter(classroom_id=request.query_params["classroom"])
        answers = {
            (a.child_id, a.item_id): a.given for a in ChildConsent.objects.filter(child__in=children, item__in=items)
        }
        return Response(
            {
                "items": [{"id": str(i.id), "code": i.code, "title": i.title, "title_ne": i.title_ne} for i in items],
                "children": [
                    {
                        "id": str(c.id),
                        "name": str(c),
                        "classroom": c.classroom.name if c.classroom_id else "",
                        "answers": {str(i.id): answers.get((c.id, i.id)) for i in items},
                    }
                    for c in children
                ],
            }
        )


# --- Class parent list -----------------------------------------------------------------


class ShareSerializer(serializers.Serializer):
    share = serializers.BooleanField()


def class_list(child, me):
    """Families in my child's class who chose to share their contact. Nothing else is shown."""
    if not child.classroom_id:
        return {"classroom": None, "me_sharing": me.share_contact_in_class, "families": []}
    links = (
        ChildGuardian.objects.filter(
            child__classroom_id=child.classroom_id, child__is_active=True, share_contact_in_class=True
        )
        .select_related("child", "user")
        .order_by("child__first_name", "-is_primary")
    )
    families: dict = {}
    for link in links:
        kid = link.child
        fam = families.setdefault(
            kid.id,
            {
                "child": f"{kid.display_name} {kid.last_name[:1]}".strip(),
                "is_mine": kid.id == child.id,
                "guardians": [],
            },
        )
        fam["guardians"].append({**_person(link.user), "relation_label": link.get_relation_display()})
    return {
        "classroom": child.classroom.name,
        "me_sharing": me.share_contact_in_class,
        "families": list(families.values()),
    }


class ClassListView(APIView):
    @extend_schema(responses={200: None})
    def get(self, request, child_id):
        """Class parent list (only parents who opted in)."""
        child, link = my_child(request, child_id)
        return Response(class_list(child, link))

    @extend_schema(request=ShareSerializer, responses={200: None})
    def patch(self, request, child_id):
        """Turn on/off sharing my own name and phone in this class list."""
        child, link = my_child(request, child_id)
        s = ShareSerializer(data=request.data)
        if not s.is_valid():
            raise ValidationError(s.errors)
        link.share_contact_in_class = s.validated_data["share"]
        link.save(update_fields=["share_contact_in_class", "updated_at"])
        return Response(class_list(child, link))


class MyChildPhotoView(APIView):
    """A parent can see, change or remove their own child's profile photo."""

    parser_classes = [MultiPartParser, FormParser]

    @extend_schema(responses={(200, "image/jpeg"): None})
    def get(self, request, child_id):
        child, _ = my_child(request, child_id)
        return photo_response(child)

    @extend_schema(
        request={
            "multipart/form-data": {"type": "object", "properties": {"image": {"type": "string", "format": "binary"}}}
        },
        responses={200: None},
    )
    def post(self, request, child_id):
        child, _ = my_child(request, child_id)
        save_child_photo(child, request.FILES.get("image"))
        return Response(ParentChildSerializer(child).data)

    @extend_schema(responses={204: None})
    def delete(self, request, child_id):
        child, _ = my_child(request, child_id)
        delete_child_photo(child)
        return Response(status=204)
