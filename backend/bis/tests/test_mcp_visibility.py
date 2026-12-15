import datetime

import pytest
from bis.models import Location, User
from categories.models import (
    EventCategory,
    EventGroupCategory,
    EventIntendedForCategory,
    EventProgramCategory,
    RoleCategory,
)
from django.test import RequestFactory
from event.models import Event


def make_user(email, **fields):
    return User.objects.create(
        email=email,
        first_name="Test",
        last_name="User",
        _str="Test User",
        **fields,
    )


def make_bot(email, sees_personal_data=False, role="admin"):
    """A superuser by default, as the Brontobot is. Without a
    `BrontosaurusMovement` `update_roles` keeps the role given here."""
    bot = make_user(email, is_bot=True, sees_personal_data_over_mcp=sees_personal_data)
    if role:
        bot.roles.add(
            RoleCategory.objects.get_or_create(slug=role, defaults={"name": role})[0]
        )
    return bot


def make_event(name):
    return Event.objects.create(
        name=name,
        start=datetime.date(2026, 1, 10),
        end=datetime.date(2026, 1, 11),
        duration=2,
        location=Location.objects.create(name="Test"),
        group=EventGroupCategory.objects.create(name="Akce", slug="weekend_event"),
        category=EventCategory.objects.create(
            name="Veřejné", slug="public__volunteering"
        ),
        program=EventProgramCategory.objects.create(name="Příroda", slug="nature"),
        intended_for=EventIntendedForCategory.objects.create(
            name="Pro všechny", slug="for_all"
        ),
    )


@pytest.fixture
def permitted_events(db):
    # project.urls pulls in api.urls, whose filters query the DB at import
    # time, so bis.mcp_schema must only be imported once the db fixture is
    # active.
    from bis.mcp_schema import _permitted

    return lambda info: _permitted(info, Event)


def make_info(user):
    request = RequestFactory().get("/mcp")
    request.user = user
    return type("Info", (), {"context": {"request": request}})()


@pytest.mark.django_db
def test_bot_user_sees_all_events(permitted_events):
    make_event("Some other event")

    bot = make_bot("brontosaurus.bot@gmail.com")

    assert set(permitted_events(make_info(bot))) == set(Event.objects.all())


@pytest.mark.django_db
def test_member_is_refused_core_data(permitted_events):
    make_event("Some other event")

    member = make_user("member@example.com")

    with pytest.raises(PermissionError, match="core BIS data"):
        permitted_events(make_info(member))
