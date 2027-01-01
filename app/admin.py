from datetime import date
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, PlainTextResponse
from pydantic import BaseModel, Field

from app import darktable, db
from app.images import SIZES, get_cached_image

ADMIN_HTML = Path(__file__).resolve().parent / "static" / "admin.html"
ALLOWED_HOSTS = {"127.0.0.1:8001", "localhost:8001"}
ALLOWED_ORIGINS = {"http://127.0.0.1:8001", "http://localhost:8001"}

app = FastAPI(title="Photo Peek - Dashboard")


@app.middleware("http")
async def check_host_and_origin(request: Request, call_next):
    host = request.headers.get("host", "").lower()
    if host not in ALLOWED_HOSTS:
        return PlainTextResponse("Forbidden host.", status_code=403)
    origin = request.headers.get("origin")
    if origin is not None and origin.lower() not in ALLOWED_ORIGINS:
        return PlainTextResponse("Forbidden origin.", status_code=403)
    return await call_next(request)


class ShootCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    folder: str = Field(min_length=1)
    expires_at: str = ""


class ShootUpdate(BaseModel):
    active: bool | None = None
    expires_at: str | None = None
    regenerate_token: bool = False


class StatusUpdate(BaseModel):
    status: Literal["new", "editing", "done"]


class SyncConfirm(BaseModel):
    confirm: bool


def _validate_date(value: str) -> str:
    value = value.strip()
    if value:
        try:
            date.fromisoformat(value)
        except ValueError:
            raise HTTPException(status_code=400, detail="Expiry date must be YYYY-MM-DD.")
    return value


@app.get("/")
def dashboard_page():
    db.init_db(db.DB_PATH)
    return FileResponse(ADMIN_HTML)


@app.get("/api/browse")
def browse_folders(path: str = ""):
    target = Path(path).expanduser().resolve() if path else Path.cwd().resolve()
    if not target.is_dir():
        raise HTTPException(status_code=400, detail="Folder does not exist.")
    try:
        dirs = sorted(
            (p.name for p in target.iterdir() if p.is_dir() and not p.name.startswith(".")),
            key=str.lower,
        )
    except PermissionError:
        raise HTTPException(status_code=403, detail="Permission denied.")
    parent = str(target.parent) if target.parent != target else ""
    return {"path": str(target), "parent": parent, "dirs": dirs}


@app.get("/api/shoots")
def get_shoots():
    db.init_db(db.DB_PATH)
    return db.list_shoots(db.DB_PATH)


@app.post("/api/shoots")
def add_shoot(body: ShootCreate):
    db.init_db(db.DB_PATH)
    folder = Path(body.folder).expanduser()
    if not folder.is_dir():
        raise HTTPException(status_code=400, detail="Folder does not exist.")
    expires_at = _validate_date(body.expires_at)
    return db.create_shoot(body.name.strip(), str(folder), expires_at=expires_at, db_path=db.DB_PATH)


@app.patch("/api/shoots/{shoot_id}")
def patch_shoot(shoot_id: int, body: ShootUpdate):
    db.init_db(db.DB_PATH)
    expires_at = _validate_date(body.expires_at) if body.expires_at is not None else None
    updated = db.update_shoot(
        shoot_id,
        active=body.active,
        expires_at=expires_at,
        regenerate_token=body.regenerate_token,
        db_path=db.DB_PATH,
    )
    if not updated:
        raise HTTPException(status_code=404, detail="Shoot not found.")
    return updated


@app.delete("/api/shoots/{shoot_id}")
def remove_shoot(shoot_id: int):
    db.init_db(db.DB_PATH)
    if not db.delete_shoot(shoot_id, db.DB_PATH):
        raise HTTPException(status_code=404, detail="Shoot not found.")
    return {"deleted": shoot_id}


@app.get("/api/shoots/{shoot_id}/photos")
def get_photos(shoot_id: int, sort: str = "stars"):
    db.init_db(db.DB_PATH)
    if not db.get_shoot(shoot_id, db.DB_PATH):
        raise HTTPException(status_code=404, detail="Shoot not found.")
    photos = db.list_photos(shoot_id, db.DB_PATH)
    if sort == "stars":
        photos.sort(key=lambda p: (-p["rating"], p["filename"].lower()))
    return photos


@app.patch("/api/photos/{photo_id}")
def patch_photo(photo_id: int, body: StatusUpdate):
    db.init_db(db.DB_PATH)
    updated = db.update_photo_status(photo_id, body.status, db.DB_PATH)
    if not updated:
        raise HTTPException(status_code=404, detail="Photo not found.")
    return updated


@app.get("/api/shoots/{shoot_id}/export", response_class=PlainTextResponse)
def export_filenames(shoot_id: int, min_stars: int = Query(default=1, ge=1, le=5)):
    db.init_db(db.DB_PATH)
    shoot = db.get_shoot(shoot_id, db.DB_PATH)
    if not shoot:
        raise HTTPException(status_code=404, detail="Shoot not found.")
    photos = [p for p in db.list_photos(shoot_id, db.DB_PATH) if p["rating"] >= min_stars]
    photos.sort(key=lambda p: (-p["rating"], p["filename"].lower()))
    content = "\n".join(p["filename"] for p in photos) + ("\n" if photos else "")
    return PlainTextResponse(
        content=content,
        headers={"Content-Disposition": f'attachment; filename="shoot_{shoot_id}_{min_stars}plus.txt"'},
    )


@app.get("/api/shoots/{shoot_id}/darktable/preview")
def preview_darktable_sync(shoot_id: int):
    db.init_db(db.DB_PATH)
    if not db.get_shoot(shoot_id, db.DB_PATH):
        raise HTTPException(status_code=404, detail="Shoot not found.")
    return darktable.plan_sync(db.list_photos(shoot_id, db.DB_PATH))


@app.post("/api/shoots/{shoot_id}/darktable/sync")
def run_darktable_sync(shoot_id: int, body: SyncConfirm):
    if not body.confirm:
        raise HTTPException(status_code=400, detail="Confirmation required.")
    db.init_db(db.DB_PATH)
    if not db.get_shoot(shoot_id, db.DB_PATH):
        raise HTTPException(status_code=404, detail="Shoot not found.")
    return darktable.apply_sync(db.list_photos(shoot_id, db.DB_PATH))


@app.get("/api/image/{photo_id}/{kind}")
def serve_admin_image(photo_id: int, kind: str):
    if kind not in SIZES:
        raise HTTPException(status_code=404, detail="Unknown image size.")
    db.init_db(db.DB_PATH)
    with db.connect(db.DB_PATH) as conn:
        row = conn.execute("SELECT jpg_path FROM photos WHERE id = ?", (photo_id,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Photo not found.")
    return FileResponse(get_cached_image(row["jpg_path"], kind), media_type="image/jpeg")

