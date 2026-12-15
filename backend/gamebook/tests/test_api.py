import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from gamebook.models import Comment, CommentFile, Game, GameFile
from gamebook.tests.conftest import make_game
from gamebook_categories.models import PhysicalCategory, Tag
from rest_framework.test import APIClient

GAMES = "/api/gamebook/games/"


def client_for(user=None):
    client = APIClient()
    if user is not None:
        client.force_authenticate(user)
    return client


def names(response):
    return sorted(game["name"] for game in response.data["results"])


@pytest.fixture
def media(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path


@pytest.fixture
def game_data(public_game):
    data = client_for().get(f"{GAMES}{public_game.id}/").data
    return {
        name: data[name]
        for name in (
            "short_description",
            "description",
            "is_original",
            "physical_category",
            "mental_category",
            "location_category",
            "participant_number_category",
            "participant_age_category",
            "game_length_category",
            "preparation_length_category",
            "material_requirement_category",
            "organizers_number_category",
        )
    } | {"name": "Nová hra"}


@pytest.mark.parametrize(
    ("viewer", "visible"),
    [
        (None, ["Pašeráci"]),
        ("other_user", ["Pašeráci"]),
        ("contributor", ["Pašeráci", "Rozpracovaná hra"]),
        ("editor", ["Pašeráci", "Rozpracovaná hra"]),
    ],
)
def test_list_shows_the_visible_games(
    request, public_game, private_game, viewer, visible
):
    user = request.getfixturevalue(viewer) if viewer else None

    assert names(client_for(user).get(GAMES)) == visible


def test_detail_names_people_without_their_email(public_game):
    data = client_for().get(f"{GAMES}{public_game.id}/").data

    assert data["contributor"] == {
        "id": str(public_game.contributor_id),
        "name": "Anonym",
    }
    assert "contributor_email" not in data
    assert data["can_edit"] is False


def test_filters_by_category_slug_and_own_lists(contributor, other_user, public_game):
    tagged = make_game(other_user, "Noční hra", is_public=True)
    tagged.tags.set([Tag.objects.get(slug="night")])
    tagged.favourites.add(contributor)
    client = client_for(contributor)

    assert names(client.get(GAMES, {"tags": "night,icebreaker"})) == ["Noční hra"]
    assert names(client.get(GAMES, {"mine": True})) == ["Pašeráci"]
    assert names(client.get(GAMES, {"favourite": True})) == ["Noční hra"]
    assert names(client_for().get(GAMES, {"mine": True})) == []


def test_filters_by_text_and_orders_by_favourites(contributor, other_user, public_game):
    popular = make_game(other_user, "Ztracený poklad", is_public=True)
    popular.favourites.add(contributor, other_user)

    found = client_for().get(GAMES, {"search": "poklad"})
    ordered = client_for().get(GAMES, {"order": "favourite"})

    assert names(found) == ["Ztracený poklad"]
    assert [game["name"] for game in ordered.data["results"]] == [
        "Ztracený poklad",
        "Pašeráci",
    ]
    assert ordered.data["results"][0]["favourites_count"] == 2


def test_create_saves_a_private_game_of_the_signed_in_user(other_user, game_data):
    response = client_for(other_user).post(
        GAMES,
        {
            **game_data,
            "description": "<h3>Pravidla</h3><p onclick='x()'>Běž</p>",
            "stars": 5,
        },
        format="json",
    )

    game = Game.objects.get(id=response.data["id"])
    assert response.status_code == 201
    assert (game.contributor, game.is_public, game.stars) == (other_user, False, None)
    assert game.description == "<h3>Pravidla</h3><p>Běž</p>"
    assert response.data["can_edit"] is True


def test_signed_out_cannot_create(db, game_data):
    response = client_for().post(GAMES, game_data, format="json")

    assert response.status_code == 401


@pytest.mark.parametrize(
    ("editor_name", "status"),
    [("other_user", 403), ("contributor", 200), ("editor", 200)],
)
def test_only_contributor_and_editors_update_and_delete(
    request, public_game, editor_name, status
):
    client = client_for(request.getfixturevalue(editor_name))
    url = f"{GAMES}{public_game.id}/"

    updated = client.patch(url, {"name": "Pašeráci 2"}, format="json")
    deleted = client.delete(url)

    assert updated.status_code == status
    assert deleted.status_code == (204 if status == 200 else 403)


def test_contributor_email_is_for_editors(editor, contributor, other_user, game_data):
    data = {**game_data, "contributor_email": other_user.email}

    by_editor = client_for(editor).post(GAMES, data, format="json")
    by_contributor = client_for(contributor).post(GAMES, data, format="json")

    assert Game.objects.get(id=by_editor.data["id"]).contributor == other_user
    assert by_contributor.status_code == 400
    assert list(by_contributor.data) == ["contributor_email"]


def test_favourites_are_per_user(other_user, editor, public_game):
    url = f"{GAMES}{public_game.id}"
    client = client_for(other_user)

    added = client.put(f"{url}/favourites/")
    client_for(editor).put(f"{url}/favourites/")
    removed = client.delete(f"{url}/favourites/")

    assert (added.data["is_favourite"], added.data["favourites_count"]) == (True, 1)
    assert (removed.data["is_favourite"], removed.data["favourites_count"]) == (
        False,
        1,
    )


def test_private_game_is_not_found_for_others(other_user, private_game):
    response = client_for(other_user).put(f"{GAMES}{private_game.id}/favourites/")

    assert response.status_code == 404


def test_files_are_added_and_removed_by_who_edits(
    media, contributor, other_user, public_game
):
    upload = {"game": public_game.id, "file": SimpleUploadedFile("sifra.pdf", b"%")}

    refused = client_for(other_user).post("/api/gamebook/game_files/", upload)
    upload["file"].seek(0)
    added = client_for(contributor).post("/api/gamebook/game_files/", upload)
    game_file = GameFile.objects.get()
    kept = client_for(other_user).delete(f"/api/gamebook/game_files/{game_file.id}/")
    removed = client_for(contributor).delete(
        f"/api/gamebook/game_files/{game_file.id}/"
    )

    assert refused.status_code == 403
    assert (added.status_code, added.data["name"]) == (201, "sifra.pdf")
    assert kept.status_code == 403
    assert removed.status_code == 204


def test_comments_with_files_and_their_visibility(
    media, contributor, other_user, editor, public_game
):
    response = client_for(other_user).post(
        "/api/gamebook/comments/",
        {
            "game": public_game.id,
            "comment": "Hráli jsme to v lese.",
            "is_public": False,
            "new_files": [
                SimpleUploadedFile("a.jpg", b"a"),
                SimpleUploadedFile("b.jpg", b"b"),
            ],
        },
    )

    comment = Comment.objects.get()
    assert response.status_code == 201
    assert comment.author == other_user
    assert CommentFile.objects.filter(comment=comment).count() == 2

    def comments(user):
        response = client_for(user).get(
            "/api/gamebook/comments/", {"game": public_game.id}
        )
        return [row["comment"] for row in response.data]

    assert comments(None) == []
    assert comments(contributor) == ["Hráli jsme to v lese."]
    assert comments(editor) == ["Hráli jsme to v lese."]


def test_comment_is_not_written_on_a_hidden_game(other_user, private_game):
    response = client_for(other_user).post(
        "/api/gamebook/comments/", {"game": private_game.id, "comment": "Ahoj"}
    )

    assert response.status_code == 400
    assert not Comment.objects.exists()


@pytest.mark.parametrize(
    ("deleter", "status"),
    [("other_user", 403), ("contributor", 204), ("editor", 204)],
)
def test_comment_deletion(request, editor, contributor, public_game, deleter, status):
    author = make_game(editor, "Jiná hra").contributor
    comment = Comment.objects.create(game=public_game, author=author, comment="x")

    response = client_for(request.getfixturevalue(deleter)).delete(
        f"/api/gamebook/comments/{comment.id}/"
    )

    assert response.status_code == status


def test_categories_list_every_category_field(db):
    response = client_for().get("/api/gamebook/categories/")

    assert set(response.data) >= {"tags", "physical_category", "location_category"}
    assert [row["slug"] for row in response.data["physical_category"]] == list(
        PhysicalCategory.objects.values_list("slug", flat=True)
    )


def test_contributors_are_those_of_visible_games(other_user, public_game, editor):
    make_game(other_user, "Soukromá hra")

    hidden = client_for().get("/api/gamebook/contributors/")
    shown = client_for(editor).get("/api/gamebook/contributors/")

    assert [row["id"] for row in hidden.data] == [str(public_game.contributor_id)]
    assert {row["id"] for row in shown.data} == {
        str(public_game.contributor_id),
        str(other_user.id),
    }


def test_signed_out_cannot_toggle(public_game):
    response = client_for().put(f"{GAMES}{public_game.id}/favourites/")

    assert response.status_code == 401
    assert not public_game.favourites.exists()


def test_hidden_comment_cannot_be_deleted(contributor, other_user, public_game):
    comment = Comment.objects.create(
        game=public_game, author=contributor, comment="x", is_public=False
    )

    response = client_for(other_user).delete(f"/api/gamebook/comments/{comment.id}/")

    assert response.status_code == 404
    assert Comment.objects.exists()


def test_bot_uses_the_apps_only_through_the_mcp(public_game):
    from api.frontend.tests.conftest import authenticated_client
    from bis.tests.test_mcp_visibility import make_bot
    from cookbook.models.chefs import Chef

    bot = make_bot("brontosaurus.bot@gmail.com")
    Chef.objects.create(user=bot, name="Bot")
    client = authenticated_client(bot)
    session = APIClient()
    session.force_login(bot)

    assert client.get("/api/gamebook/games/").json()["count"] == 0
    assert client.post("/api/gamebook/games/", {"name": "x"}).status_code == 403
    assert client.get("/api/cookbook/recipes/").json()["count"] == 0
    assert client.post("/api/cookbook/ingredients/", {"name": "x"}).status_code == 403
    assert session.get("/api/nest_boxes/areas/").status_code == 403
