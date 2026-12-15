from bis.models import User
from common.policies import (
    CAN_SEE_ALL,
    EVERYONE,
    IS_BOARD_MEMBER,
    IS_EDUCATION_MEMBER,
    IS_OFFICE_WORKER,
    IS_SUPERUSER,
    OFFICE_AND_SUPERUSERS,
    Policy,
    StaffPolicy,
    label,
    register,
)
from dateutil.utils import today
from django.db.models import Q
from django.utils import timezone
from other.models import (
    Announcement,
    DashboardItem,
    DonationPoints,
    DonationPointsAggregation,
    DonationPointsColumn,
    DonationPointsSection,
    DuplicateUser,
    SavedFile,
    UserTag,
)

register(DonationPointsAggregation, DonationPointsColumn, DonationPointsSection)(
    StaffPolicy
)
register(SavedFile)(StaffPolicy)


@register(UserTag)
class UserTagPolicy(Policy):
    can_view = can_add = can_change = can_delete = (IS_SUPERUSER, IS_OFFICE_WORKER)


class NoticePolicy(Policy):
    """The office writes notices for everyone or for some roles; the frontend
    shows a user the current ones meant for them."""

    can_view = can_add = can_change = can_delete = OFFICE_AND_SUPERUSERS
    can_view_all_rows = (EVERYONE,)

    def sees_all_rows(self):
        return self.source != "frontend" and super().sees_all_rows()

    def _for_audience(self, queryset):
        audience = Q(for_roles__isnull=True)
        if self.user.is_authenticated:
            audience |= Q(for_roles__in=self.user.roles.all())
        return queryset.filter(audience).distinct()


@register(Announcement)
class AnnouncementPolicy(NoticePolicy):
    @label("Aktuální oznámení pro jeho role")
    def visible_rows(self, queryset):
        now = timezone.now()
        return self._for_audience(queryset.filter(start__lte=now, end__gte=now))


@register(DashboardItem)
class DashboardItemPolicy(NoticePolicy):
    @label("Nadcházející položky nástěnky pro jeho role")
    def visible_rows(self, queryset):
        return self._for_audience(queryset.filter(date__gte=today().date()))


@register(DonationPoints)
class DonationPointsPolicy(Policy):
    can_view = (CAN_SEE_ALL,)
    can_add = can_change = can_delete = (IS_SUPERUSER, IS_OFFICE_WORKER)


@register(DuplicateUser)
class DuplicateUserPolicy(Policy):
    can_view = (
        IS_SUPERUSER,
        IS_OFFICE_WORKER,
        (CAN_SEE_ALL | IS_BOARD_MEMBER | IS_EDUCATION_MEMBER).if_object,
    )
    can_add = can_change = can_delete = (
        IS_SUPERUSER,
        IS_OFFICE_WORKER,
        IS_EDUCATION_MEMBER.if_object,
        IS_BOARD_MEMBER.if_editable.if_object,
    )

    @label("Duplicity mezi lidmi, které vidí")
    def visible_rows(self, queryset):
        users = self.of(User).visible_rows(User.objects.all())
        return queryset.filter(user__in=users, other__in=users)

    @label("Duplicity mezi lidmi, které smí upravit")
    def editable_rows(self, queryset):
        users = self.of(User).editable_rows(User.objects.all())
        return queryset.filter(user__in=users, other__in=users)

    @label(
        "Sloučit duplicitní účty",
        "Superuser vždy, kancelář jen když ani jeden z účtů není superuser.",
    )
    def may_merge(self, duplicate):
        """The office does not merge a superuser's account."""
        if self._granted((IS_SUPERUSER,), None):
            return True
        return self._granted((IS_OFFICE_WORKER,), None) and not (
            IS_SUPERUSER.test(duplicate.user) or IS_SUPERUSER.test(duplicate.other)
        )
