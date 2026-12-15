"""MCP tools that change nest box data.

Each tool calls the manager endpoint of /api/nest_boxes/ the app uses, as the
signed-in account, so permissions, validation and the domain functions are the
REST API's own. A dry run is the same call in a transaction rolled back.
Answers leave out people (read them through GraphQL, where personal data is
guarded) and batch tokens, which only the app shows.
"""

import json
import logging

from api.nest_boxes.views.manage import BatchViewSet, BoxViewSet, CheckViewSet
from django.db import transaction
from mcp_server import MCPToolset
from rest_framework.renderers import JSONRenderer
from rest_framework.test import APIRequestFactory, force_authenticate

logger = logging.getLogger("mcp")

HIDDEN = {
    "token",
    "created_by",
    "entered_by",
    "confirmed_by",
    "volunteer_nickname",
    "volunteer_email",
}


def _without_hidden(data):
    if isinstance(data, dict):
        return {
            key: _without_hidden(value)
            for key, value in data.items()
            if key not in HIDDEN
        }
    if isinstance(data, list):
        return [_without_hidden(value) for value in data]
    return data


def _error_lines(detail, prefix=""):
    if isinstance(detail, dict):
        return [
            line
            for key, value in detail.items()
            for line in _error_lines(value, f"{prefix}{key}: ")
        ]
    if isinstance(detail, list):
        return [line for value in detail for line in _error_lines(value, prefix)]
    return [f"{prefix}{detail}"]


def _with_location(fields):
    if "latitude" not in fields and "longitude" not in fields:
        return fields
    fields = dict(fields)
    coordinates = [fields.pop("longitude"), fields.pop("latitude")]
    return {**fields, "location": {"type": "Point", "coordinates": coordinates}}


class NestBoxTools(MCPToolset):
    """Changes to the nest box database (budky), for its managers."""

    def nest_boxes_create_box(
        self, fields: dict, validate_only: bool = False
    ) -> dict | str:
        """Create a nest box in an area you manage.

        fields: area_id, name, status (planned or in_use), latitude, longitude;
        optionally type_id, hole_shape, hole_size, opening, material, note,
        previous_names, installed_on, planned_radius, batch_id. Look up ids
        through the GraphQL roots nestBoxAreas and nestBoxBatches; box type
        ids are on nestBoxes { type { id slug } }.
        Returns the box, with `warnings` about boxes too close or of the same
        name; ask the user before going on despite them.
        """
        return self._call(
            BoxViewSet, "create", "post", validate_only, _with_location(fields)
        )

    def nest_boxes_update_box(
        self, box_id: str, fields: dict, validate_only: bool = False
    ) -> dict | str:
        """Change a nest box; only the given fields change, and the box's
        history records it.

        fields as in nest_boxes_create_box, area_id excepted (use
        nest_boxes_move_boxes). A box is ended with nest_boxes_end_box, and a
        hung box never goes back to planned.
        """
        return self._call(
            BoxViewSet,
            "partial_update",
            "patch",
            validate_only,
            _with_location(fields),
            pk=box_id,
        )

    def nest_boxes_end_box(
        self,
        box_id: str,
        end_reason_id: int,
        ended_on: str,
        validate_only: bool = False,
    ) -> dict | str:
        """End a box that is gone for good (status ended).

        end_reason_id: an id from nestBoxes { endReason { id slug name } }.
        ended_on: ISO date. A planned box that never hung should be deleted in
        the app instead.
        """
        return self._call(
            BoxViewSet,
            "end",
            "post",
            validate_only,
            {"end_reason_id": end_reason_id, "ended_on": ended_on},
            pk=box_id,
        )

    def nest_boxes_move_boxes(
        self, box_ids: list[str], area_id: int, validate_only: bool = False
    ) -> dict | str:
        """Move boxes, as they hang, to another area you manage. They leave
        the open batches of their old area. Returns the boxes and
        `duplicate_names`, the moved names the area already has."""
        return self._call(
            BoxViewSet,
            "move",
            "post",
            validate_only,
            {"box_ids": box_ids, "area_id": area_id},
        )

    def nest_boxes_update_check(
        self, check_id: str, fields: dict, validate_only: bool = False
    ) -> dict | str:
        """Correct a check a volunteer or manager entered, before or after
        confirming it. Checks are recorded in the app, not here.

        fields, only those to change: date, found (found, not_found,
        not_reached), note (why, when not found), cleaning (cleaned,
        not_cleaned), not_cleaned_reason_id, contents (list of nothing,
        bird_nest, other_animal, unknown), occupant_ids, eggs_left,
        dead_birds, breeding_note, box_left (fine, needs_repair,
        needs_replacing, taken_down). Category ids are on nestBoxChecks
        { notCleanedReason { id slug } occupants { id slug } }. A wrong
        combination fails with the field to fix.
        """
        return self._call(
            CheckViewSet, "partial_update", "patch", validate_only, fields, pk=check_id
        )

    def nest_boxes_confirm_check(
        self, check_id: str, validate_only: bool = False
    ) -> dict | str:
        """Confirm a pending check: the box takes its state from it, and a
        check hanging a new box hangs it. Pending checks are
        nestBoxChecks(filters: {is_confirmed: false})."""
        return self._call(
            CheckViewSet, "confirm", "post", validate_only, {}, pk=check_id
        )

    def nest_boxes_confirm_batch(
        self, batch_id: int, validate_only: bool = False
    ) -> dict | str:
        """Confirm every pending check of a batch (obchůzka) at once."""
        return self._call(
            BatchViewSet, "confirm", "post", validate_only, {}, pk=batch_id
        )

    def nest_boxes_open_batch(
        self,
        area_id: int,
        name: str,
        box_ids: list[str] | None = None,
        validate_only: bool = False,
    ) -> dict | str:
        """Open a batch (obchůzka) of an area's boxes for volunteers to check.

        Without box_ids it takes the boxes hanging and not yet checked this
        season, and in no other open batch. The volunteers' link is only shown
        in the app (/budky/obchuzka/<id>/), never here.
        """
        data = {"area_id": area_id, "name": name}
        if box_ids is not None:
            data["box_ids"] = box_ids
        return self._call(BatchViewSet, "create", "post", validate_only, data)

    def _call(self, viewset, action, method, validate_only, data, pk=None):
        logger.info(
            "Received MCP nest box change",
            extra={
                "data": {
                    "view": viewset.__name__,
                    "action": action,
                    "validate_only": validate_only,
                }
            },
        )
        request = APIRequestFactory().generic(
            method, "/mcp", json.dumps(data), content_type="application/json"
        )
        force_authenticate(request, self.request.user)
        request.via_mcp = True
        view = viewset.as_view({method: action})
        try:
            with transaction.atomic():
                response = view(request, **({"pk": pk} if pk else {}))
                if validate_only or response.status_code >= 400:
                    transaction.set_rollback(True)
        except Exception as e:
            logger.exception("Failed MCP nest box change")
            return f"Error: {type(e).__name__}: {e}"
        result = json.loads(JSONRenderer().render(response.data))
        if response.status_code >= 400:
            return "Error:\n" + "\n".join(f"- {line}" for line in _error_lines(result))
        if validate_only:
            return {"validate_only": "nothing was saved", **_without_hidden(result)}
        return _without_hidden(result)
