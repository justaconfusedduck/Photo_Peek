from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel, Field

from app import db
from app.images import SIZES, get_cached_image

STATIC_DIR = Path(__file__).resolve().parent / "static"
CLIENT_HTML = STATIC_DIR / "client.html"

app = FastAPI(title="Photo Priority - Client")


class FeedbackUpdate(BaseModel):
    rating: int | None = Field(default=None, ge=0, le=5)
    note: str | None = Field(default=None, max_length=500)


def _require_shoot(token: str) -> dict:
    db.init_db(db.DB_PATH)
    shoot = db.get_shoot_by_token(token, db.DB_PATH)
    err = db.shoot_access_error(shoot)
    if err:
        raise HTTPException(status_code=err[0], detail=err[1])
    return shoot


def _public_photo(p: dict) -> dict:
    return {
        "id": p["id"],
        "filename": p["filename"],
        "rating": p["rating"],
        "note": p["note"],
        "status": p["status"],
    }


@app.get("/s/{token}", response_class=HTMLResponse)
def client_page(token: str):
    db.init_db(db.DB_PATH)
    shoot = db.get_shoot_by_token(token, db.DB_PATH)
    err = db.shoot_access_error(shoot)
    if err:
        return HTMLResponse(
            content=(
                "<!doctype html><meta name='viewport' content='width=device-width,initial-scale=1'>"
                f"<body style='font-family:system-ui,sans-serif;padding:2rem;text-align:center'>"
                f"<h1>Unavailable</h1><p>{err[1]}</p></body>"
            ),
            status_code=err[0],
        )
    return FileResponse(CLIENT_HTML)


@app.get("/s/{token}/photos")
def list_shoot_photos(token: str):
    shoot = _require_shoot(token)
    photos = db.list_photos(shoot["id"], db.DB_PATH)
    return {"name": shoot["name"], "photos": [_public_photo(p) for p in photos]}


@app.get("/s/{token}/image/{photo_id}/{kind}")
def serve_image(token: str, photo_id: int, kind: str):
    if kind not in SIZES:
        raise HTTPException(status_code=404, detail="Unknown image size.")
    shoot = _require_shoot(token)
    photo = db.get_shoot_photo(shoot["id"], photo_id, db.DB_PATH)
    if not photo:
        raise HTTPException(status_code=404, detail="Photo not found.")
    path = get_cached_image(photo["jpg_path"], kind)
    return FileResponse(path, media_type="image/jpeg")


@app.post("/s/{token}/photos/{photo_id}")
def save_feedback(token: str, photo_id: int, body: FeedbackUpdate):
    shoot = _require_shoot(token)
    if not db.get_shoot_photo(shoot["id"], photo_id, db.DB_PATH):
        raise HTTPException(status_code=404, detail="Photo not found.")
    updated = db.update_photo_feedback(
        shoot["id"], photo_id, rating=body.rating, note=body.note, db_path=db.DB_PATH
    )
    return _public_photo(updated)

