"""Who may see and do what in BIS, role by role: the data of /docs/access/.

The policies are run, not read. A persona is a user with a role set, and for
each model, source and persona `Policy.reach` tells how far an action goes,
and each `may_*` without arguments says yes or no. Running them needs the
database (a board member's unit, a chef's profile), so `cells()` runs in the
test database and `bis/tests/test_access_overview.py` keeps the result in
`access_overview.json`, which also shows every change of access in a diff.
`overview()` joins those cells with what needs no database: the labels, the
sensitivity levels and which fields the MCP shows each persona.
"""

import inspect
import json
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path

from bis.data_sensitivity import (
    LEVEL_DESCRIPTIONS,
    NOTES,
    documented_models,
    level_of,
    model_fields,
)
from bis.models import User
from common.access import OPEN_APP_LABELS, Access
from common.policies import (
    ALL,
    IS_ADMIN_USER,
    NONE,
    SOME,
    AppPolicy,
    CategoryPolicy,
    Policy,
    policy,
)
from django.contrib.auth.models import AnonymousUser

SNAPSHOT = Path(__file__).with_name("access_overview.json")

SOURCES = {
    "backend": "Administrace",
    "frontend": "Aplikace",
    "mcp": "MCP",
}
SOURCE_DESCRIPTIONS = {
    "backend": "Administrace BISu na /admin/.",
    "frontend": "Nový BIS, kuchařka, sborník a budky a jejich API.",
    "mcp": "AI asistenti připojení přes /mcp. Jádro BISu jen pro boty, údaje "
    "podle citlivosti; zapisuje se jen do kuchařky, sborníku a budek.",
}
ACTIONS = {"view": "Zobrazit", "add": "Přidat", "change": "Upravit", "delete": "Smazat"}
ROW_RULES = {
    "view": "visible_rows",
    "add": "editable_rows",
    "change": "editable_rows",
    "delete": "deletable_rows",
}
CODES = {ALL: "A", SOME: "S", NONE: "N", True: "A", False: "N"}
DEPENDS = "?"
WRITTEN_BY_POLICIES = {"may_add", "may_change", "may_delete"}
MCP_CORE_TOOLS = {"bis.Location may_merge"}

GROUPS = {
    "core": "BIS",
    "gamebook": "Sborník",
    "cookbook": "Kuchařka",
    "nest_boxes": "Budky",
}
APP_GROUPS = {
    "gamebook": "gamebook",
    "gamebook_categories": "gamebook",
    "cookbook": "cookbook",
    "cookbook_categories": "cookbook",
    "nest_boxes": "nest_boxes",
}


@dataclass(frozen=True)
class Persona:
    key: str
    label: str
    description: str
    roles: frozenset = field(default_factory=frozenset)
    signed_in: bool = True
    board_member: bool = False
    unit_nest_box_manager: bool = False
    chef: bool = False
    cookbook_editor: bool = False
    is_bot: bool = False
    sees_personal_data: bool = False


PERSONAS = [
    Persona("anonymous", "Nepřihlášený", "Kdokoli bez přihlášení.", signed_in=False),
    Persona("member", "Přihlášený", "Přihlášený člověk bez role."),
    Persona("chef", "Kuchař", "Má profil kuchaře v kuchařce.", chef=True),
    Persona(
        "cookbook_editor",
        "Editor kuchařky",
        "Kuchař s právy editora.",
        chef=True,
        cookbook_editor=True,
    ),
    Persona(
        "gamebook_editor",
        "Editor sborníku",
        "Editor sborníku her.",
        frozenset({"gamebook_editor"}),
    ),
    Persona(
        "unit_nest_box_manager",
        "Budkař článku",
        "Spravuje budky svého článku, bez jiné role.",
        unit_nest_box_manager=True,
    ),
    Persona(
        "nest_box_manager",
        "Budkař",
        "Spravuje budky ve všech lokalitách.",
        frozenset({"nest_box_manager"}),
    ),
    Persona(
        "organizer",
        "Organizátor",
        "Organizuje akce, není v radě článku.",
        frozenset({"organizer", "qualified_organizer", "main_organizer"}),
    ),
    Persona(
        "board_member",
        "Člen rady",
        "Člen rady článku.",
        frozenset({"board_member", "organizer"}),
        board_member=True,
    ),
    Persona(
        "chairman",
        "Předseda",
        "Předseda článku.",
        frozenset({"chairman", "board_member", "organizer"}),
        board_member=True,
    ),
    Persona(
        "education_member",
        "Vzdělávání",
        "Člen vzdělávacího týmu.",
        frozenset({"education_member"}),
    ),
    Persona(
        "fundraiser", "Fundraiser", "Fundraising hnutí.", frozenset({"fundraiser"})
    ),
    Persona("auditor", "Kontrolní komise", "Člen KRK.", frozenset({"auditor"})),
    Persona(
        "executive", "Výkonný výbor", "Člen výkonného výboru.", frozenset({"executive"})
    ),
    Persona(
        "office_worker",
        "Kancelář",
        "Pracovník kanceláře.",
        frozenset({"office_worker"}),
    ),
    Persona("superuser", "Superuser", "Ředitel a správci BISu.", frozenset({"admin"})),
    Persona(
        "bot",
        "Bot superuser",
        "Účet AI asistenta s rolí správce BISu, bez smlouvy o zpracování "
        "osobních údajů. Smí jen přes MCP.",
        frozenset({"admin"}),
        is_bot=True,
    ),
    Persona(
        "bot_personal",
        "Bot kanceláře se smlouvou",
        "Účet AI asistenta s rolí kanceláře, jehož poskytovatel AI má smlouvu o "
        "zpracování osobních údajů. Smí jen přes MCP.",
        frozenset({"office_worker"}),
        is_bot=True,
        sees_personal_data=True,
    ),
]


def unsaved_user(persona):
    """Enough of a user for `Access`, which reads only the account flags."""
    if not persona.signed_in:
        return AnonymousUser()
    return User(
        email=f"{persona.key}@example.com",
        is_bot=persona.is_bot,
        sees_personal_data_over_mcp=persona.sees_personal_data,
    )


def models():
    return documented_models()


def group_of(model):
    return APP_GROUPS.get(model._meta.app_label, "core")


def _shut_out(user, model, source):
    """The admin is for its own users. The BIS models are behind a sign-in
    everywhere, the apps' are read anonymously in the apps."""
    if source == "backend":
        return not IS_ADMIN_USER.test(user)
    return not user.is_authenticated and (
        source != "frontend" or not isinstance(policy(user, model, source), AppPolicy)
    )


def _closed_over_mcp(user, model, source, writes):
    """The MCP writes only through the apps' tools and `MCP_CORE_TOOLS`."""
    if source != "mcp":
        return False
    return not Access(user).allows_model(model) or (
        writes and model._meta.app_label not in OPEN_APP_LABELS
    )


def _may_methods(policy_class):
    names = sorted(
        name
        for name in dir(policy_class)
        if name.startswith("may_") and name not in WRITTEN_BY_POLICIES
    )
    for name in names:
        method = getattr(policy_class, name)
        parameters = list(inspect.signature(method).parameters.values())[1:]
        yield name, method, not parameters


def _defining_class(policy_class, name):
    return next(cls for cls in policy_class.__mro__ if name in cls.__dict__)


def _mays_by_model():
    """Each `may_*` once, under the first model whose policy has it. The base
    policies' own go under no model."""
    seen = set()
    result = {}
    for model in models():
        policy_class = _policy_class(model)
        result[model] = []
        for name, method, evaluated in _may_methods(policy_class):
            owner = _defining_class(policy_class, name)
            if owner in (Policy, AppPolicy) or (owner, name) in seen:
                continue
            seen.add((owner, name))
            result[model].append((name, method, evaluated))
    return result


def _general_mays():
    return [
        (name, method, evaluated)
        for name, method, evaluated in _may_methods(Policy)
        if _defining_class(Policy, name) is Policy
    ]


def cells(users):
    """The persona codes per "<model> <source> <action or may_*>", for the
    users made for `PERSONAS` in that order."""
    result = {}
    mays = _mays_by_model()
    for model in models():
        for source in SOURCES:
            for action in ACTIONS:
                result[f"{model._meta.label} {source} {action}"] = "".join(
                    CODES[_action_reach(user, model, source, action)] for user in users
                )
            for name, _, evaluated in mays[model]:
                result[f"{model._meta.label} {source} {name}"] = "".join(
                    _may(user, model, source, name, evaluated) for user in users
                )
    for source in SOURCES:
        for name, _, evaluated in _general_mays():
            result[f"general {source} {name}"] = "".join(
                _may(user, User, source, name, evaluated) for user in users
            )
    return result


def _action_reach(user, model, source, action):
    if _shut_out(user, model, source) or _closed_over_mcp(
        user, model, source, action != "view"
    ):
        return NONE
    reach = policy(user, model, source).reach(action)
    if reach == SOME and _rule_text(model, action) is None:
        return NONE
    return reach


def _may(user, model, source, name, evaluated):
    """A `may_*` that takes a row or a request can only be told for that."""
    writes = f"{model._meta.label} {name}" not in MCP_CORE_TOOLS
    if _shut_out(user, model, source) or _closed_over_mcp(user, model, source, writes):
        return CODES[False]
    if not evaluated:
        return DEPENDS
    return CODES[bool(getattr(policy(user, model, source), name)())]


def _owner(model):
    """The row a model without a row rule of its own belongs to: what its
    first foreign key names, a fixed list aside."""
    return next(
        (
            field.related_model
            for field in model._meta.concrete_fields
            if (field.many_to_one or field.one_to_one)
            and field.name not in {"created_by", "updated_by"}
            and not issubclass(_policy_class(field.related_model), CategoryPolicy)
        ),
        None,
    )


def _policy_class(model):
    return type(policy(AnonymousUser(), model, "frontend"))


def _rule_text(model, action):
    """What limits an action that reaches some rows: the row rule's label, or
    the row the model belongs to. None where there is neither, so no row is
    reached."""
    policy_class = _policy_class(model)
    method = getattr(policy_class, ROW_RULES[action])
    if method is Policy.deletable_rows:
        method = policy_class.editable_rows
    if hasattr(method, "label"):
        return method.label
    owner = _owner(model)
    if owner is None:
        return None
    seen = "který vidí" if action == "view" else "který smí upravit"
    return f"Jen u záznamu „{owner._meta.verbose_name}“, {seen}"


def _per_source(snapshot, key):
    return {source: snapshot[key.format(source=source)] for source in SOURCES}


def _may_row(snapshot, prefix, name, method):
    return {
        "kind": "may",
        "name": method.label,
        "code": f"{name}()",
        "rule": method.rule,
        "cells": _per_source(snapshot, f"{prefix} {{source}} {name}"),
    }


def _field_cells(model, name, view):
    """The MCP shows a field of the rows a persona sees, by its level."""
    return "".join(
        code if Access(unsaved_user(persona)).sees_field(model, name) else "N"
        for persona, code in zip(PERSONAS, view)
    )


@cache
def overview():
    snapshot = json.loads(SNAPSHOT.read_text())
    listed = set(models())
    mays = _mays_by_model()
    entries = [
        {
            "id": "general",
            "name": "Obecně",
            "label": "",
            "group": "core",
            "rows": [
                _may_row(snapshot, "general", name, method)
                for name, method, _ in _general_mays()
            ],
        }
    ]
    for model in models():
        label = model._meta.label
        rows = [
            {
                "kind": "action",
                "name": action_name,
                "rule": _rule_text(model, action),
                "cells": _per_source(snapshot, f"{label} {{source}} {action}"),
            }
            for action, action_name in ACTIONS.items()
        ]
        rows += [
            _may_row(snapshot, label, name, method) for name, method, _ in mays[model]
        ]
        view = snapshot[f"{label} mcp view"]
        rows += [
            {
                "kind": "field",
                "name": str(getattr(field, "verbose_name", field.name)),
                "code": field.name,
                "level": level_of(model, field.name),
                "note": NOTES.get(f"{label}.{field.name}", ""),
                "target": field.related_model._meta.label
                if field.related_model in listed
                else None,
                "rule": rows[0]["rule"],
                "cells": {"mcp": _field_cells(model, field.name, view)},
            }
            for field in model_fields(model)
        ]
        entries.append(
            {
                "id": label,
                "name": str(model._meta.verbose_name),
                "label": label,
                "app": str(model._meta.app_config.verbose_name),
                "group": group_of(model),
                "rows": rows,
            }
        )
    return {
        "personas": [
            {"key": p.key, "label": p.label, "description": p.description}
            for p in PERSONAS
        ],
        "sources": [
            {"key": key, "label": name, "description": SOURCE_DESCRIPTIONS[key]}
            for key, name in SOURCES.items()
        ],
        "groups": [{"key": key, "label": name} for key, name in GROUPS.items()],
        "levels": [
            {"value": level.value, "label": level.label, "description": description}
            for level, description in LEVEL_DESCRIPTIONS.items()
        ],
        "models": entries,
    }
