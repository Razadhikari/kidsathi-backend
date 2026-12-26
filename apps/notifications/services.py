from django.utils import timezone

from apps.children.models import Child
from apps.notifications.models import Notification

TEXT_LIMIT = 300


def guardians_of(children) -> set:
    """Users linked as guardian to any of these children."""
    users = set()
    for child in children:
        users.update(link.user for link in child.guardian_links.all())
    return users


def parents_in(school, classroom=None) -> set:
    """Guardians of the active children of a school, or of one class."""
    children = Child.objects.filter(school=school, is_active=True).prefetch_related("guardian_links__user")
    if classroom is not None:
        children = children.filter(classroom=classroom)
    return guardians_of(children)


def notify(users, *, kind, key, title, title_ne="", body="", target="", school=None, child=None, bump=True):
    """Create or refresh one notification per user.

    bump=True: a repeat of the same key moves it to the top again and marks it unread.
    bump=False: a repeat is ignored (e.g. a check-in that is saved twice).
    """
    now = timezone.now()
    for user in users:
        if user is None or not user.is_active:
            continue
        values = {
            "kind": kind,
            "title": title[:200],
            "title_ne": title_ne[:200],
            "body": body[:TEXT_LIMIT],
            "target": target,
            "school": school,
            "child": child,
        }
        if bump:
            Notification.objects.update_or_create(
                user=user, key=key, defaults={**values, "bumped_at": now, "read_at": None}
            )
        else:
            Notification.objects.get_or_create(user=user, key=key, defaults={**values, "bumped_at": now})


def unread_count(user) -> int:
    return Notification.objects.filter(user=user, read_at__isnull=True).count()


def mark_read(user, ids=None) -> int:
    qs = Notification.objects.filter(user=user, read_at__isnull=True)
    if ids:
        qs = qs.filter(id__in=ids)
    return qs.update(read_at=timezone.now())
