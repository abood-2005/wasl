"""The API's limited database role, mooda_api (migration 0032_api_role).

The API's DATABASE_URL signs in as mooda_api, which can only read and write rows. Its password
is the API service's API_DB_PASSWORD variable: migration/env.py runs password_sql() after the
migrations on every deploy (as the main account, MIGRATION_DATABASE_URL), so changing the
variable and redeploying changes the password.
"""

import os
import re

ROLE = "mooda_api"
# Letters and digits only: safe inside the SQL quotes and in a URL without escaping.
_PASSWORD = re.compile(r"[A-Za-z0-9]{32,128}")


def password_sql() -> str | None:
    """The statement that lets mooda_api sign in with API_DB_PASSWORD; None when the variable
    isn't set (the role then stays unable to sign in)."""
    password = os.getenv("API_DB_PASSWORD", "").strip()
    if not password:
        return None
    if not _PASSWORD.fullmatch(password):
        raise RuntimeError("API_DB_PASSWORD must be 32 to 128 letters and digits")
    return f"ALTER ROLE {ROLE} WITH LOGIN PASSWORD '{password}'"
