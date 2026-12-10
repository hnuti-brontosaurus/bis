"""Game book serializers, the one validation path for writes to games.

- Categories and tags are written by slug; an unknown slug names the valid
  ones.
- `Game.clean()` runs in `validate`, so its rules come back as field errors
  before anything is saved.
- HTML fields keep only what the game book's TinyMCE toolbar produces.
- `contributor` and `is_verified` are not writable: the contributor is the
  user who creates the game, verification is the editors' toggle.
"""

from api.helpers import SanitizedHTMLField
from django.core.exceptions import ValidationError as DjangoValidationError
from game_book.forms import GAME_FORM_SECTIONS
from game_book.models import Game, GameFile
from game_book_categories.models import BaseCategory
from rest_framework import serializers
from rest_framework.fields import get_error_detail
from rest_framework.relations import SlugRelatedField
from tinymce.models import HTMLField


class GameBookHTMLField(SanitizedHTMLField):
    tags = SanitizedHTMLField.tags | {"h3"}


class CategorySlugField(SlugRelatedField):
    def __init__(self, **kwargs):
        super().__init__(slug_field="slug", **kwargs)

    def fail(self, key, **kwargs):
        if key == "does_not_exist":
            slugs = ", ".join(self.get_queryset().values_list("slug", flat=True))
            raise serializers.ValidationError(
                f'Unknown slug "{kwargs["value"]}", choose from: {slugs}.'
            )
        super().fail(key, **kwargs)


class GameSerializer(serializers.ModelSerializer):
    serializer_field_mapping = {
        **serializers.ModelSerializer.serializer_field_mapping,
        HTMLField: GameBookHTMLField,
    }

    class Meta:
        model = Game
        fields = [
            "id",
            "created_at",
            *(name for names in GAME_FORM_SECTIONS.values() for name in names),
        ]
        read_only_fields = ["contributor", "is_verified"]

    def build_relational_field(self, field_name, relation_info):
        field_class, kwargs = super().build_relational_field(field_name, relation_info)
        if issubclass(relation_info.related_model, BaseCategory):
            return CategorySlugField, kwargs
        return field_class, kwargs

    def validate(self, attrs):
        try:
            self._unsaved(attrs).clean()
        except DjangoValidationError as error:
            raise serializers.ValidationError(get_error_detail(error))
        return attrs

    def _unsaved(self, attrs):
        """The game as it would be saved, without its many-to-many fields."""
        current = {
            field.attname: getattr(self.instance, field.attname)
            for field in Game._meta.concrete_fields
            if self.instance and field.name not in attrs
        }
        changed = {
            name: value
            for name, value in attrs.items()
            if not Game._meta.get_field(name).many_to_many
        }
        return Game(**current, **changed)


class GameFileSerializer(serializers.ModelSerializer):
    file = serializers.FileField()

    class Meta:
        model = GameFile
        fields = ["id", "game", "file"]
