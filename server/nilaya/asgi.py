"""The ASGI application Daphne serves (`make ct`): plain HTTP, Django's own handler."""

import os

from django.core.asgi import get_asgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "nilaya.settings")
application = get_asgi_application()

try:
    from daphne.server import Server
except ImportError:  # another ASGI server
    pass
else:
    from .bodies import install
    install(Server)
