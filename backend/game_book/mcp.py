"""MCP tools that write to the game book; reads are the `games` GraphQL root.

Every write is validated by `api.game_book.serializers` and allowed by
`game_book.permissions`, the same rules the game book pages follow.
"""

import base64
import binascii

from api.game_book.serializers import GameFileSerializer, GameSerializer
from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import transaction
from game_book.models import Game, GameFile
from game_book.permissions import can_edit_game, filter_visible_games
from mcp_server import MCPToolset


class GameBookError(Exception):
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


class GameBookTools(MCPToolset):
    """Creating and editing games of the game book (sborník)."""

    def game_book_create_game(
        self, game: dict, validate_only: bool = False
    ) -> dict | str:
        """Create a game book game. It is created private (`is_public: false`,
        seen only by you and the editors) unless the user explicitly asks to
        publish it.

        `game` fields: name (≤60 chars), short_description (≤250, plain
        text), description (required), goal, motivation, material, notes;
        is_original, origin (who or where the game comes from, required
        unless is_original), administration_unit (id), is_public.
        Categories by slug, see the `gameBookCategories` root: one slug each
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
            validate_only: Only check the fields, save nothing.

        Returns:
            The game's id and URL, or the errors, one `field: message` a line.
        """
        return self._run(self._create, game, validate_only)

    def game_book_update_game(
        self, game_id: int, changes: dict, validate_only: bool = False
    ) -> dict | str:
        """Change fields of a game book game you contributed, or of any game if
        you are a game book editor. Fields as in `game_book_create_game`; only
        the given ones change, a list of slugs replaces the whole list. Set
        `is_public` only when the user asks to publish or hide the game; games
        are never deleted, only hidden.

        Args:
            game_id: The game's id.
            changes: The fields to change.
            validate_only: Only check the changes, save nothing.

        Returns:
            The game's id and URL, or the errors, one `field: message` a line.
        """
        return self._run(self._update, game_id, changes, validate_only)

    def game_book_add_file(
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

    def game_book_remove_file(self, file_id: int) -> str:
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
        except GameBookError as error:
            return f"Error: {error}"

    def _editable_game(self, game_id):
        user = self.request.user
        game = filter_visible_games(user, Game.objects).filter(id=game_id).first()
        if game is None:
            raise GameBookError(f"there is no game {game_id}.")
        if not can_edit_game(user, game):
            raise GameBookError(
                f"only the game's contributor or a game book editor may edit game {game_id}."
            )
        return game

    def _validate(self, serializer):
        if not serializer.is_valid():
            lines = "\n".join(_error_lines(serializer.errors))
            raise GameBookError(f"nothing saved, fix these fields:\n{lines}")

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

    def _create(self, data, validate_only):
        return self._save_game(
            GameSerializer(data=data), validate_only, contributor=self.request.user
        )

    def _update(self, game_id, changes, validate_only):
        game = self._editable_game(game_id)
        return self._save_game(
            GameSerializer(game, data=changes, partial=True), validate_only
        )

    def _add_file(self, game_id, filename, data_base64):
        game = self._editable_game(game_id)
        try:
            content = base64.b64decode(data_base64, validate=True)
        except binascii.Error as error:
            raise GameBookError(f"data_base64 is not base64: {error}")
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
            raise GameBookError(f"there is no file {file_id}.")
        self._editable_game(game_file.game_id)
        game_file.delete()
        return f"Removed file {file_id}."
