from bis.helpers import filter_queryset_with_multiple_or_queries
from common.policies import (
    CAN_SEE_ALL,
    EVERYONE,
    HAS_ROLE,
    IS_BOARD_MEMBER,
    IS_EDUCATION_MEMBER,
    IS_OFFICE_WORKER,
    IS_ORGANIZER,
    IS_SUPERUSER,
    OFFICE_AND_SUPERUSERS,
    Policy,
    label,
    register,
)
from django.db.models import Exists, OuterRef, Q
from event.models import (
    Event,
    EventAttendanceListPage,
    EventDraft,
    EventFinance,
    EventFinanceReceipt,
    EventPhoto,
    EventPropagation,
    EventPropagationImage,
    EventRecord,
    EventRegistration,
    VIPEventPropagation,
)

EVENT_ORGANIZERS = (
    IS_SUPERUSER,
    IS_OFFICE_WORKER,
    (IS_ORGANIZER | IS_BOARD_MEMBER).if_editable,
)


@register(Event)
class EventPolicy(Policy):
    can_view = (CAN_SEE_ALL, IS_BOARD_MEMBER, IS_EDUCATION_MEMBER)
    can_add = can_change = EVENT_ORGANIZERS
    can_delete = (IS_SUPERUSER, IS_OFFICE_WORKER, IS_BOARD_MEMBER.if_editable)

    @label("Archivovat akce a měnit akce v uzavřených letech")
    def may_manage_archive(self):
        """Archiving events, and events in the years whose books are closed."""
        return self._granted(OFFICE_AND_SUPERUSERS, None)

    @label("Vidět organizátorské údaje akce: poznámku, finance, evidenci")
    def may_see_organizer_fields(self):
        """The organizers' note, finances and record: not for a participant."""
        return self._granted((HAS_ROLE,), None)

    @label("Zmenšit fotky akcí")
    def may_resize_photos(self):
        return self._granted((IS_SUPERUSER,), None)

    @label(
        "Uložit akci s danými články a organizátory",
        "Akci svého článku, nebo kde je hlavním či dalším organizátorem; kancelář "
        "a superuser jakoukoli.",
    )
    def may_organize(self, units, main_organizer, other_organizers):
        """An event saved in the admin has to stay one the user organizes."""
        return (
            self._granted(OFFICE_AND_SUPERUSERS, None)
            or self.user.administration_units.filter(
                pk__in=[unit.pk for unit in units]
            ).exists()
            or main_organizer == self.user
            or self.user in other_organizers
        )

    @label(
        "Akce, kterých se účastnil, na které se přihlásil, které organizuje nebo pořádá jeho článek"
    )
    def visible_rows(self, queryset):
        if self.source != "frontend":
            if IS_EDUCATION_MEMBER.test(self.user):
                return queryset

            return queryset.filter(administration_units__board_members=self.user)

        queries = [
            Q(record__participants=self.user),
            Q(registration__applications__user=self.user),
        ]
        if IS_ORGANIZER.test(self.user):
            queries += [Q(other_organizers=self.user)]
        if IS_BOARD_MEMBER.test(self.user):
            queries += [Q(administration_units__board_members=self.user)]
        return filter_queryset_with_multiple_or_queries(queryset, queries)

    @label("Nearchivované akce, které organizuje nebo pořádá jeho článek")
    def editable_rows(self, queryset, ignore_archived=False):
        if not ignore_archived:
            queryset = queryset.filter(is_archived=False)
        event = OuterRef("pk")
        return queryset.filter(
            Exists(
                Event.other_organizers.through.objects.filter(
                    event=event, user=self.user
                )
            )
            | Exists(
                Event.administration_units.through.objects.filter(
                    event=event, administrationunit__board_members=self.user
                )
            )
        )


@register(VIPEventPropagation)
class EventPartPolicy(Policy):
    can_view = (CAN_SEE_ALL, IS_BOARD_MEMBER, IS_EDUCATION_MEMBER)
    can_add = can_change = can_delete = EVENT_ORGANIZERS

    def _visible_events(self):
        return self.of(Event).visible_rows(Event.objects.all())


@register(EventDraft)
class EventDraftPolicy(EventPartPolicy):
    can_add = can_change = can_delete = (
        IS_SUPERUSER,
        IS_OFFICE_WORKER,
        EVERYONE.if_editable,
        (IS_ORGANIZER | IS_BOARD_MEMBER).if_editable,
    )

    @label("Vlastní koncepty")
    def visible_rows(self, queryset):
        return queryset.filter(owner=self.user)

    @label("Vlastní koncepty")
    def editable_rows(self, queryset):
        return queryset.filter(owner=self.user)


@register(EventFinance, EventPropagation, EventRegistration, EventRecord)
class EventOneToOnePolicy(EventPartPolicy):
    @label("U akcí, které smí upravit")
    def editable_rows(self, queryset):
        return queryset.filter(
            event__in=self.of(Event).editable_rows(Event.objects.all())
        )


@register(EventFinanceReceipt)
class EventFinanceReceiptPolicy(EventPartPolicy):
    @label("U akcí, které vidí")
    def visible_rows(self, queryset):
        return queryset.filter(finance__event__in=self._visible_events())

    @label("U akcí, které smí upravit")
    def editable_rows(self, queryset):
        return queryset.filter(
            finance__in=self.of(EventFinance).editable_rows(EventFinance.objects.all())
        )


@register(EventPropagationImage)
class EventPropagationImagePolicy(EventPartPolicy):
    @label("U akcí, které vidí")
    def visible_rows(self, queryset):
        return queryset.filter(propagation__event__in=self._visible_events())

    @label("U akcí, které smí upravit")
    def editable_rows(self, queryset):
        return queryset.filter(
            propagation__in=self.of(EventPropagation).editable_rows(
                EventPropagation.objects.all()
            )
        )


@register(EventAttendanceListPage, EventPhoto)
class EventRecordPartPolicy(EventPartPolicy):
    @label("U akcí, které vidí")
    def visible_rows(self, queryset):
        return queryset.filter(record__event__in=self._visible_events())

    @label("U akcí, které smí upravit")
    def editable_rows(self, queryset):
        return queryset.filter(
            record__in=self.of(EventRecord).editable_rows(EventRecord.objects.all())
        )
