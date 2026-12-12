MCP_CORE_EMAILS = {"lamanchy@gmail.com"}


def sees_core_data_over_mcp(user):
    """The core BIS roots (events, people, donors, …), as opposed to the apps'.

    Only accounts that see no personal data until the data processing
    agreements are signed.
    """
    return (
        user.is_bot or user.email in MCP_CORE_EMAILS
    ) and not user.sees_personal_data_over_mcp


def reads_logs_over_mcp(user):
    return user.is_superuser or user.is_bot
