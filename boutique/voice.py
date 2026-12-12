"""Voix off française (Kokoro ff_siwis) avec le minutage de chaque mot pour les sous-titres.

Kokoro ne donne le minutage des mots qu'en anglais (c'est ce qu'utilise la chaîne d'histoires,
shorts/media_gen.py). En français, il est estimé ici d'après la durée de chaque morceau de voix.
"""
import json
from pathlib import Path

from shorts import media_gen

_PIPELINES = {}  # une pipeline Kokoro par langue : 'f' français, 'a' anglais US, 'b' anglais UK…
DEFAULT_VOICE = "ff_siwis"  # seule voix française de Kokoro (féminine)


def synthesize_voice(text, out_dir, voice=None, speed=1.0):
    """Renvoie (chemin_wav, liste de mots [{word,start,end}]) ; autant de mots que text.split()."""
    out_dir = Path(out_dir)
    wav = out_dir / "voice.wav"
    words_json = out_dir / "words.json"
    if wav.exists() and words_json.exists():
        return wav, json.loads(words_json.read_text())

    import numpy as np
    import soundfile as sf
    from kokoro import KPipeline

    voice = voice or DEFAULT_VOICE
    lang = voice[0]
    if lang not in _PIPELINES:
        _PIPELINES[lang] = KPipeline(lang_code=lang)
    chunks, tokens, estimated, offset = [], [], [], 0.0
    for res in _PIPELINES[lang](text, voice=voice, speed=float(speed)):
        audio = res.audio.cpu().numpy() if hasattr(res.audio, "cpu") else np.asarray(res.audio)
        dur = len(audio) / 24000
        if res.tokens:  # anglais : minutage de chaque mot fourni par Kokoro
            for t in res.tokens:
                tokens.append({
                    "text": t.text, "ws": t.whitespace,
                    "start": None if t.start_ts is None else t.start_ts + offset,
                    "end": None if t.end_ts is None else t.end_ts + offset,
                })
        else:  # autres langues : pas de minutage, on l'estime sur la durée du morceau
            estimated += estimate_word_times(res.graphemes or "", offset, dur, audio)
        chunks.append(audio)
        offset += dur
    sf.write(wav, np.concatenate(chunks), 24000)
    words = media_gen.words_from_tokens(tokens) if tokens else estimated
    words = align_to_text(words, text)
    words_json.write_text(json.dumps(words, indent=1, ensure_ascii=False))
    return wav, words


def _speech_bounds(audio, rate=24000, threshold=0.02):
    """Début et fin de la parole dans un morceau (silences du début et de la fin retirés), en secondes."""
    import numpy as np
    a = np.abs(np.asarray(audio, dtype="float32"))
    if not len(a):
        return 0.0, 0.0
    loud = np.nonzero(a > threshold * max(1e-6, float(a.max())))[0]
    if not len(loud):
        return 0.0, len(a) / rate
    return float(loud[0] / rate), float((loud[-1] + 1) / rate)


def estimate_word_times(chunk_text, offset, dur, audio=None):
    """Minutage approché des mots d'un morceau : la parole est répartie selon la longueur des mots
    (un mot long dure plus longtemps), avec une petite pause après la ponctuation."""
    words = chunk_text.split()
    if not words:
        return []
    start, end = _speech_bounds(audio) if audio is not None else (0.0, dur)
    if end - start < 0.2:
        start, end = 0.0, dur
    weights = [len(w) + 1 + (3 if w[-1] in ".!?…" else 1.5 if w[-1] in ",;:" else 0) for w in words]
    unit = (end - start) / sum(weights)
    out, t = [], offset + start
    for w, k in zip(words, weights):
        spoken = (len(w) + 1) * unit
        out.append({"word": w, "start": round(t, 3), "end": round(t + spoken, 3)})
        t += k * unit
    return out


def align_to_text(words, text):
    """Ramène la liste au découpage exact de text.split() (le montage associe les mots aux plans dans cet
    ordre) : mêmes mots, minutages repris de la liste reçue ou répartis s'il y a un écart."""
    target = text.split()
    if not target:
        return []
    if len(words) == len(target):
        return [{"word": t, "start": float(w["start"]), "end": float(w["end"])} for t, w in zip(target, words)]
    if not words:
        raise RuntimeError("aucun mot minuté dans la voix off")
    t0, t1 = words[0]["start"], words[-1]["end"]
    return [w for w in estimate_word_times(text, t0, t1 - t0)]
