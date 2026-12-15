"""The game book's rules, one `AppPolicy` per model.

Rows:
  * Game: editors see all; signed-in users public + their own; others public.
  * Game file: of a visible game.
  * Comment: on a visible game, public ones to everyone; a private one only to
    its author, the game's contributor and editors.

Writes:
  * Game: any signed-in user creates; the contributor edits and deletes their
    own, an editor edits and deletes any and alone hands a game to another
    contributor. Only the contributor or an editor publishes.
  * Game file: whoever may edit the game.
  * Favourites, comments: any signed-in user, on a game they can see.
  * Deleting a comment: its author, the game's contributor and editors; nobody
    edits one.

Editors are `BrontosaurusMovement.gamebook_editors`, superusers and the bots.
"""

from common.policies import (
    IS_BOT,
    IS_SIGNED_IN,
    IS_SUPERUSER,
    AppPolicy,
    label,
    register,
    role,
)
from django.apps import apps
from django.db.models import Q
from gamebook.models import Comment, Game, GameFile

IS_GAMEBOOK_EDITOR = IS_SUPERUSER | role("is_gamebook_editor") | IS_BOT


class GamebookPolicy(AppPolicy):
    can_view_all_rows = (IS_GAMEBOOK_EDITOR,)


@register(Game)
class GamePolicy(GamebookPolicy):
    can_add = (IS_SIGNED_IN,)
    can_change = can_delete = (IS_GAMEBOOK_EDITOR, IS_SIGNED_IN.if_editable)

    @label("Veřejné hry a vlastní hry")
    def visible_rows(self, queryset):
        if self.user.is_authenticated:
            return queryset.filter(Q(is_public=True) | Q(contributor=self.user))
        return queryset.filter(is_public=True)

    @label("Vlastní hry")
    def editable_rows(self, queryset):
        return queryset.filter(contributor=self.user)

    @label("Upravit všechny hry a předat hru jinému autorovi")
    def may_edit_all(self):
        """Editing every game, and handing one to another contributor."""
        return self._decide(lambda: IS_GAMEBOOK_EDITOR.test(self.user))


@register(GameFile)
class GameFilePolicy(GamebookPolicy):
    """A file goes with its game."""

    can_view_all_rows = ()
    can_add = can_delete = GamePolicy.can_change

    @label("Soubory viditelných her")
    def visible_rows(self, queryset):
        return queryset.filter(game__in=self.of(Game).filter_visible())

    def may_add(self, obj, data):
        return self.of(Game).has_change_permission(data["game"])

    def may_delete(self, obj):
        return self.of(Game).has_change_permission(obj.game)


@register(Comment)
class CommentPolicy(GamebookPolicy):
    can_view_all_rows = ()
    can_add = (IS_SIGNED_IN,)
    can_delete = (IS_GAMEBOOK_EDITOR, IS_SIGNED_IN.if_editable)

    @label("Komentáře u viditelných her: veřejné, vlastní a u vlastních her")
    def visible_rows(self, queryset):
        queryset = queryset.filter(game__in=self.of(Game).filter_visible())
        if IS_GAMEBOOK_EDITOR.test(self.user):
            return queryset
        if self.user.is_authenticated:
            return queryset.filter(
                Q(is_public=True) | Q(author=self.user) | Q(game__contributor=self.user)
            )
        return queryset.filter(is_public=True)

    @label("Vlastní komentáře a komentáře u vlastních her")
    def editable_rows(self, queryset):
        return queryset.filter(Q(author=self.user) | Q(game__contributor=self.user))


register(
    *(
        model
        for model in apps.get_app_config("gamebook").get_models()
        if model not in (Game, GameFile, Comment)
    )
)(GamebookPolicy)
