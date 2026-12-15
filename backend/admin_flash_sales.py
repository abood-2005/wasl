"""The admin site's switch for Home's "Flash sale" row (backend/flash_sales.py).

GET /api/admin/flash-sales  -> {"homeSection", "running", "scheduled"}
PUT /api/admin/flash-sales  {"homeSection": true|false}

Off: the app's Home hides the row. Sellers' flash sales still run and their prices still
apply; only the row is hidden. The switch keeps who changed it last (changed_by); the change
goes to the API log, like the other whole-app settings (the activity log is per store).
"""

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict

from backend.admin_activity import record_mooda_activity
from backend.auth import require_admin
from backend.database import open_database
from backend.flash_sales import HOME_SWITCH, home_section_on
from backend.observability import log_event

router = APIRouter(prefix="/api/admin/flash-sales", tags=["admin"])


class SwitchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    homeSection: bool


def flash_sales_state(cursor) -> dict:
    cursor.execute(
        """
        SELECT count(*) FILTER (WHERE state = 'running'),
               count(*) FILTER (WHERE state = 'scheduled')
        FROM wasl_flash_sales WHERE state IN ('running', 'scheduled')
        """
    )
    running, scheduled = cursor.fetchone()
    return {"homeSection": home_section_on(cursor), "running": running, "scheduled": scheduled}


@router.get("")
def get_flash_sales_switch(_admin: str = Depends(require_admin)):
    with open_database() as connection:
        with connection.cursor() as cursor:
            return flash_sales_state(cursor)


@router.put("")
def set_flash_sales_switch(request: SwitchRequest, admin: str = Depends(require_admin)):
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO wasl_app_switches (name, is_on, changed_by) VALUES (%s, %s, %s)
                ON CONFLICT (name) DO UPDATE
                SET is_on = EXCLUDED.is_on, changed_at = now(), changed_by = EXCLUDED.changed_by
                """,
                (HOME_SWITCH, request.homeSection, admin),
            )
            record_mooda_activity(
                cursor,
                admin,
                "Home flash sale row turned " + ("on" if request.homeSection else "off"),
                "The app's Home flash sale row",
            )
            state = flash_sales_state(cursor)
    log_event(
        "flash_sales_home_switch",
        "Admin turned the Home flash sale row " + ("on" if request.homeSection else "off"),
        actor="admin",
        on=request.homeSection,
    )
    return state
