from bis.models import User
from common.policies import (
    CAN_SEE_ALL,
    EVERYONE,
    IS_BOARD_MEMBER,
    IS_OFFICE_WORKER,
    IS_ORGANIZER,
    IS_SUPERUSER,
    Policy,
    label,
    register,
)
from opportunities.models import OfferedHelp, Opportunity


@register(Opportunity)
class OpportunityPolicy(Policy):
    can_view = (CAN_SEE_ALL, IS_BOARD_MEMBER)
    can_add = can_change = can_delete = (
        IS_SUPERUSER,
        IS_OFFICE_WORKER,
        (IS_ORGANIZER | IS_BOARD_MEMBER).if_editable,
    )

    @label("Příležitosti lidí, které vidí")
    def visible_rows(self, queryset):
        users = self.of(User).visible_rows(User.objects.all())
        return queryset.filter(contact_person__in=users)

    @label("Příležitosti, kde je kontaktní osobou")
    def editable_rows(self, queryset):
        return queryset.filter(contact_person=self.user)


@register(OfferedHelp)
class OfferedHelpPolicy(Policy):
    can_view = (CAN_SEE_ALL, IS_BOARD_MEMBER)
    can_add = can_change = can_delete = (
        IS_SUPERUSER,
        IS_OFFICE_WORKER,
        EVERYONE.if_editable,
    )
