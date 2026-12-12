"""Le personnage virtuel qui présente les produits : sa fiche et son portrait de référence.

state/boutique/persona.json      : nom, apparence fixe, style d'image, ton, mode des images
state/boutique/persona/ref.jpg   : portrait de référence (ton image déposée dans l'admin, ou généré une fois)
state/boutique/persona/photos/   : tes images du personnage, utilisées telles quelles dans les vidéos (mode
                                   « photos ») : le visage est alors exactement le même dans toutes les vidéos
"""
from pathlib import Path

from boutique import store

FILE = store.STATE / "persona.json"
DIR = store.STATE / "persona"
REF = DIR / "ref.jpg"
PHOTO_EXT = {".jpg", ".jpeg", ".png", ".webp"}
MODES = {"photos": "Mes images (visage identique dans toutes les vidéos)",
         "ia": "Images générées par l'IA à partir du portrait (plus de variété, visage proche)"}

STYLES = {
    # style : description envoyée au générateur d'images. Les styles non photo font tout de suite comprendre
    # qu'il s'agit d'un personnage virtuel.
    "3d": ("stylized 3D animated character, high-end animated feature film look, soft global illumination, "
           "expressive eyes, clean shapes"),
    "illustration": ("modern 2D digital illustration, clean line art, soft cel shading, warm friendly colors"),
    "photo": ("photorealistic portrait photography, natural light, 50mm lens, shallow depth of field"),
}
STYLE_LABELS = {"3d": "3D animé (recommandé)", "illustration": "Illustration 2D", "photo": "Photo réaliste"}
COMMON = "{framing}, sharp focus, high detail, no text, no letters, no watermark, no logo"

DEFAULT = {
    "name": "Lina",
    "look": ("young woman in her late twenties, warm brown eyes, shoulder-length wavy dark brown hair, "
             "friendly smile, light makeup, cream knit sweater, small gold hoop earrings"),
    "place": "bright modern apartment living room with plants and soft daylight",
    "style": "3d",
    "tone": "enthousiaste mais honnête, phrases courtes, tutoiement, comme une amie qui donne un bon plan",
    "mode": "photos",
}


def get():
    p = {**DEFAULT, **store.read(FILE, {})}
    if p["style"] not in STYLES:
        p["style"] = DEFAULT["style"]
    if p.get("mode") not in MODES:
        p["mode"] = DEFAULT["mode"]
    return p


def save(data):
    p = get()
    for k, n in (("name", 40), ("look", 600), ("place", 300), ("tone", 300)):
        if k in data:
            v = " ".join(str(data[k]).split())[:n]
            if not v:
                raise ValueError(f"Le champ « {k} » ne peut pas être vide")
            p[k] = v
    if data.get("style") in STYLES:
        p["style"] = data["style"]
    if data.get("mode") in MODES:
        p["mode"] = data["mode"]
    store.write(FILE, p)
    return p


def style_text(p, framing="vertical 9:16 composition"):
    return STYLES[p["style"]] + ", " + COMMON.format(framing=framing)


def portrait_prompt(p):
    return (f"Character reference portrait of a fictional virtual presenter: {p['look']}. Head and shoulders, "
            f"facing the viewer, gentle smile, plain soft neutral background. " + style_text(p, "centered square composition"))


def scene_prompt(p, shot, with_ref=True):
    """Prompt d'un plan du personnage. Le produit n'est JAMAIS dessiné par l'IA : il n'apparaît que dans
    tes vraies photos et vidéos, pour ne pas montrer un objet différent de celui qui est vendu."""
    who = (f"the woman looks exactly like the character in image 0 (same face, hair and clothes; use that image "
           f"only for her appearance): {p['look']}") if with_ref else f"a woman: {p['look']}"
    return (f"{shot.strip().rstrip('.')}. {who}. Setting: {p['place']}. She is talking to the camera like a "
            f"content creator, empty hands or natural gestures, no product, no packaging, no phone screen. "
            + style_text(p))


def make_reference(force=False):
    """Génère (ou régénère) le portrait de référence avec Cloudflare FLUX.2. Renvoie son chemin, ou None
    sans Cloudflare (les images se font alors sans référence et le visage peut varier)."""
    import os

    from PIL import Image

    from shorts import media_gen
    if REF.exists() and not force:
        return REF
    if not (os.environ.get("CF_ACCOUNT_ID") and os.environ.get("CF_API_TOKEN")):
        print("  pas de Cloudflare : portrait de référence impossible, le visage pourra varier")
        return None
    DIR.mkdir(parents=True, exist_ok=True)
    raw = DIR / "ref_full.png"
    raw.write_bytes(media_gen._retry(lambda: media_gen._cf_image(portrait_prompt(get()), 77, (1024, 1024)),
                                     tries=2, wait=5))
    # FLUX.2 klein exige des images de référence de moins de 512×512
    Image.open(raw).convert("RGB").resize((496, 496), Image.LANCZOS).save(REF, quality=92)
    Image.open(raw).convert("RGB").save(DIR / "ref_preview.jpg", quality=90)
    print(f"  portrait de référence enregistré : {REF}")
    return REF


def reference():
    return REF if Path(REF).exists() else None


# ---------- Tes images du personnage ----------
def photos_dir():
    return DIR / "photos"


def photos():
    d = photos_dir()
    if not d.exists():
        return []
    return sorted(f.name for f in d.iterdir() if f.suffix.lower() in PHOTO_EXT and not f.name.startswith("."))


def photo_path(name):
    if "/" in name or "\\" in name or name.startswith("."):
        raise ValueError("nom de fichier invalide")
    f = photos_dir() / name
    if not f.is_file():
        raise FileNotFoundError(name)
    return f


def _load(fileobj, max_bytes):
    from PIL import Image, ImageOps
    data = fileobj.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise ValueError(f"image trop lourde (plus de {max_bytes // 1024 // 1024} Mo)")
    import io
    try:
        im = ImageOps.exif_transpose(Image.open(io.BytesIO(data))).convert("RGB")
    except Exception:  # noqa: BLE001
        raise ValueError("ce fichier n'est pas une image lisible (JPG, PNG ou WEBP)")
    if min(im.size) < 400:
        raise ValueError("image trop petite (400 px minimum de côté)")
    return im


def add_photo(filename, fileobj, max_bytes=25 * 1024 * 1024):
    """Ajoute une image du personnage (réenregistrée en JPEG, 2 000 px au plus : aucune donnée cachée gardée)."""
    from pathlib import Path as _P
    if _P(filename or "").suffix.lower() not in PHOTO_EXT:
        raise ValueError("format non accepté : JPG, PNG ou WEBP")
    im = _load(fileobj, max_bytes)
    im.thumbnail((2000, 2000))
    d = photos_dir()
    d.mkdir(parents=True, exist_ok=True)
    n = len(photos()) + 1
    while (d / f"{n:02d}.jpg").exists():
        n += 1
    dest = d / f"{n:02d}.jpg"
    im.save(dest, quality=93)
    return dest.name


def remove_photo(name):
    photo_path(name).unlink()


def set_reference_from_photo(name):
    """Fait d'une de tes images le portrait de référence (aperçu entier + carré autour du visage pour FLUX.2)."""
    from PIL import Image
    im = Image.open(photo_path(name)).convert("RGB")
    DIR.mkdir(parents=True, exist_ok=True)
    im.save(DIR / "ref_preview.jpg", quality=92)
    w, h = im.size
    side = min(w, h)
    # le visage est en général dans le haut et au centre de l'image : carré centré horizontalement, calé en haut
    # (en paysage), ou un peu sous le haut (en portrait)
    left = (w - side) // 2
    top = 0 if w >= h else min(h - side, int(h * 0.05))
    im.crop((left, top, left + side, top + side)).resize((496, 496), Image.LANCZOS).save(REF, quality=92)
    p = get()
    p["ref_photo"] = name
    store.write(FILE, p)
    return REF
