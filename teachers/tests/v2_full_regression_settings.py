"""Full V1/V2 regression settings for the disposable PostgreSQL container only."""
from .v2_postgres_settings import *

# Preserve the base settings' explicit opt-in and dedicated host/port.
# The legacy isolation test requires the name to contain "examduty_test".
DATABASES = {"default": {**DATABASES["default"],
    "TEST": {"NAME": "test_examduty_test_v2_sandbox"},
}}
