import pytest
from bis.tests.test_mcp_datasets import every_field
from bis.tests.test_mcp_visibility import make_bot, make_event, make_user
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import RequestFactory
from game_book.models import Comment, CommentFile, GameFile, PlayedAt, PlayedAtFile
from game_book.tests.conftest import make_game
from game_book_categories.models import PhysicalCategory, Tag
from graphql import get_named_type


@pytest.fixture
def schema(db):
    # project.urls pulls in api.urls, whose filters query the DB at import
    # time, so bis.mcp_schema must only be imported once the db fixture is
    # active.
    from bis.mcp_schema import schema

    return schema


@pytest.fixture
def run(schema):
    def _run(query, user):
        request = RequestFactory().get("/mcp")
        request.user = user
        result = schema.execute_sync(
            query,
            context_value={"request": request, "_export": False, "_export_qs": {}},
        )
        assert result.errors is None, result.errors
        return result.data

    return _run


@pytest.fixture
def commenter(movement):
    return make_user("commenter@example.com")


@pytest.fixture
def comments(public_game, commenter):
    Comment.objects.create(game=public_game, author=commenter, comment="veřejný")
    Comment.objects.create(
        game=public_game, author=commenter, comment="soukromý", is_public=False
    )


@pytest.fixture
def every_relation(settings, tmp_path, public_game, comments):
    settings.MEDIA_ROOT = tmp_path
    public_game.tags.set(Tag.objects.all()[:1])
    GameFile.objects.create(
        game=public_game, file=SimpleUploadedFile("pravidla.txt", b"x")
    )
    CommentFile.objects.create(
        comment=public_game.comments.first(),
        file=SimpleUploadedFile("foto.txt", b"x"),
    )
    played_at = PlayedAt.objects.create(
        game=public_game, event=make_event("Akce"), comment="Hráli jsme"
    )
    PlayedAtFile.objects.create(
        played_at=played_at, file=SimpleUploadedFile("zapis.txt", b"x")
    )
    public_game.thumbs_up.add(public_game.contributor)


def test_games_resolve_every_field(schema, run, every_relation, movement):
    chatbot = make_bot("chatbot@example.com", sees_personal_data=True)
    game_type = get_named_type(schema._schema.query_type.fields["games"].type)

    data = run(f"{{ games {{ {every_field(game_type, depth=2)} }} }}", chatbot)

    [game] = data["games"]
    assert game["thumbsUpCount"] == 1
    assert game["files"][0]["url"].endswith(".txt")
    assert game["url"].endswith(f"/sbornik/program/{game['id']}/")


def test_games_are_reached_only_from_their_roots(schema):
    game_type = get_named_type(schema._schema.query_type.fields["games"].type)

    sources = [
        (type_.name, name)
        for type_ in schema._schema.type_map.values()
        for name, field in getattr(type_, "fields", {}).items()
        if get_named_type(field.type) is game_type
    ]

    assert sources == [("Query", "games"), ("Query", "game")]


@pytest.mark.parametrize(
    ("viewer", "sees_private"),
    [("other_user", False), ("contributor", True), ("editor", True)],
)
def test_games_follow_game_book_visibility(
    request, run, public_game, private_game, viewer, sees_private
):
    user = request.getfixturevalue(viewer)

    data = run("{ games { name } }", user)
    single = run(f"{{ game(gameId: {private_game.id}) {{ name }} }}", user)

    names = {game["name"] for game in data["games"]}
    assert names == (
        {public_game.name, private_game.name} if sees_private else {public_game.name}
    )
    assert (single["game"] is not None) == sees_private


def test_bot_sees_only_public_games(run, movement, public_game, private_game):
    data = run("{ games { name } }", make_bot("bot@example.com"))

    assert data["games"] == [{"name": public_game.name}]


@pytest.mark.parametrize(
    ("viewer", "sees_private"),
    [
        ("other_user", False),
        ("commenter", True),
        ("contributor", True),
        ("editor", True),
    ],
)
def test_private_comments_show_to_author_contributor_and_editors(
    request, run, comments, viewer, sees_private
):
    data = run("{ games { comments { comment } } }", request.getfixturevalue(viewer))

    [game] = data["games"]
    shown = {comment["comment"] for comment in game["comments"]}
    assert shown == ({"veřejný", "soukromý"} if sees_private else {"veřejný"})


@pytest.mark.parametrize(
    "arguments",
    ['filters: {comments__comment: "soukromý"}', 'ordering: ["comments__comment"]'],
)
def test_comments_cannot_be_filtered(schema, other_user, comments, arguments):
    request = RequestFactory().get("/mcp")
    request.user = other_user

    result = schema.execute_sync(
        f"{{ games({arguments}) {{ id }} }}",
        context_value={"request": request, "_export": False, "_export_qs": {}},
    )

    assert "is not exposed" in result.errors[0].message


def test_games_search_their_texts(run, other_user, public_game, contributor):
    make_game(contributor, "Šifrovačka", is_public=True)

    data = run('{ games(search: "šifrovačka") { name } }', other_user)

    assert data["games"] == [{"name": "Šifrovačka"}]


def test_aggregate_counts_only_visible_games(
    run, other_user, public_game, private_game
):
    data = run(
        '{ aggregate(dataset: GAMES, groupBy: ["physical_category__slug"]) }',
        other_user,
    )

    assert data["aggregate"] == [
        {"physical_category__slug": public_game.physical_category.slug, "count": 1}
    ]


def test_categories_list_slugs_per_game_field(run, other_user):
    data = run(
        '{ gameBookCategories(field: "physical_category") { field slug } }',
        other_user,
    )

    assert data["gameBookCategories"] == [
        {"field": "physical_category", "slug": slug}
        for slug in PhysicalCategory.objects.values_list("slug", flat=True)
    ]
