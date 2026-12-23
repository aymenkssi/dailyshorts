"""Image du classement (même moteur que les infographies du pipeline) + texte de publication."""
from shorts import infographic as I

from pathlib import Path

from . import common as C
from . import data as D

DISCLAIMER = "Not financial advice. For information only."


def caption(ds, board, ai):
    """Texte de la publication : accroche (IA ou standard), top 5 chiffré, question, source, avertissement."""
    top = sorted(board["values"].items(), key=lambda kv: -kv[1])[:5]
    hook = ai["hook"] if ai else f"{ds['head'].capitalize()} {board['pill'].lower()}."
    lines = [hook, "", f"{ds['sub']}."]
    lines += [f"{i}. {board['names'][k]}  {ds['fmt'](v)}" for i, (k, v) in enumerate(top, 1)]
    lines += ["", "Which one surprised you? Tell us below 👇", "", f"Source: {board['source_text']}", DISCLAIMER, "", board["tags"]]
    return "\n".join(lines)


def make(kind, snap, out_dir):
    """Crée l'image et le texte du classement ; renvoie {kind, jpg, text, title}."""
    ds, board = D.build(kind, snap)
    ai = I.ai_texts(ds, board)
    board["ai"] = ai
    img = I.draw_ranking(ds, board, rows=board.get("rows", 10))
    out_dir.mkdir(parents=True, exist_ok=True)
    jpg = out_dir / f"{snap['day']}-{kind}.jpg"
    img.save(jpg, quality=92)
    img.save(out_dir / f"{snap['day']}-{kind}.png")
    C.emit(f"classement « {kind} » dessiné ({'texte IA' if ai else 'texte standard'})")
    return {"kind": kind, "jpg": str(jpg), "text": caption(ds, board, ai), "title": ds["head"].title()}


def make_info(day, out_dir):
    """Infographie statistique du samedi (États-Unis ou monde), même style que les classements.
    Renvoie {kind, jpg, text, title}. Lève RuntimeError si aucun jeu de données n'est utilisable."""
    from shorts import store
    store.apply_env()  # zones cochées et texte IA, réglés dans l'admin
    meta = I.generate(day, out_dir, 0)
    text = meta["description"]
    for e in ("\U0001F947 ", "\U0001F53B ", "\U0001F1E8\U0001F1F3 ", " \U0001F447"):  # médailles, drapeau : pas d'emoji dans le corps du texte
        text = text.replace(e, "")
    tags = " ".join("#" + t.lstrip("#").replace(" ", "") for t in meta["hashtags"][:6])
    return {"kind": "info", "jpg": str(Path(out_dir) / "infographic.jpg"), "title": meta["title"],
            "text": f"{text}\n\n{tags}"}
