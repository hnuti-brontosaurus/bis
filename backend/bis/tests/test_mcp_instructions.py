import json

import pytest
from bis.tests.test_mcp_visibility import make_bot, make_user


@pytest.fixture
def instructions_for(db):
    # project.urls pulls in api.urls, whose filters query the DB at import
    # time, so the MCP modules must only be imported once the db fixture is
    # active.
    from bis.mcp_instructions import instructions_for

    return instructions_for


def test_a_member_sees_what_they_cannot_do(instructions_for):
    text = instructions_for(make_user("member@example.com"))

    assert "Roles: none." in text
    assert "- [no] Core BIS data" in text
    assert "- [no] Application logs" in text
    assert "- [yes] Read public games" in text
    assert "- [no] Create recipes" in text
    assert "Yours: none." in text
    assert "- recipes:" in text
    assert "- events:" not in text
    assert "CORE DATA:" not in text


def test_a_bot_sees_the_core_data(instructions_for):
    text = instructions_for(make_bot("bot@example.com"))

    assert "Roles: bot." in text
    assert "- [yes] Core BIS data" in text
    assert "- [yes] See, edit, publish and verify every game" in text
    assert "Yours: every area." in text
    assert "- events:" in text
    assert "CORE DATA:" in text


def test_initialize_answers_with_the_account_instructions(db):
    from bis.mcp import MCPView
    from rest_framework.test import APIRequestFactory, force_authenticate

    message = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {
            "protocolVersion": "2025-06-18",
            "capabilities": {},
            "clientInfo": {"name": "test", "version": "1"},
        },
    }
    request = APIRequestFactory().post(
        "/mcp",
        json.dumps(message),
        content_type="application/json",
        HTTP_ACCEPT="application/json, text/event-stream",
    )
    force_authenticate(request, make_user("member@example.com"))

    response = MCPView.as_view()(request)

    instructions = json.loads(response.content)["result"]["instructions"]
    assert "- [no] Core BIS data" in instructions
