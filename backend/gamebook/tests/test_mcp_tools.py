import base64

import pytest
from django.conf import settings
from django.contrib.auth.models import AnonymousUser
from django.test import RequestFactory
from gamebook.mcp import GamebookTools
from gamebook.models import Game, GameFile
from gamebook_categories.models import (
    GameLengthCategory,
    LocationCategory,
    MaterialRequirementCategory,
    OrganizersNumberCategory,
    ParticipantAgeCategory,
    ParticipantNumberCategory,
    PreparationLengthCategory,
)

GAME = {
    "name": "Pašeráci",
    "short_description": "Honička přes hranici",
    "description": "<p>Pašeráci nosí zboží přes hranici.</p>",
    "is_original": True,
    "physical_category": "running",
    "mental_category": "minimal",
    "tags": ["night"],
}


@pytest.fixture
def game_data(db):
    first = {
        "game_length_category": GameLengthCategory,
        "preparation_length_category": PreparationLengthCategory,
        "material_requirement_category": MaterialRequirementCategory,
        "organizers_number_category": OrganizersNumberCategory,
    }
    first_of_many = {
        "location_category": LocationCategory,
        "participant_number_category": ParticipantNumberCategory,
        "participant_age_category": ParticipantAgeCategory,
    }
    return {
        **GAME,
        **{name: model.objects.first().slug for name, model in first.items()},
        **{name: [model.objects.first().slug] for name, model in first_of_many.items()},
    }


def tools_for(user):
    request = RequestFactory().post("/mcp")
    request.user = user or AnonymousUser()
    return GamebookTools(request=request)


def test_create_saves_a_private_game_of_the_signed_in_user(other_user, game_data):
    result = tools_for(other_user).gamebook_create_game(game_data)

    game = Game.objects.get()
    assert result == {
        "id": game.id,
        "url": f"{settings.FULL_HOSTNAME}/sbornik/program/{game.id}/",
        "is_public": False,
    }
    assert game.contributor == other_user
    assert [tag.slug for tag in game.tags.all()] == ["night"]
    assert game.location_category.count() == 1


def test_create_ignores_server_set_fields(other_user, game_data):
    tools_for(other_user).gamebook_create_game(
        {**game_data, "stars": 5, "contributor": 1}
    )

    game = Game.objects.get()
    assert (game.stars, game.contributor) == (None, other_user)


def test_validate_only_saves_nothing(other_user, game_data):
    result = tools_for(other_user).gamebook_create_game(game_data, validate_only=True)

    assert result == "Valid, nothing saved."
    assert not Game.objects.exists()


def test_signed_out_cannot_write(db, game_data):
    result = tools_for(None).gamebook_create_game(game_data)

    assert result == "Error: sign in to write to the game book."
    assert not Game.objects.exists()


def test_unknown_slug_names_the_valid_ones(other_user, game_data):
    result = tools_for(other_user).gamebook_create_game(
        {**game_data, "physical_category": "flying", "tags": ["night", "x"]}
    )

    [heading, tags, physical_category] = result.splitlines()
    assert heading == "Error: nothing saved, fix these fields:"
    assert tags.startswith('tags: Unknown slug "x", choose from: icebreaker, ')
    assert physical_category == (
        'physical_category: Unknown slug "flying", choose from: '
        "minimal, moving, running, hardcore."
    )


def test_origin_is_required_unless_original(other_user, game_data):
    result = tools_for(other_user).gamebook_create_game(
        {**game_data, "is_original": False}
    )

    assert result.splitlines()[1:] == [
        "origin: Původ hry musí být vyplněn, pokud nejsi autorem"
    ]


def test_missing_and_too_long_fields_are_reported(other_user, game_data):
    del game_data["description"]

    result = tools_for(other_user).gamebook_create_game(
        {**game_data, "short_description": "x" * 251, "location_category": []}
    )

    assert set(result.splitlines()[1:]) == {
        "short_description: Zkontrolujte, že toto pole není delší než 250 znaků.",
        "location_category: Tento list by neměl být prázdný.",
        "description: Toto pole je vyžadováno.",
    }


def test_html_is_sanitized(other_user, game_data):
    tools_for(other_user).gamebook_create_game(
        {
            **game_data,
            "description": '<h3>Pravidla</h3><p onclick="x()">Běž<script>alert(1)'
            '</script></p><p></p><img src="x">',
        }
    )

    assert Game.objects.get().description == "<h3>Pravidla</h3><p>Běž</p>"


@pytest.mark.parametrize(
    ("editor_name", "allowed"),
    [("other_user", False), ("contributor", True), ("editor", True)],
)
def test_only_contributor_and_editors_update(
    request, public_game, editor_name, allowed
):
    result = tools_for(request.getfixturevalue(editor_name)).gamebook_update_game(
        public_game.id, {"name": "Pašeráci 2", "is_public": False}
    )

    public_game.refresh_from_db()
    assert (public_game.name == "Pašeráci 2") == allowed
    if not allowed:
        assert result == (
            "Error: Only the game's contributor or a game book editor may edit"
            " the game."
        )


def test_update_is_partial_and_validated(contributor, public_game):
    tools = tools_for(contributor)

    rejected = tools.gamebook_update_game(public_game.id, {"is_original": False})
    tools.gamebook_update_game(public_game.id, {"is_public": False}, validate_only=True)
    tools.gamebook_update_game(
        public_game.id, {"is_original": False, "origin": "Z tábora"}
    )

    public_game.refresh_from_db()
    assert rejected.splitlines()[1].startswith("origin: ")
    assert public_game.is_public
    assert (public_game.origin, public_game.name) == ("Z tábora", "Pašeráci")


def test_private_game_of_someone_else_is_not_found(other_user, private_game):
    result = tools_for(other_user).gamebook_update_game(private_game.id, {})

    assert result == f"Error: there is no game {private_game.id}."


@pytest.fixture
def media(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path


def test_files_are_added_and_removed(media, contributor, public_game):
    tools = tools_for(contributor)

    added = tools.gamebook_add_file(
        public_game.id, "sifra.pdf", base64.b64encode(b"%PDF").decode()
    )

    game_file = GameFile.objects.get()
    assert game_file.filename() == "sifra.pdf"
    assert game_file.file.read() == b"%PDF"
    assert added == {
        "id": game_file.id,
        "url": f"{settings.FULL_HOSTNAME}/media/game_files/sifra.pdf",
    }
    assert tools.gamebook_remove_file(game_file.id) == f"Removed file {game_file.id}."
    assert not GameFile.objects.exists()


def test_files_need_edit_permission(media, other_user, public_game):
    game_file = GameFile.objects.create(game=public_game, file="game_files/a.pdf")
    tools = tools_for(other_user)

    added = tools.gamebook_add_file(public_game.id, "b.pdf", "JQ==")
    removed = tools.gamebook_remove_file(game_file.id)

    assert added.startswith("Error: Only the game's contributor")
    assert removed.startswith("Error: Only the game's contributor")
    assert GameFile.objects.count() == 1


def test_invalid_base64_is_reported(contributor, public_game):
    result = tools_for(contributor).gamebook_add_file(public_game.id, "a.pdf", "!!")

    assert result.startswith("Error: data_base64 is not base64")


def test_editor_credits_another_contributor(editor, other_user, game_data):
    result = tools_for(editor).gamebook_create_game(
        game_data, contributor_email=other_user.email.upper()
    )

    assert Game.objects.get(id=result["id"]).contributor == other_user


def test_only_editors_name_the_contributor(contributor, other_user, game_data):
    result = tools_for(other_user).gamebook_create_game(
        game_data, contributor_email=contributor.email
    )

    assert result.splitlines()[1:] == [
        "contributor_email: Only game book editors may name the contributor."
    ]
    assert not Game.objects.filter(name=game_data["name"]).exists()


def test_unknown_contributor_is_reported(editor, public_game):
    result = tools_for(editor).gamebook_update_game(
        public_game.id, {}, contributor_email="nobody@example.com"
    )

    assert result.splitlines()[1:] == [
        "contributor_email: There is no BIS account with the email nobody@example.com."
    ]
