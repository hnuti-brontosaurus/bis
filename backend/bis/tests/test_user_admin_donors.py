import datetime

import pytest
from administration_units.models import AdministrationUnit
from bis.admin import DonorAdminInline
from bis.models import Membership, User
from categories.models import (
    AdministrationUnitCategory,
    DonationSourceCategory,
    DonorEventCategory,
    MembershipCategory,
    RoleCategory,
)
from django.contrib.admin.sites import site
from django.test import Client, RequestFactory
from django.urls import reverse
from donations.models import Donation, Donor, DonorEvent, FundraisingCampaign
from openpyxl import load_workbook
from xlsx_export.export import do_export_to_xlsx
from xlsx_export.serializers import UserExportSerializer


def make_user(email):
    return User.objects.create(email=email, first_name=email, last_name="Test")


@pytest.fixture
def unit(db):
    chairman = make_user("chairman@example.com")
    return AdministrationUnit.objects.create(
        name="Článek",
        abbreviation="CL",
        is_for_kids=False,
        email="clanek@example.com",
        category=AdministrationUnitCategory.objects.create(
            name="Základní článek", slug="basic_section"
        ),
        chairman=chairman,
        manager=chairman,
    )


@pytest.fixture
def board_member(unit):
    user = make_user("board@example.com")
    unit.board_members.add(user)
    user.is_board_member = True
    return user


@pytest.fixture
def superuser(db):
    user = make_user("admin@example.com")
    user.roles.add(RoleCategory.objects.get_or_create(slug="admin")[0])
    return user


def make_donor(email, amounts, **kwargs):
    donor = Donor.objects.create(user=make_user(email), **kwargs)
    source, _ = DonationSourceCategory.objects.get_or_create(
        slug="darujme", defaults={"name": "Darujme"}
    )
    for month, amount in enumerate(amounts, start=1):
        Donation.objects.create(
            donor=donor,
            donated_at=datetime.date(2026, month, 1),
            amount=amount,
            donation_source=source,
        )
    return donor


def make_member(user, unit):
    category, _ = MembershipCategory.objects.get_or_create(
        slug="adult", defaults={"name": "Dospělý"}
    )
    Membership.objects.create(user=user, category=category, administration_unit=unit)


def listed_users(viewer, params):
    request = RequestFactory().get("/admin/bis/user/", params)
    request.user = viewer
    changelist = site._registry[User].get_changelist_instance(request)
    return set(changelist.get_queryset(request))


def test_board_members_see_donors_read_only(unit, board_member):
    supporter = make_donor("supporter@example.com", [], basic_section_support=unit)
    request = RequestFactory().get("/admin/bis/user/")
    request.user = board_member
    inline = DonorAdminInline(User, site)

    assert inline.has_view_permission(request, supporter.user)
    assert not inline.has_change_permission(request, supporter.user)
    assert not inline.has_add_permission(request, supporter.user)


def test_donor_filters_see_only_visible_donors(unit, board_member):
    supporter = make_donor("supporter@example.com", [600], basic_section_support=unit)
    member = make_donor("member@example.com", [600]).user
    make_member(member, unit)

    assert member in listed_users(board_member, {})
    assert listed_users(board_member, {"donations_sum_from": "500"}) == {supporter.user}
    assert listed_users(board_member, {"is_donor": "yes"}) == {supporter.user}


def test_donation_sum_follows_the_date_range(superuser):
    make_donor("early@example.com", [600])
    late = make_donor("late@example.com", [100, 100, 600])

    users = listed_users(
        superuser,
        {"donated_at__range__gte": "2026-02-01", "donations_sum_from": "500"},
    )

    assert users == {late.user}


def test_donors_without_confirmation_can_be_left_out(superuser):
    person = make_donor("person@example.com", [600])
    company = make_donor(
        "company@example.com", [600], do_not_send_donation_confirmation=True
    )
    param = "do_not_send_donation_confirmation__exact"

    assert listed_users(superuser, {"is_donor": "yes", param: "0"}) == {person.user}
    assert listed_users(superuser, {param: "1"}) == {company.user}


def test_bulk_confirmation_skips_donors_without_it(superuser, monkeypatch):
    person = make_donor("person@example.com", [600])
    company = make_donor(
        "company@example.com", [600], do_not_send_donation_confirmation=True
    )
    sent_to = []
    monkeypatch.setattr(
        "bis.admin.donation_confirmation", lambda donor, *args: sent_to.append(donor)
    )
    monkeypatch.setattr("bis.admin.get_donation_confirmation", lambda donor: ())
    client = Client()
    client.force_login(superuser)

    client.post(
        reverse("admin:bis_user_changelist"),
        {
            "action": "send_donation_confirmation",
            "_selected_action": [person.user.id, company.user.id],
        },
    )

    assert sent_to == [person]


def test_campaign_filters_see_only_visible_donors(unit, board_member):
    campaign = FundraisingCampaign.objects.create(name="Kampaň", slug="kampan")
    event_type = DonorEventCategory.objects.create(description="Volat", slug="test")
    supporter = make_donor("supporter@example.com", [], basic_section_support=unit)
    member = make_user("member@example.com")
    make_member(member, unit)
    for user in [supporter.user, member]:
        DonorEvent.objects.create(user=user, campaign=campaign, event_type=event_type)

    params = {"campaign_events__campaign__id__in": str(campaign.id)}

    assert member in listed_users(board_member, {})
    assert listed_users(board_member, params) == {supporter.user}


def test_user_list_renders_with_donor_filters(superuser):
    make_donor("donor@example.com", [600])
    client = Client()
    client.force_login(superuser)

    response = client.get(
        reverse("admin:bis_user_changelist"),
        {
            "columns": "donor",
            "is_donor": "yes",
            "has_recurrent_donation_filter": "no",
            "is_public__exact": "1",
            "first_donation__range__gte": "2026-01-01",
            "reccuring_donor_who_stopped": "yes",
        },
    )

    assert response.status_code == 200
    assert response.context["cl"].result_count == 0


def test_donor_is_edited_on_the_user(superuser):
    donor = make_donor("donor@example.com", [600])
    client = Client()
    client.force_login(superuser)

    response = client.get(reverse("admin:bis_user_change", args=[donor.user.id]))

    assert response.status_code == 200
    assert b"_donation_confirmation_pdf_export" in response.content
    assert DonorAdminInline in response.context["adminform"].model_admin.get_inlines(
        response.wsgi_request, donor.user
    )


def test_old_donor_links_lead_to_the_user(superuser):
    donor = make_donor("donor@example.com", [])
    client = Client()
    client.force_login(superuser)

    response = client.get(reverse("admin:donations_donor_change", args=[donor.id]))

    assert response.url == reverse("admin:bis_user_change", args=[donor.user.id])


def test_user_list_filters_by_supported_unit(superuser, unit):
    supporter = make_donor("supporter@example.com", [], basic_section_support=unit)
    make_donor("other@example.com", [])
    client = Client()
    client.force_login(superuser)

    response = client.get(
        reverse("admin:bis_user_changelist"), {"basic_section_support": unit.pk}
    )

    assert response.status_code == 200
    assert list(response.context["cl"].result_list) == [supporter.user]


@pytest.mark.parametrize("order", ["7", "-7"])
def test_sorting_by_donation_sum_keeps_non_donors_last(superuser, order):
    make_donor("small@example.com", [100])
    make_donor("big@example.com", [900])
    make_user("nondonor@example.com")
    request = RequestFactory().get("/admin/bis/user/", {"columns": "donor", "o": order})
    request.user = superuser

    changelist = site._registry[User].get_changelist_instance(request)

    emails = [user.email for user in changelist.get_queryset(request)]
    donors = ["small@example.com", "big@example.com"]
    assert emails[:2] == (donors if order == "7" else donors[::-1])
    assert "nondonor@example.com" in emails[2:]


def test_donation_form_does_not_offer_adding_a_donor(superuser):
    client = Client()
    client.force_login(superuser)

    response = client.get(reverse("admin:donations_donation_add"))

    assert reverse("admin:donations_donor_add") not in response.content.decode()


def export_context(viewer, sections, params=None):
    request = RequestFactory().get("/admin/bis/user/", params or {})
    request.user = viewer
    return UserExportSerializer.export_context(request, site._registry[User], sections)


def exported_users(viewer, sections, params=None):
    context = export_context(viewer, sections, params)
    users = UserExportSerializer.get_related(User.objects.all(), context)
    rows = UserExportSerializer(users, many=True, context=context).data
    return {row["email"]: row for row in rows}


def test_user_export_carries_the_visible_donors(unit, board_member):
    make_donor("supporter@example.com", [600], basic_section_support=unit)
    make_member(make_donor("member@example.com", [600]).user, unit)

    rows = exported_users(board_member, ["donor"])

    assert rows["supporter@example.com"]["is_donor"]
    assert rows["supporter@example.com"]["donor"]["basic_section_support"] == "CL"
    assert not rows["member@example.com"]["is_donor"]
    assert rows["member@example.com"]["donor"] is None


def test_user_export_sums_follow_the_list_filters(superuser):
    make_donor("donor@example.com", [100, 600])

    rows = exported_users(
        superuser, ["donor"], {"donated_at__range__gte": "2026-02-01"}
    )

    assert rows["donor@example.com"]["donor"]["donations_sum"] == 600


def test_user_export_leaves_out_sections_not_picked(superuser):
    make_donor("donor@example.com", [600])

    row = exported_users(superuser, ["communication"])["donor@example.com"]

    assert "do_not_call" in row
    assert "address" not in row
    assert "donor" not in row


def test_user_export_asks_for_sections_first(superuser):
    make_donor("donor@example.com", [600])
    client = Client()
    client.force_login(superuser)

    response = client.post(
        reverse("admin:bis_user_changelist"),
        {"action": "export_to_xlsx", "_selected_action": [superuser.id]},
    )

    assert response.status_code == 200
    assert ("donor", "Dárce a dary") in response.context["sections"]


def test_user_export_writes_donor_columns(superuser):
    make_donor("donor@example.com", [600])

    file = do_export_to_xlsx(User.objects.all(), export_context(superuser, ["donor"]))

    header = [cell.value for cell in next(load_workbook(file.name).active.rows)]
    assert "Dárce" in header
