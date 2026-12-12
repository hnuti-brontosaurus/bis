"""The MCP server instructions, written for the account that connects.

Each capability line says who may do it in general and whether this account
can, from the same functions that enforce it, so the text cannot promise
what the server then refuses.
"""

from bis.mcp_access import reads_logs_over_mcp, sees_core_data_over_mcp
from bis.mcp_roots import root_index, root_names, root_type
from bis.mcp_schema import CORE_DATASETS, NEST_BOXES_DATASETS, TYPE_MODELS, schema
from gamebook.permissions import is_editor as is_gamebook_editor
from nest_boxes.permissions import managed_units, manages_all

GENERAL = """\
BIS (Brontosaurus Information System) MCP server: the game book (sborník her), \
the cookbook (kuchařka), the nest box database (budky) and the core BIS data \
of Hnutí Brontosaurus.

Read with the `query` tool (GraphQL). Before the first query on a root, call \
`schema` with it to get its types, and request only the fields you need. \
`filters` is a JSON dict of Django ORM lookups on the root model, e.g. \
{name__icontains: "les"}; `ordering` takes Django order_by fields. At most 1000 \
rows per request, page with offset. Count with the `aggregate` root instead of \
listing rows, e.g. {aggregate(dataset: RECIPES, groupBy: ["chef__name"])}.
Write with the app tools (gamebook_*, cookbook_*, nest_boxes_*); each takes \
validate_only for a dry run. Health data is never returned."""

CORE = """\
CORE DATA: people appear as anonymous users with a birth year and region \
unless the account may see personal data; a query, filter or ordering on \
personal data fails otherwise, and answers to questions asking for it are null. \
export=true sends all matching rows as XLSX with full personal data to your \
email instead of returning them; a bot has no inbox and names export_to, the \
email of a person who can see all data."""


def _roles(user):
    roles = list(user.roles.order_by("name").values_list("name", flat=True))
    if user.is_bot:
        roles.append("bot")
    if user.is_chef:
        roles.append("kuchař, editor kuchařky" if user.chef.is_editor else "kuchař")
    if user.sees_personal_data_over_mcp:
        roles.append("may see personal data")
    return ", ".join(roles) or "none"


def _nest_boxes(user):
    if manages_all(user):
        return True, "every area"
    units = list(managed_units(user).order_by("name").values_list("name", flat=True))
    return bool(units), ", ".join(units) or "none"


def _capabilities(user):
    managing, areas = _nest_boxes(user)
    return [
        (
            sees_core_data_over_mcp(user),
            "Core BIS data (events, people, memberships, donors, units, "
            "locations, opportunities): bots and a few named accounts without "
            "personal data, until the data processing agreements are in place.",
        ),
        (
            user.sees_personal_data_over_mcp,
            "Personal data of people (names, emails, phones, birthdays, addresses, "
            "notes): accounts a superuser allowed, for an LLM provider with a data "
            "processing agreement.",
        ),
        (reads_logs_over_mcp(user), "Application logs (`logs`): superusers and bots."),
        (
            True,
            "Read public games, create games (private until published), edit "
            "and publish your own: everyone signed in.",
        ),
        (
            is_gamebook_editor(user),
            "See, edit, publish and verify every game: game book editors, "
            "superusers and bots.",
        ),
        (
            True,
            "Read public recipes, ingredients and chefs: everyone signed in.",
        ),
        (
            user.is_chef,
            "Create recipes (private until published) and ingredients, edit your "
            "own recipes: chefs, with a chef profile made at /kucharka/ucet/.",
        ),
        (
            user.is_editor,
            "See, edit and publish every recipe: cookbook editors and bots.",
        ),
        (True, "Public nest box statistics: everyone."),
        (
            managing,
            "Read nest box areas, boxes, checks and batches, create, move and end "
            "boxes, open batches, correct and confirm checks: budkaři, superusers "
            "and bots in every area, a unit's board and budkaři in its areas. "
            f"Yours: {areas}.",
        ),
    ]


def _root_model(name):
    return TYPE_MODELS.get(root_type(schema, name).name)


def _roots(user):
    """The roots this account gets rows from, and what is left out and why."""
    hidden = {}
    if not sees_core_data_over_mcp(user):
        hidden["core BIS"] = set(CORE_DATASETS.values())
    if not _nest_boxes(user)[0]:
        hidden["nest box list"] = set(NEST_BOXES_DATASETS.values())
    roots = [
        name
        for name in root_names(schema)
        if not any(_root_model(name) in models for models in hidden.values())
    ]
    return roots, [
        f"The {what} roots are left out: not for this account." for what in hidden
    ]


def instructions_for(user):
    core = sees_core_data_over_mcp(user)
    capabilities = "\n".join(
        f"- [{'yes' if allowed else 'no'}] {text}"
        for allowed, text in _capabilities(user)
    )
    roots, left_out = _roots(user)
    return "\n\n".join(
        [
            GENERAL,
            *([CORE] if core else []),
            f"YOUR ACCOUNT\nRoles: {_roles(user)}.\nWhat is possible, who may, and "
            f"whether you can:\n{capabilities}\n"
            "These instructions are written for this account when it connects: "
            "after its roles or rights change, call `get_server_instructions` "
            "for the current ones.",
            "\n".join(
                [
                    "QUERY ROOTS (call `schema` with the ones you need):",
                    *left_out,
                    root_index(schema, roots),
                ]
            ),
        ]
    )
