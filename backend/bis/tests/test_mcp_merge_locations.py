from types import SimpleNamespace

import pytest
from bis.mcp import BISTools
from bis.models import Location
from bis.tests.test_mcp_visibility import make_bot, make_event
from django.contrib.gis.geos import Point


def tools(user):
    return BISTools(request=SimpleNamespace(user=user))


@pytest.mark.django_db
def test_superuser_merges_into_the_location_kept():
    event = make_event("Akce")
    duplicate = event.location
    kept = Location.objects.create(name="Kept")
    duplicate.gps_location = Point(16.6, 49.2)
    duplicate.save()

    result = tools(make_bot("brontosaurus.bot@gmail.com")).merge_locations(
        kept.id, [duplicate.id]
    )

    assert result["merged"] == [
        {"id": duplicate.id, "name": "Test", "events": 1, "has_gps": True}
    ]
    assert not Location.objects.filter(id=duplicate.id).exists()
    kept.refresh_from_db()
    assert kept.gps_location.coords == (16.6, 49.2)
    event.refresh_from_db()
    assert event.location == kept


@pytest.mark.django_db
def test_validate_only_changes_nothing():
    kept, duplicate = (Location.objects.create(name=name) for name in "AB")

    result = tools(make_bot("brontosaurus.bot@gmail.com")).merge_locations(
        kept.id, [duplicate.id], validate_only=True
    )

    assert result["kept"]["id"] == kept.id
    assert Location.objects.filter(id=duplicate.id).exists()


@pytest.mark.django_db
def test_office_worker_may_not_merge():
    kept, duplicate = (Location.objects.create(name=name) for name in "AB")
    office = make_bot("brontosaurus.bot@gmail.com", role="office_worker")

    result = tools(office).merge_locations(kept.id, [duplicate.id])

    assert result.startswith("Error")
    assert Location.objects.filter(id=duplicate.id).exists()


@pytest.mark.django_db
def test_unknown_or_kept_ids_are_refused():
    kept = Location.objects.create(name="A")
    bot = make_bot("brontosaurus.bot@gmail.com")

    assert tools(bot).merge_locations(kept.id, [kept.id]).startswith("Error")
    assert tools(bot).merge_locations(kept.id, [0]).startswith("Error")


@pytest.mark.django_db
def test_renames_with_or_without_a_merge():
    kept, duplicate = (Location.objects.create(name=name) for name in "AB")
    bot = make_bot("brontosaurus.bot@gmail.com")

    tools(bot).merge_locations(kept.id, [duplicate.id], name="Lednice")
    tools(bot).merge_locations(kept.id, name=" Zámek Lednice ")

    kept.refresh_from_db()
    assert kept.name == "Zámek Lednice"
    assert not Location.objects.filter(id=duplicate.id).exists()
