import pytest
from bis.models import User
from common.access import Access


def sees_core_data(user):
    return Access(user).sees_core_data


def make_user(email):
    return User.objects.create(
        email=email,
        first_name="Test",
        last_name="User",
        _str="Test User",
    )


@pytest.mark.django_db
def test_member_denied():
    assert not sees_core_data(make_user("member@example.com"))


@pytest.mark.django_db
def test_bot_without_personal_data_admitted():
    from bis.tests.test_mcp_visibility import make_bot

    assert sees_core_data(make_bot("brontosaurus.bot@gmail.com"))


@pytest.mark.django_db
def test_bot_with_personal_data_denied():
    from bis.tests.test_mcp_visibility import make_bot

    bot = make_bot("chatbot@example.com", sees_personal_data=True)
    assert not sees_core_data(bot)


@pytest.mark.django_db
def test_staff_denied():
    from bis.models import RoleCategory

    role = RoleCategory.objects.get_or_create(
        slug="board_member", defaults={"name": "Board member"}
    )[0]
    user = make_user("staff@example.com")
    user.roles.add(role)
    assert not sees_core_data(user)


@pytest.mark.django_db
def test_listed_email_admitted():
    assert sees_core_data(make_user("lamanchy@gmail.com"))


@pytest.mark.django_db
def test_listed_email_with_personal_data_denied():
    user = make_user("lamanchy@gmail.com")
    user.sees_personal_data_over_mcp = True
    user.save()
    assert not sees_core_data(user)


@pytest.mark.django_db
@pytest.mark.parametrize(
    "query",
    [
        "{ events { id } }",
        "{ aggregate(dataset: USERS) }",
        "{ event(eventId: 1) { id } }",
    ],
)
def test_core_roots_need_core_access(query):
    from bis.mcp_schema import schema
    from django.test import RequestFactory

    request = RequestFactory().get("/mcp")
    request.user = make_user("member@example.com")
    result = schema.execute_sync(
        query, context_value={"request": request, "_export": False, "_export_qs": {}}
    )

    assert "core BIS data, not available to this account." in str(result.errors[0])


@pytest.mark.django_db
def test_bot_sees_every_row_over_mcp_only():
    from bis.tests.test_mcp_visibility import make_bot, make_event
    from common.policies import policy
    from event.models import Event

    make_event("Some event")
    bot = make_bot("brontosaurus.bot@gmail.com")

    assert Access(bot).filter_visible(Event).count() == 1
    for source in ("frontend", "backend"):
        bot_policy = policy(bot, Event, source)
        assert not bot_policy.filter_visible(Event.objects.all()).exists()
        assert not bot_policy.has_change_permission()
    assert not policy(bot, Event, "backend").has_view_permission()


@pytest.mark.django_db
def test_bot_signs_in_to_the_frontend_and_sees_only_itself():
    """Connecting the MCP means signing in as the bot at /login, which loads
    whoami and the user's own row before following `next` to /o/authorize."""
    from api.frontend.tests.conftest import authenticated_client
    from bis.tests.test_mcp_visibility import make_bot, make_event

    make_event("Some event")
    make_user("member@example.com")
    bot = make_bot("brontosaurus.bot@gmail.com")
    client = authenticated_client(bot)

    assert client.get("/api/auth/whoami/").json() == {"id": str(bot.id)}
    assert client.get(f"/api/frontend/users/{bot.id}/").status_code == 200
    assert client.get("/api/frontend/users/").json()["count"] == 1
    assert client.get("/api/frontend/events/").json()["count"] == 0


@pytest.mark.django_db
def test_answers_of_health_questions_reach_no_llm():
    from bis.tests.test_mcp_visibility import make_bot
    from common.sensitivity import Sensitivity

    bot = make_bot("chatbot@example.com", sees_personal_data=True)

    assert Sensitivity.HEALTH not in Access(bot).answer_sensitivities
