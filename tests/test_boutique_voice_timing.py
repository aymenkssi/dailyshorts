import numpy as np

from boutique import voice as media_gen


def test_estimate_word_times_follows_speech():
    audio = np.zeros(24000 * 3, dtype="float32")
    audio[12000:60000] = 0.5  # parole de 0,5 s à 2,5 s
    words = media_gen.estimate_word_times("Bonjour, voici une lampe.", 10.0, 3.0, audio)
    assert [w["word"] for w in words] == ["Bonjour,", "voici", "une", "lampe."]
    assert abs(words[0]["start"] - 10.5) < 0.01
    assert words[-1]["end"] <= 12.51
    assert all(a["end"] <= b["start"] + 1e-6 for a, b in zip(words, words[1:]))


def test_align_to_text_keeps_exact_split():
    text = "Tu perds tes clés ? Plus maintenant."
    est = media_gen.estimate_word_times("Tu perds tes clés ? Plus", 0, 2.0)
    out = media_gen.align_to_text(est, text)
    assert [w["word"] for w in out] == text.split()
    same = media_gen.align_to_text(media_gen.estimate_word_times(text, 0, 2.0), text)
    assert len(same) == len(text.split())
