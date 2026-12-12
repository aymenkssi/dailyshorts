"""Pages « Boutique » de l'admin (préfixe /boutique) : vidéos produit, produits, personnage, réglages, journal.

Même principe que le reste de l'admin : rien n'est lancé d'ici, on écrit des fiches, des réglages et des
drapeaux que le planificateur de la boutique (conteneur « boutique ») lit chaque minute. La connexion, le jeton
anti-CSRF et les en-têtes de sécurité sont ceux de admin/app.py.
"""
import datetime as dt
import io
import shutil
import zipfile
from pathlib import Path
from typing import List

from fastapi import APIRouter, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, Response

from admin import app as core
from boutique import persona, products, store

router = APIRouter(prefix="/boutique")
MAX_UPLOAD_MB = int(core.os.environ.get("BOUTIQUE_MAX_UPLOAD_MB", 300))
FIELD_NAMES = tuple(products.FIELDS)


def page(request, name, **ctx):
    return core.page(request, f"boutique/{name}", bs=store.get_settings(), **ctx)


def today():
    return dt.datetime.now(core.TZ).date().isoformat()


def check_day(day):
    if not store.valid_day(day):
        raise HTTPException(404)
    return day


def log_tail(n=40):
    try:
        return (store.OUTPUT / "scheduler.log").read_text(errors="replace").splitlines()[-n:]
    except OSError:
        return []


# ---------------- Tableau de bord et vidéos ----------------
@router.get("", response_class=HTMLResponse)
def dashboard(request: Request):
    recent = [store.day_status(d) for d in store.list_days(14)]
    return page(request, "dashboard", d=store.day_status(today()), plans=avatar_info(today()), queue=products.queue()[:5],
                schedule=store.schedule_text(), n_photos=len(persona.photos()),
                ready=products.next_ready(), recent=recent, log=log_tail(), has_ref=bool(persona.reference()),
                tt_connected=(store.STATE / "tiktok_token.json").exists())


CLIP_EXT = (".mp4", ".mov", ".webm", ".m4v")


def avatar_info(day):
    """Plans du personnage (d'après le kit préparé par le pipeline) et clips déjà déposés."""
    out = store.day_dir(day)
    plans = store.read(out / "kit" / "plans.json", [])
    for p in plans:
        p["clip"] = next((f"scene_{p['i']:03d}{e}" for e in CLIP_EXT if (out / "clips" / f"scene_{p['i']:03d}{e}").exists()), "")
    return plans


@router.get("/videos/{day}", response_class=HTMLResponse)
def day_page(request: Request, day: str):
    return page(request, "day", d=store.day_status(check_day(day)), plans=avatar_info(day))


@router.get("/videos/{day}/kit.zip")
def avatar_kit(day: str):
    kit = store.day_dir(check_day(day)) / "kit"
    if not (kit / "plans.json").exists():
        raise HTTPException(404)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(kit.iterdir()):
            if f.is_file() and f.name != "plans.json":
                z.write(f, f.name)
    return Response(buf.getvalue(), media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="kit-avatar-{day}.zip"'})


@router.post("/videos/{day}/clips")
async def avatar_clips(request: Request, day: str):
    check_day(day)
    st = store.day_status(day)
    home = "/boutique" if day == today() else f"/boutique/videos/{day}"
    if st["flags"]["done"] or st["flags"]["running"]:
        return core.back(home, "Impossible maintenant : vidéo déjà envoyée, ou création en cours.")
    plans = {p["i"] for p in avatar_info(day)}
    form = await request.form()
    saved, errors = 0, []
    clips = store.day_dir(day) / "clips"
    for key, f in form.multi_items():
        if not key.startswith("clip_") or not getattr(f, "filename", ""):
            continue
        try:
            i = int(key[5:])
            ext = Path(f.filename).suffix.lower()
            if i not in plans:
                raise ValueError("plan inconnu")
            if ext not in CLIP_EXT:
                raise ValueError("format non accepté (MP4, MOV, WEBM)")
            clips.mkdir(parents=True, exist_ok=True)
            for e in CLIP_EXT:  # un seul clip par plan
                (clips / f"scene_{i:03d}{e}").unlink(missing_ok=True)
            dest, size = clips / f"scene_{i:03d}{ext}", 0
            with open(dest, "wb") as out:
                while chunk := await f.read(1024 * 1024):
                    size += len(chunk)
                    if size > MAX_UPLOAD_MB * 1024 * 1024:
                        out.close()
                        dest.unlink(missing_ok=True)
                        raise ValueError(f"fichier trop lourd (plus de {MAX_UPLOAD_MB} Mo)")
                    out.write(chunk)
            saved += 1
        except ValueError as e:
            errors.append(f"{f.filename} : {e}")
        finally:
            await f.close()
    msg = f"{saved} clip(s) déposé(s)."
    if saved:
        store.set_flag(day, "remix")
        store.set_flag(day, "approved", False)  # la vidéo change : à revoir avant l'envoi
        msg += " Nouveau montage dans la minute (1 à 3 min) ; recharge la page ensuite."
    if errors:
        msg += " Refusé : " + " ; ".join(errors)
    return core.back(home, msg)


@router.post("/videos/{day}/clips/{i}/supprimer")
def avatar_clip_remove(day: str, i: int):
    check_day(day)
    for e in CLIP_EXT:
        (store.day_dir(day) / "clips" / f"scene_{i:03d}{e}").unlink(missing_ok=True)
    store.set_flag(day, "remix")
    store.set_flag(day, "approved", False)
    return core.back("/boutique" if day == today() else f"/boutique/videos/{day}",
                     "Clip retiré : nouveau montage dans la minute.")


@router.get("/media/{day}.mp4")
def media(day: str):
    f = store.day_dir(check_day(day)) / "final.mp4"
    if not f.exists():
        raise HTTPException(404)
    return FileResponse(f, media_type="video/mp4", filename=f"boutique-{day}.mp4")


@router.post("/videos/{day}/{action}")
def day_action(day: str, action: str):
    check_day(day)
    st = store.day_status(day)
    home = "/boutique" if day == today() else f"/boutique/videos/{day}"
    if st["flags"]["running"] and action != "reject":
        return core.back(home, "Création ou envoi en cours : attends la fin.")
    if action == "approve":
        store.set_flag(day, "approved")
        store.set_flag(day, "rejected", False)
        msg = "Vidéo approuvée : elle partira à l'heure prévue."
    elif action == "reject":
        store.set_flag(day, "rejected")
        store.set_flag(day, "approved", False)
        msg = "Vidéo refusée : rien ne sera envoyé aujourd'hui."
    elif action == "publish_now":
        if not store.get_settings()["publish_tiktok"]:
            return core.back(home, "Active d'abord l'envoi TikTok dans Boutique > Réglages.")
        for fl in ("publish_now", "approved"):
            store.set_flag(day, fl)
        for fl in ("failed", "rejected"):
            store.set_flag(day, fl, False)
        msg = "Envoi demandé : le brouillon arrive dans la boîte TikTok de la boutique d'ici quelques minutes."
    elif action == "generate_now":
        for fl in ("gen_tried", "no_product", "failed", "rejected"):
            store.set_flag(day, fl, False)
        store.set_flag(day, "generate_now")
        msg = "Création demandée : elle démarre dans la minute (environ 5 à 15 min)."
    elif action == "redo":
        if st["flags"]["done"]:
            return core.back(home, "Déjà envoyée : impossible de la refaire.")
        pid = st["script"].get("product_id")
        shutil.rmtree(store.day_dir(day), ignore_errors=True)
        if pid and products.get(pid):
            products.set_status(pid, "file", front=True)  # le même produit repasse en tête de file
        store.set_flag(day, "generate_now")
        msg = "Nouvelle vidéo demandée (même produit, nouveau script)."
    else:
        raise HTTPException(404)
    return core.back(home, msg)


# ---------------- Produits ----------------
async def _save_uploads(pid, files):
    saved, errors = 0, []
    for f in files or []:
        if not f or not f.filename:
            continue
        try:
            products.add_media(pid, f.filename, f.file, max_bytes=MAX_UPLOAD_MB * 1024 * 1024)
            saved += 1
        except ValueError as e:
            errors.append(f"{f.filename} : {e}")
        finally:
            await f.close()
    return saved, errors


def _product(pid):
    try:
        p = products.get(pid)
    except ValueError:
        p = None
    if not p:
        raise HTTPException(404)
    return p


@router.get("/produits", response_class=HTMLResponse)
def products_page(request: Request):
    return page(request, "products", items=products.all_products(), form={})


@router.post("/produits/ajouter")
async def product_add(request: Request, files: List[UploadFile] = File(default=[])):
    form = await request.form()
    data = {k: form.get(k, "") for k in FIELD_NAMES}
    try:
        pid = products.add(data)
    except ValueError as e:
        return page(request, "products", items=products.all_products(), form=data, error=str(e))
    saved, errors = await _save_uploads(pid, files)
    msg = f"Produit ajouté avec {saved} média(s)."
    if errors:
        msg += " Refusé : " + " ; ".join(errors)
    if not saved:
        msg += " Ajoute au moins une photo ou une vidéo : sans média, il ne passera pas en vidéo."
    return core.back(f"/boutique/produits/{pid}", msg)


@router.get("/produits/{pid}", response_class=HTMLResponse)
def product_page(request: Request, pid: str):
    return page(request, "product", p=_product(pid), is_video=products.is_video)


@router.post("/produits/{pid}/modifier")
async def product_edit(request: Request, pid: str):
    _product(pid)
    form = await request.form()
    try:
        products.update(pid, {k: form.get(k, "") for k in FIELD_NAMES})
    except ValueError as e:
        return core.back(f"/boutique/produits/{pid}", str(e))
    return core.back(f"/boutique/produits/{pid}", "Fiche enregistrée.")


@router.post("/produits/{pid}/media")
async def product_media_add(pid: str, files: List[UploadFile] = File(default=[])):
    _product(pid)
    saved, errors = await _save_uploads(pid, files)
    return core.back(f"/boutique/produits/{pid}",
                     f"{saved} média(s) ajouté(s)." + (" Refusé : " + " ; ".join(errors) if errors else ""))


@router.get("/produits/{pid}/media/{name}")
def product_media(pid: str, name: str):
    _product(pid)
    try:
        return FileResponse(products.media_path(pid, name))
    except (ValueError, FileNotFoundError):
        raise HTTPException(404)


@router.post("/produits/{pid}/media/{name}/supprimer")
def product_media_remove(pid: str, name: str):
    _product(pid)
    try:
        products.remove_media(pid, name)
    except (ValueError, FileNotFoundError):
        raise HTTPException(404)
    return core.back(f"/boutique/produits/{pid}", "Média supprimé.")


@router.post("/produits/{pid}/{action}")
def product_action(pid: str, action: str):
    _product(pid)
    if action == "supprimer":
        products.remove(pid)
        return core.back("/boutique/produits", "Produit supprimé.")
    if action in ("monter", "descendre"):
        products.move(pid, -1 if action == "monter" else 1)
        return core.back("/boutique/produits")
    if action == "remettre":
        products.set_status(pid, "file")
        return core.back("/boutique/produits", "Produit remis dans la file.")
    raise HTTPException(404)


# ---------------- Personnage ----------------
@router.get("/personnage", response_class=HTMLResponse)
def persona_page(request: Request):
    return page(request, "persona", p=persona.get(), styles=persona.STYLE_LABELS, modes=persona.MODES,
                photos=persona.photos(), has_ref=bool(persona.reference()), pending=(persona.DIR / ".regen").exists(),
                stamp=int(persona.REF.stat().st_mtime) if persona.reference() else 0)


@router.post("/personnage/photos")
async def persona_photos_add(files: List[UploadFile] = File(default=[])):
    saved, errors = [], []
    for f in files or []:
        if not f or not f.filename:
            continue
        try:
            saved.append(persona.add_photo(f.filename, f.file))
        except ValueError as e:
            errors.append(f"{f.filename} : {e}")
        finally:
            await f.close()
    msg = f"{len(saved)} image(s) ajoutée(s)."
    if saved and not persona.reference():
        persona.set_reference_from_photo(saved[0])  # la première image devient le portrait de référence
        msg += " La première est aussi le portrait de référence."
    if errors:
        msg += " Refusé : " + " ; ".join(errors)
    return core.back("/boutique/personnage", msg)


@router.get("/personnage/photos/{name}")
def persona_photo(name: str):
    try:
        return FileResponse(persona.photo_path(name), media_type="image/jpeg")
    except (ValueError, FileNotFoundError):
        raise HTTPException(404)


@router.post("/personnage/photos/{name}/{action}")
def persona_photo_action(name: str, action: str):
    try:
        persona.photo_path(name)
    except (ValueError, FileNotFoundError):
        raise HTTPException(404)
    if action == "reference":
        persona.set_reference_from_photo(name)
        return core.back("/boutique/personnage", "Portrait de référence mis à jour.")
    if action == "supprimer":
        persona.remove_photo(name)
        return core.back("/boutique/personnage", "Image supprimée.")
    raise HTTPException(404)


@router.post("/personnage")
async def persona_save(request: Request):
    form = await request.form()
    before = persona.get()
    try:
        p = persona.save({k: form.get(k, before[k]) for k in ("name", "look", "place", "style", "tone", "mode")})
    except ValueError as e:
        return core.back("/boutique/personnage", str(e))
    changed = p["look"] != before["look"] or p["style"] != before["style"]
    return core.back("/boutique/personnage", "Personnage enregistré." + (
        " Son apparence a changé : clique sur « Nouveau portrait » pour mettre à jour le visage de référence."
        if changed else ""))


@router.post("/personnage/portrait")
def persona_portrait():
    persona.DIR.mkdir(parents=True, exist_ok=True)
    (persona.DIR / ".regen").touch()
    return core.back("/boutique/personnage", "Nouveau portrait demandé : il apparaît ici d'ici une à deux minutes.")


@router.get("/personnage/portrait.jpg")
def persona_image():
    f = persona.DIR / "ref_preview.jpg"
    if not f.exists():
        f = persona.REF
    if not f.exists():
        raise HTTPException(404)
    return FileResponse(f, media_type="image/jpeg")


# ---------------- Réglages et journal ----------------
@router.get("/reglages", response_class=HTMLResponse)
def settings_page(request: Request):
    return page(request, "settings", s=store.get_settings(), voices=store.VOICES.split(","),
                day_names=store.DAY_NAMES, auto_days=store.auto_days(),
                tt_connected=(store.STATE / "tiktok_token.json").exists(),
                tt_ready=core.os.environ.get("TIKTOK_CLIENT_KEY", "") not in ("", "..."))


@router.post("/reglages")
async def settings_save(request: Request):
    form = await request.form()
    values = {k: form.get(k, "") for k, (_, _, kind) in store.SCHEMA.items() if kind not in ("bool", "days")}
    values["auto_days"] = form.getlist("auto_days")  # cases à cocher des jours ; aucune = à la demande
    values.update({k: k in form for k, (_, _, kind) in store.SCHEMA.items() if kind == "bool"})
    try:
        store.save_settings(values)
    except ValueError as e:
        return core.back("/boutique/reglages", f"Non enregistré : {e}")
    return core.back("/boutique/reglages", "Réglages enregistrés.")


@router.post("/tiktok/deconnecter")
def tiktok_disconnect():
    (store.STATE / "tiktok_token.json").unlink(missing_ok=True)
    return core.back("/boutique/reglages", "Compte TikTok de la boutique déconnecté.")


@router.get("/journal", response_class=HTMLResponse)
def journal(request: Request):
    return page(request, "journal", log=log_tail(400))
