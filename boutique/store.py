"""Boutique : état partagé entre son pipeline, son planificateur et l'interface d'administration.

Tout est dans des fichiers JSON de state/ et des fichiers-drapeaux dans output/<jour>/ :
aucune base de données, pour que l'image de l'admin reste légère.
"""
import json
import os
import re
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# à part de la chaîne d'histoires : state/boutique/ et output/boutique/
STATE = ROOT / "state" / "boutique"
OUTPUT = ROOT / "output" / "boutique"
SETTINGS_FILE = STATE / "settings.json"
DAY_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
TIME_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")

VOICES = "ff_siwis,af_heart,af_bella,af_nicole,af_sarah,af_sky,bf_emma,bf_isabella"

# clé -> (variable d'environnement, valeur par défaut, type). Préfixe BOUTIQUE_ : le .env est partagé avec
# la chaîne d'histoires, dont les GENERATE_AT, KOKORO_VOICE… ne doivent pas s'appliquer ici.
SCHEMA = {
    # jours de création automatique (0 = lundi … 6 = dimanche) ; vide = à la demande seulement
    "auto_days": ("BOUTIQUE_AUTO_DAYS", "", "days"),
    "generate_at": ("BOUTIQUE_GENERATE_AT", "06:00", "time"),
    "publish_at": ("BOUTIQUE_PUBLISH_AT", "12:00", "time"),
    "require_approval": ("BOUTIQUE_REQUIRE_APPROVAL", True, "bool"),
    "publish_tiktok": ("BOUTIQUE_PUBLISH_TIKTOK", False, "bool"),
    "video_seconds": ("BOUTIQUE_VIDEO_SECONDS", 30, "int"),
    "disclosure": ("BOUTIQUE_DISCLOSURE_TEXT", "Image virtuelle · Collaboration commerciale", "text"),
    "cta_text": ("BOUTIQUE_CTA_TEXT", "Le lien est dans la vidéo", "text"),
    "use_claude": ("BOUTIQUE_USE_CLAUDE", True, "bool"),
    "claude_model": ("BOUTIQUE_CLAUDE_MODEL", "sonnet", "choice:sonnet,opus"),
    "kokoro_voice": ("BOUTIQUE_KOKORO_VOICE", "ff_siwis", "choice:" + VOICES),
    "kokoro_speed": ("BOUTIQUE_KOKORO_SPEED", 1.0, "float"),
    "music_volume": ("BOUTIQUE_MUSIC_VOLUME", 0.08, "float"),
    "parallax": ("BOUTIQUE_PARALLAX", True, "bool"),
}
LIMITS = {"video_seconds": (15, 60), "music_volume": (0.0, 1.0), "kokoro_speed": (0.7, 1.4)}


def read(path, default):
    try:
        return json.loads(Path(path).read_text())
    except (OSError, ValueError):
        return default


def write(path, data):
    """Écriture atomique : jamais de fichier à moitié écrit si deux processus se croisent."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".")
    with os.fdopen(fd, "w") as f:
        json.dump(data, f, indent=1, ensure_ascii=False)
    os.replace(tmp, path)


def _coerce(key, value):
    kind = SCHEMA[key][2]
    if kind == "bool":
        return value if isinstance(value, bool) else str(value).strip().lower() in ("1", "true", "yes", "on")
    if kind == "int":
        v = int(float(value))
    elif kind == "float":
        v = float(value)
    elif kind == "days":
        items = value if isinstance(value, (list, tuple)) else str(value).replace(" ", "").split(",")
        days = sorted({int(x) for x in items if str(x).strip() != ""})
        if any(not 0 <= d <= 6 for d in days):
            raise ValueError(f"{key} : jour invalide")
        return ",".join(map(str, days))
    elif kind == "time":
        v = str(value).strip()
        if not TIME_RE.match(v):
            raise ValueError(f"{key} : heure invalide (format HH:MM)")
        return v
    elif kind.startswith("choice:"):
        v = str(value).strip()
        if v not in kind[7:].split(","):
            raise ValueError(f"{key} : valeur non autorisée")
        return v
    else:
        return " ".join(str(value).split())[:120]
    lo, hi = LIMITS.get(key, (None, None))
    if lo is not None and not lo <= v <= hi:
        raise ValueError(f"{key} : doit être entre {lo} et {hi}")
    return v


def get_settings():
    """Valeurs du .env (ou par défaut), remplacées par celles enregistrées depuis l'admin."""
    saved = read(SETTINGS_FILE, {})
    out = {}
    for key, (env, default, _) in SCHEMA.items():
        try:
            out[key] = _coerce(key, saved.get(key, os.environ.get(env, default)))
        except (ValueError, TypeError):
            out[key] = default
    if not out["disclosure"].lower().startswith("image virtuelle"):
        # la mention « Image virtuelle » est obligatoire en France (loi du 9 juin 2023) : elle reste en tête
        out["disclosure"] = ("Image virtuelle · " + out["disclosure"]).strip(" ·")
    return out


DAY_NAMES = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]


def auto_days(s=None):
    """Jours de création automatique (liste d'entiers, 0 = lundi) ; vide = à la demande."""
    s = s or get_settings()
    return [int(d) for d in s["auto_days"].split(",") if d != ""]


def schedule_text(s=None):
    s = s or get_settings()
    days = auto_days(s)
    if not days:
        return "à la demande"
    names = "tous les jours" if len(days) == 7 else ", ".join(DAY_NAMES[d] for d in days)
    return f"{names} à {s['generate_at']}"


def save_settings(values):
    """Valide et enregistre ; lève ValueError avec un message lisible si une valeur est refusée."""
    current = read(SETTINGS_FILE, {})
    for key, value in values.items():
        if key in SCHEMA:
            current[key] = _coerce(key, value)
    write(SETTINGS_FILE, current)
    return get_settings()


def apply_env():
    """Dans le processus de la boutique seulement : choix de Claude pour les scripts (lu par shorts.script_writer)."""
    s = get_settings()
    os.environ["USE_CLAUDE"] = "true" if s["use_claude"] else "false"
    os.environ["CLAUDE_MODEL"] = s["claude_model"]


# ---------- État d'une journée ----------
FLAGS = ("approved", "rejected", "publish_now", "generate_now", "remix", "done", "failed", "running", "gen_tried", "no_product")


def valid_day(day):
    return bool(DAY_RE.match(str(day)))


def day_dir(day):
    if not valid_day(day):
        raise ValueError("date invalide")
    return OUTPUT / day


def has_flag(day, name):
    return (day_dir(day) / f".{name}").exists()


def set_flag(day, name, on=True):
    f = day_dir(day) / f".{name}"
    if on:
        f.parent.mkdir(parents=True, exist_ok=True)
        f.touch()
    else:
        f.unlink(missing_ok=True)


def day_status(day):
    """Résumé d'une journée pour l'admin et le planificateur."""
    d = day_dir(day)
    flags = {n: (d / f".{n}").exists() for n in FLAGS}
    video = (d / "final.mp4").exists()
    script = read(d / "script.json", {})
    published = read(d / "published.json", {})
    if flags["done"]:
        state = "envoyée"
    elif flags["rejected"]:
        state = "refusée"
    elif flags["failed"]:
        state = "échec"
    elif flags["running"]:
        state = "en cours"
    elif video:
        state = "approuvée" if flags["approved"] else "prête"
    elif flags["no_product"]:
        state = "aucun produit"
    elif flags["gen_tried"]:
        state = "création échouée"
    else:
        state = "à créer"
    return {"day": day, "state": state, "flags": flags, "video": video, "script": script,
            "published": published, "title": script.get("title", ""),
            "product": script.get("product_name", "")}


def list_days(limit=60):
    if not OUTPUT.exists():
        return []
    days = sorted((p.name for p in OUTPUT.iterdir() if p.is_dir() and valid_day(p.name)), reverse=True)
    return days[:limit]
