import pytest
from api.frontend.tests.conftest import authenticated_client
from bis.models import Location
from categories.models import RoleCategory
from django.contrib.gis.geos import Point
from django.test import Client
from django.urls import reverse
from other.tests.test_user_tag import make_user


@pytest.fixture
def locations(db):
    return (
        Location.objects.create(name="Lednice", gps_location=Point(16.8, 48.8)),
        Location.objects.create(name="Lednice, zámek"),
    )


def test_frontend_search_offers_only_locations_with_gps(locations):
    with_gps, _ = locations
    client = authenticated_client(make_user("organizer@example.com"))

    response = client.get(
        "/api/frontend/locations/", {"search": "Lednice", "has_gps": True}
    )

    assert [row["id"] for row in response.json()["results"]] == [with_gps.id]


def test_admin_autocomplete_offers_only_locations_with_gps(locations):
    with_gps, _ = locations
    admin = make_user("admin@example.com")
    admin.roles.add(RoleCategory.objects.get_or_create(slug="admin")[0])
    client = Client()
    client.force_login(admin)

    response = client.get(
        reverse("admin:autocomplete"),
        {
            "term": "Lednice",
            "app_label": "bis",
            "model_name": "event",
            "field_name": "location",
        },
    )

    assert [row["id"] for row in response.json()["results"]] == [str(with_gps.id)]


def test_admin_list_leaves_out_locations_without_gps(locations):
    with_gps, _ = locations
    admin = make_user("admin@example.com")
    admin.roles.add(RoleCategory.objects.get_or_create(slug="admin")[0])
    client = Client()
    client.force_login(admin)

    response = client.get(reverse("admin:bis_location_changelist"))

    assert list(response.context["cl"].result_list) == [with_gps]
