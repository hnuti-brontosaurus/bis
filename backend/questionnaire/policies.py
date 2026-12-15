from common.policies import (
    CAN_SEE_ALL,
    EVERYONE,
    IS_BOARD_MEMBER,
    IS_OFFICE_WORKER,
    IS_ORGANIZER,
    IS_SUPERUSER,
    Policy,
    register,
)
from django.db.models import Q
from event.models import Event, EventRegistration
from questionnaire.models import (
    Answer,
    EventApplication,
    EventApplicationAddress,
    EventApplicationClosePerson,
    Question,
    Questionnaire,
)


class QuestionnairePartPolicy(Policy):
    can_view = (CAN_SEE_ALL, IS_BOARD_MEMBER)

    def _visible_events(self):
        return self.of(Event).visible_rows(Event.objects.all())


@register(EventApplication)
class EventApplicationPolicy(QuestionnairePartPolicy):
    can_add = (IS_SUPERUSER, IS_OFFICE_WORKER, EVERYONE.if_editable)
    can_change = (
        IS_SUPERUSER,
        IS_OFFICE_WORKER,
        (IS_ORGANIZER | IS_BOARD_MEMBER).if_editable,
    )
    can_delete = (IS_SUPERUSER, IS_OFFICE_WORKER)

    def visible_rows(self, queryset):
        return queryset.filter(event_registration__event__in=self._visible_events())

    def editable_rows(self, queryset):
        return queryset.filter(
            event_registration__in=self.of(EventRegistration).editable_rows(
                EventRegistration.objects.all()
            )
        )


@register(EventApplicationAddress, EventApplicationClosePerson)
class EventApplicationPartPolicy(QuestionnairePartPolicy):
    can_add = (IS_SUPERUSER, IS_OFFICE_WORKER, EVERYONE.if_editable)
    can_change = can_delete = (IS_SUPERUSER, IS_OFFICE_WORKER)


@register(Questionnaire)
class QuestionnairePolicy(QuestionnairePartPolicy):
    can_add = can_change = can_delete = (
        IS_SUPERUSER,
        IS_OFFICE_WORKER,
        (IS_ORGANIZER | IS_BOARD_MEMBER).if_editable,
    )

    def editable_rows(self, queryset):
        return queryset.filter(
            Q(event_registration=None)
            | Q(
                event_registration__in=self.of(EventRegistration).editable_rows(
                    EventRegistration.objects.all()
                )
            )
        )


@register(Question)
class QuestionPolicy(QuestionnairePartPolicy):
    can_add = can_change = can_delete = (
        IS_SUPERUSER,
        IS_OFFICE_WORKER,
        (IS_ORGANIZER | IS_BOARD_MEMBER).if_editable,
    )

    def visible_rows(self, queryset):
        return queryset.filter(
            questionnaire__event_registration__event__in=self._visible_events()
        )

    def editable_rows(self, queryset):
        return queryset.filter(
            questionnaire__in=self.of(Questionnaire).editable_rows(
                Questionnaire.objects.all()
            )
        )


@register(Answer)
class AnswerPolicy(QuestionnairePartPolicy):
    can_add = (IS_SUPERUSER, IS_OFFICE_WORKER, EVERYONE.if_editable)
    can_change = can_delete = (IS_SUPERUSER, IS_OFFICE_WORKER)

    def visible_rows(self, queryset):
        return queryset.filter(
            application__event_registration__event__in=self._visible_events()
        )

    def editable_rows(self, queryset):
        return queryset.none()
