import base64
import binascii
import io
import re
from functools import wraps
from typing import TypedDict

import nh3
import pyheif
from common.thumbnails import ThumbnailImageField, get_thumbnail_path
from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import models
from PIL import Image
from rest_framework.exceptions import ValidationError
from rest_framework.fields import CharField, FileField, ImageField, SkipField
from rest_framework.pagination import PageNumberPagination
from rest_framework.serializers import ModelSerializer
from tinymce.models import HTMLField


class Pagination(PageNumberPagination):
    page_size_query_param = "page_size"
    max_page_size = 200


class LightPagination(Pagination):
    max_page_size = 1000


def parse_request_data(serializer_class, data_name="data"):
    def decorator(fn):
        @wraps(fn)
        def wrapper(request, *args, **kwargs):
            serializer = serializer_class(data=getattr(request, data_name))
            serializer.is_valid(raise_exception=True)
            return fn(request, serializer.validated_data, *args, **kwargs)

        return wrapper

    return decorator


def catch_related_object_does_not_exist(fn):
    def wrapper(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except AttributeError as e:
            raise ValidationError(str(e))

    return wrapper


class Base64FieldMixin:
    EMPTY_VALUES = None, "", [], (), {}

    def validate_empty_values(self, data):
        # Read renders "no file" as null, so writes have to accept null back.
        # The columns are NOT NULL — Django stores an empty file as "".
        if data is None and not self.required:
            return True, ""
        return super().validate_empty_values(data)

    def to_internal_value(self, base64_data):
        if isinstance(base64_data, dict):
            raise SkipField()

        try:
            assert isinstance(base64_data, str), "Expects base64 string"
            assert ";base64," in base64_data, '";base64," not in data'
            header, base64_data = base64_data.split(";base64,", 1)
            assert re.match(r"data:\w+/\w+;filename=.*", header), (
                f'{header=} does not match "data:\\w+/\\w+;filename=.*"'
            )
            header = header[5:]
            content_type, filename = header.split(";")
            filename = filename.split("=", 1)[1]
            extension = content_type.split("/", 1)[1]

        except AssertionError as e:
            raise ValidationError(e)

        try:
            decoded_file = base64.b64decode(base64_data)
        except (TypeError, binascii.Error, ValueError) as e:
            raise ValidationError(e)

        if extension in ["heic", "heif"]:
            heif_file = pyheif.read(decoded_file)
            image = Image.frombytes(
                heif_file.mode,
                heif_file.size,
                heif_file.data,
                "raw",
                heif_file.mode,
                heif_file.stride,
            )
            jpeg_bytes_io = io.BytesIO()
            image.save(jpeg_bytes_io, format="JPEG")
            decoded_file = jpeg_bytes_io.getvalue()
            extension = "jpeg"
            content_type = "image/jpeg"

        complete_file_name = filename + "." + extension
        data = SimpleUploadedFile(
            name=complete_file_name, content=decoded_file, content_type=content_type
        )

        return super().to_internal_value(data)


class Base64ImageField(Base64FieldMixin, ImageField):
    pass


class ThumbnailedBase64ImageField(Base64ImageField):
    UrlsType = TypedDict(
        "UrlsType",
        dict.fromkeys([*settings.THUMBNAIL_SIZES, "original"], str),
    )

    def to_representation(self, value) -> UrlsType:
        if not value:
            return None

        try:
            url = value.url
            name = value.name
        except AttributeError:
            return None

        urls = {
            size: "/media/" + get_thumbnail_path(name, size)
            for size in settings.THUMBNAIL_SIZES
        }
        urls["original"] = url

        request = self.context.get("request", None)
        if request:
            for key, value in urls.items():
                urls[key] = request.build_absolute_uri(value)

        return urls


class Base64FileField(Base64FieldMixin, FileField):
    pass


ModelSerializer.serializer_field_mapping[models.ImageField] = Base64ImageField
ModelSerializer.serializer_field_mapping[ThumbnailImageField] = (
    ThumbnailedBase64ImageField
)
ModelSerializer.serializer_field_mapping[models.FileField] = Base64FileField


BLANK = r"(?:\s|&nbsp;|\xa0|<br>)*"


class SanitizedHTMLField(CharField):
    tags = {"p", "br", "strong", "em", "ul", "ol", "li", "a"}
    attributes = {"a": {"href"}}
    classes = {}

    def to_internal_value(self, data):
        html = nh3.clean(
            super().to_internal_value(data),
            tags=self.tags,
            attributes=self.attributes,
            allowed_classes=self.classes,
            set_tag_attribute_values={"a": {"target": "_blank"}},
        )
        html = re.sub(rf"(<(?:p|li|h2|h3)>){BLANK}", r"\1", html)
        html = re.sub(rf"{BLANK}(</(?:p|li|h2|h3)>)", r"\1", html)
        html = re.sub(r"<(p|li|h2|h3)></\1>", "", html)
        html = re.sub(r"<(ul|ol)></\1>", "", html)
        html = re.sub(rf"<br>{BLANK}<br>", "<br>", html).strip()
        if not html and not self.allow_blank:
            self.fail("blank")
        return html


class ArticleHTMLField(SanitizedHTMLField):
    """A page edited in place: headings, quotes, rules and images too."""

    tags = SanitizedHTMLField.tags | {"h2", "h3", "blockquote", "hr", "img"}
    attributes = {**SanitizedHTMLField.attributes, "img": {"src"}}
    classes = {
        "img": {"size-small-left", "size-small-right", "size-medium", "size-full"}
    }


class SanitizesHTML:
    """Model HTMLFields are written in the apps' rich-text editor and rendered
    as HTML, so they keep only what the editor can produce."""

    serializer_field_mapping = {
        **ModelSerializer.serializer_field_mapping,
        HTMLField: SanitizedHTMLField,
    }


IMAGE = re.compile(r'<img[^>]*\bsrc="([^"]*)"[^>]*>')


class KeepsContentImages:
    def update(self, instance, validated_data):
        """An image is uploaded on its own the moment it is inserted, see
        `ArticleImageSerializer`. The content is what decides which of them
        the article keeps: the rest are deleted, and an <img> that is not one
        of the article's images is dropped."""
        images = {image.src: image for image in instance.images.all()}
        kept = set()

        def keep(match):
            image = images.get(match[1])
            if image is None:
                return ""
            kept.add(image.id)
            return match[0]

        validated_data["content"] = IMAGE.sub(keep, validated_data["content"])
        instance = super().update(instance, validated_data)
        instance.images.exclude(id__in=kept).delete()
        return instance
