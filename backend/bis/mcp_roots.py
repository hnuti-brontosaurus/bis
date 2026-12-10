"""The GraphQL schema printed per root, so a client loads only what it queries.

A root is a list field of `Query` (`events`, `users`, …), together with the
other `Query` fields returning the same type (`event`). Its SDL holds those
fields and every type reachable from the root type, except that a type which
is another root's own type is printed without following its fields further:
`events` shows `UserType` for its organizers, but not the user's memberships.
"""

from functools import cache

from graphql import (
    GraphQLInputObjectType,
    GraphQLObjectType,
    get_named_type,
    print_type,
)
from graphql.type.introspection import introspection_types
from graphql.type.scalars import specified_scalar_types


def _query_fields(schema):
    return schema._schema.query_type.fields


@cache
def _roots(schema):
    """Root name -> (its object type, the Query fields returning it)."""
    roots = {}
    fields = _query_fields(schema)
    for name, field in fields.items():
        if field.args.get("limit") is not None:
            roots[name] = (get_named_type(field.type), [])
    for name, field in fields.items():
        for root_type, root_fields in roots.values():
            if get_named_type(field.type) is root_type:
                root_fields.append(name)
    return roots


def _common_field_names(schema):
    owned = {name for _, fields in _roots(schema).values() for name in fields}
    return [name for name in _query_fields(schema) if name not in owned]


def _is_printed(type_):
    return not (
        type_.name in specified_scalar_types or type_.name in introspection_types
    )


def _reachable(start, stop):
    found = {}
    pending = [start]
    while pending:
        type_ = get_named_type(pending.pop())
        if type_.name in found:
            continue
        found[type_.name] = type_
        if type_ is not start and type_.name in stop:
            continue
        if isinstance(type_, (GraphQLObjectType, GraphQLInputObjectType)):
            for field in type_.fields.values():
                pending.append(field.type)
                pending.extend(arg.type for arg in getattr(field, "args", {}).values())
    return found


def _query_sdl(schema, names):
    fields = _query_fields(schema)
    root_query = GraphQLObjectType("Query", {name: fields[name] for name in names})
    return print_type(root_query)


def root_names(schema):
    return list(_roots(schema))


def root_index(schema):
    """One line per root, for the server instructions."""
    fields = _query_fields(schema)
    return "\n".join(f"- {name}: {fields[name].description}" for name in _roots(schema))


def common_sdl(schema):
    """The Query fields that belong to no root (`aggregate`) and their types."""
    names = _common_field_names(schema)
    types = {}
    for name in names:
        field = _query_fields(schema)[name]
        for type_ in [field.type, *(arg.type for arg in field.args.values())]:
            types.update(_reachable(type_, stop=set()))
    printed = [print_type(t) for t in types.values() if _is_printed(t)]
    return "\n\n".join([_query_sdl(schema, names), *printed])


def root_sdl(schema, names):
    """SDL of the given roots, each type printed once."""
    roots = _roots(schema)
    unknown = [name for name in names if name not in roots]
    if unknown:
        raise ValueError(
            f"Unknown roots {', '.join(unknown)}; choose from {', '.join(roots)}"
        )
    root_types = {root_type.name for root_type, _ in roots.values()}
    query_fields = [field for name in names for field in roots[name][1]]
    types = {}
    for name in names:
        root_type = roots[name][0]
        types.update(_reachable(root_type, stop=root_types - {root_type.name}))
        for field in query_fields:
            for arg in _query_fields(schema)[field].args.values():
                types.update(_reachable(arg.type, stop=set()))
    printed = [print_type(t) for t in types.values() if _is_printed(t)]
    return "\n\n".join([_query_sdl(schema, query_fields), *printed])
