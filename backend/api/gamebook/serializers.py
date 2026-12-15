"""Game book serializers, the one validation path for writes to games.

- Categories and tags are written by slug; an unknown slug names the valid
  ones.
- `Game.clean()` runs in `validate`, so its rules come back as field errors
  before anything is saved.
- HTML fields keep only what the game book's editor produces.
- The contributor is the user who creates the game; an editor alone names
  another one by `contributor_email`.
- People are shown by name only, never by email.
"""

from os.path import basename

from api.helpers import SanitizedHTMLField
from bis.models import User
from common.policies import policy_of
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from gamebook.models import Comment, CommentFile, Game, GameFile
from gamebook_categories.models import BaseCategory
from rest_framework import serializers
from rest_framework.fields import get_error_detail
from rest_framework.relations import SlugRelatedField
from tinymce.models import HTMLField

GAME_FIELDS = [
    "name",
    "short_description",
    "administration_unit",
    "is_original",
    "origin",
    "is_public",
    "tags",
    "physical_category",
    "physical_note",
    "mental_category",
    "mental_note",
    "location_category",
    "location_note",
    "participant_number_category",
    "participant_number_note",
    "participant_age_category",
    "participant_age_note",
    "game_length_category",
    "game_length_note",
    "preparation_length_category",
    "preparation_length_note",
    "material_requirement_category",
    "material_requirement_note",
    "organizers_number_category",
    "organizers_number_note",
    "goal",
    "motivation",
    "description",
    "material",
    "notes",
]


class GamebookHTMLField(SanitizedHTMLField):
    """What the shared editor's `rich` mode writes, without images."""

    tags = SanitizedHTMLField.tags | {"h2", "h3", "blockquote", "hr"}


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


class PersonSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    name = serializers.SerializerMethodField()

    def get_name(self, user):
        return user.get_name() if user.first_name or user.nickname else "Anonym"


class FileSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    url = serializers.FileField(source="file")
    name = serializers.SerializerMethodField()

    def get_name(self, row):
        return basename(row.file.name)


class GameSerializer(serializers.ModelSerializer):
    serializer_field_mapping = {
        **serializers.ModelSerializer.serializer_field_mapping,
        HTMLField: GamebookHTMLField,
    }

    contributor = PersonSerializer(read_only=True)
    contributor_email = serializers.EmailField(write_only=True, required=False)
    administration_unit_name = serializers.CharField(
        source="administration_unit.name", read_only=True, allow_null=True
    )
    files = FileSerializer(many=True, read_only=True)
    favourites_count = serializers.IntegerField(read_only=True)
    is_favourite = serializers.BooleanField(read_only=True)
    can_edit = serializers.SerializerMethodField()

    class Meta:
        model = Game
        fields = [
            "id",
            "created_at",
            "contributor",
            "contributor_email",
            "administration_unit_name",
            "stars",
            "files",
            "favourites_count",
            "is_favourite",
            "can_edit",
            *GAME_FIELDS,
        ]
        read_only_fields = ["stars"]

    def build_relational_field(self, field_name, relation_info):
        field_class, kwargs = super().build_relational_field(field_name, relation_info)
        if issubclass(relation_info.related_model, BaseCategory):
            return CategorySlugField, kwargs
        return field_class, kwargs

    def get_can_edit(self, game):
        return policy_of(self.context["request"], Game).has_change_permission(game)

    def validate_contributor_email(self, email):
        if not policy_of(self.context["request"], Game).may_edit_all():
            raise serializers.ValidationError(
                "Only game book editors may name the contributor."
            )
        contributor = User.get(email=email)
        if contributor is None:
            raise serializers.ValidationError(
                f"There is no BIS account with the email {email}."
            )
        return contributor

    def validate(self, attrs):
        if "contributor_email" in attrs:
            attrs["contributor"] = attrs.pop("contributor_email")
        try:
            self._unsaved(attrs).clean()
        except DjangoValidationError as error:
            raise serializers.ValidationError(get_error_detail(error))
        return attrs

    def create(self, validated_data):
        validated_data.setdefault("contributor", self.context["request"].user)
        return super().create(validated_data)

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
    file = serializers.FileField(write_only=True)
    url = serializers.FileField(source="file", read_only=True)
    name = serializers.SerializerMethodField()

    class Meta:
        model = GameFile
        fields = ["id", "game", "file", "url", "name"]

    def get_name(self, row):
        return basename(row.file.name)


class CommentSerializer(serializers.ModelSerializer):
    author = PersonSerializer(read_only=True)
    files = FileSerializer(many=True, read_only=True)
    new_files = serializers.ListField(
        child=serializers.FileField(), write_only=True, required=False
    )
    can_delete = serializers.SerializerMethodField()

    class Meta:
        model = Comment
        fields = [
            "id",
            "game",
            "author",
            "is_public",
            "created_at",
            "comment",
            "files",
            "new_files",
            "can_delete",
        ]

    def __init__(self, *args, games=None, **kwargs):
        super().__init__(*args, **kwargs)
        if games is not None:
            self.fields["game"].queryset = games

    def get_can_delete(self, comment):
        request = self.context["request"]
        return policy_of(request, Comment).has_delete_permission(comment)

    @transaction.atomic
    def create(self, validated_data):
        files = validated_data.pop("new_files", [])
        comment = super().create(
            {**validated_data, "author": self.context["request"].user}
        )
        for file in files:
            CommentFile.objects.create(comment=comment, file=file)
        return comment
