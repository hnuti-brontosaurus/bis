import pytest
from bis.models import User
from django.urls import reverse
from gamebook.models import Comment, Game


def client_for(client, user):
    if user is not None:
        client.force_login(user)
    return client


def listed_names(client):
    return {game.name for game in client.get(reverse("gamebook")).context["games"]}


@pytest.mark.parametrize(
    ("viewer", "sees_private"),
    [(None, False), ("other_user", False), ("contributor", True), ("editor", True)],
)
def test_private_games_show_only_to_contributor_and_editors(
    request, client, public_game, private_game, viewer, sees_private
):
    user = viewer and request.getfixturevalue(viewer)
    client = client_for(client, user)

    assert listed_names(client) == (
        {public_game.name, private_game.name} if sees_private else {public_game.name}
    )
    detail = client.get(reverse("game", kwargs={"pk": private_game.pk}))
    assert detail.status_code == (200 if sees_private else 404)


@pytest.mark.parametrize(
    ("viewer", "status"),
    [("other_user", 403), ("contributor", 200), ("editor", 200)],
)
def test_only_contributor_and_editors_edit(
    request, client, public_game, viewer, status
):
    client = client_for(client, request.getfixturevalue(viewer))

    response = client.get(reverse("edit_game", kwargs={"pk": public_game.pk}))

    assert response.status_code == status


def test_anonymous_edit_redirects_to_login(client, public_game):
    response = client.get(reverse("edit_game", kwargs={"pk": public_game.pk}))

    assert response.status_code == 302


def toggle_url(game, what):
    return f"/sbornik/program/{game.pk}/prepnout/{what}/"


@pytest.mark.parametrize(("viewer", "status"), [("contributor", 403), ("editor", 200)])
def test_only_editors_verify(request, client, public_game, viewer, status):
    client = client_for(client, request.getfixturevalue(viewer))

    response = client.post(toggle_url(public_game, "is_verified"))

    assert response.status_code == status
    public_game.refresh_from_db()
    assert public_game.is_verified == (status == 200)


def test_anonymous_cannot_toggle(client, public_game):
    response = client.post(toggle_url(public_game, "is_verified"))

    assert response.status_code == 302
    public_game.refresh_from_db()
    assert not public_game.is_verified


def test_toggle_accepts_only_known_relations(client, other_user, public_game):
    client = client_for(client, other_user)

    assert client.post(toggle_url(public_game, "thumbs_up")).json() == {"on": True}
    assert client.post(toggle_url(public_game, "contributor")).status_code == 404


def test_toggle_hides_private_games(client, other_user, private_game):
    client = client_for(client, other_user)

    assert client.post(toggle_url(private_game, "thumbs_up")).status_code == 404


def comment_post(client, game):
    return client.post(
        reverse("game", kwargs={"pk": game.pk}),
        {
            "comment": "Hráli jsme, super",
            "files-TOTAL_FORMS": 0,
            "files-INITIAL_FORMS": 0,
        },
    )


def test_anonymous_cannot_comment(client, public_game):
    response = comment_post(client, public_game)

    assert response.status_code == 302
    assert not Comment.objects.exists()


def test_signed_in_user_comments(client, other_user, public_game):
    response = comment_post(client_for(client, other_user), public_game)

    assert response.status_code == 302
    assert Comment.objects.get().author == other_user


@pytest.mark.parametrize(
    ("viewer", "sees_private"),
    [
        (None, False),
        ("other_user", False),
        ("commenter", True),
        ("contributor", True),
        ("editor", True),
    ],
)
def test_private_comments_show_to_author_contributor_and_editors(
    request, client, movement, public_game, viewer, sees_private
):
    commenter = User.objects.create(email="commenter@example.com")
    Comment.objects.create(game=public_game, author=commenter, comment="veřejný")
    Comment.objects.create(
        game=public_game, author=commenter, comment="soukromý", is_public=False
    )
    user = (
        commenter
        if viewer == "commenter"
        else viewer and request.getfixturevalue(viewer)
    )

    response = client_for(client, user).get(
        reverse("game", kwargs={"pk": public_game.pk})
    )

    shown = {comment.comment for comment in response.context["comments"]}
    assert shown == ({"veřejný", "soukromý"} if sees_private else {"veřejný"})


@pytest.mark.parametrize(
    ("viewer", "deleted"),
    [("other_user", False), ("contributor", True), ("editor", True)],
)
def test_only_contributor_and_editors_delete_games(
    request, client, public_game, viewer, deleted
):
    client = client_for(client, request.getfixturevalue(viewer))

    response = client.post(reverse("delete_game", kwargs={"pk": public_game.pk}))

    assert response.status_code == (302 if deleted else 403)
    assert Game.objects.filter(pk=public_game.pk).exists() != deleted


def test_deleting_a_hidden_game_is_a_404(client, other_user, private_game):
    client = client_for(client, other_user)

    response = client.post(reverse("delete_game", kwargs={"pk": private_game.pk}))

    assert response.status_code == 404


@pytest.mark.parametrize(
    ("viewer", "deleted"),
    [
        ("other_user", False),
        ("commenter", True),
        ("contributor", True),
        ("editor", True),
    ],
)
def test_comment_is_deleted_by_its_author_contributor_and_editors(
    request, client, movement, public_game, viewer, deleted
):
    commenter = User.objects.create(email="commenter@example.com")
    comment = Comment.objects.create(game=public_game, author=commenter, comment="x")
    user = commenter if viewer == "commenter" else request.getfixturevalue(viewer)

    response = client_for(client, user).post(
        reverse("delete_comment", kwargs={"pk": comment.pk})
    )

    assert response.status_code == (302 if deleted else 403)
    assert Comment.objects.filter(pk=comment.pk).exists() != deleted


def test_deleting_a_hidden_comment_is_a_404(client, other_user, public_game, movement):
    commenter = User.objects.create(email="commenter@example.com")
    comment = Comment.objects.create(
        game=public_game, author=commenter, comment="x", is_public=False
    )

    response = client_for(client, other_user).post(
        reverse("delete_comment", kwargs={"pk": comment.pk})
    )

    assert response.status_code == 404
