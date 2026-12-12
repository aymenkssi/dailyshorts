"""main.py de bout en bout, l'IA (texte, voix, images) étant remplacée par des fichiers locaux."""
import io
import json
import subprocess

import pytest
from PIL import Image

pytestmark = pytest.mark.skipif(subprocess.call(["which", "ffmpeg"], stdout=subprocess.DEVNULL) != 0,
                                reason="ffmpeg absent")


def test_main_produces_video(tmp_state, monkeypatch):
    from boutique import main
    from boutique import voice as media_gen
    from shorts import media_gen as images
    from boutique import products, script, store

    pid = products.add({"name": "Lampe pliante", "facts": "Lampe LED pliable, 3 intensités, recharge USB-C."})
    buf = io.BytesIO()
    Image.new("RGB", (900, 1200), (200, 60, 60)).save(buf, "JPEG")
    buf.seek(0)
    products.add_media(pid, "photo.jpg", buf)
    clip = tmp_state / "demo.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=720x1280:rate=30",
                    "-t", "1", "-pix_fmt", "yuv420p", str(clip)], check=True)
    with open(clip, "rb") as fh:
        products.add_media(pid, "demo.mp4", fh)

    sc = {"title": "Lampe", "caption": "Une lampe qui se plie.", "hashtags": ["lampe"], "scenes": [
        {"type": "persona", "narration": "Tu cherches une lampe pratique ?", "shot": "medium shot"},
        {"type": "product", "narration": "Celle-ci se plie en deux.", "media": 1},
        {"type": "product", "narration": "Trois intensités, recharge USB-C.", "media": 0},
        {"type": "persona", "narration": "Le lien est dans la vidéo.", "shot": "close-up"}]}
    monkeypatch.setattr(script, "write", lambda product, p, seconds=30: json.loads(json.dumps(sc)))

    def fake_voice(text, out_dir, voice=None, speed=1.0):
        wav = out_dir / "voice.wav"
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "sine=f=200:sample_rate=24000",
                        "-t", "5", str(wav)], check=True)
        return wav, media_gen.estimate_word_times(text, 0.2, 4.6)

    def fake_images(prompts, out_dir, size, refs=None, plain=None, spare=()):
        assert all("no product" in p for p in prompts)  # le produit n'est jamais dessiné par l'IA
        out_dir.mkdir(parents=True, exist_ok=True)
        paths = []
        for i, _ in enumerate(prompts):
            p = out_dir / f"scene_{i:03d}.jpg"
            Image.new("RGB", size, (90, 90, 160)).save(p)
            paths.append(p)
        return paths

    monkeypatch.setattr(media_gen, "synthesize_voice", fake_voice)
    monkeypatch.setattr(images, "generate_images", fake_images)
    monkeypatch.delenv("CF_ACCOUNT_ID", raising=False)
    store.save_settings({"parallax": False})
    monkeypatch.setattr("sys.argv", ["boutique.main", "--date", "2026-12-12", "--no-publish"])
    with pytest.raises(SystemExit) as e:
        main.main()
    assert e.value.code == 0
    st = store.day_status("2026-12-12")
    assert st["video"] and st["state"] == "prête"
    assert st["script"]["product_name"] == "Lampe pliante"
    assert "Image virtuelle" in st["script"]["caption_full"]
    assert products.get(pid)["status"] == "utilisé"
    # kit pour l'avatar parlant : image + extrait de voix de chaque plan du personnage
    out = store.day_dir("2026-12-12")
    plans = json.loads((out / "kit" / "plans.json").read_text())
    assert [p["i"] for p in plans] == [0, 3]
    for p in plans:
        assert (out / "kit" / f"plan_{p['n']:02d}_audio.mp3").stat().st_size > 0
        assert (out / "kit" / f"plan_{p['n']:02d}_image.jpg").exists()
    assert "Higgsfield" in (out / "kit" / "LISEZMOI.txt").read_text()
    # un clip d'avatar parlant déposé pour le plan 1 : nouveau montage avec ce clip
    (out / "clips").mkdir()
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=1280x720:rate=25",
                    "-t", "1", "-pix_fmt", "yuv420p", str(out / "clips" / "scene_000.mp4")], check=True)
    before = (out / "final.mp4").stat().st_mtime
    monkeypatch.setattr("sys.argv", ["boutique.main", "--date", "2026-12-12", "--remix", "--no-publish"])
    with pytest.raises(SystemExit) as e:
        main.main()
    assert e.value.code == 0
    assert (out / "shots" / "clip_000.mp4").exists() and (out / "final.mp4").stat().st_mtime > before
    # le lendemain : plus de produit prêt -> pas de vidéo, état « aucun produit »
    monkeypatch.setattr("sys.argv", ["boutique.main", "--date", "2026-12-13", "--no-publish"])
    with pytest.raises(SystemExit) as e:
        main.main()
    assert e.value.code == 0 and store.day_status("2026-12-13")["state"] == "aucun produit"


def test_persona_photos_mode_uses_own_images(tmp_state, monkeypatch):
    """Mode « photos » : tes images du personnage sont utilisées telles quelles, aucune image n'est générée."""
    from boutique import editing, main, persona
    from shorts import media_gen as images
    buf = io.BytesIO()
    Image.new("RGB", (1200, 655), (180, 140, 120)).save(buf, "JPEG")
    buf.seek(0)
    persona.add_photo("lina.jpg", buf)
    monkeypatch.setattr(images, "generate_images", lambda *a, **k: (_ for _ in ()).throw(AssertionError("pas d'IA")))
    sc = {"scenes": [{"type": "persona", "shot": "x"}, {"type": "product", "media": 0}, {"type": "persona", "shot": "y"}]}
    out = tmp_state / "output" / "boutique" / "2026-12-12"
    out.mkdir(parents=True)
    imgs, flat = main.persona_images(sc, out)
    assert set(imgs) == {0, 2} and flat == {0, 2}      # paysage : posée entière sur fond flou
    assert Image.open(imgs[0]).size == (editing.SHOP.w, editing.SHOP.h)
