from django.apps import AppConfig
from django.core import checks


class NilayaConfig(AppConfig):
    name = "nilaya"
    verbose_name = "Nilaya"

    def ready(self):
        checks.register(site_settings_check, checks.Tags.compatibility)
        # Every app that's on registers its feeds, jobs, services, receivers and guide (nilaya/sdk/context.py). The
        # models of every installed app are loaded by now; the URL list and the API are built after this.
        from nilaya.sdk import context
        context.start()


def site_settings_check(app_configs, **kwargs):
    """Warn (manage.py check / migrate) when a production server still has the repo's example.com defaults."""
    from django.conf import settings
    if settings.DEBUG or not any(h == "example.com" or h.endswith(".example.com") for h in settings.ALLOWED_HOSTS):
        return []
    return [checks.Warning(
        "Site settings not found: the site only answers to example.com (every other host gets 400 Bad Request).",
        hint=f"Set [site] url and origins in {settings.CONFIG.path} (deploy/nilaya.example.toml).",
        id="nilaya.W001")]
