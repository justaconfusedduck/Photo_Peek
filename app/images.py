import hashlib
import io
from pathlib import Path

from PIL import Image, ImageCms, ImageOps

CACHE_DIR = Path(__file__).resolve().parent.parent / "data" / "cache"
SIZES = {"thumb": 300, "preview": 1600}
SRGB_PROFILE = ImageCms.createProfile("sRGB")


def scan_folder(folder: str | Path) -> list[dict]:
    root = Path(folder)
    jpgs: dict[str, Path] = {}
    arws: dict[str, Path] = {}

    for entry in sorted(root.iterdir()):
        if not entry.is_file():
            continue
        ext = entry.suffix.lower()
        stem = entry.stem.lower()
        if ext in (".jpg", ".jpeg"):
            jpgs.setdefault(stem, entry)
        elif ext == ".arw":
            arws.setdefault(stem, entry)

    return [
        {
            "filename": jpg.name,
            "jpg_path": str(jpg),
            "arw_path": str(arws[stem]) if stem in arws else "",
        }
        for stem, jpg in jpgs.items()
    ]


def _to_srgb(img: Image.Image) -> Image.Image:
    icc = img.info.get("icc_profile")
    if icc:
        try:
            src_profile = ImageCms.ImageCmsProfile(io.BytesIO(icc))
            return ImageCms.profileToProfile(
                img, src_profile, SRGB_PROFILE, outputMode="RGB"
            )
        except Exception:
            pass
    return img.convert("RGB") if img.mode != "RGB" else img


def get_cached_image(jpg_path: str | Path, kind: str, cache_dir: Path = CACHE_DIR) -> Path:
    max_edge = SIZES[kind]
    src = Path(jpg_path)
    st = src.stat()
    key = hashlib.sha256(f"{src.resolve()}|{st.st_mtime_ns}|{st.st_size}".encode()).hexdigest()[:16]
    dest = cache_dir / f"{kind}_{key}.jpg"
    if dest.exists():
        return dest

    cache_dir.mkdir(parents=True, exist_ok=True)
    with Image.open(src) as img:
        img = ImageOps.exif_transpose(img)
        img = _to_srgb(img)
        img.thumbnail((max_edge, max_edge))
        tmp = dest.with_suffix(".tmp")
        img.save(tmp, format="JPEG", quality=85)
        tmp.replace(dest)
    return dest

