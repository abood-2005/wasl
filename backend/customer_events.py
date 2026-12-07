"""An event's page in the app, such as Christmas (a Home banner opens it).

GET /api/customer/events/{id}   The running event's name and last day; 404 once it ended.

Its products come from Home's list with ?eventId= (backend/customer_products.py): the ones
the admin site approved, with the same filters as Home.
"""

from fastapi import APIRouter, HTTPException

from backend.database import open_database
from backend.events import RUNNING

router = APIRouter(prefix="/api/customer/events", tags=["customer"])


@router.get("/{event_id}")
def get_event(event_id: str):
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                f"""
                SELECT ev.id, ev.name_en, ev.name_ar, ev.ends_on FROM wasl_events AS ev
                WHERE ev.id = %s AND {RUNNING}
                """,
                (event_id,),
            )
            row = cursor.fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="This event has ended.")
    return {"id": row[0], "name": {"en": row[1], "ar": row[2]}, "endsOn": row[3].isoformat()}
