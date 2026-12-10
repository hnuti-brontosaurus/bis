"""The nest_boxes part of the MCP GraphQL schema, merged by `bis.mcp_schema`.

Import it only through `bis.mcp_schema`, see the note there.
"""

import strawberry

# GraphQL root field name -> model, also a choice of `aggregate`.
DATASETS = {}
# Model -> function(request, queryset) giving the rows the account may see.
VISIBILITY = {}


@strawberry.type
class Query:
    pass
