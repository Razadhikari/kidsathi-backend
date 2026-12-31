from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.accounts.models import User
from apps.accounts.sms import send_sms
from apps.schools.models import Classroom, Membership, School


@transaction.atomic
def invite_member(
    *, school: School, phone_number: str, full_name: str, role: str, email: str | None = None
) -> Membership:
    """Create (or reuse) the person by phone number and give them a role in the school.

    Parents can't sign themselves up: they can only log in after a school invites them.
    """
    user = User.objects.filter(phone_number=phone_number).first()
    if user is None:
        user = User.objects.create_user(phone_number, full_name=full_name, email=email or None)
    elif full_name and not user.full_name:
        user.full_name = full_name
        user.save(update_fields=["full_name"])

    membership, created = Membership.objects.get_or_create(user=user, school=school, role=role)
    if not created and not membership.is_active:
        membership.is_active = True
        membership.save(update_fields=["is_active"])
    return membership


@transaction.atomic
def remove_member(membership: Membership) -> None:
    """Switch off one role in a school, together with the access that came with it.

    Parent role: they are unlinked from their children at this school.
    Staff role: they stop being a class guide and leave message threads, except threads about their own children.
    Safe to repeat, e.g. for someone who was removed before this clean-up existed.
    """
    from apps.children.models import ChildGuardian
    from apps.messaging.models import Thread, ThreadParticipant

    school, user = membership.school, membership.user
    membership.is_active = False
    membership.save(update_fields=["is_active", "updated_at"])

    if membership.role == Membership.Role.PARENT:
        ChildGuardian.objects.filter(user=user, child__school=school).delete()

    # Someone can hold several roles: a teacher or admin who only loses another role keeps classes and threads.
    guide_roles = [Membership.Role.SCHOOL_ADMIN, Membership.Role.TEACHER]
    if Membership.objects.filter(user=user, school=school, role__in=guide_roles, is_active=True).exists():
        return
    Classroom.guides.through.objects.filter(classroom__school=school, user=user).delete()
    own_children = ChildGuardian.objects.filter(user=user, child__school=school).values_list("child_id", flat=True)
    threads = Thread.objects.filter(school=school).exclude(child_id__in=list(own_children))
    ThreadParticipant.objects.filter(user=user, thread__in=threads).delete()


INVITE_MESSAGES = {
    "ne": "नमस्ते {name}! {school} ले तपाईंलाई KidSathi मा {child} को अभिभावकका रूपमा थप्नुभएको छ। "
    "KidSathi एप डाउनलोड गरी यही मोबाइल नम्बरबाट लगइन गर्नुहोस्।{link}",
    "en": "Namaste {name}! {school} has added you to KidSathi as {child}'s parent. "
    "Download the KidSathi app and log in with this mobile number.{link}",
}


def send_parent_invite(*, user: User, school: School, child_name: str) -> None:
    """SMS telling a parent they were added, and how to log in (no password needed: they get a code)."""
    template = INVITE_MESSAGES.get(user.preferred_language, INVITE_MESSAGES["ne"])
    link = f" {settings.APP_DOWNLOAD_URL}" if settings.APP_DOWNLOAD_URL else ""
    send_sms(
        user.phone_number,
        template.format(name=user.full_name or "", school=school.name, child=child_name, link=link),
    )


MAX_PENDING_REQUESTS_PER_NUMBER = 3


def create_access_request(
    *, school: School, phone_number: str, full_name: str, child_name: str, relation: str, message: str
) -> None:
    """Store a parent's request to join. Quietly does nothing when there's no need (already a parent here)
    or when the number is spamming, so the answer never reveals who is registered."""
    from apps.schools.models import AccessRequest

    if Membership.objects.filter(
        school=school, user__phone_number=phone_number, role=Membership.Role.PARENT, is_active=True
    ).exists():
        return
    pending = AccessRequest.objects.filter(phone_number=phone_number, status=AccessRequest.Status.PENDING)
    existing = pending.filter(school=school).first()
    fields = {"full_name": full_name, "child_name": child_name, "relation": relation, "message": message}
    if existing:  # asked again: just update the details
        for name, value in fields.items():
            setattr(existing, name, value)
        existing.save()
        return
    if pending.count() >= MAX_PENDING_REQUESTS_PER_NUMBER:
        return
    AccessRequest.objects.create(school=school, phone_number=phone_number, **fields)


class AccessRequestError(Exception):
    pass


def approve_access_request(*, request_obj, child, relation: str, is_primary: bool, approved_by: User):
    """Create the parent's login, link them to the child and send the SMS invite."""
    from apps.children.models import ChildGuardian
    from apps.schools.models import AccessRequest

    with transaction.atomic():
        request_obj = AccessRequest.objects.select_for_update().get(pk=request_obj.pk)
        if request_obj.status != AccessRequest.Status.PENDING:
            raise AccessRequestError("This request was already handled.")
        membership = invite_member(
            school=request_obj.school,
            phone_number=request_obj.phone_number,
            full_name=request_obj.full_name,
            role=Membership.Role.PARENT,
        )
        _, created = ChildGuardian.objects.update_or_create(
            child=child, user=membership.user, defaults={"relation": relation, "is_primary": is_primary}
        )
        request_obj.status = AccessRequest.Status.APPROVED
        request_obj.handled_by = approved_by
        request_obj.handled_at = timezone.now()
        request_obj.approved_child_id = child.id
        request_obj.save()

    if created:
        send_parent_invite(user=membership.user, school=request_obj.school, child_name=child.display_name)
    return request_obj


def reject_access_request(*, request_obj, rejected_by: User):
    from apps.schools.models import AccessRequest

    with transaction.atomic():
        request_obj = AccessRequest.objects.select_for_update().get(pk=request_obj.pk)
        if request_obj.status != AccessRequest.Status.PENDING:
            raise AccessRequestError("This request was already handled.")
        request_obj.status = AccessRequest.Status.REJECTED
        request_obj.handled_by = rejected_by
        request_obj.handled_at = timezone.now()
        request_obj.save()
    return request_obj


PILOT_SMS_GAP = timedelta(hours=24)


def create_pilot_request(**data):
    """Save a pilot request, tell the SyntaxEdge team and thank the school by SMS.

    Repeated requests from the same number within a day are saved, but send no more SMS.
    """
    from django.conf import settings

    from apps.schools.models import PilotRequest

    texted_recently = PilotRequest.objects.filter(
        phone_number=data["phone_number"], created_at__gte=timezone.now() - PILOT_SMS_GAP
    ).exists()
    req = PilotRequest.objects.create(**data)
    if texted_recently:
        return req
    if settings.PILOT_NOTIFY_PHONE:
        send_sms(
            settings.PILOT_NOTIFY_PHONE,
            f"New KidSathi pilot request: {req.school_name} ({req.municipality or req.district}, {req.district}). "
            f"{req.contact_name} {req.phone_number}",
        )
    if req.language == "ne":
        thanks = (
            f"धन्यवाद! {req.school_name} को किडसाथी पाइलट अनुरोध प्राप्त भयो। हामी १–२ कार्यदिनभित्र फोन गर्नेछौं। – SyntaxEdge"
        )
    else:
        thanks = (
            f"Thank you! We got the KidSathi pilot request for {req.school_name}. "
            "We will call you within 1-2 working days. - SyntaxEdge"
        )
    send_sms(req.phone_number, thanks)
    return req
