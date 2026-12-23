"""Image du classement (même moteur que les infographies du pipeline) + texte de publication."""
from shorts import infographic as I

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
