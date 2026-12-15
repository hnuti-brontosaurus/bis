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
from event.models import Event
from feedback.models import EventFeedback, FeedbackForm, Inquiry, Reply

EVENT_ORGANIZERS = (
    IS_SUPERUSER,
    IS_OFFICE_WORKER,
    (IS_ORGANIZER | IS_BOARD_MEMBER).if_editable,
)


class FeedbackPartPolicy(Policy):
    can_view = (CAN_SEE_ALL, IS_BOARD_MEMBER)

    def _visible_events(self):
        return self.of(Event).visible_rows(Event.objects.all())


@register(EventFeedback)
class EventFeedbackPolicy(FeedbackPartPolicy):
    can_add = (IS_SUPERUSER, IS_OFFICE_WORKER, EVERYONE.if_editable)
    can_change = EVENT_ORGANIZERS
    can_delete = (IS_SUPERUSER, IS_OFFICE_WORKER)

    @label("Zpětné vazby akcí, které vidí")
    def visible_rows(self, queryset):
        return queryset.filter(event__in=self._visible_events())

    @label("Zpětné vazby akcí, které smí upravit")
    def editable_rows(self, queryset):
        return queryset.filter(
            event__in=self.of(Event).editable_rows(Event.objects.all())
        )


@register(FeedbackForm)
class FeedbackFormPolicy(FeedbackPartPolicy):
    can_add = can_change = can_delete = EVENT_ORGANIZERS

    @label("Formuláře akcí, které smí upravit")
    def editable_rows(self, queryset):
        return queryset.filter(
            event__in=self.of(Event).editable_rows(Event.objects.all())
        )


@register(Inquiry)
class InquiryPolicy(FeedbackPartPolicy):
    can_add = can_change = can_delete = EVENT_ORGANIZERS

    @label("Otázky u akcí, které vidí")
    def visible_rows(self, queryset):
        return queryset.filter(feedback_form__event__in=self._visible_events())

    @label("Otázky u akcí, které smí upravit")
    def editable_rows(self, queryset):
        return queryset.filter(
            feedback_form__in=self.of(FeedbackForm).editable_rows(
                FeedbackForm.objects.all()
            )
        )


@register(Reply)
class ReplyPolicy(FeedbackPartPolicy):
    can_add = (IS_SUPERUSER, IS_OFFICE_WORKER, EVERYONE.if_editable)
    can_change = can_delete = (IS_SUPERUSER, IS_OFFICE_WORKER)

    @label("Odpovědi u akcí, které vidí")
    def visible_rows(self, queryset):
        return queryset.filter(feedback__event__in=self._visible_events())

    @label("Nikdo")
    def editable_rows(self, queryset):
        return queryset.none()
