import pytest
from bis.models import User


@pytest.fixture
def event_url(event):
    return f"/api/frontend/events/{event.id}/"


@pytest.fixture
def cook(event):
    return User.objects.create(
        first_name="Eva", last_name="Kuchařová", email="eva@example.com"
    )


@pytest.mark.django_db
def test_cooks_are_saved_with_the_team(api_client, event_url, event, organizer, cook):
    response = api_client.patch(
        event_url,
        {
            "other_organizers": [str(organizer.id), str(cook.id)],
            "cooks": [str(cook.id)],
        },
        format="json",
    )

    assert response.status_code == 200, response.data
    assert list(event.cooks.all()) == [cook]


@pytest.mark.django_db
def test_a_cook_joins_the_team(event, cook):
    event.cooks.add(cook)

    assert cook in event.other_organizers.all()
    assert cook.is_organizer


@pytest.mark.django_db
def test_a_cook_joins_the_team_from_the_user_side(event, cook):
    cook.events_where_was_cook.add(event)

    assert cook in event.other_organizers.all()


@pytest.mark.django_db
def test_leaving_the_team_leaves_the_kitchen(event, organizer, cook):
    event.cooks.add(cook)

    event.other_organizers.set([organizer])

    assert not event.cooks.exists()


@pytest.mark.django_db
def test_clearing_the_team_from_the_user_side_leaves_the_kitchen(event, cook):
    event.cooks.add(cook)

    cook.events_where_was_organizer.clear()

    assert not event.cooks.exists()


@pytest.mark.django_db
def test_a_patch_keeping_the_cooks_out_of_the_team_still_saves_them_in_it(
    api_client, event_url, event, organizer, cook
):
    response = api_client.patch(
        event_url,
        {"other_organizers": [str(organizer.id)], "cooks": [str(cook.id)]},
        format="json",
    )

    assert response.status_code == 200, response.data
    assert set(event.other_organizers.all()) == {organizer, cook}
    assert list(event.cooks.all()) == [cook]
