"""Le personnage virtuel qui présente les produits : sa fiche et son portrait de référence.

state/persona.json   : nom, apparence fixe, style d'image, ton
state/persona/ref.jpg : portrait de référence (généré une fois, réutilisé dans toutes les images pour garder
                        le même visage d'une vidéo à l'autre ; à régénérer seulement si tu changes l'apparence)
"""
from pathlib import Path

from boutique import store

FILE = store.STATE / "persona.json"
DIR = store.STATE / "persona"
REF = DIR / "ref.jpg"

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
}


def get():
    p = {**DEFAULT, **store.read(FILE, {})}
    if p["style"] not in STYLES:
        p["style"] = DEFAULT["style"]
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
