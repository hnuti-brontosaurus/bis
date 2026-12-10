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
    """Root name -> the Query fields it prints: a list field (it takes
    `limit`) with the other fields returning its type, or any other field on
    its own (`aggregate`)."""
    fields = _query_fields(schema)
    lists = {
        name: get_named_type(field.type)
        for name, field in fields.items()
        if field.args.get("limit") is not None
    }
    roots = {}
    for name, field in fields.items():
        owner = next(
            (
                root
                for root, type_ in lists.items()
                if get_named_type(field.type) is type_
            ),
            name,
        )
        roots.setdefault(owner, []).append(name)
    return roots


def _list_root_types(schema):
    fields = _query_fields(schema)
    return {
        get_named_type(field.type).name
        for field in fields.values()
        if field.args.get("limit") is not None
    }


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


def root_type(schema, name):
    return get_named_type(_query_fields(schema)[_roots(schema)[name][0]].type)


def root_index(schema, names):
    """One line per root, for the server instructions."""
    fields = _query_fields(schema)
    roots = _roots(schema)
    return "\n".join(
        f"- {name}: {fields[roots[name][0]].description}" for name in names
    )


def root_sdl(schema, names):
    """SDL of the given roots, each type printed once."""
    roots = _roots(schema)
    unknown = [name for name in names if name not in roots]
    if unknown:
        raise ValueError(
            f"Unknown roots {', '.join(unknown)}; choose from {', '.join(roots)}"
        )
    list_types = _list_root_types(schema)
    query_fields = [field for name in names for field in roots[name]]
    types = {}
    for field_name in query_fields:
        field = _query_fields(schema)[field_name]
        own = get_named_type(field.type)
        types.update(_reachable(own, stop=list_types - {own.name}))
        for arg in field.args.values():
            types.update(_reachable(arg.type, stop=set()))
    printed = [print_type(t) for t in types.values() if _is_printed(t)]
    return "\n\n".join([_query_sdl(schema, query_fields), *printed])
