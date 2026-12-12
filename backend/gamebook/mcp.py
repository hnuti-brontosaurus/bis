"""MCP tools that write to the game book; reads are the `games` GraphQL root.

Every write is validated by `api.gamebook.serializers` and allowed by
`gamebook.permissions`, the same rules the game book pages follow.
"""

import base64
import binascii

from api.gamebook.serializers import GameFileSerializer, GameSerializer
from bis.models import User
from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import transaction
from gamebook.models import Game, GameFile
from gamebook.permissions import can_edit_game, filter_visible_games, is_editor
from mcp_server import MCPToolset


class GamebookError(Exception):
    pass


def _error_lines(errors, prefix=""):
    if isinstance(errors, dict):
        return [
            line
            for name, value in errors.items()
            for line in _error_lines(value, f"{prefix}{name}: ")
        ]
    if isinstance(errors, list):
        return [line for value in errors for line in _error_lines(value, prefix)]
    return [f"{prefix}{errors}"]


class GamebookTools(MCPToolset):
    """Creating and editing games of the game book (sborník)."""

    def gamebook_create_game(
        self,
        game: dict,
        contributor_email: str | None = None,
        validate_only: bool = False,
    ) -> dict | str:
        """Create a game book game. It is created private (`is_public: false`,
        seen only by you and the editors) unless the user explicitly asks to
        publish it.

        `game` fields: name (≤60 chars), short_description (≤250, plain
        text), description (required), goal, motivation, material, notes;
        is_original, origin (who or where the game comes from, required
        unless is_original), administration_unit (id), is_public.
        Categories by slug, see the `gamebookCategories` root: one slug each
        for physical_category, mental_category, game_length_category,
        preparation_length_category, material_requirement_category,
        organizers_number_category; a list of slugs for location_category,
        participant_number_category, participant_age_category and tags
        (optional). Every category field has an optional plain-text note,
        e.g. physical_note for physical_category.

        description, goal, motivation, material and notes are HTML limited to
        <p>, <h3>, <br>, <strong>, <em>, <ul>, <ol>, <li> and <a href>.

        Args:
            game: The game's fields.
            contributor_email: The BIS account to credit as the game's
                contributor, when it is not you; game book editors only.
            validate_only: Only check the fields, save nothing.

        Returns:
            The game's id and URL, or the errors, one `field: message` a line.
        """
        return self._run(self._create, game, contributor_email, validate_only)

    def gamebook_update_game(
        self,
        game_id: int,
        changes: dict,
        contributor_email: str | None = None,
        validate_only: bool = False,
    ) -> dict | str:
        """Change fields of a game book game you contributed, or of any game if
        you are a game book editor. Fields as in `gamebook_create_game`; only
        the given ones change, a list of slugs replaces the whole list. Set
        `is_public` only when the user asks to publish or hide the game.
        Deleting a game is done in the game book itself, not here.

        Args:
            game_id: The game's id.
            changes: The fields to change.
            contributor_email: Credit another BIS account as the game's
                contributor; game book editors only.
            validate_only: Only check the changes, save nothing.

        Returns:
            The game's id and URL, or the errors, one `field: message` a line.
        """
        return self._run(
            self._update, game_id, changes, contributor_email, validate_only
        )

    def gamebook_add_file(
        self, game_id: int, filename: str, data_base64: str
    ) -> dict | str:
        """Attach a file (a worksheet, a picture, …) to a game you can edit.

        Args:
            game_id: The game's id.
            filename: The file name with its extension, e.g. "sifra.pdf".
            data_base64: The file's content, base64-encoded.

        Returns:
            The file's id and URL, or the errors.
        """
        return self._run(self._add_file, game_id, filename, data_base64)

    def gamebook_remove_file(self, file_id: int) -> str:
        """Remove a file from a game you can edit. File ids are in the
        `files` of the `games` root.

        Args:
            file_id: The file's id.
        """
        return self._run(self._remove_file, file_id)

    def _run(self, action, *args):
        if not self.request.user.is_authenticated:
            return "Error: sign in to write to the game book."
        try:
            return action(*args)
        except GamebookError as error:
            return f"Error: {error}"

    def _editable_game(self, game_id):
        user = self.request.user
        game = filter_visible_games(user, Game.objects).filter(id=game_id).first()
        if game is None:
            raise GamebookError(f"there is no game {game_id}.")
        if not can_edit_game(user, game):
            raise GamebookError(
                f"only the game's contributor or a game book editor may edit game {game_id}."
            )
        return game

    def _validate(self, serializer):
        if not serializer.is_valid():
            lines = "\n".join(_error_lines(serializer.errors))
            raise GamebookError(f"nothing saved, fix these fields:\n{lines}")

    def _save_game(self, serializer, validate_only, **extra):
        self._validate(serializer)
        if validate_only:
            return "Valid, nothing saved."
        with transaction.atomic():
            game = serializer.save(**extra)
        return {
            "id": game.id,
            "url": f"{settings.FULL_HOSTNAME}{game.get_absolute_url()}",
            "is_public": game.is_public,
        }

    def _contributor(self, email):
        if not is_editor(self.request.user):
            raise GamebookError("only game book editors may name the contributor.")
        contributor = User.get(email=email)
        if contributor is None:
            raise GamebookError(f"there is no BIS account with the email {email}.")
        return contributor

    def _create(self, data, contributor_email, validate_only):
        contributor = (
            self._contributor(contributor_email)
            if contributor_email
            else self.request.user
        )
        return self._save_game(
            GameSerializer(data=data), validate_only, contributor=contributor
        )

    def _update(self, game_id, changes, contributor_email, validate_only):
        game = self._editable_game(game_id)
        extra = (
            {"contributor": self._contributor(contributor_email)}
            if contributor_email
            else {}
        )
        return self._save_game(
            GameSerializer(game, data=changes, partial=True), validate_only, **extra
        )

    def _add_file(self, game_id, filename, data_base64):
        game = self._editable_game(game_id)
        try:
            content = base64.b64decode(data_base64, validate=True)
        except binascii.Error as error:
            raise GamebookError(f"data_base64 is not base64: {error}")
        serializer = GameFileSerializer(
            data={"game": game.id, "file": SimpleUploadedFile(filename, content)}
        )
        self._validate(serializer)
        game_file = serializer.save()
        return {
            "id": game_file.id,
            "url": f"{settings.FULL_HOSTNAME}{game_file.file.url}",
        }

    def _remove_file(self, file_id):
        visible = filter_visible_games(self.request.user, Game.objects)
        game_file = GameFile.objects.filter(id=file_id, game__in=visible).first()
        if game_file is None:
            raise GamebookError(f"there is no file {file_id}.")
        self._editable_game(game_file.game_id)
        game_file.delete()
        return f"Removed file {file_id}."
