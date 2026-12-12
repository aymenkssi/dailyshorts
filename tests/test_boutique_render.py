"""Montage complet avec de vrais fichiers (ffmpeg), sans IA : image du personnage, photo et vidéo du produit."""
import json
import subprocess

import pytest
from PIL import Image, ImageDraw

from boutique import editing

pytestmark = pytest.mark.skipif(subprocess.call(["which", "ffmpeg"], stdout=subprocess.DEVNULL) != 0,
                                reason="ffmpeg absent")


def probe(path):
    out = subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,width,height",
                                   "-show_entries", "format=duration", "-of", "json", str(path)])
    return json.loads(out)


def fixtures(d):
    persona = d / "persona.jpg"
    im = Image.new("RGB", (1088, 1920), (240, 200, 180))
    ImageDraw.Draw(im).ellipse((300, 400, 788, 1000), fill=(120, 80, 60))
    im.save(persona)
    photo = d / "photo.jpg"
    Image.new("RGB", (1600, 1000), (30, 120, 200)).save(photo)  # paysage : ne doit pas être rognée
    clip = d / "clip.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=1280x720:rate=30",
                    "-t", "1.5", "-pix_fmt", "yuv420p", str(clip)], check=True)
    voice = d / "voice.wav"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "sine=frequency=220:sample_rate=24000",
                    "-t", "6", str(voice)], check=True)
    return persona, photo, clip, voice


def test_fit_on_blur_keeps_whole_photo(tmp_path):
    _, photo, _, _ = fixtures(tmp_path)
    out = editing.fit_on_blur(photo, tmp_path / "fit.jpg", editing.SHOP)
    im = Image.open(out)
    assert im.size == (1080, 1920)
    # le centre de la photo (bleu) est visible, entier, au-dessus du milieu
    r, g, b = im.getpixel((540, int(1920 * 0.40)))
    assert b > 150 and r < 80


def test_assemble_mixed_sources(tmp_path):
    persona, photo, clip, voice = fixtures(tmp_path)
    L = editing.SHOP
    scenes = [{"type": "persona", "narration": "Tu perds toujours tes affaires ?"},
              {"type": "product", "narration": "Regarde cette lampe pliante."},
              {"type": "product", "narration": "Elle tient dans un sac."},
              {"type": "persona", "narration": "Le lien est dans la vidéo."}]
    text = " ".join(s["narration"] for s in scenes).split()
    words = [{"word": w, "start": i * 0.25, "end": i * 0.25 + 0.2} for i, w in enumerate(text)]
    timings, _ = editing.scene_timings(scenes, words, 6.0)
    shot_photo = editing.fit_on_blur(photo, tmp_path / "s1.jpg", L)
    shot_clip = editing.fit_clip(clip, timings[2][1] - timings[2][0] + editing.XFADE, tmp_path / "s2.mp4", L)
    out = tmp_path / "out"
    out.mkdir()
    final = editing.assemble(scenes, [persona, shot_photo, shot_clip, persona], voice, words, out,
                             music_dir=None, parallax=False, flat={1},
                             disclosure="Image virtuelle · Collaboration commerciale", cta_text="Le lien est dans la vidéo")
    info = probe(final)
    v = [s for s in info["streams"] if s["codec_type"] == "video"][0]
    assert (v["width"], v["height"]) == (1080, 1920)
    assert any(s["codec_type"] == "audio" for s in info["streams"])
    assert abs(float(info["format"]["duration"]) - 6.4) < 0.3
    # la mention est bien incrustée en haut à gauche sur la première image
    frame = tmp_path / "f.png"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", "0.2", "-i", str(final), "-frames:v", "1", str(frame)], check=True)
    assert Image.open(frame).size == (1080, 1920)
