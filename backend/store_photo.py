from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request

from backend.auth import require_permission, require_ready_store
from backend.database import open_database
from backend.permissions import Permission
from backend.photo_store import save_upload
from backend.photos import read_photo_upload
from backend.store_helpers import photo_response, photo_version, record_store_activity

router = APIRouter(prefix="/api/store", tags=["store"])


@router.get("/photo")
def get_store_photo(
    v: str | None = Query(default=None, max_length=64),
    if_none_match: str | None = Header(default=None),
    identity: dict = Depends(require_ready_store),
):
    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT photo_key, photo_bytes, photo_content_type, photo_version
                FROM wasl_stores
                WHERE id = %s AND deleted_at IS NULL
                """,
                (identity["store_id"],),
            )
            photo = cursor.fetchone()

    return photo_response(
        photo, requested_version=v, if_none_match=if_none_match, not_found="Store photo not found."
    )


@router.put("/photo", status_code=204)
async def update_store_photo(
    request: Request,
    identity: dict = Depends(require_permission(Permission.MANAGE_SETTINGS)),
):
    # A logo with a see-through background keeps it (stays PNG).
    image, content_type = await read_photo_upload(request, keep_transparency=True)
    key = await save_upload("stores", image, content_type)

    with open_database() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                UPDATE wasl_stores AS s
                SET photo_key = %s, photo_bytes = NULL, photo_content_type = %s,
                    photo_version = %s
                WHERE s.id = %s AND s.deleted_at IS NULL
                  AND EXISTS (
                      SELECT 1 FROM wasl_store_accounts AS a
                      WHERE a.store_id = s.id
                        AND a.email = %s
                        AND a.role IN ('Owner', 'Admin')
                        AND a.deleted_at IS NULL
                        AND a.blocked = false
                        AND a.password_reset_required = false
                  )
                RETURNING s.id
                """,
                (
                    key,
                    content_type,
                    photo_version(image),
                    identity["store_id"],
                    identity["email"],
                ),
            )
            if cursor.fetchone() is None:
                raise HTTPException(status_code=403, detail="Photo update not allowed.")
            record_store_activity(
                cursor, identity, "Store photo changed", "New store photo uploaded."
            )
