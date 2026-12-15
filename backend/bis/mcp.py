"""
MCP (Model Context Protocol) tools for BIS.

Single GraphQL-based tool for BIS data analysis.
The LLM writes GraphQL queries to select exactly the fields it needs.
Export mode sends full XLSX (with PII) to the authenticated user's email; the
bot accounts have to name a recipient who can see all data instead.
A second tool reads the application logs, see bis/logs.py, and a third merges
duplicate locations.
"""

import logging
from concurrent.futures import ThreadPoolExecutor

from api.api_token import issue as issue_api_token
from bis import logs as log_files
from bis.background import closes_db_connection
from bis.mcp_instructions import instructions_for
from bis.models import Location, User
from common.access import Access
from common.policies import policy
from django.conf import settings
from django.db import transaction
from django.utils.text import get_valid_filename
from mcp_server import MCPToolset
from mcp_server.djangomcp import django_request_ctx, global_mcp_server
from mcp_server.views import MCPServerStreamableHttpView
from other.models import SavedFile

logger = logging.getLogger("mcp")


@closes_db_connection
def _export_and_email(queryset, user_email, name):
    """Run do_export_to_xlsx, save to SavedFile, and email the link."""
    from bis import emails
    from xlsx_export.export import do_export_to_xlsx

    try:
        file = do_export_to_xlsx(queryset)
        saved_file = SavedFile.store(file.name, f"{name}.xlsx")
        emails.text(
            [user_email],
            f"Export: {name}",
            f"tu: {saved_file.get_absolute_url()} máš!",
        )
    except Exception:
        logger.exception("Failed MCP export")


_export_executor = ThreadPoolExecutor(max_workers=1)


class BISTools(MCPToolset):
    """BIS data analysis via GraphQL."""

    def query(
        self,
        query: str,
        variables: dict | None = None,
        export: bool = False,
        export_name: str | None = None,
        export_to: str | None = None,
    ) -> dict | str:
        """Execute a GraphQL query against BIS data.

        Call `schema` first for the roots the query uses; the server
        instructions list them.
        Health data is never
        returned. Personal data (names, emails, phones, birthdays, addresses,
        notes) is returned only to accounts allowed to see it; elsewhere people
        appear as anonymous users with a birth year and region.

        When export=True, all matching data (no limit) is exported as full XLSX
        (including PII) and emailed to you instead of being returned.

        Args:
            query: A GraphQL query string.
            variables: Optional dict of GraphQL variables.
            export: If true, exports matching data as XLSX to your email.
            export_name: File name (without .xlsx) and email subject of the
                export; defaults to the dataset name.
            export_to: Recipient of the export, required for the bot accounts
                and only allowed for them. Must be the email of a person who can
                see all data (office, auditors, executives, fundraisers).

        Returns:
            Query result dict, or confirmation message when export=True.
        """
        logger.info(
            "Received MCP query",
            extra={"data": {"query": query, "variables": variables, "export": export}},
        )
        try:
            return self._execute_query(query, variables, export, export_name, export_to)
        except Exception as e:
            logger.exception("Failed MCP query")
            return f"Error: {type(e).__name__}: {e}"

    def get_server_instructions(self) -> str:
        """The server instructions for your account: what you can and cannot
        do, and the query roots. Call it again after your roles change."""
        return instructions_for(self.request.user)

    def schema(self, roots: list[str]) -> str:
        """The GraphQL schema (SDL) of the given query roots.

        Ask for every root a query starts from, e.g. ["events"] or
        ["events", "eventApplications"]. A type that is another root's is
        printed without its own relations; ask for that root to follow them.

        Args:
            roots: Root names as listed in the server instructions.
        """
        from bis.mcp_roots import root_sdl
        from bis.mcp_schema import schema

        try:
            return root_sdl(schema, roots)
        except ValueError as e:
            return f"Error: {e}"

    def logs(
        self,
        since: str | None = None,
        until: str | None = None,
        level: str = "INFO",
        message: str | None = None,
        text: str | None = None,
        filters: dict | None = None,
        exclude: dict | None = None,
        group_by: list[str] | None = None,
        limit: int = 100,
        offset: int = 0,
        tracebacks: bool = False,
    ) -> list | str:
        """Search the BIS application logs. Superusers only.

        Each record has: time, level, logger, message, request_id, user_id,
        duration (seconds), data (a dict), traceback. People appear by id only.

        The message is a fixed phrase, optionally ending in a value from a
        small set, so search by phrase: "Finished GET request on", "Sent
        email", "Logged in". Longer operations log "Started X" / "Finished X" /
        "Failed X"; a logged exception appends its class ("Failed job
        call_command sync_ecomail: HTTPError") and puts its text in data.error.
        Everything logged while serving one request, or during one scheduled
        run, shares a request_id. Loggers: `request` (one line per HTTP
        request), `mcp`, `root` (everything else).

        Start with group_by to see what exists, e.g. group_by: ["message"],
        or group_by: ["day", "level"].

        Args:
            since: ISO datetime, Prague time unless it has an offset.
                Defaults to 24 hours before `until`.
            until: ISO datetime, defaults to now.
            level: Minimal level: INFO, WARNING, ERROR or CRITICAL.
            message: Case-insensitive substring of the message.
            text: Case-insensitive substring anywhere in the record.
            filters: Exact matches by dotted path; a list means any of, e.g.
                {"user_id": 12, "data.template_id": [162, 163]}.
            exclude: Same shape as filters; drops matching records, e.g.
                {"logger": "request"}.
            group_by: Paths to count records by instead of listing them; also
                accepts `hour` and `day`. Returns the counts, largest first.
            limit: At most 1000 records, newest first.
            offset: Records to skip, for paging.
            tracebacks: Include the traceback field, which is long.

        Returns:
            A list of records, or of groups with their `count`.
        """
        if not Access(self.request.user).reads_logs:
            return "Error: logs are available to superusers only."

        parameters = {
            "since": since,
            "until": until,
            "level": level,
            "message": message,
            "text": text,
            "filters": filters,
            "exclude": exclude,
            "group_by": group_by,
            "limit": limit,
            "offset": offset,
            "tracebacks": tracebacks,
        }
        logger.info(
            "Received MCP logs search",
            extra={"data": {key: value for key, value in parameters.items() if value}},
        )
        try:
            return log_files.search(settings.LOG_DIR, **parameters)
        except Exception as e:
            logger.exception("Failed MCP logs search")
            return f"Error: {type(e).__name__}: {e}"

    def merge_locations(
        self,
        keep_id: int,
        merge_ids: list[int] | None = None,
        name: str | None = None,
        validate_only: bool = False,
    ) -> dict | str:
        """Merge duplicate event locations (lokality) into one, or rename one.
        Superusers only.

        The events, opportunities, photos, contact person and patron of the
        merged locations move to the kept one, which also takes any field it
        has empty (GPS, address, description, …) from them; the merged
        locations are deleted. It cannot be undone, so check the ids first,
        e.g. with validate_only.

        Args:
            keep_id: The location that stays.
            merge_ids: The locations merged into it and deleted.
            name: A new name for the kept location, at most 63 characters.
            validate_only: Only check the ids and say what would be done.

        Returns:
            The kept location and the merged ones, with their event counts.
        """
        user = self.request.user
        if not policy(user, Location, "mcp").may_merge():
            return "Error: merging locations is for superusers only."
        try:
            Access(user).require_model(Location)
        except PermissionError as e:
            return f"Error: {e}"

        merge_ids = list(dict.fromkeys(merge_ids or []))
        name = name and name.strip()
        if not merge_ids and not name:
            return "Error: name locations to merge or a new name."
        if keep_id in merge_ids:
            return "Error: keep_id cannot be among merge_ids."
        if name and len(name) > Location._meta.get_field("name").max_length:
            return "Error: the name is longer than 63 characters."
        locations = Location.objects.in_bulk([keep_id, *merge_ids])
        missing = [pk for pk in [keep_id, *merge_ids] if pk not in locations]
        if missing:
            return f"Error: no location with id {', '.join(map(str, missing))}."

        def described(location):
            return {
                "id": location.id,
                "name": location.name,
                "events": location.events.count(),
                "has_gps": location.gps_location is not None,
            }

        kept = locations[keep_id]
        others = [locations[pk] for pk in merge_ids]
        merged = [described(location) for location in others]
        if not validate_only:
            with transaction.atomic():
                if others:
                    kept.merge(others)
                if name:
                    kept.name = name
                    kept.save()
            logger.info(
                "Merged locations over MCP",
                extra={"data": {"kept": keep_id, "merged": merge_ids}},
            )
        return {
            "validate_only": validate_only,
            "kept": described(kept),
            "merged": merged,
            **({"new_name": name} if validate_only and name else {}),
        }

    def api_token(self) -> dict:
        """A token for the REST APIs of the game book, cookbook and nest boxes,
        valid for 60 minutes, for when you can run code with network access:
        that is how files are uploaded (a game's files, recipe photos, nest
        box check photos), and any other call of those APIs works too. It acts
        as this account, with the same rights as the other tools. If your
        environment cannot reach the server, ask the user to upload the file
        in the app instead.

        Send it as `Authorization: Bearer <token>`. The endpoints are in the
        OpenAPI schema at /api/schema/. Uploads:
        - POST /api/gamebook/game_files/, multipart: game (the game's id), file.
          DELETE /api/gamebook/game_files/<id>/ removes one.
        - POST /api/cookbook/recipe_photos/, JSON: parent_id (the recipe's id),
          order (0 is the cover; after the recipe's last photo to append),
          photo ("data:image/jpeg;filename=photo.jpg;base64,<data>").
          recipe_ingredient_photos, recipe_step_photos and recipe_tip_photos
          take the row's id as parent_id the same way.
        - POST /api/nest_boxes/check_photos/, JSON: parent_id (the check's id),
          order, photo as above.
        """
        token = issue_api_token(self.request.user)
        return {
            "token": token.token,
            "expires": token.expires.isoformat(),
            "base_url": settings.FULL_HOSTNAME,
        }

    def _export_recipient(self, export_to):
        user = self.request.user
        if not Access(user).names_export_recipient:
            if export_to:
                return None, "Error: export_to is only for the bot accounts."
            if not user.email:
                return None, "Error: No email address on your account."
            return user.email, None

        if not export_to:
            return None, "Error: the bot has to name the recipient in export_to."
        recipient = User.get(email=export_to)
        if not recipient or not Access.receives_exports(recipient):
            return (
                None,
                "Error: export_to must belong to a person who can see all data.",
            )
        return export_to.lower(), None

    def _execute_query(self, query, variables, export, export_name, export_to):
        from bis.mcp_schema import schema

        context = {
            "request": self.request,
            "_export": export,
            "_export_qs": {},
        }
        result = schema.execute_sync(
            query,
            variable_values=variables,
            context_value=context,
        )

        if result.errors:
            messages = []
            for err in result.errors:
                msg = str(err)
                if hasattr(err, "locations") and err.locations:
                    locs = ", ".join(
                        f"line {loc.line} col {loc.column}" for loc in err.locations
                    )
                    msg += f" (at {locs})"
                if hasattr(err, "path") and err.path:
                    msg += f" [path: {'.'.join(str(p) for p in err.path)}]"
                messages.append(msg)
            return (
                "GraphQL errors:\n"
                + "\n".join(f"- {m}" for m in messages)
                + "\nAn unknown field or type: call `schema` for the roots you query."
            )

        if export:
            user_email, error = self._export_recipient(export_to)
            if error:
                return error

            if not context["_export_qs"]:
                return "No data matched for export."

            datasets = context["_export_qs"]
            names = {
                dataset: get_valid_filename(
                    f"{export_name}_{dataset}"
                    if export_name and len(datasets) > 1
                    else export_name or dataset
                )
                for dataset in datasets
            }
            max_length = SavedFile._meta.get_field("name").max_length - len(".xlsx")
            if any(len(name) > max_length for name in names.values()):
                return f"Error: export_name is too long, use at most {max_length} characters."

            for dataset, queryset in datasets.items():
                _export_executor.submit(
                    _export_and_email, queryset, user_email, names[dataset]
                )

            exported = ", ".join(names.values())
            return f"Exporting {exported}. You will receive an email at {user_email}."

        return result.data


class MCPView(MCPServerStreamableHttpView):
    """Writes the instructions for the connecting account here, synchronously:
    the library builds the initialize answer inside its event loop, where the
    ORM may not run."""

    def post(self, request, *args, **kwargs):
        if request.data.get("method") == "initialize":
            request.mcp_instructions = instructions_for(request.user)
        return super().post(request, *args, **kwargs)


_server = global_mcp_server._mcp_server
_initialization_options = _server.create_initialization_options


def _personal_initialization_options(*args, **kwargs):
    options = _initialization_options(*args, **kwargs)
    instructions = getattr(django_request_ctx.get(), "mcp_instructions", None)
    return options.model_copy(update={"instructions": instructions})


_server.create_initialization_options = _personal_initialization_options
