from pathlib import Path

from backend.database import open_database


SCHEMA_FILE = Path(__file__).resolve().parent.parent / "migration" / "schema.sql"


def ensure_schema() -> None:
    sql = SCHEMA_FILE.read_text(encoding="utf-8")
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(sql)