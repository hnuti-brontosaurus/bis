from django.conf import settings

MCP_PRODUCTION_EMAILS = {"lamanchy@gmail.com"}


def sees_core_data_over_mcp(user):
    """The core BIS roots (events, people, donors, …), as opposed to the apps'.

    Production admits only accounts that see no personal data until the data
    processing agreements are signed.
    """
    if settings.ENVIRONMENT == "prod":
        return (
            user.is_bot or user.email in MCP_PRODUCTION_EMAILS
        ) and not user.sees_personal_data_over_mcp
    return user.is_staff or user.is_bot
