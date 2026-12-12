"""Boutique : crée (et envoie en brouillon sur TikTok) la vidéo produit du jour, présentée par le personnage virtuel.

Usage (depuis la racine du dépôt) :
  python -m boutique.main                     # crée + envoie le brouillon (date du jour)
  python -m boutique.main --no-publish        # crée seulement (le planificateur fait ainsi, puis envoie à l'heure prévue)
  python -m boutique.main --date 2026-12-14   # reprend un jour donné (les étapes déjà faites sont sautées)
  python -m boutique.main --persona           # (re)génère le portrait de référence du personnage

Étapes : script (fiche produit -> IA -> contrôle des règles) -> voix off française -> images du personnage
-> tes photos et vidéos du produit mises au format -> montage avec sous-titres et mention « Image virtuelle »
-> brouillon TikTok.
"""
import argparse
import datetime as dt
import fcntl
import json
import os
import shutil
import sys
import traceback
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")
sys.path.insert(0, str(ROOT))

from boutique import editing, persona, products, script as scripts, store, voice as tts  # noqa: E402
from shorts import media_gen  # noqa: E402  (images : le même générateur que la chaîne d'histoires)

store.apply_env()  # choix de Claude enregistré dans l'admin (Boutique > Réglages)
IMAGE_SIZE = (1088, 1920)  # images du personnage, format vertical natif de FLUX.2


def write_script(out):
    """Choisit le produit du jour, copie ses médias dans le dossier du jour et écrit le script.
    Renvoie le script, ou None s'il n'y a aucun produit prêt dans la file."""
    product = products.next_ready()
    if not product:
        return None
    print(f"Produit du jour : {product['name']} ({len(product['media'])} média(s))")
    p = persona.get()
    sc = scripts.write(product, p, seconds=store.get_settings()["video_seconds"])
    media_dir = out / "media"
    media_dir.mkdir(parents=True, exist_ok=True)
    for name in product["media"]:  # copie : la vidéo reste refaisable même si le produit est supprimé ensuite
        shutil.copy(products.media_path(product["id"], name), media_dir / name)
    sc.update(product_id=product["id"], product_name=product["name"], media=product["media"],
              persona=p["name"], caption_full=scripts.full_caption(sc, store.get_settings()["disclosure"]))
    (out / "script.json").write_text(json.dumps(sc, indent=2, ensure_ascii=False))
    products.set_status(product["id"], "utilisé", out.name)
    return sc


def persona_images(sc, out):
    """Une image par plan du personnage. Renvoie ({plan: image}, {plans sans parallaxe}).
    Mode « photos » (par défaut si tu as déposé des images) : tes images, tour à tour, donc exactement le même
    visage dans toutes les vidéos. Mode « ia » : images générées avec le portrait de référence."""
    p = persona.get()
    idx = [i for i, s in enumerate(sc["scenes"]) if s["type"] == "persona"]
    own = persona.photos()
    if p["mode"] == "photos" and own:
        import random
        order = own[:]
        random.Random(out.name).shuffle(order)  # ordre différent d'une vidéo à l'autre, stable pour une relance
        d = out / "persona"
        d.mkdir(parents=True, exist_ok=True)
        images, flat = {}, set()
        from PIL import Image
        for k, i in enumerate(idx):
            dest = d / f"scene_{i:03d}.jpg"
            src = persona.photo_path(order[k % len(order)])
            w, h = Image.open(src).size
            vertical = h / w >= 1.2
            if not dest.exists():
                if vertical:  # image verticale : plein cadre, zoom/pan normal
                    shutil.copy(src, dest)
                else:         # paysage ou carré : recadrée en 4:5 autour du centre (le personnage, plus grand),
                    # posée sur un fond flou ; pas de recadrage plein écran, qui agrandirait l'image 3×
                    editing.fit_on_blur(src, dest, editing.SHOP, margin=0, crop_ratio=4 / 5)
            if not vertical:
                flat.add(i)
            images[i] = dest
        print(f"  {len(idx)} plan(s) avec tes images du personnage ({len(own)} disponible(s))")
        return images, flat
    ref = persona.reference() or persona.make_reference()
    prompts = [persona.scene_prompt(p, sc["scenes"][i]["shot"], with_ref=bool(ref)) for i in idx]
    plain = [persona.scene_prompt(p, sc["scenes"][i]["shot"], with_ref=False) for i in idx]
    refs = [[ref] if ref else [] for _ in idx]
    paths = media_gen.generate_images(prompts, out / "persona", IMAGE_SIZE, refs=refs, plain=plain)
    return dict(zip(idx, paths)), set()


def produce(sc, out):
    """Voix, images, plans produit et montage ; renvoie le chemin de la vidéo finale."""
    final = out / "final.mp4"
    if final.exists():
        return final
    scenes = sc["scenes"]
    L = editing.SHOP
    print(f"{sc['title']} — {len(scenes)} plans")
    print("voix off…")
    s = store.get_settings()
    narration = " ".join(sc_["narration"].strip() for sc_ in scenes)
    voice, words = tts.synthesize_voice(narration, out, voice=s["kokoro_voice"], speed=s["kokoro_speed"])
    timings, _ = editing.scene_timings(scenes, words, editing.media_duration(voice))
    print("images du personnage…")
    sources, flat = persona_images(sc, out)
    print("plans du produit…")
    shots = out / "shots"
    shots.mkdir(exist_ok=True)
    for i, scene in enumerate(scenes):
        if scene["type"] != "product":
            continue
        name = sc["media"][scene["media"]]
        src = out / "media" / name
        if editing.is_video(name):
            dest = shots / f"{i:03d}.mp4"
            if not dest.exists():
                editing.fit_clip(src, timings[i][1] - timings[i][0] + editing.XFADE, dest, L)
        else:
            dest = shots / f"{i:03d}.jpg"
            if not dest.exists():
                editing.fit_on_blur(src, dest, L)
            flat.add(i)
        sources[i] = dest
    images = [sources[i] for i in range(len(scenes))]
    print("montage…")
    final = editing.assemble(scenes, images, voice, words, out, music_dir=ROOT / "assets" / "music",
                             music_volume=s["music_volume"], layout=L,
                             particles=False, parallax=s["parallax"], flat=flat,
                             disclosure=s["disclosure"], cta_text=s["cta_text"] or None)
    print(f"vidéo : {final} ({editing.media_duration(final):.0f} s)")
    return final


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default=dt.date.today().isoformat())
    ap.add_argument("--no-publish", action="store_true")
    ap.add_argument("--persona", action="store_true", help="(re)générer le portrait de référence du personnage")
    args = ap.parse_args()

    if args.persona:
        sys.exit(0 if persona.make_reference(force=True) else 1)

    out = store.day_dir(args.date)
    out.mkdir(parents=True, exist_ok=True)
    lock = open(out / ".lock", "w")  # un seul passage à la fois pour une même journée
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        print(f"Boutique : un autre passage est déjà en cours pour le {args.date}.")
        sys.exit(3)

    # 1. Script
    script_file = out / "script.json"
    if script_file.exists():
        sc = json.loads(script_file.read_text())
    else:
        print("Script…")
        sc = write_script(out)
        if sc is None:
            store.set_flag(args.date, "no_product")
            print("Aucun produit prêt dans la file (il faut une fiche ET au moins une photo ou vidéo) : "
                  "pas de vidéo aujourd'hui. Ajoute un produit dans l'admin : Boutique > Produits.")
            sys.exit(0)
        store.set_flag(args.date, "no_product", False)

    # 2. Vidéo
    try:
        final = produce(sc, out)
    except Exception as e:  # noqa: BLE001
        traceback.print_exc()
        print(f"ÉCHEC de la création : {e}")
        sys.exit(1)
    if args.no_publish:
        sys.exit(0)

    # 3. Brouillon TikTok
    results_file = out / "published.json"
    results = store.read(results_file, {})
    if not store.get_settings()["publish_tiktok"]:
        print("Envoi TikTok désactivé (Boutique > Réglages) : télécharge la vidéo depuis l'admin.")
        sys.exit(0)
    if str(results.get("tiktok", "")).startswith("OK"):
        print("Déjà envoyée sur TikTok.")
        sys.exit(0)
    from boutique import tiktok
    try:
        results["tiktok"] = "OK " + tiktok.send_draft(final)
        code = 0
    except Exception as e:  # noqa: BLE001
        traceback.print_exc()
        results["tiktok"] = f"ERREUR {e}"
        code = 1
    print(f"tiktok : {results['tiktok']}")
    store.write(results_file, results)
    if code == 0:
        store.set_flag(args.date, "failed", False)
        store.set_flag(args.date, "done")
    sys.exit(code)


if __name__ == "__main__":
    main()
