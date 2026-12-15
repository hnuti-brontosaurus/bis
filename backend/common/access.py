"""What may reach an LLM over the MCP, beyond what the policies let the
person see.

The policies (`common.policies`) say what a person may see and do in BIS. Over
the MCP the data also reaches an LLM, and what that LLM may be shown depends on
its provider's data processing agreement, which is set on the account:
`sees_personal_data_over_mcp`. A field reaches it by its level in
`bis.data_sensitivity`: public and internal data always, personal data only
with that agreement, secret data never. Until the agreements are signed, the
core BIS data (events, people, donors, …) is only for the bots and the
accounts in `MCP_CORE_EMAILS`, and only for those who see no personal data;
the game book, cookbook and nest boxes are open to everyone by their own rules.
"""

from administration_units.models import AdministrationUnit
from bis.data_sensitivity import SENSITIVITY_LEVELS, Level, level_of
from categories.models import AdministrationUnitCategory
from common.policies import CAN_SEE_ALL, IS_BOT, IS_SUPERUSER, Grant, policy, role
from common.sensitivity import Sensitivity
from django.utils.functional import cached_property
from regions.models import Region

MCP_CORE_EMAILS = {"lamanchy@gmail.com"}

PERSONAL_DATA_LLM = role("sees_personal_data_over_mcp")
CORE_DATA_ACCOUNT = IS_BOT | Grant(lambda user: user.email in MCP_CORE_EMAILS)

# Everyone signed in may read these over the MCP; the rest is core BIS data.
# Units and regions are public, so an app's row may name them.
OPEN_APP_LABELS = {
    "gamebook",
    "gamebook_categories",
    "cookbook",
    "cookbook_categories",
    "nest_boxes",
}
OPEN_MODELS = {AdministrationUnit, AdministrationUnitCategory, Region}


def is_core(model):
    return model._meta.app_label not in OPEN_APP_LABELS and model not in OPEN_MODELS


class Access:
    def __init__(self, user):
        self.user = user

    @cached_property
    def sees_personal_data(self):
        return PERSONAL_DATA_LLM.test(self.user)

    @cached_property
    def sees_core_data(self):
        return CORE_DATA_ACCOUNT.test(self.user) and not self.sees_personal_data

    @cached_property
    def reads_logs(self):
        return (IS_SUPERUSER | IS_BOT).test(self.user)

    @cached_property
    def levels(self):
        if self.sees_personal_data:
            return {Level.PUBLIC, Level.INTERNAL, Level.PERSONAL}
        return {Level.PUBLIC, Level.INTERNAL}

    def sees_field(self, model, name):
        return level_of(model, name) in self.levels

    @cached_property
    def answer_sensitivities(self):
        """Answers to questions of these sensitivities may be shown."""
        return [
            sensitivity
            for sensitivity in Sensitivity
            if SENSITIVITY_LEVELS[sensitivity] in self.levels
        ]

    @cached_property
    def names_export_recipient(self):
        """A bot has no inbox, so it names a person to send exports to."""
        return IS_BOT.test(self.user)

    @staticmethod
    def receives_exports(recipient):
        """Exports carry full personal data, so they go to a person who may
        see all of it."""
        return CAN_SEE_ALL.test(recipient) and not IS_BOT.test(recipient)

    def allows_model(self, model):
        return self.sees_core_data or not is_core(model)

    def require_model(self, model):
        if not self.allows_model(model):
            raise PermissionError(
                f"{model._meta.verbose_name_plural} are core BIS data, "
                "not available to this account."
            )

    def filter_visible(self, model, queryset=None):
        self.require_model(model)
        return policy(self.user, model, "mcp").filter_visible(queryset)
