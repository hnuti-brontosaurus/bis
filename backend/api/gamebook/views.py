"""The game book's REST API. Who may read and write what is decided only by
`gamebook.policies`; these views apply it."""

from administration_units.models import AdministrationUnit
from api.gamebook.filters import CATEGORY_FIELDS, GameFilter
from api.gamebook.serializers import (
    CommentSerializer,
    GameFileSerializer,
    GameSerializer,
    PersonSerializer,
)
from bis.models import User
from common.policies import policy_of
from django.db.models import Count, Exists, OuterRef, Subquery, Value
from django.db.models.functions import Coalesce
from gamebook.models import Comment, Game, GameFile
from rest_framework import mixins, status
from rest_framework.decorators import action, api_view
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAuthenticatedOrReadOnly
from rest_framework.response import Response
from rest_framework.viewsets import GenericViewSet, ModelViewSet

CANNOT_EDIT = "Only the game's contributor or a game book editor may edit the game."


def annotate_games(queryset, user):
    """The count is a scalar subquery, so it never multiplies rows."""
    favourites = Game.favourites.through.objects.filter(game=OuterRef("pk"))
    count = favourites.values("game").annotate(count=Count("*")).values("count")
    return queryset.annotate(
        favourites_count=Coalesce(Subquery(count), 0),
        is_favourite=Exists(favourites.filter(user=user))
        if user.is_authenticated
        else Value(False),
    )


class VisibleGamesMixin:
    def policy(self, model):
        return policy_of(self.request, model)

    def visible_games(self):
        return self.policy(Game).filter_visible()


class GameViewSet(VisibleGamesMixin, ModelViewSet):
    serializer_class = GameSerializer
    filterset_class = GameFilter
    permission_classes = [IsAuthenticatedOrReadOnly]

    def get_queryset(self):
        return annotate_games(
            self.visible_games()
            .select_related(
                "contributor",
                "administration_unit",
                *(
                    name
                    for name in CATEGORY_FIELDS
                    if not Game._meta.get_field(name).many_to_many
                ),
            )
            .prefetch_related(
                "files",
                *(
                    name
                    for name in CATEGORY_FIELDS
                    if Game._meta.get_field(name).many_to_many
                ),
            ),
            self.request.user,
        )

    def get_object(self):
        game = super().get_object()
        if self.action in ("update", "partial_update", "destroy"):
            if not self.policy(Game).has_change_permission(game):
                raise PermissionDenied(CANNOT_EDIT)
        return game

    def _saved(self, serializer, status_code):
        serializer.is_valid(raise_exception=True)
        game = serializer.save()
        return Response(
            self.get_serializer(self.get_queryset().get(pk=game.pk)).data,
            status=status_code,
        )

    def create(self, request, *args, **kwargs):
        if not self.policy(Game).has_add_permission():
            raise PermissionDenied
        return self._saved(
            self.get_serializer(data=request.data), status.HTTP_201_CREATED
        )

    def update(self, request, *args, partial=False, **kwargs):
        serializer = self.get_serializer(
            self.get_object(), data=request.data, partial=partial
        )
        return self._saved(serializer, status.HTTP_200_OK)

    @action(detail=True, methods=["put", "delete"])
    def favourites(self, request, pk=None):
        """PUT adds the game to the signed-in user's favourites, DELETE
        removes it."""
        game = self.get_object()
        if request.method == "PUT":
            game.favourites.add(request.user)
        else:
            game.favourites.remove(request.user)
        return Response(self.get_serializer(self.get_queryset().get(pk=game.pk)).data)


class GameFileViewSet(
    VisibleGamesMixin, mixins.CreateModelMixin, mixins.DestroyModelMixin, GenericViewSet
):
    serializer_class = GameFileSerializer
    permission_classes = [IsAuthenticatedOrReadOnly]

    def get_queryset(self):
        return GameFile.objects.filter(game__in=self.visible_games()).select_related(
            "game"
        )

    def get_serializer(self, *args, **kwargs):
        serializer = super().get_serializer(*args, **kwargs)
        serializer.fields["game"].queryset = self.visible_games()
        return serializer

    def perform_create(self, serializer):
        rules = self.policy(GameFile)
        if not rules.has_add_permission(data=serializer.validated_data):
            raise PermissionDenied(CANNOT_EDIT)
        serializer.save()

    def perform_destroy(self, game_file):
        if not self.policy(GameFile).has_delete_permission(game_file):
            raise PermissionDenied(CANNOT_EDIT)
        game_file.delete()


class CommentViewSet(
    VisibleGamesMixin,
    mixins.ListModelMixin,
    mixins.CreateModelMixin,
    mixins.DestroyModelMixin,
    GenericViewSet,
):
    """Comments are written once and never edited."""

    serializer_class = CommentSerializer
    permission_classes = [IsAuthenticatedOrReadOnly]
    filterset_fields = ["game"]
    pagination_class = None

    def get_queryset(self):
        return (
            self.policy(Comment)
            .filter_visible()
            .select_related("author", "game")
            .prefetch_related("files")
            .order_by("created_at")
        )

    def get_serializer(self, *args, **kwargs):
        return super().get_serializer(*args, games=self.visible_games(), **kwargs)

    def perform_create(self, serializer):
        if not self.policy(Comment).has_add_permission():
            raise PermissionDenied
        serializer.save()

    def perform_destroy(self, comment):
        if not self.policy(Comment).has_delete_permission(comment):
            raise PermissionDenied(
                "Only its author, the game's contributor and game book editors"
                " may delete a comment."
            )
        comment.delete()


@api_view(["get"])
def categories(request):
    """Every category field of a game with its choices, tags included."""
    return Response(
        {
            name: [
                {
                    "slug": category.slug,
                    "name": category.name,
                    "emoji": category.emoji,
                    "description": category.description,
                }
                for category in Game._meta.get_field(name).related_model.objects.all()
            ]
            for name in CATEGORY_FIELDS
        }
    )


@api_view(["get"])
def contributors(request):
    games = policy_of(request, Game).filter_visible()
    users = User.objects.filter(id__in=games.values("contributor")).order_by(
        "first_name", "last_name"
    )
    return Response(PersonSerializer(users, many=True).data)


@api_view(["get"])
def administration_units(request):
    return Response(
        AdministrationUnit.objects.filter(existed_till=None)
        .order_by("name")
        .values("id", "name")
    )
