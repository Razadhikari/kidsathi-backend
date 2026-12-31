"""Settings for pytest: the normal settings with a throwaway key, so tests run without a .env file."""

import os

os.environ.setdefault("DJANGO_SECRET_KEY", "tests-only-key-never-used-by-a-running-server")

from config.settings import *  # noqa: E402, F403
