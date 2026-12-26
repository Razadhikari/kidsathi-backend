"""Turn school events into parent notifications.

Each listener only reads the saved object and calls `notify`, so the feature apps
(attendance, daily, photos, messaging, billing) don't need to know about notifications.
"""

from django.db.models.signals import post_save
from django.dispatch import receiver
from django.utils import timezone

from apps.attendance.models import Attendance
from apps.billing.models import Invoice
from apps.core.nepali_date import bs_period
from apps.daily.models import CareLog
from apps.messaging.models import Message, Notice
from apps.notifications.models import Notification
from apps.notifications.services import guardians_of, notify, parents_in
from apps.photos.models import Photo

K = Notification.Kind


def _ne_name(child) -> str:
    return child.full_name_ne or child.display_name


def _clock(dt) -> str:
    return timezone.localtime(dt).strftime("%H:%M")


@receiver(post_save, sender=Notice, dispatch_uid="notify_notice")
def on_notice(sender, instance, created, **kwargs):
    if not created:
        return
    notice = instance

    notify(
        parents_in(notice.school, notice.classroom),
        kind=K.NOTICE,
        key=f"notice:{notice.id}",
        title=f"New notice: {notice.title}",
        title_ne=f"नयाँ सूचना: {notice.title}",
        body=notice.body[:140],
        target=f"notice:{notice.id}",
        school=notice.school,
    )


@receiver(post_save, sender=Attendance, dispatch_uid="notify_attendance")
def on_attendance(sender, instance, **kwargs):
    att = instance
    child = att.child
    parents = guardians_of([child])
    if att.check_in_at:
        notify(
            parents,
            kind=K.CHECK_IN,
            key=f"check_in:{att.id}",
            title=f"{child.display_name} was dropped off at {_clock(att.check_in_at)}",
            title_ne=f"{_ne_name(child)} {_clock(att.check_in_at)} मा विद्यालय आइपुग्यो",
            target="today",
            school=att.school,
            child=child,
            bump=False,
        )
    if att.check_out_at:
        notify(
            parents,
            kind=K.CHECK_OUT,
            key=f"check_out:{att.id}",
            title=f"{child.display_name} was picked up at {_clock(att.check_out_at)}",
            title_ne=f"{_ne_name(child)} लाई {_clock(att.check_out_at)} मा लगियो",
            target="today",
            school=att.school,
            child=child,
            bump=False,
        )


@receiver(post_save, sender=CareLog, dispatch_uid="notify_care_log")
def on_care_log(sender, instance, created, **kwargs):
    if not created:
        return
    log = instance
    child = log.child
    detail = f"{log.get_kind_display()}" + (f": {log.details}" if log.details else "")
    notify(
        guardians_of([child]),
        kind=K.DAILY,
        key=f"daily:{child.id}:{log.date.isoformat()}",
        title=f"New in {child.display_name}'s day",
        title_ne=f"{_ne_name(child)} को दिनमा नयाँ अपडेट",
        body=detail,
        target=f"today:{log.date.isoformat()}",
        school=log.school,
        child=child,
    )


@receiver(post_save, sender=Photo, dispatch_uid="notify_photo")
def on_photo(sender, instance, created, **kwargs):
    if not created:
        return
    album = instance.album

    notify(
        parents_in(album.school, album.classroom),
        kind=K.PHOTOS,
        key=f"photos:{album.id}",
        title=f"New photos: {album.title}",
        title_ne=f"नयाँ फोटो: {album.title}",
        target="photos",
        school=album.school,
    )


@receiver(post_save, sender=Message, dispatch_uid="notify_message")
def on_message(sender, instance, created, **kwargs):
    if not created:
        return
    msg = instance
    thread = msg.thread

    others = [u for u in thread.participants.all() if u.pk != msg.sender_id]
    name = msg.sender.full_name if msg.sender else "School"
    notify(
        others,
        kind=K.MESSAGE,
        key=f"thread:{thread.id}",
        title=f"New message from {name}",
        title_ne=f"{name} बाट नयाँ सन्देश",
        body=msg.body[:140],
        target=f"thread:{thread.id}",
        school=thread.school,
        child=thread.child,
    )


@receiver(post_save, sender=Invoice, dispatch_uid="notify_invoice")
def on_invoice(sender, instance, created, **kwargs):
    if not created:
        return
    inv = instance
    child = inv.child
    notify(
        guardians_of([child]),
        kind=K.INVOICE,
        key=f"invoice:{inv.id}",
        title=f"New bill for {child.display_name}: {bs_period(inv.bs_year, inv.bs_month)}",
        title_ne=f"{_ne_name(child)} को नयाँ बिल: {bs_period(inv.bs_year, inv.bs_month, 'ne')}",
        target="fees",
        school=inv.school,
        child=child,
    )
