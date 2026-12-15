from api.permissions import allowed_by
from django.shortcuts import get_object_or_404
from event.models import Event, EventPhoto, EventPropagationImage
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response


@api_view(["post"])
@permission_classes([allowed_by(Event, "may_resize_photos")])
def resize_event_photos(request, event_id, size):
    event = get_object_or_404(Event, id=event_id)

    for image in EventPropagationImage.objects.filter(propagation__event=event):
        image.image.resize_original_image(size)

    for photo in EventPhoto.objects.filter(record__event=event):
        photo.photo.resize_original_image(size)

    return Response()
