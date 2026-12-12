"""Game book access rules — visibility and write permissions in one place.

Visibility:
  * Game: editors see all; signed-in users see is_public + their own; others
    see is_public.
  * Comment: on a visible game, public ones to everyone; a private one only to
    its author, the game's contributor and editors.

Writes:
  * Game: any signed-in user creates; the contributor edits and deletes their
    own, an editor edits and deletes any and alone hands a game to another
    contributor. Only the contributor or an editor publishes.
  * is_verified: editors only.
  * Thumbs up, favourites, watching, comments: any signed-in user, on a game
    they can see.
  * Deleting a comment: its author, the game's contributor and editors; nobody
    edits one.

Editors are `BrontosaurusMovement.gamebook_editors`, superusers and the bots.
"""

from django.db.models import Q


def is_editor(user):
    return user.is_authenticated and (
        user.is_superuser or user.is_gamebook_editor or user.is_bot
    )


def filter_visible_games(user, queryset):
    if is_editor(user):
        return queryset
    if user.is_authenticated:
        return queryset.filter(Q(is_public=True) | Q(contributor=user))
    return queryset.filter(is_public=True)


def can_edit_game(user, game):
    return is_editor(user) or (user.is_authenticated and game.contributor_id == user.id)


def filter_visible_comments(user, queryset):
    if is_editor(user):
        return queryset
    if user.is_authenticated:
        return queryset.filter(
            Q(is_public=True) | Q(author=user) | Q(game__contributor=user)
        )
    return queryset.filter(is_public=True)


def can_delete_comment(user, comment):
    return is_editor(user) or (
        user.is_authenticated
        and user.id in (comment.author_id, comment.game.contributor_id)
    )
