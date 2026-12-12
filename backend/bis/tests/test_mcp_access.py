import pytest
from bis.mcp_access import sees_core_data_over_mcp
from bis.models import User


def make_user(email):
    return User.objects.create(
        email=email,
        first_name="Test",
        last_name="User",
        _str="Test User",
    )


@pytest.mark.django_db
def test_member_denied():
    assert not sees_core_data_over_mcp(make_user("member@example.com"))


@pytest.mark.django_db
def test_bot_without_personal_data_admitted():
    from bis.tests.test_mcp_visibility import make_bot

    assert sees_core_data_over_mcp(make_bot("brontosaurus.bot@gmail.com"))


@pytest.mark.django_db
def test_bot_with_personal_data_denied():
    from bis.tests.test_mcp_visibility import make_bot

    bot = make_bot("chatbot@example.com", sees_personal_data=True)
    assert not sees_core_data_over_mcp(bot)


@pytest.mark.django_db
def test_staff_denied():
    from bis.models import RoleCategory

    role = RoleCategory.objects.get_or_create(
        slug="board_member", defaults={"name": "Board member"}
    )[0]
    user = make_user("staff@example.com")
    user.roles.add(role)
    assert not sees_core_data_over_mcp(user)


@pytest.mark.django_db
def test_listed_email_admitted():
    assert sees_core_data_over_mcp(make_user("lamanchy@gmail.com"))


@pytest.mark.django_db
def test_listed_email_with_personal_data_denied():
    user = make_user("lamanchy@gmail.com")
    user.sees_personal_data_over_mcp = True
    user.save()
    assert not sees_core_data_over_mcp(user)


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
