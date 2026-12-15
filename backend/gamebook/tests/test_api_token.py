import datetime

import pytest
from api.api_token import issue
from api.frontend.tests.conftest import authenticated_client
from bis.tests.test_mcp_visibility import make_bot
from django.core.files.uploadedfile import SimpleUploadedFile
from gamebook.models import GameFile
from oauth2_provider.models import AccessToken
from rest_framework.test import APIClient


def bearer(token):
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
    return client


def client_for(user):
    return bearer(issue(user).token)


@pytest.fixture
def media(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path


def upload(client, game):
    return client.post(
        "/api/gamebook/game_files/",
        {"game": game.id, "file": SimpleUploadedFile("sifra.pdf", b"%PDF")},
        format="multipart",
    )


def test_files_are_uploaded_and_removed(media, contributor, public_game):
    client = client_for(contributor)

    assert upload(client, public_game).status_code == 201
    game_file = GameFile.objects.get()
    assert game_file.file.read() == b"%PDF"
    assert client.delete(f"/api/gamebook/game_files/{game_file.id}/").status_code == 204
    assert not GameFile.objects.exists()


def test_the_account_needs_the_right(media, other_user, public_game):
    assert upload(client_for(other_user), public_game).status_code == 403
    assert not GameFile.objects.exists()


def test_a_bot_acts_by_its_roles_and_only_as_the_mcp(movement, public_game):
    bot = make_bot("bot@example.com")
    movement.gamebook_editors.add(bot)
    change = {"name": "Nové jméno"}
    url = f"/api/gamebook/games/{public_game.id}/"

    assert authenticated_client(bot).patch(url, change).status_code == 404
    assert client_for(bot).patch(url, change).status_code == 200


def test_it_works_only_for_the_apps(contributor):
    client = client_for(contributor)

    assert client.get("/api/frontend/users/").status_code == 401
    whoami = client.get("/api/nest_boxes/whoami/").json()
    assert whoami["user"]["id"] == str(contributor.id)


def test_an_expired_token_is_refused(media, contributor, public_game):
    token = issue(contributor)
    token.expires = token.created - datetime.timedelta(minutes=1)
    token.save()

    assert upload(bearer(token.token), public_game).status_code == 401


def test_the_mcp_refuses_it_and_the_api_an_mcp_token(contributor):
    mcp_token = AccessToken.objects.create(
        user=contributor,
        scope="mcp",
        token="mcp-token",
        expires=issue(contributor).expires,
    )

    assert client_for(contributor).post("/mcp", {}).status_code == 401
    whoami = bearer(mcp_token.token).get("/api/nest_boxes/whoami/").json()
    assert whoami["user"] is None
