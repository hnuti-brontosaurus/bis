"""MCP tools that write to the game book; reads are the `games` GraphQL root.

Each tool calls the game book's REST viewset as the signed-in user, so
validation and permissions cannot differ from the API's.
"""

import base64
import binascii

from api.gamebook.views import GameFileViewSet, GameViewSet
from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import transaction
from gamebook.models import Game, GameFile
from mcp_server import MCPToolset
from rest_framework.test import APIRequestFactory, force_authenticate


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
        <p>, <h2>, <h3>, <blockquote>, <hr>, <br>, <strong>, <em>, <ul>, <ol>,
        <li> and <a href>.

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

    def _call(
        self,
        viewset,
        method,
        action,
        data,
        *,
        missing=None,
        validate_only=False,
        **kwargs,
    ):
        factory = APIRequestFactory()
        request = getattr(factory, method)(
            "/mcp", data, format="multipart" if "file" in data else "json"
        )
        force_authenticate(request, self.request.user)
        with transaction.atomic():
            response = viewset.as_view({method: action})(request, **kwargs)
            if validate_only or response.status_code >= 400:
                transaction.set_rollback(True)
        if response.status_code == 404:
            raise GamebookError(missing)
        if response.status_code == 400:
            lines = "\n".join(_error_lines(response.data))
            raise GamebookError(f"nothing saved, fix these fields:\n{lines}")
        if response.status_code >= 300:
            raise GamebookError(response.data["detail"])
        return response.data

    def _game(self, data, validate_only):
        if validate_only:
            return "Valid, nothing saved."
        game = Game(id=data["id"])
        return {
            "id": game.id,
            "url": f"{settings.FULL_HOSTNAME}{game.get_absolute_url()}",
            "is_public": data["is_public"],
        }

    @staticmethod
    def _with_contributor(data, contributor_email):
        return (
            {**data, "contributor_email": contributor_email}
            if contributor_email
            else data
        )

    def _create(self, data, contributor_email, validate_only):
        data = self._call(
            GameViewSet,
            "post",
            "create",
            self._with_contributor(data, contributor_email),
            validate_only=validate_only,
        )
        return self._game(data, validate_only)

    def _update(self, game_id, changes, contributor_email, validate_only):
        data = self._call(
            GameViewSet,
            "patch",
            "partial_update",
            self._with_contributor(changes, contributor_email),
            missing=f"there is no game {game_id}.",
            validate_only=validate_only,
            pk=game_id,
        )
        return self._game(data, validate_only)

    def _add_file(self, game_id, filename, data_base64):
        try:
            content = base64.b64decode(data_base64, validate=True)
        except binascii.Error as error:
            raise GamebookError(f"data_base64 is not base64: {error}")
        data = self._call(
            GameFileViewSet,
            "post",
            "create",
            {"game": game_id, "file": SimpleUploadedFile(filename, content)},
        )
        game_file = GameFile.objects.get(id=data["id"])
        return {
            "id": game_file.id,
            "url": f"{settings.FULL_HOSTNAME}{game_file.file.url}",
        }

    def _remove_file(self, file_id):
        self._call(
            GameFileViewSet,
            "delete",
            "destroy",
            {},
            missing=f"there is no file {file_id}.",
            pk=file_id,
        )
        return f"Removed file {file_id}."
