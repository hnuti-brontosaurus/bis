import logging

import pytest
from bis.logs import HourlyFileHandler


@pytest.fixture(autouse=True, scope="session")
def no_log_files():
    """Keep what the tests log out of the log files the MCP `logs` tool reads."""
    root = logging.getLogger()
    for handler in root.handlers:
        if isinstance(handler, HourlyFileHandler):
            root.removeHandler(handler)


@pytest.fixture
def core_data_for_everyone(db, monkeypatch):
    """Opens the core MCP data to every account, the personal-data accounts
    included. Production admits none of those yet, so the code that shows
    them personal data inside the core data is otherwise out of reach."""
    monkeypatch.setattr("bis.mcp_schema.sees_core_data_over_mcp", lambda user: True)
