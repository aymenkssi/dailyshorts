"""File des produits à présenter : une fiche (product.json) et tes photos/vidéos (media/) par produit.

state/products/<id>/product.json  : nom, prix, caractéristiques, public visé, angle, état
state/products/<id>/media/        : photos et vidéos que TU as prises du produit (échantillon reçu)

Le pipeline prend chaque jour le premier produit de la file qui a au moins une photo ou une vidéo,
puis le marque « utilisé » une fois la vidéo créée.
"""
import datetime as dt
import re
import secrets
import shutil
from pathlib import Path

from boutique import store

DIR = store.STATE / "products"
IMAGE_EXT = {".jpg", ".jpeg", ".png", ".webp"}
VIDEO_EXT = {".mp4", ".mov", ".m4v", ".webm"}
ID_RE = re.compile(r"^[a-z0-9-]{3,60}$")
FIELDS = {  # champ -> longueur maximale
    "name": 120, "price": 40, "facts": 3000, "audience": 300, "angle": 300, "link": 500, "notes": 1000,
}


def _dir(pid):
    if not ID_RE.match(str(pid)):
        raise ValueError("identifiant de produit invalide")
    return DIR / pid


def _slug(text):
    import unicodedata
    t = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", t).strip("-")[:40] or "produit"


def _clean(data):
    out = {}
    for k, n in FIELDS.items():
        v = str(data.get(k, "") or "").strip()
        out[k] = v[:n] if k in ("facts", "notes") else " ".join(v.split())[:n]
    if not out["name"]:
        raise ValueError("Le nom du produit est obligatoire")
    if len(out["facts"]) < 20:
        raise ValueError("Décris le produit (caractéristiques, à quoi il sert) : 20 caractères minimum. "
                         "La vidéo ne dira rien d'autre que ce qui est écrit ici.")
    return out


def get(pid):
    p = store.read(_dir(pid) / "product.json", None)
    if not p:
        return None
    p["media"] = media(pid)
    return p


def media(pid):
    d = _dir(pid) / "media"
    if not d.exists():
        return []
    return sorted(f.name for f in d.iterdir() if f.suffix.lower() in IMAGE_EXT | VIDEO_EXT)


def media_path(pid, name):
    """Chemin d'un fichier média du produit, sans sortir de son dossier."""
    if "/" in name or "\\" in name or name.startswith("."):
        raise ValueError("nom de fichier invalide")
    f = _dir(pid) / "media" / name
    if not f.is_file():
        raise FileNotFoundError(name)
    return f


def is_video(name):
    return Path(name).suffix.lower() in VIDEO_EXT


def all_products():
    if not DIR.exists():
        return []
    items = [get(d.name) for d in DIR.iterdir() if d.is_dir() and ID_RE.match(d.name)]
    items = [p for p in items if p]
    return sorted(items, key=lambda p: (p.get("status") != "file", p.get("position", 0), p.get("added", "")))


def queue():
    return [p for p in all_products() if p.get("status") == "file"]


def next_ready():
    """Premier produit de la file avec au moins un média, ou None."""
    return next((p for p in queue() if p["media"]), None)


def add(data):
    fields = _clean(data)
    pid = f"{_slug(fields['name'])}-{secrets.token_hex(3)}"
    last = max((p.get("position", 0) for p in all_products()), default=0)
    product = {"id": pid, **fields, "status": "file", "position": last + 1,
               "added": dt.date.today().isoformat(), "used_on": ""}
    (_dir(pid) / "media").mkdir(parents=True, exist_ok=True)
    store.write(_dir(pid) / "product.json", product)
    return pid


def update(pid, data):
    p = get(pid)
    if not p:
        raise ValueError("produit introuvable")
    p.update(_clean(data))
    p.pop("media", None)
    store.write(_dir(pid) / "product.json", p)


def add_media(pid, filename, fileobj, max_bytes=300 * 1024 * 1024):
    """Enregistre un fichier envoyé depuis l'admin ; refuse les formats non prévus et les fichiers trop lourds."""
    if not get(pid):
        raise ValueError("produit introuvable")
    ext = Path(filename or "").suffix.lower()
    if ext not in IMAGE_EXT | VIDEO_EXT:
        raise ValueError(f"Format non accepté ({ext or 'sans extension'}) : photos JPG/PNG/WEBP, vidéos MP4/MOV/WEBM")
    d = _dir(pid) / "media"
    d.mkdir(parents=True, exist_ok=True)
    n = len(media(pid)) + 1
    dest = d / f"{n:02d}-{_slug(Path(filename).stem)[:30]}{ext}"
    while dest.exists():
        n += 1
        dest = d / f"{n:02d}-{_slug(Path(filename).stem)[:30]}{ext}"
    tmp = dest.with_name("." + dest.name + ".part")
    size = 0
    with open(tmp, "wb") as out:
        while chunk := fileobj.read(1024 * 1024):
            size += len(chunk)
            if size > max_bytes:
                out.close()
                tmp.unlink(missing_ok=True)
                raise ValueError(f"Fichier trop lourd (plus de {max_bytes // 1024 // 1024} Mo)")
            out.write(chunk)
    if size == 0:
        tmp.unlink(missing_ok=True)
        raise ValueError("Fichier vide")
    tmp.replace(dest)
    return dest.name


def remove_media(pid, name):
    media_path(pid, name).unlink()


def remove(pid):
    shutil.rmtree(_dir(pid), ignore_errors=True)


def move(pid, delta):
    """Monte (delta=-1) ou descend (delta=+1) un produit dans la file."""
    q = queue()
    ids = [p["id"] for p in q]
    if pid not in ids:
        return
    i = ids.index(pid)
    j = i + delta
    if not 0 <= j < len(q):
        return
    a, b = q[i], q[j]
    a["position"], b["position"] = b.get("position", j), a.get("position", i)
    if a["position"] == b["position"]:
        b["position"] += -1 if delta > 0 else 1
    for p in (a, b):
        p = dict(p)
        p.pop("media", None)
        store.write(_dir(p["id"]) / "product.json", p)


def set_status(pid, status, day="", front=False):
    p = get(pid)
    if not p:
        return
    p.pop("media", None)
    p["status"] = status
    p["used_on"] = day if status == "utilisé" else ""
    if status == "file":  # remis en fin de file, ou en tête (vidéo refaite avec le même produit)
        pos = [x.get("position", 0) for x in all_products()]
        p["position"] = (min(pos, default=0) - 1) if front else (max(pos, default=0) + 1)
    store.write(_dir(pid) / "product.json", p)
