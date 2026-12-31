import secrets
import sqlite3
from contextlib import contextmanager
from datetime import date
from pathlib import Path

from app.images import scan_folder

DB_PATH = Path(__file__).resolve().parent.parent / "data" / "app.db"
VALID_STATUSES = ("new", "editing", "done")


@contextmanager
def connect(db_path: Path = DB_PATH):
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        with conn:
            yield conn
    finally:
        conn.close()


def init_db(db_path: Path = DB_PATH) -> None:
    with connect(db_path) as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS shoots (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                folder TEXT NOT NULL,
                token TEXT NOT NULL UNIQUE,
                expires_at TEXT DEFAULT '',
                active INTEGER NOT NULL DEFAULT 1
            );
            CREATE TABLE IF NOT EXISTS photos (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                shoot_id INTEGER NOT NULL REFERENCES shoots(id) ON DELETE CASCADE,
                filename TEXT NOT NULL,
                jpg_path TEXT NOT NULL,
                arw_path TEXT NOT NULL DEFAULT '',
                rating INTEGER NOT NULL DEFAULT 0 CHECK (rating BETWEEN 0 AND 5),
                note TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'new' CHECK (status IN ('new', 'editing', 'done')),
                UNIQUE (shoot_id, filename)
            );
            """
        )


def create_shoot(name: str, folder: str, expires_at: str = "", db_path: Path = DB_PATH) -> dict:
    token = secrets.token_urlsafe(32)
    items = scan_folder(folder)
    with connect(db_path) as conn:
        cur = conn.execute(
            "INSERT INTO shoots (name, folder, token, expires_at, active) VALUES (?, ?, ?, ?, 1)",
            (name, str(Path(folder).resolve()), token, expires_at),
        )
        shoot_id = cur.lastrowid
        conn.executemany(
            "INSERT INTO photos (shoot_id, filename, jpg_path, arw_path) VALUES (?, ?, ?, ?)",
            [(shoot_id, p["filename"], p["jpg_path"], p["arw_path"]) for p in items],
        )
        row = conn.execute("SELECT * FROM shoots WHERE id = ?", (shoot_id,)).fetchone()
    return dict(row)


def get_shoot(shoot_id: int, db_path: Path = DB_PATH) -> dict | None:
    with connect(db_path) as conn:
        row = conn.execute("SELECT * FROM shoots WHERE id = ?", (shoot_id,)).fetchone()
    return dict(row) if row else None


def list_shoots(db_path: Path = DB_PATH) -> list[dict]:
    with connect(db_path) as conn:
        rows = conn.execute(
            """
            SELECT s.*,
                   COUNT(p.id) AS photo_count,
                   SUM(CASE WHEN p.rating > 0 THEN 1 ELSE 0 END) AS rated_count
            FROM shoots s
            LEFT JOIN photos p ON p.shoot_id = s.id
            GROUP BY s.id
            ORDER BY s.id DESC
            """
        ).fetchall()
    return [dict(r) for r in rows]


def update_shoot(
    shoot_id: int,
    active: bool | None = None,
    expires_at: str | None = None,
    regenerate_token: bool = False,
    db_path: Path = DB_PATH,
) -> dict | None:
    fields, values = [], []
    if active is not None:
        fields.append("active = ?")
        values.append(1 if active else 0)
    if expires_at is not None:
        fields.append("expires_at = ?")
        values.append(expires_at)
    if regenerate_token:
        fields.append("token = ?")
        values.append(secrets.token_urlsafe(32))
    if not fields:
        return get_shoot(shoot_id, db_path)

    values.append(shoot_id)
    with connect(db_path) as conn:
        conn.execute(f"UPDATE shoots SET {', '.join(fields)} WHERE id = ?", values)
        row = conn.execute("SELECT * FROM shoots WHERE id = ?", (shoot_id,)).fetchone()
    return dict(row) if row else None


def delete_shoot(shoot_id: int, db_path: Path = DB_PATH) -> bool:
    with connect(db_path) as conn:
        cur = conn.execute("DELETE FROM shoots WHERE id = ?", (shoot_id,))
    return cur.rowcount > 0


def update_photo_status(photo_id: int, status: str, db_path: Path = DB_PATH) -> dict | None:
    with connect(db_path) as conn:
        conn.execute("UPDATE photos SET status = ? WHERE id = ?", (status, photo_id))
        row = conn.execute("SELECT * FROM photos WHERE id = ?", (photo_id,)).fetchone()
    return dict(row) if row else None


def get_shoot_by_token(token: str, db_path: Path = DB_PATH) -> dict | None:
    with connect(db_path) as conn:
        row = conn.execute("SELECT * FROM shoots WHERE token = ?", (token,)).fetchone()
    return dict(row) if row else None


def shoot_access_error(shoot: dict | None) -> tuple[int, str] | None:
    if not shoot:
        return (404, "Shoot link not found.")
    if not shoot["active"]:
        return (403, "This shoot link has been disabled.")
    if shoot["expires_at"]:
        try:
            if date.fromisoformat(shoot["expires_at"]) < date.today():
                return (410, "This shoot link has expired.")
        except ValueError:
            pass
    return None


def list_photos(shoot_id: int, db_path: Path = DB_PATH) -> list[dict]:
    with connect(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM photos WHERE shoot_id = ? ORDER BY filename COLLATE NOCASE",
            (shoot_id,),
        ).fetchall()
    return [dict(r) for r in rows]


def get_shoot_photo(shoot_id: int, photo_id: int, db_path: Path = DB_PATH) -> dict | None:
    with connect(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM photos WHERE id = ? AND shoot_id = ?",
            (photo_id, shoot_id),
        ).fetchone()
    return dict(row) if row else None


def update_photo_feedback(
    shoot_id: int,
    photo_id: int,
    rating: int | None = None,
    note: str | None = None,
    db_path: Path = DB_PATH,
) -> dict | None:
    fields, values = [], []
    if rating is not None:
        fields.append("rating = ?")
        values.append(rating)
    if note is not None:
        fields.append("note = ?")
        values.append(note)
    if not fields:
        return get_shoot_photo(shoot_id, photo_id, db_path)

    values.extend([photo_id, shoot_id])
    with connect(db_path) as conn:
        conn.execute(
            f"UPDATE photos SET {', '.join(fields)} WHERE id = ? AND shoot_id = ?",
            values,
        )
        row = conn.execute(
            "SELECT * FROM photos WHERE id = ? AND shoot_id = ?",
            (photo_id, shoot_id),
        ).fetchone()
    return dict(row) if row else None
