from datetime import date

import pytest
from bis.models import User
from bis.tests.test_mcp_datasets import every_field
from bis.tests.test_mcp_visibility import make_bot
from categories.models import NestBoxEndReason, NestBoxOccupant
from django.test import RequestFactory
from graphql import get_named_type
from nest_boxes.boxes import update_box
from nest_boxes.models import Batch, Check, CheckPhoto, NestBox, NestBoxHistory
from nest_boxes.tests.conftest import made_at, near

ROOTS = ["nestBoxAreas", "nestBoxes", "nestBoxChecks", "nestBoxBatches"]


def fresh(user):
    return User.objects.get(pk=user.pk)


def request_for(user):
    request = RequestFactory().get("/mcp")
    request.user = fresh(user)
    return request


@pytest.fixture
def schema(db):
    # project.urls pulls in api.urls, whose filters query the DB at import time
    from bis.mcp_schema import schema

    return schema


@pytest.fixture
def run(schema):
    def _run(user, query):
        context = {"request": request_for(user), "_export": False, "_export_qs": {}}
        result = schema.execute_sync(query, context_value=context)
        assert result.errors is None, result.errors
        return result.data

    return _run


@pytest.fixture
def superuser(movement):
    User.objects.filter(pk=movement.director_id).update(
        sees_personal_data_over_mcp=True
    )
    return movement.director


@pytest.fixture
def nest_box_cleaner(movement, manager):
    movement.nest_box_managers.add(manager)
    return manager


@pytest.fixture
def board_member(movement, unit):
    user = User.objects.create(email="board@example.com")
    unit.board_members.add(user)
    return user


@pytest.fixture
def units_nest_box_cleaner(movement, unit):
    user = User.objects.create(email="units.nest_box_cleaner@example.com")
    unit.nest_box_managers.add(user)
    return user


@pytest.fixture
def other_board_member(movement, other_unit):
    user = User.objects.create(email="other.board@example.com")
    other_unit.board_members.add(user)
    return user


@pytest.fixture
def stranger(movement):
    return User.objects.create(email="stranger@example.com")


@pytest.fixture
def one_of_each(batch, superuser):
    box = batch.boxes.get()
    check = Check.objects.create(
        box=box,
        batch=batch,
        date=date(2025, 11, 1),
        made_at=made_at(10),
        found=Check.Found.FOUND,
        cleaning=Check.Cleaning.CLEANED,
        contents=[Check.Content.BIRD_NEST],
        box_left=Check.BoxLeft.FINE,
        volunteer_nickname="Sýkorka",
        volunteer_email="sykorka@example.com",
    )
    check.occupants.add(NestBoxOccupant.objects.first())
    CheckPhoto.objects.create(box_check=check, photo="nest_box_checks/photo.jpg")
    update_box(box, {"note": "U cesty"}, fresh(superuser), date(2025, 11, 2), check)
    return box


@pytest.mark.parametrize("root", ROOTS)
@pytest.mark.usefixtures("core_data_for_everyone")
def test_root_resolves_every_field(schema, run, one_of_each, superuser, root):
    row_type = get_named_type(schema._schema.query_type.fields[root].type)

    data = run(superuser, f"{{ {root} {{ {every_field(row_type, depth=2)} }} }}")

    assert data[root]


def test_box_shows_location_and_season_state(run, nest_box_cleaner, make_box):
    location = near(east=100)
    make_box(location=location, verified=True)

    data = run(
        nest_box_cleaner,
        "{ nestBoxes { latitude longitude isVerified shouldBeMoved seasonState"
        " area { boxes { seasonState } } } }",
    )

    [box] = data["nestBoxes"]
    assert (box["longitude"], box["latitude"]) == pytest.approx(location.coords)
    assert box["isVerified"] is True
    assert box["seasonState"] == "to_check"
    assert box["area"]["boxes"] == [{"seasonState": "to_check"}]


def test_aggregates_boxes(run, nest_box_cleaner, make_box):
    make_box()
    make_box("2", status=NestBox.Status.PLANNED)

    data = run(
        nest_box_cleaner, '{ aggregate(dataset: NEST_BOXES, groupBy: ["status"]) }'
    )

    assert data["aggregate"] == [
        {"status": "in_use", "count": 1},
        {"status": "planned", "count": 1},
    ]


@pytest.mark.parametrize(
    "user, visible",
    [
        ("superuser", {"Cibulka", "Jinde"}),
        ("nest_box_cleaner", {"Cibulka", "Jinde"}),
        ("board_member", {"Cibulka"}),
        ("units_nest_box_cleaner", {"Cibulka"}),
        ("other_board_member", {"Jinde"}),
        ("stranger", set()),
    ],
)
def test_areas_are_visible_to_their_managers(
    request, run, make_box, area, other_area, user, visible
):
    make_box()
    make_box("2", area=other_area)
    Batch.objects.create(area=other_area, name="Jaro")

    data = run(
        request.getfixturevalue(user),
        "{ nestBoxAreas { name } nestBoxes { area { name } }"
        " nestBoxBatches { area { name } } }",
    )

    assert {row["name"] for row in data["nestBoxAreas"]} == visible
    assert {row["area"]["name"] for row in data["nestBoxes"]} == visible
    assert {row["area"]["name"] for row in data["nestBoxBatches"]} <= visible


@pytest.mark.parametrize("sees_personal_data", [False, True])
def test_bots_see_every_box(run, movement, make_box, other_area, sees_personal_data):
    make_box()
    make_box("2", area=other_area)
    bot = make_bot("brontosaurus.bot@gmail.com", sees_personal_data)

    data = run(bot, "{ nestBoxes { name } aggregate(dataset: NEST_BOXES) }")

    assert len(data["nestBoxes"]) == 2
    assert data["aggregate"] == [{"count": 2}]


def test_statistics_are_public(run, stranger, pending_check):
    pending_check.is_confirmed = True
    pending_check.save()

    data = run(
        stranger,
        "{ nestBoxStatistics(season: 2025) nestBoxStatisticsBySeason"
        " nestBoxRegions nestBoxes { id } }",
    )

    [row] = data["nestBoxStatistics"]["areas"]
    assert row["area"]["name"] == pending_check.box.area.name
    assert data["nestBoxStatistics"]["total"]["boxes"] == 1
    assert data["nestBoxStatisticsBySeason"]["areas"]
    assert sum(region["box_count"] for region in data["nestBoxRegions"]) == 1
    assert data["nestBoxes"] == []


@pytest.fixture
def moved_box(batch, other_area, superuser):
    """A box checked in a batch of `area`, then moved to `other_area`."""
    box = batch.boxes.get()
    Check.objects.create(
        box=box,
        batch=batch,
        date=date(2025, 11, 1),
        made_at=made_at(10),
        found=Check.Found.NOT_FOUND,
        note="Spadla",
    )
    batch.closed_at = made_at(12)
    batch.save()
    update_box(box, {"area": other_area}, fresh(superuser), date(2025, 11, 2))
    return box


def test_batch_hides_boxes_and_checks_moved_away(run, board_member, moved_box):
    data = run(
        board_member,
        "{ nestBoxBatches { name boxes { id } checks { id } } nestBoxChecks { id } }",
    )

    assert data == {
        "nestBoxBatches": [{"name": "Podzim 2025", "boxes": [], "checks": []}],
        "nestBoxChecks": [],
    }


def test_moved_box_hides_batches_of_its_old_area(run, other_board_member, moved_box):
    data = run(
        other_board_member,
        "{ nestBoxes { batches { id } checks { note batch { id } } } }",
    )

    assert data == {
        "nestBoxes": [{"batches": [], "checks": [{"note": "Spadla", "batch": None}]}]
    }


@pytest.mark.parametrize(
    "root, lookup",
    [
        ("nestBoxBatches", "boxes__note"),
        ("nestBoxBatches", "checks__note"),
        ("nestBoxes", "batches__name"),
        ("nestBoxChecks", "batch__area__note"),
        ("nestBoxes", "location__isnull"),
    ],
)
def test_filters_do_not_cross_areas(schema, nest_box_cleaner, root, lookup):
    result = schema.execute_sync(
        f'{{ {root}(filters: {{{lookup}: "x"}}) {{ id }} }}',
        context_value={"request": request_for(nest_box_cleaner)},
    )

    assert "is not exposed" in result.errors[0].message


def test_volunteer_contacts_are_personal(schema, nest_box_cleaner, one_of_each):
    result = schema.execute_sync(
        "{ nestBoxChecks { volunteerNickname volunteerEmail } }",
        context_value={"request": request_for(nest_box_cleaner)},
    )

    assert [error.message for error in result.errors] == [
        "NestBoxCheckType.volunteerNickname is personal data, not available to this account.",
        "NestBoxCheckType.volunteerEmail is personal data, not available to this account.",
    ]


def test_schema_has_no_batch_token(schema):
    nest_box_fields = {
        name.lower()
        for type_ in schema._schema.type_map.values()
        if type_.name.startswith("NestBox")
        for name in getattr(type_, "fields", {})
    }
    assert nest_box_fields
    assert not {"token", "link"} & nest_box_fields


@pytest.fixture
def tools_for(db):
    from nest_boxes.mcp import NestBoxTools

    return lambda user: NestBoxTools(request=request_for(user))


NEW_BOX = {
    "name": "7",
    "status": "planned",
    "latitude": 50.08,
    "longitude": 14.42,
}


def test_create_box(tools_for, nest_box_cleaner, area, types):
    result = tools_for(nest_box_cleaner).nest_boxes_create_box(
        NEW_BOX | {"area_id": area.pk, "type_id": types["velky_sykornik"].pk}
    )

    box = NestBox.objects.get(pk=result["id"])
    assert (box.name, box.area, box.location.coords) == ("7", area, (14.42, 50.08))
    assert box.created_by == nest_box_cleaner
    assert box.history.exists()
    assert result["warnings"] == {"spacing": [], "duplicate_names": []}
    assert "created_by" not in result


def test_create_box_validate_only_saves_nothing(
    tools_for, nest_box_cleaner, area, make_box
):
    make_box("7")

    result = tools_for(nest_box_cleaner).nest_boxes_create_box(
        NEW_BOX | {"area_id": area.pk}, validate_only=True
    )

    assert result["validate_only"] == "nothing was saved"
    assert [d["name"] for d in result["warnings"]["duplicate_names"]] == ["7"]
    assert NestBox.objects.count() == 1


def test_create_box_reports_invalid_fields(tools_for, nest_box_cleaner, area):
    result = tools_for(nest_box_cleaner).nest_boxes_create_box(
        {"area_id": area.pk, "status": "ended", "latitude": 50, "longitude": 14}
    )

    assert result.startswith("Error:\n")
    assert "- name: " in result
    assert "- status: Budka se ukončuje vlastní akcí, ne změnou stavu." in result
    assert not NestBox.objects.exists()


@pytest.mark.parametrize("user", ["stranger", "board_member"])
def test_create_box_needs_to_manage_the_area(request, tools_for, other_area, user):
    result = tools_for(request.getfixturevalue(user)).nest_boxes_create_box(
        NEW_BOX | {"area_id": other_area.pk}
    )

    assert result.startswith("Error:\n- detail: ")
    assert not NestBox.objects.exists()


def test_bot_changes_boxes(tools_for, movement, make_box):
    box = make_box()
    bot = make_bot("brontosaurus.bot@gmail.com")

    result = tools_for(bot).nest_boxes_update_box(str(box.pk), {"note": "x"})

    assert result["note"] == "x"


def test_update_box_records_history(tools_for, board_member, make_box):
    box = make_box()

    result = tools_for(board_member).nest_boxes_update_box(
        str(box.pk), {"note": "Za plotem", "latitude": 50.081, "longitude": 14.42}
    )

    box.refresh_from_db()
    assert result["note"] == box.note == "Za plotem"
    assert box.location.coords == (14.42, 50.081)
    [entry] = NestBoxHistory.objects.filter(box=box, user=board_member)
    assert set(entry.changes) == {"note", "location"}


def test_update_box_validate_only(tools_for, board_member, make_box):
    box = make_box()

    result = tools_for(board_member).nest_boxes_update_box(
        str(box.pk), {"note": "Za plotem"}, validate_only=True
    )

    box.refresh_from_db()
    assert result["note"] == "Za plotem"
    assert box.note == ""
    assert not box.history.exists()


def test_update_box_of_another_unit_is_not_found(
    tools_for, board_member, make_box, other_area
):
    box = make_box(area=other_area)

    result = tools_for(board_member).nest_boxes_update_box(str(box.pk), {"note": "x"})

    assert result.startswith("Error:\n- detail: ")
    box.refresh_from_db()
    assert box.note == ""


def test_end_box(tools_for, board_member, make_box):
    box = make_box()
    reason = NestBoxEndReason.objects.first()

    result = tools_for(board_member).nest_boxes_end_box(
        str(box.pk), reason.pk, "2025-11-01"
    )

    box.refresh_from_db()
    assert result["status"] == box.status == NestBox.Status.ENDED
    assert box.end_reason == reason


def test_move_boxes_needs_to_manage_the_target(
    tools_for, board_member, nest_box_cleaner, make_box, other_area
):
    box = make_box()

    refused = tools_for(board_member).nest_boxes_move_boxes(
        [str(box.pk)], other_area.pk
    )
    dry_run = tools_for(nest_box_cleaner).nest_boxes_move_boxes(
        [str(box.pk)], other_area.pk, validate_only=True
    )
    box.refresh_from_db()
    unmoved_area = box.area_id
    moved = tools_for(nest_box_cleaner).nest_boxes_move_boxes(
        [str(box.pk)], other_area.pk
    )

    assert refused.startswith("Error:\n- detail: ")
    assert dry_run["boxes"][0]["area_id"] == other_area.pk
    assert unmoved_area != other_area.pk
    assert moved["boxes"][0]["area_id"] == other_area.pk
    assert NestBox.objects.get(pk=box.pk).area == other_area


@pytest.fixture
def pending_check(batch):
    return Check.objects.create(
        box=batch.boxes.get(),
        batch=batch,
        date=date(2025, 11, 1),
        made_at=made_at(10),
        found=Check.Found.FOUND,
        cleaning=Check.Cleaning.CLEANED,
        contents=[Check.Content.NOTHING],
        box_left=Check.BoxLeft.NEEDS_REPAIR,
    )


def test_update_check_corrects_it(tools_for, board_member, pending_check):
    result = tools_for(board_member).nest_boxes_update_check(
        str(pending_check.pk), {"box_left": "fine"}
    )

    pending_check.refresh_from_db()
    assert result["box_left"] == pending_check.box_left == Check.BoxLeft.FINE
    assert not {"entered_by", "confirmed_by", "volunteer_nickname"} & set(result)


def test_update_check_follows_the_check_form(tools_for, board_member, pending_check):
    result = tools_for(board_member).nest_boxes_update_check(
        str(pending_check.pk), {"found": "not_found"}
    )

    assert result.startswith("Error:\n- note: Napiš, proč.")
    pending_check.refresh_from_db()
    assert pending_check.found == Check.Found.FOUND


def test_update_check_validate_only(tools_for, board_member, pending_check):
    result = tools_for(board_member).nest_boxes_update_check(
        str(pending_check.pk), {"box_left": "fine"}, validate_only=True
    )

    pending_check.refresh_from_db()
    assert result["validate_only"] == "nothing was saved"
    assert pending_check.box_left == Check.BoxLeft.NEEDS_REPAIR


def test_update_check_needs_to_manage_the_box(
    tools_for, other_board_member, pending_check
):
    result = tools_for(other_board_member).nest_boxes_update_check(
        str(pending_check.pk), {"box_left": "fine"}
    )

    assert result.startswith("Error:\n- detail: ")


def test_confirm_check_applies_it(tools_for, board_member, pending_check):
    tools = tools_for(board_member)

    dry_run = tools.nest_boxes_confirm_check(str(pending_check.pk), validate_only=True)
    still_pending = not Check.objects.get(pk=pending_check.pk).is_confirmed
    tools.nest_boxes_confirm_check(str(pending_check.pk))

    pending_check.refresh_from_db()
    assert dry_run["validate_only"] == "nothing was saved" and still_pending
    assert pending_check.is_confirmed
    assert pending_check.box.status == NestBox.Status.NEEDS_REPAIR


def test_confirm_batch_confirms_its_checks(tools_for, board_member, pending_check):
    tools_for(board_member).nest_boxes_confirm_batch(pending_check.batch_id)

    pending_check.refresh_from_db()
    assert pending_check.is_confirmed


def test_confirm_batch_needs_to_manage_the_area(
    tools_for, other_board_member, pending_check
):
    result = tools_for(other_board_member).nest_boxes_confirm_batch(
        pending_check.batch_id
    )

    assert result.startswith("Error:\n- detail: ")
    pending_check.refresh_from_db()
    assert not pending_check.is_confirmed


def test_open_batch_shows_no_token(tools_for, board_member, area, make_box):
    box = make_box()
    tools = tools_for(board_member)

    dry_run = tools.nest_boxes_open_batch(area.pk, "Podzim", validate_only=True)
    no_batches = not Batch.objects.exists()
    result = tools.nest_boxes_open_batch(area.pk, "Podzim")

    assert no_batches
    assert dry_run["box_count"] == result["box_count"] == 1
    batch = Batch.objects.get(pk=result["id"])
    assert list(batch.boxes.all()) == [box]
    assert str(batch.token) not in str(result)
    assert "token" not in result and "created_by" not in result


def test_open_batch_needs_to_manage_the_area(tools_for, board_member, other_area):
    result = tools_for(board_member).nest_boxes_open_batch(other_area.pk, "Podzim")

    assert result.startswith("Error:\n- detail: ")
    assert not Batch.objects.exists()
