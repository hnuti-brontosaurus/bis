import inspect
import json

import pytest
from administration_units.models import AdministrationUnit
from bis.access_overview import PERSONAS, SNAPSHOT, cells, overview, unsaved_user
from categories.models import AdministrationUnitCategory
from common.policies import AppPolicy, Policy, registered_models
from common.policies import policy as policy_of_model
from cookbook.models.chefs import Chef
from django.contrib.auth.models import AnonymousUser

ROW_RULES = ("visible_rows", "editable_rows", "deletable_rows")


def persona_user(persona, unit):
    user = unsaved_user(persona)
    if not persona.signed_in:
        return user
    user.first_name = persona.label
    user.save()
    user.__dict__["_role_slugs"] = set(persona.roles)
    if persona.board_member:
        unit.board_members.add(user)
    if persona.unit_nest_box_manager:
        unit.nest_box_managers.add(user)
    if persona.chef:
        Chef.objects.create(
            user=user,
            name=persona.label,
            email=user.email,
            photo="chef.jpg",
            is_editor=persona.cookbook_editor,
        )
    return user


@pytest.mark.django_db
def test_snapshot_is_current():
    unit = AdministrationUnit.objects.create(
        name="Článek",
        abbreviation="ČL",
        is_for_kids=False,
        email="clanek@example.com",
        category=AdministrationUnitCategory.objects.create(name="Klub", slug="club"),
    )
    users = [persona_user(persona, unit) for persona in PERSONAS]
    current = cells(users)
    stored = json.loads(SNAPSHOT.read_text()) if SNAPSHOT.exists() else None
    if current != stored:
        SNAPSHOT.write_text(json.dumps(current, indent=1, ensure_ascii=False) + "\n")
        pytest.fail(f"{SNAPSHOT.name} was out of date and is rewritten, commit it")


def policy_classes():
    return {
        type(policy_of_model(AnonymousUser(), model, "frontend"))
        for model in registered_models()
    }


def test_every_rule_has_a_label():
    unlabelled = set()
    for policy_class in policy_classes():
        for owner in policy_class.__mro__:
            for name, member in vars(owner).items():
                rule = name in ROW_RULES and owner not in (Policy, AppPolicy)
                may = name.startswith("may_") and name not in {
                    "may_add",
                    "may_change",
                    "may_delete",
                }
                if inspect.isfunction(member) and (rule or may):
                    if not hasattr(member, "label"):
                        unlabelled.add(f"{owner.__qualname__}.{name}")
    assert not unlabelled, f"Add a @label to {sorted(unlabelled)}"


def test_overview_covers_every_snapshot_cell():
    data = overview()
    assert all(
        len(codes) == len(PERSONAS)
        for model in data["models"]
        for row in model["rows"]
        for codes in row["cells"].values()
    )


def test_every_partial_cell_tells_its_rule():
    """A cell that reaches some rows, or depends on one, shows its rule."""
    unexplained = {
        f"{model['id']} {row['name']}"
        for model in overview()["models"]
        for row in model["rows"]
        if any("S" in codes or "?" in codes for codes in row["cells"].values())
        and not row.get("rule")
    }
    assert not unexplained, f"Give these a rule: {sorted(unexplained)}"


@pytest.mark.django_db
def test_docs_page_is_public(client):
    response = client.get("/docs/access/")
    assert response.status_code == 200
    assert "bis.User" in response.content.decode()
