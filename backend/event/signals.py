from django.db.models.signals import m2m_changed, post_save, pre_save
from django.dispatch import receiver
from event.models import Event


@receiver(post_save, sender=Event, dispatch_uid="add_main_organizer_as_organizer")
def add_main_organizer_as_organizer(instance: Event, **kwargs):
    if instance.main_organizer:
        instance.other_organizers.add(instance.main_organizer)


@receiver(
    m2m_changed, sender=Event.cooks.through, dispatch_uid="add_cooks_as_organizers"
)
def add_cooks_as_organizers(instance, action, reverse, pk_set, **kwargs):
    if action == "post_add":
        team = (
            instance.events_where_was_organizer
            if reverse
            else instance.other_organizers
        )
        team.add(*pk_set)


@receiver(
    m2m_changed,
    sender=Event.other_organizers.through,
    dispatch_uid="remove_former_organizers_from_cooks",
)
def remove_former_organizers_from_cooks(instance, action, reverse, pk_set, **kwargs):
    cooks = instance.events_where_was_cook if reverse else instance.cooks
    if action == "post_remove":
        cooks.remove(*pk_set)
    if action == "post_clear":
        cooks.clear()


@receiver(pre_save, sender=Event, dispatch_uid="compute_duration_of_event")
def compute_duration_of_event(instance: Event, **kwargs):
    new_value = max((instance.end - instance.start).days + 1, 0)
    new_value *= instance.number_of_sub_events

    if instance.duration != new_value:
        instance.duration = new_value


# @receiver(post_save, sender=Event, dispatch_uid='send_event_created_email')
# def send_event_created_email(instance: Event, created, **kwargs):
#     email_text()
#     if instance.main_organizer: instance.other_organizers.add(instance.main_organizer)
