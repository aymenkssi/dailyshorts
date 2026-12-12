import hashlib
import importlib
import io
import re

import pytest

PW = "un-mot-de-passe-solide"


@pytest.fixture
def client(tmp_state, monkeypatch):
    salt = b"0123456789abcdef"
    digest = hashlib.scrypt(PW.encode(), salt=salt, n=2 ** 14, r=8, p=1, dklen=32)
    monkeypatch.setenv("ADMIN_PASSWORD_HASH", f"scrypt${salt.hex()}${digest.hex()}")
    monkeypatch.setenv("SESSION_SECRET", "s" * 64)
    monkeypatch.setenv("INSECURE_COOKIE", "1")
    from fastapi.testclient import TestClient

    import admin.app as appmod
    importlib.reload(appmod)
    c = TestClient(appmod.app)
    r = c.post("/login", data={"password": PW, "next": "/"}, follow_redirects=False)
    assert r.status_code == 303
    return c


def csrf(c, path="/boutique"):
    return re.search(r'name="csrf" value="([0-9a-f]+)"', c.get(path).text).group(1)


def test_login_required(tmp_state):
    from fastapi.testclient import TestClient

    import admin.app as appmod
    r = TestClient(appmod.app).get("/boutique/produits", follow_redirects=False)
    assert r.status_code == 303 and "/login" in r.headers["location"]


def test_wrong_password(client):
    client.cookies.clear()
    assert client.post("/login", data={"password": "faux"}, follow_redirects=False).status_code == 401


def test_csrf_required(client):
    assert client.post("/boutique/reglages", data={"generate_at": "07:00"}).status_code == 403
    assert client.post("/boutique/produits/ajouter", data={"name": "x"}).status_code == 403


def test_product_flow(client):
    from boutique import products
    tok = csrf(client, "/boutique/produits")
    r = client.post(f"/boutique/produits/ajouter?csrf={tok}",
                    data={"name": "Gourde isotherme", "facts": "Gourde inox 500 ml, garde le froid 24 h."},
                    files=[("files", ("deballage.jpg", io.BytesIO(b"jpgdata"), "image/jpeg")),
                           ("files", ("demo.mp4", io.BytesIO(b"mp4data"), "video/mp4")),
                           ("files", ("script.sh", io.BytesIO(b"rm -rf"), "text/plain"))])
    assert r.status_code == 200 and "2 média(s)" in r.text and "Refusé" in r.text
    p = products.queue()[0]
    assert len(p["media"]) == 2
    page = client.get(f"/boutique/produits/{p['id']}")
    assert "Gourde isotherme" in page.text
    assert client.get(f"/boutique/produits/{p['id']}/media/{p['media'][0]}").content in (b"jpgdata", b"mp4data")
    assert client.get(f"/boutique/produits/{p['id']}/media/..%2Fproduct.json").status_code == 404
    r = client.post(f"/boutique/produits/{p['id']}/supprimer", data={"csrf": tok})
    assert r.status_code == 200 and products.queue() == []


def test_persona_and_settings(client):
    from boutique import persona, store
    tok = csrf(client, "/boutique/personnage")
    client.post("/boutique/personnage", data={"csrf": tok, "name": "Maya", "look": "young woman, red scarf", "place": "kitchen",
                                     "style": "illustration", "tone": "drôle"})
    assert persona.get()["name"] == "Maya" and persona.get()["style"] == "illustration"
    client.post("/boutique/personnage/portrait", data={"csrf": tok})
    assert (persona.DIR / ".regen").exists()
    r = client.post("/boutique/reglages", data={"csrf": tok, "generate_at": "07:30", "publish_at": "13:00", "video_seconds": "25",
                                       "disclosure": "Publicité", "cta_text": "", "kokoro_voice": "ff_siwis",
                                       "kokoro_speed": "1.0", "music_volume": "0.05", "claude_model": "sonnet",
                                       "publish_tiktok": "on", "auto_days": ["0", "3"]})
    assert "Réglages enregistrés" in r.text
    s = store.get_settings()
    assert s["generate_at"] == "07:30" and s["publish_tiktok"] and not s["require_approval"]
    assert s["auto_days"] == "0,3"
    assert s["disclosure"].startswith("Image virtuelle")  # la mention obligatoire est remise en tête
    r = client.post("/boutique/reglages", data={"csrf": tok, "generate_at": "25:00"})
    assert "Non enregistré" in r.text


def test_day_actions(client):
    from boutique import store
    tok = csrf(client)
    day = "2026-12-12"
    client.post(f"/boutique/videos/{day}/generate_now", data={"csrf": tok})
    assert store.has_flag(day, "generate_now")
    client.post(f"/boutique/videos/{day}/reject", data={"csrf": tok})
    assert store.day_status(day)["state"] == "refusée"
    assert client.post("/boutique/videos/not-a-day/approve", data={"csrf": tok}).status_code == 404
    assert client.get("/boutique").status_code == 200 and client.get("/boutique/journal").status_code == 200


def test_existing_pages_still_work(client):
    for path in ("/", "/videos", "/sujets", "/reglages", "/journal"):
        r = client.get(path)
        assert r.status_code == 200, path
        assert 'href="/boutique"' in r.text  # l'onglet Boutique est dans le menu
    assert client.get("/une-page-inconnue").status_code == 404  # la route attrape-tout n'avale pas /boutique
    assert "Boutique" in client.get("/boutique").text


def test_tiktok_connect_for_boutique_uses_separate_token(client, monkeypatch, tmp_state):
    import admin.app as appmod
    from boutique import store
    monkeypatch.setenv("TIKTOK_CLIENT_KEY", "ck")
    monkeypatch.setenv("TIKTOK_CLIENT_SECRET", "cs")
    r = client.get("/tiktok/connect?target=boutique", follow_redirects=False)
    assert r.status_code == 303 and "tiktok.com" in r.headers["location"]
    assert appmod.tiktok_token_file("boutique") == store.STATE / "tiktok_token.json"
    assert appmod.tiktok_token_file("") == appmod.TT_TOKEN


def test_persona_photo_upload(client):
    from PIL import Image

    from boutique import persona
    tok = csrf(client, "/boutique/personnage")
    buf = io.BytesIO()
    Image.new("RGB", (1200, 655), (200, 160, 140)).save(buf, "JPEG")
    r = client.post(f"/boutique/personnage/photos?csrf={tok}",
                    files=[("files", ("lina.jpg", io.BytesIO(buf.getvalue()), "image/jpeg"))])
    assert "1 image(s) ajoutée(s)" in r.text and "portrait de référence" in r.text
    name = persona.photos()[0]
    assert persona.reference() is not None
    assert client.get(f"/boutique/personnage/photos/{name}").status_code == 200
    assert client.get("/boutique/personnage/portrait.jpg").status_code == 200
    client.post(f"/boutique/personnage/photos/{name}/supprimer", data={"csrf": tok})
    assert persona.photos() == []


def test_video_page_kit_and_clips(client, tmp_state):
    """Page d'une vidéo terminée : boutons, kit à télécharger, dépôt d'un clip par plan."""
    import json
    import zipfile

    from boutique import store
    day = "2026-12-12"
    out = store.day_dir(day)
    (out / "kit").mkdir(parents=True)
    (out / "final.mp4").write_bytes(b"x")
    (out / "script.json").write_text(json.dumps({"title": "t", "product_name": "Lampe", "persona": "Lina",
        "caption_full": "Légende", "media": ["a.jpg"], "scenes": [
            {"type": "persona", "narration": "Bonjour", "shot": "x"}, {"type": "product", "narration": "Voici", "media": 0}]}))
    (out / "kit" / "plans.json").write_text(json.dumps([{"i": 0, "n": 1, "narration": "Bonjour", "duration": 1.2}]))
    (out / "kit" / "plan_01_audio.mp3").write_bytes(b"mp3")
    (out / "kit" / "LISEZMOI.txt").write_text("mode d'emploi")
    r = client.get(f"/boutique/videos/{day}")
    assert r.status_code == 200 and "Approuver" in r.text and "Avatar parlant" in r.text
    z = zipfile.ZipFile(io.BytesIO(client.get(f"/boutique/videos/{day}/kit.zip").content))
    assert sorted(z.namelist()) == ["LISEZMOI.txt", "plan_01_audio.mp3"]
    tok = csrf(client, f"/boutique/videos/{day}")
    r = client.post(f"/boutique/videos/{day}/clips?csrf={tok}",
                    files=[("clip_0", ("lina.mp4", io.BytesIO(b"mp4"), "video/mp4")),
                           ("clip_5", ("x.mp4", io.BytesIO(b"mp4"), "video/mp4"))])
    assert "1 clip(s) déposé(s)" in r.text and "plan inconnu" in r.text
    assert (out / "clips" / "scene_000.mp4").exists() and store.has_flag(day, "remix")
    assert "clip déposé" in client.get(f"/boutique/videos/{day}").text
    client.post(f"/boutique/videos/{day}/clips/0/supprimer", data={"csrf": tok})
    assert not (out / "clips" / "scene_000.mp4").exists()
