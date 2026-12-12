"""Montage des vidéos produit.

Réutilise le montage de la chaîne d'histoires (shorts/editing.py : sous-titres mot à mot, zoom/pan, parallaxe,
fondus) sans le modifier. Ajouts : plans tirés de tes photos et vidéos du produit (posées entières sur un fond
flou), mention « Image virtuelle · … » pendant toute la vidéo, bandeau d'appel à l'action à la fin, et
sous-titres plus bas pour ne pas cacher le produit.
"""
import json
import random
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from shorts.editing import (FONT, FPS, GRADE, MOTIONS, XFADE, Layout, Particles, build_captions,  # noqa: F401
                            estimate_depth, kb_frame, media_duration, prepare, run, scene_timings, title_card)

# Vidéo produit verticale : 2 mots empilés sous le milieu, pour laisser le produit visible au centre
# (et au-dessus de la zone du bas où TikTok affiche le lien produit et la légende)
SHOP = Layout(1080, 1920, 92, 460, int(1920 * 0.64), 2, True, "6M")


def render_shots(images, timings, motions, out, L, particles=True, seed=0, parallax=True, flat=()):
    """Tous les plans en un seul flux, avec un fondu enchaîné à chaque changement de plan.
    images[i] : chemin d'une image (zoom/pan) ou d'une vidéo .mp4 déjà au format (lue telle quelle) ;
    flat : indices des images sans parallaxe (photos du produit : on ne déforme pas le produit)."""
    total = timings[-1][1]
    n_frames = max(1, round(total * FPS))
    starts = [s for s, _ in timings]
    cache = {}

    def src(i):
        if i not in cache:
            for k in [k for k in cache if k < i - 1]:  # deux plans en mémoire au plus
                old = cache.pop(k)
                if isinstance(old, ClipReader):
                    old.close()
            if is_video(images[i]):
                cache[i] = ClipReader(images[i], L)
            else:
                im = prepare(images[i], L)
                dm = estimate_depth(images[i]) if parallax and i not in flat else None
                if dm is not None:
                    from PIL import ImageFilter
                    dm = dm.resize(im.size, Image.BICUBIC).filter(ImageFilter.GaussianBlur(max(2, im.size[0] / 400)))
                cache[i] = (im, dm)
        return cache[i]

    def shot_frame(i, t):
        s, e = timings[i]
        source = src(i)
        if isinstance(source, ClipReader):
            return source.frame(round((t - s) * FPS))
        im, dm = source
        return kb_frame(im, motions[i], (t - s) / max(0.1, e - s), L, depth=dm, sign=1 if i % 2 == 0 else -1)

    dust = Particles(L, seed) if particles else None
    proc = subprocess.Popen([
        "ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{L.w}x{L.h}",
        "-r", str(FPS), "-i", "-", "-vf", GRADE, "-c:v", "libx264", "-preset", "veryfast", "-crf", "17",
        "-pix_fmt", "yuv420p", str(out)], stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    i = 0
    try:
        for f in range(n_frames):
            t = f / FPS
            while i + 1 < len(starts) and t >= starts[i + 1]:
                i += 1
            frame = shot_frame(i, t)
            # fondu centré sur la coupe : la fin du plan précédent ou le début du suivant
            if i > 0 and t - starts[i] < XFADE / 2:
                a = 0.5 + (t - starts[i]) / XFADE
                frame = Image.blend(shot_frame(i - 1, t), frame, a)
            elif i + 1 < len(starts) and starts[i + 1] - t < XFADE / 2:
                a = 0.5 - (starts[i + 1] - t) / XFADE
                frame = Image.blend(frame, shot_frame(i + 1, t), a)
            if dust:
                dust.draw(frame, t)
            proc.stdin.write(frame.tobytes())
        proc.stdin.close()
    except BrokenPipeError:
        pass
    finally:
        for v in cache.values():
            if isinstance(v, ClipReader):
                v.close()
    if proc.wait():
        raise RuntimeError(f"ffmpeg a échoué pendant le rendu des plans : {proc.stderr.read().decode()[-300:]}")


# ---------- Tes photos et vidéos du produit ----------
VIDEO_EXT = {".mp4", ".mov", ".m4v", ".webm"}


def is_video(path):
    return Path(path).suffix.lower() in VIDEO_EXT


def fit_on_blur(img_path, out, L, margin=0.06, crop_ratio=None):
    """Photo posée entière au centre du cadre vertical, sur un agrandissement flou d'elle-même : rien n'est
    rogné, quel que soit le format de la photo. crop_ratio (largeur/hauteur) : recadre d'abord une image plus
    large que ce rapport, autour de son centre (personnage d'une image en paysage)."""
    from PIL import ImageFilter, ImageOps
    src = ImageOps.exif_transpose(Image.open(img_path)).convert("RGB")
    if crop_ratio and src.width / src.height > crop_ratio:
        w = round(src.height * crop_ratio)
        left = (src.width - w) // 2
        src = src.crop((left, 0, left + w, src.height))
    bg = ImageOps.fit(src, (L.w, L.h), Image.LANCZOS).filter(ImageFilter.GaussianBlur(L.w / 22))
    bg = Image.blend(bg, Image.new("RGB", bg.size, (12, 10, 20)), 0.35)
    maxw, maxh = L.w * (1 - 2 * margin), L.h * 0.62
    k = min(maxw / src.width, maxh / src.height)
    fg = src.resize((max(1, round(src.width * k)), max(1, round(src.height * k))), Image.LANCZOS)
    top = int(L.h * 0.40 - fg.height / 2)  # centré un peu au-dessus du milieu (les sous-titres sont dessous)
    bg.paste(fg, ((L.w - fg.width) // 2, max(int(L.h * 0.08), top)))
    bg.save(out, quality=94)
    return Path(out)


def fit_clip(video_path, dur, out, L, slow=True, crop_ratio=None):
    """Vidéo mise au format vertical : entière sur un fond flou si elle n'est pas verticale, sans le son, puis
    figée sur sa dernière image si elle est plus courte que le plan. slow : la ralentir d'abord (1,5× au plus) ;
    à couper pour un avatar parlant, dont les lèvres doivent rester calées sur la voix.
    crop_ratio (largeur/hauteur) : recadre d'abord une vidéo plus large autour de son centre."""
    W, H = L.w, L.h
    src_dur = max(0.1, media_duration(video_path))
    k = min(1.5, max(1.0, dur / src_dur)) if slow else 1.0
    crop = f"crop='min(iw,ih*{crop_ratio:.4f})':ih," if crop_ratio else ""
    vf = (f"[0:v]{crop}setpts={k:.4f}*PTS,fps={FPS},split[a][b];"
          f"[a]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},boxblur=40:2,eq=brightness=-0.06[bg];"
          f"[b]scale={W}:{H}:force_original_aspect_ratio=decrease[fg];"
          f"[bg][fg]overlay=(W-w)/2:'if(gte(h,H*0.8),(H-h)/2,max(H*0.08,H*0.40-h/2))',tpad=stop_mode=clone:stop_duration={dur:.3f},format=yuv420p[v]")
    run(["ffmpeg", "-y", "-i", str(video_path), "-an", "-filter_complex", vf, "-map", "[v]",
         "-t", f"{dur + XFADE:.3f}", "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", str(out)])
    return Path(out)


class ClipReader:
    """Lit les images d'une vidéo déjà au format, dans l'ordre. Une demande avant le début (fondu d'entrée)
    renvoie la 1re image ; après la fin, la dernière."""

    def __init__(self, path, L):
        self.L, self.pos, self.first, self.last = L, -1, None, None
        self.proc = subprocess.Popen(["ffmpeg", "-v", "error", "-i", str(path), "-f", "rawvideo", "-pix_fmt", "rgb24",
                                      "-s", f"{L.w}x{L.h}", "-r", str(FPS), "-"],
                                     stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)

    def _next(self):
        size = self.L.w * self.L.h * 3
        raw = self.proc.stdout.read(size) if self.proc else b""
        if len(raw) < size:
            return None
        self.pos += 1
        return Image.frombytes("RGB", (self.L.w, self.L.h), raw)

    def frame(self, n):
        if self.first is None:
            self.first = self.last = self._next() or Image.new("RGB", (self.L.w, self.L.h))
        if n <= 0:
            return self.first.copy()
        while self.pos < n:
            im = self._next()
            if im is None:
                break
            self.last = im
        return self.last.copy()

    def close(self):
        if self.proc:
            self.proc.kill()
            self.proc.wait()
            self.proc = None


# ---------- Montage ----------
def badge(L, text, out, fill=(0, 0, 0, 150), size=None):
    """Pastille de texte blanc sur fond arrondi, en PNG transparent ; renvoie sa taille."""
    size = size or int(L.w * 0.036)
    f = ImageFont.truetype(str(FONT), size)
    probe = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
    x0, y0, x1, y1 = probe.textbbox((0, 0), text, font=f)
    pad_x, pad_y = int(size * 0.7), int(size * 0.45)
    w, h = int(x1 - x0 + 2 * pad_x), int(y1 - y0 + 2 * pad_y)
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((0, 0, w - 1, h - 1), radius=h // 2, fill=fill)
    d.text((pad_x - x0, pad_y - y0), text, font=f, fill="white")
    im.save(out)
    return im.size


def assemble(scenes, images, voice, words, out_dir, music_dir=None, music_volume=0.1, layout=SHOP,
             particles=False, parallax=True, title=None, flat=(), disclosure=None, cta_text=None):
    """images[i] : image ou vidéo (déjà au format) du plan i. disclosure : mention affichée en haut pendant
    toute la vidéo (« Image virtuelle · Collaboration commerciale ») ; cta_text : bandeau pendant le dernier plan,
    juste au-dessus des sous-titres (sous le visage du personnage)."""
    L = layout
    out_dir = Path(out_dir)
    audio_dur = media_duration(voice)
    timings, ranges = scene_timings(scenes, words, audio_dur)
    total = timings[-1][1]

    rnd = random.Random(str(out_dir))
    motions, last = [], None
    for _ in timings:  # jamais deux fois de suite le même mouvement
        m = rnd.choice([x for x in MOTIONS if x != last])
        motions.append(m)
        last = m
    video = out_dir / "video_noaudio.mp4"
    if not video.exists():
        tmp = out_dir / "video_noaudio.tmp.mp4"
        render_shots(images, timings, motions, tmp, L, particles=particles, seed=str(out_dir),
                     parallax=parallax, flat=flat)
        tmp.replace(video)

    captions = build_captions(words, ranges, total, out_dir / "captions", L)

    music = None
    if music_dir and music_volume > 0:
        tracks = sorted(Path(music_dir).glob("*.mp3"))
        if tracks:
            music = rnd.choice(tracks)

    final = out_dir / "final.mp4"
    cmd = ["ffmpeg", "-y", "-i", str(video), "-i", str(voice),
           "-f", "concat", "-safe", "0", "-i", str(captions)]
    nin = 3
    if music:
        cmd += ["-stream_loop", "-1", "-i", str(music)]
        music_idx, nin = nin, nin + 1
    fc = (f"[2:v]fps={FPS},format=rgba[cap];"
          f"[0:v][cap]overlay=0:{L.cap_center_y - L.cap_box_h // 2}:eof_action=pass[v0];")
    last = "v0"
    if cta_text:  # bandeau d'appel à l'action pendant le dernier plan
        png = out_dir / "cta.png"
        bw, bh = badge(L, cta_text, png, fill=(124, 58, 237, 235), size=int(L.w * 0.05))
        a, b = timings[-1]
        cmd += ["-loop", "1", "-framerate", str(FPS), "-t", f"{total:.3f}", "-i", str(png)]
        fc += (f"[{nin}:v]format=rgba,fade=t=in:st={a:.2f}:d=0.4:alpha=1[ct];"
               f"[{last}][ct]overlay={(L.w - bw) // 2}:{int(L.h * 0.52)}:enable='between(t,{a:.2f},{b:.2f})'[oc];")
        last, nin = "oc", nin + 1
    if title:  # titre en gros sur la 1re seconde : sert de couverture
        card = out_dir / "title.png"
        title_card(L, title, card)
        cmd += ["-loop", "1", "-framerate", str(FPS), "-t", "2", "-i", str(card)]
        fc += (f"[{nin}:v]format=rgba,fade=t=out:st=1.0:d=0.4:alpha=1[tc];"
               f"[{last}][tc]overlay=0:0:enable='lt(t,1.5)'[ot];")
        last, nin = "ot", nin + 1
    if disclosure:  # en dernier : toujours au-dessus du reste, du début à la fin
        png = out_dir / "disclosure.png"
        badge(L, disclosure, png)
        cmd += ["-loop", "1", "-framerate", str(FPS), "-t", f"{total:.3f}", "-i", str(png)]
        fc += f"[{nin}:v]format=rgba[dc];[{last}][dc]overlay={int(L.w * 0.04)}:{int(L.h * 0.115)}[od];"
        last, nin = "od", nin + 1
    fc += f"[{last}]format=yuv420p[v];"
    if music:
        fc += (f"[{music_idx}:a]volume={music_volume},afade=t=out:st={max(0, total - 2):.2f}:d=2[m];"
               f"[1:a][m]amix=inputs=2:duration=first:dropout_transition=0:normalize=0[a]")
    else:
        fc += "[1:a]anull[a]"
    cmd += ["-filter_complex", fc, "-map", "[v]", "-map", "[a]", "-t", f"{total:.3f}",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-maxrate", L.maxrate, "-bufsize", "12M",
            "-pix_fmt", "yuv420p", "-r", str(FPS),
            "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-movflags", "+faststart", str(final)]
    run(cmd)
    (out_dir / "timings.json").write_text(json.dumps({"scenes": timings, "total": total}, indent=1))
    return final
