import re

import pytest
from graphql.type.introspection import introspection_types
from graphql.type.scalars import specified_scalar_types


@pytest.fixture
def schema(db):
    # project.urls pulls in api.urls, whose filters query the DB at import
    # time, so bis.mcp_schema must only be imported once the db fixture is
    # active.
    from bis.mcp_schema import schema

    return schema


def test_every_type_is_printed_for_some_root(schema):
    from bis.mcp_roots import root_names, root_sdl

    sdl = root_sdl(schema, root_names(schema))
    printed = set(re.findall(r"^(?:type|enum|scalar|input) (\w+)", sdl, re.MULTILINE))
    missing = [
        name
        for name in schema._schema.type_map
        if name not in specified_scalar_types
        and name not in introspection_types
        and name not in printed
    ]
    assert missing == []


def test_every_root_is_described(schema):
    from bis.mcp_roots import root_index, root_names

    assert "None" not in root_index(schema, root_names(schema))


def test_a_root_prints_another_root_type_without_its_relations(schema):
    from bis.mcp_roots import root_sdl

    memberships = root_sdl(schema, ["memberships"])

    assert "type MembershipType" in memberships
    assert "type UserType" in memberships
    assert "type QualificationType" not in memberships
    assert "type QualificationType" in root_sdl(schema, ["memberships", "users"])


def test_unknown_root_is_rejected(schema):
    from bis.mcp_roots import root_sdl

    with pytest.raises(ValueError, match="choose from"):
        root_sdl(schema, ["no_such_root"])


def test_a_field_of_no_list_root_is_a_root_of_its_own(schema):
    from bis.mcp_roots import root_sdl

    aggregate = root_sdl(schema, ["aggregate"])

    assert "aggregate(dataset: Dataset!" in aggregate
    assert "enum Dataset" in aggregate
    assert "type EventType" not in aggregate
