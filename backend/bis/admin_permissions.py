from common.policies import policy
from django.contrib.admin.options import InlineModelAdmin


class PermissionMixin:
    def policy(self, request):
        return policy(request.user, self.model, "backend")

    def get_action_choices(self, request):
        return super().get_action_choices(request, [("", "Vyber hromadnou akci zde")])

    def get_queryset(self, request):
        self.request = request
        queryset = super().get_queryset(request)

        if isinstance(self, InlineModelAdmin):
            return queryset

        queryset = self.policy(request).filter_visible(queryset)

        if ordering := self.get_ordering(request):
            queryset = queryset.order_by(*ordering)

        return queryset

    def has_view_permission(self, request, obj=None):
        # individual objects are filtered using get_queryset,
        # this is used only for disabling whole admin model
        return self.policy(request).has_view_permission(obj)

    def has_add_permission(self, request, obj=None):
        return self.policy(request).has_add_permission(obj)

    def has_change_permission(self, request, obj=None):
        return self.policy(request).has_change_permission(obj)

    def has_delete_permission(self, request, obj=None):
        return self.policy(request).has_delete_permission(obj)

    def get_extra(self, request, obj=None, **kwargs):
        if self.has_add_permission(request, obj):
            return super().get_extra(request, obj, **kwargs)

        return 0

    def saving_raw(self, request):
        return (
            request.method == "POST"
            and "_save_raw" in request.POST
            and self.policy(request).may_save_without_validation()
        )

    def render_change_form(self, request, context, *args, **kwargs):
        context["saves_without_validation"] = self.policy(
            request
        ).may_save_without_validation()
        return super().render_change_form(request, context, *args, **kwargs)

    def set_no_validation_if_raw_saving(self, request, kwargs):
        if self.saving_raw(request):

            class NoValidationForm(self.form):
                def full_clean(_self):
                    super().full_clean()
                    _self._errors = {}

            kwargs["form"] = NoValidationForm

    def get_form(self, request, obj=None, change=False, **kwargs):
        self.set_no_validation_if_raw_saving(request, kwargs)
        return super().get_form(request, obj, change, **kwargs)

    def get_formset(self, request, obj=None, **kwargs):
        self.set_no_validation_if_raw_saving(request, kwargs)
        return super().get_formset(request, obj, **kwargs)
