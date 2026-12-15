from bis.helpers import filter_queryset_with_multiple_or_queries
from common.policies import (
    CAN_SEE_ALL,
    IS_BOARD_MEMBER,
    IS_FUNDRAISER,
    IS_OFFICE_WORKER,
    IS_SUPERUSER,
    Policy,
    StaffPolicy,
    label,
    register,
)
from django.db.models import Q
from donations.models import (
    Company,
    Donation,
    Donor,
    DonorEvent,
    FundraisingCampaign,
    Pledge,
    UploadBankRecords,
    VariableSymbol,
)

register(Company, Pledge, DonorEvent)(StaffPolicy)


@register(Donor)
class DonorPolicy(Policy):
    can_view = (CAN_SEE_ALL, IS_BOARD_MEMBER)
    can_add = can_change = (IS_SUPERUSER, IS_OFFICE_WORKER, IS_FUNDRAISER)
    can_delete = (IS_SUPERUSER, IS_OFFICE_WORKER)

    @label(
        "Vidět dárcovskou sekci člověka",
        "Když vidí dárcovský profil toho člověka, nebo vidí všechny dárce.",
    )
    def may_see_donor_of(self, user):
        """Whether the donor section of the user shows: with the profile, or
        without one to whoever sees every donor."""
        return (
            self.sees_all_rows()
            or self.filter_visible(Donor.objects.filter(user=user)).exists()
        )

    @label("Telefonovat dárcům (telesales)")
    def may_telesell(self):
        return self._granted((IS_SUPERUSER, IS_FUNDRAISER), None)

    @label("Vlastní dárcovský profil a dárce podporující jeho články")
    def visible_rows(self, queryset):
        queries = [Q(user=self.user)]
        if IS_BOARD_MEMBER.test(self.user):
            units = self.user.administration_units.all()
            queries += [
                Q(regional_center_support__in=units),
                Q(basic_section_support__in=units),
            ]
        return filter_queryset_with_multiple_or_queries(queryset, queries)


@register(VariableSymbol)
class VariableSymbolPolicy(Policy):
    can_view = (CAN_SEE_ALL, IS_BOARD_MEMBER)
    can_add = can_delete = (IS_SUPERUSER, IS_OFFICE_WORKER)


@register(FundraisingCampaign)
class FundraisingCampaignPolicy(Policy):
    can_view = (CAN_SEE_ALL,)
    can_add = can_change = can_delete = (IS_SUPERUSER, IS_OFFICE_WORKER)


@register(Donation)
class DonationPolicy(Policy):
    can_view = (CAN_SEE_ALL, IS_BOARD_MEMBER)
    can_add = can_change = can_delete = (IS_SUPERUSER,)

    @label("Dary dárců podporujících jeho články")
    def visible_rows(self, queryset):
        units = self.user.administration_units.all()
        return filter_queryset_with_multiple_or_queries(
            queryset,
            [
                Q(donor__regional_center_support__in=units),
                Q(donor__basic_section_support__in=units),
            ],
        )


@register(UploadBankRecords)
class UploadBankRecordsPolicy(Policy):
    can_view = can_add = can_change = (IS_SUPERUSER, IS_OFFICE_WORKER)
