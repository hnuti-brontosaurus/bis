from administration_units.models import (
    AdministrationSubUnit,
    AdministrationSubUnitAddress,
    AdministrationUnit,
    AdministrationUnitAddress,
    AdministrationUnitContactAddress,
    BrontosaurusMovement,
    GeneralMeeting,
)
from common.policies import (
    CAN_SEE_ALL,
    EVERYONE,
    IS_BOARD_MEMBER,
    IS_OFFICE_WORKER,
    IS_SUPERUSER,
    Policy,
    label,
    register,
)

IS_BOARD_OF_UNIT = (IS_SUPERUSER, IS_OFFICE_WORKER, IS_BOARD_MEMBER.if_editable)


class PublicUnitPolicy(Policy):
    can_view = (EVERYONE,)
    can_view_all_rows = (EVERYONE,)


@register(AdministrationUnit)
class AdministrationUnitPolicy(PublicUnitPolicy):
    can_add = can_delete = (IS_SUPERUSER, IS_OFFICE_WORKER)
    can_change = IS_BOARD_OF_UNIT

    @label("Články, v jejichž radě je")
    def editable_rows(self, queryset):
        return queryset.filter(
            pk__in=AdministrationUnit.objects.filter(board_members=self.user).values(
                "pk"
            )
        )


@register(AdministrationUnitAddress)
class AdministrationUnitAddressPolicy(PublicUnitPolicy):
    can_add = can_change = IS_BOARD_OF_UNIT
    can_delete = (IS_SUPERUSER, IS_OFFICE_WORKER)


@register(
    AdministrationUnitContactAddress, GeneralMeeting, AdministrationSubUnitAddress
)
class UnitDetailPolicy(PublicUnitPolicy):
    can_add = can_change = can_delete = IS_BOARD_OF_UNIT


@register(AdministrationSubUnit)
class AdministrationSubUnitPolicy(PublicUnitPolicy):
    can_add = can_change = IS_BOARD_OF_UNIT
    can_delete = (IS_SUPERUSER, IS_OFFICE_WORKER)

    @label("Pod články, v jejichž radě je")
    def editable_rows(self, queryset):
        return queryset.filter(
            administration_unit__in=self.of(AdministrationUnit).editable_rows(
                AdministrationUnit.objects.all()
            )
        )


@register(BrontosaurusMovement)
class BrontosaurusMovementPolicy(Policy):
    can_view = (CAN_SEE_ALL,)
    can_change = (IS_SUPERUSER,)
    can_view_all_rows = (EVERYONE,)
