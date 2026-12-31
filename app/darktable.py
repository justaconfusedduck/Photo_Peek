import re
import shutil
import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path

BACKUP_DIR = Path(__file__).resolve().parent.parent / "data" / "backups"
RATING_RE = re.compile(r'(xmp:Rating=")([^"]*)(")')


def _duplicate_xmps(img_path: Path) -> list[str]:
    parent = img_path.parent
    if not parent.is_dir():
        return []
    pattern = re.compile(
        rf"^{re.escape(img_path.stem)}_\d+{re.escape(img_path.suffix)}\.xmp$",
        re.IGNORECASE,
    )
    return sorted(e.name for e in parent.iterdir() if e.is_file() and pattern.match(e.name))


def plan_sync(photos: list[dict]) -> dict:
    updates = []
    skipped = []

    for photo in photos:
        rating = photo["rating"]
        filename = photo["filename"]
        if not rating:
            continue

        candidates = [Path(p) for p in (photo.get("arw_path"), photo.get("jpg_path")) if p]
        found_any = False

        for img_path in candidates:
            dups = _duplicate_xmps(img_path)
            if dups:
                skipped.append({
                    "filename": filename,
                    "xmp_path": str(img_path) + ".xmp",
                    "reason": f"duplicate version(s) found: {', '.join(dups)}",
                })
                found_any = True
                continue

            xmp_path = Path(f"{img_path}.xmp")
            if not xmp_path.is_file():
                continue

            found_any = True
            text = xmp_path.read_text(encoding="utf-8")
            m = RATING_RE.search(text)
            if not m:
                skipped.append({
                    "filename": filename,
                    "xmp_path": str(xmp_path),
                    "reason": "missing xmp:Rating field",
                })
                continue

            old_rating = m.group(2)
            if old_rating == "-1":
                skipped.append({
                    "filename": filename,
                    "xmp_path": str(xmp_path),
                    "reason": "rejected in darktable (rating -1)",
                })
                continue

            if old_rating == str(rating):
                skipped.append({
                    "filename": filename,
                    "xmp_path": str(xmp_path),
                    "reason": f"already rated {rating}",
                })
                continue

            updates.append({
                "photo_id": photo["id"],
                "filename": filename,
                "xmp_path": str(xmp_path),
                "old_rating": old_rating,
                "new_rating": str(rating),
            })

        if not found_any:
            skipped.append({
                "filename": filename,
                "xmp_path": "",
                "reason": "missing XMP",
            })

    return {"updates": updates, "skipped": skipped}


def apply_sync(photos: list[dict], backup_root: Path = BACKUP_DIR) -> dict:
    plan = plan_sync(photos)
    updates = plan["updates"]
    skipped = plan["skipped"]
    updated = []
    errors = []
    backup_dir_str = ""

    if updates:
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_dir = backup_root / stamp
        backup_dir.mkdir(parents=True, exist_ok=True)
        backup_dir_str = str(backup_dir)

        for item in updates:
            xmp_path = Path(item["xmp_path"])
            backup_path = backup_dir / xmp_path.name
            try:
                original = xmp_path.read_text(encoding="utf-8")
                new_text, count = RATING_RE.subn(
                    lambda m: f"{m.group(1)}{item['new_rating']}{m.group(3)}",
                    original,
                    count=1,
                )
                if count != 1:
                    errors.append({"xmp_path": str(xmp_path), "error": "rating field not found"})
                    continue

                ET.fromstring(new_text)
                shutil.copy2(xmp_path, backup_path)

                tmp = xmp_path.with_suffix(".xmp.tmp")
                tmp.write_text(new_text, encoding="utf-8")
                tmp.replace(xmp_path)

                try:
                    ET.parse(xmp_path)
                except ET.ParseError as exc:
                    shutil.copy2(backup_path, xmp_path)
                    errors.append({"xmp_path": str(xmp_path), "error": f"invalid XML restored: {exc}"})
                    continue

                updated.append(item)
            except Exception as exc:
                errors.append({"xmp_path": str(xmp_path), "error": str(exc)})

    return {
        "backup_dir": backup_dir_str,
        "updated": updated,
        "skipped": skipped,
        "errors": errors,
    }

