from django import forms
from django.contrib import admin
from django.contrib.auth import admin as auth_admin
from django.contrib.auth import get_user_model

from care.users.forms import UserChangeForm, UserCreationForm
from care.users.models import UserFlag
from care.utils.registries.feature_flag import FlagRegistry, FlagType

User = get_user_model()


@admin.register(User)
class UserAdmin(auth_admin.UserAdmin):
    form = UserChangeForm
    add_form = UserCreationForm
    actions = ["export_as_csv"]
    fieldsets = (
        (
            "User",
            {
                "fields": (
                    "phone_number",
                    "alt_phone_number",
                    "gender",
                )
            },
        ),
        *auth_admin.UserAdmin.fieldsets,
    )
    list_display = ["username", "is_superuser"]
    search_fields = ["first_name", "last_name"]

    def get_queryset(self, request):
        # use the base manager to avoid filtering out soft deleted objects
        qs = self.model._base_manager.get_queryset()  # noqa: SLF001
        if ordering := self.get_ordering(request):
            qs = qs.order_by(*ordering)
        return qs


@admin.register(UserFlag)
class UserFlagAdmin(admin.ModelAdmin):
    class UserFlagForm(forms.ModelForm):
        flag = forms.ChoiceField(
            choices=lambda: FlagRegistry.get_all_flags_as_choices(FlagType.USER)
        )

        class Meta:
            fields = (
                "user",
                "flag",
            )
            model = UserFlag

    form = UserFlagForm


from care.users.models import PlugConfig  # noqa: E402


@admin.register(PlugConfig)
class PlugConfigAdmin(admin.ModelAdmin):
    class PlugConfigForm(forms.ModelForm):
        business_number = forms.CharField(
            label="WhatsApp Business Number",
            required=False,
            help_text="Example: +916202899289",
        )
        phone_number_id = forms.CharField(
            label="Phone Number ID",
            required=False,
            help_text="Example: 1041242705729158",
        )
        template_name = forms.CharField(
            label="OTP Template Name",
            required=False,
            help_text="Example: otp_verify_code",
        )
        api_url = forms.URLField(
            label="WhatsApp API URL",
            required=False,
            help_text="Example: https://wa.it4b.in",
        )
        api_key = forms.CharField(
            label="WhatsApp API Key",
            required=False,
            widget=forms.TextInput(attrs={"style": "width: 420px;"}),
        )

        class Meta:
            model = PlugConfig
            fields = ("slug",)

        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            meta = (self.instance.meta or {}) if self.instance and self.instance.pk else {}
            self.fields["business_number"].initial = meta.get("business_number", "")
            self.fields["phone_number_id"].initial = meta.get("phone_number_id", "")
            self.fields["template_name"].initial = meta.get("template_name", "otp_verify_code")
            self.fields["api_url"].initial = meta.get("api_url", "https://wa.it4b.in")
            self.fields["api_key"].initial = meta.get("api_key", "")

        def save(self, commit=True):
            obj = super().save(commit=False)
            meta = dict(obj.meta or {})
            for key in ("business_number", "phone_number_id", "template_name", "api_url", "api_key"):
                val = self.cleaned_data.get(key)
                if val is not None:
                    meta[key] = val.strip() if isinstance(val, str) else val
            obj.meta = meta
            if commit:
                obj.save()
            return obj

    form = PlugConfigForm
    list_display = ("slug", "get_business_number", "get_phone_number_id", "get_template_name")
    search_fields = ("slug",)

    @admin.display(description="Business Number")
    def get_business_number(self, obj):
        return (obj.meta or {}).get("business_number", "-")

    @admin.display(description="Phone Number ID")
    def get_phone_number_id(self, obj):
        return (obj.meta or {}).get("phone_number_id", "-")

    @admin.display(description="Template")
    def get_template_name(self, obj):
        return (obj.meta or {}).get("template_name", "-")
