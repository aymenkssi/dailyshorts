"""Style « Closing Ranks » des classements : fond papier, titre noir ultra-gras avec un mot dans un bloc rouge,
barres en pilule colorées par catégorie, pastille d'icône, deux cartes de chiffres, source en pied. Image 1440 × 1800.

Valable pour tous les classements : actions (markets/), États américains, pays. Une couleur = une catégorie
(secteur, région, continent), jamais « bien / mal ».
"""
import io
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

FONTS = Path(__file__).resolve().parent.parent / "assets" / "fonts"
W, H, K = 1440, 1800, 2
INK, RED, RED2, ORANGE, BLUE, GREEN, NAVY, GREY = "#14161F", "#B0102E", "#BE2440", "#E88C1E", "#1C70B0", "#248C60", "#1F4E79", "#6B6B70"
PAPER1, PAPER2, DOT = (248, 246, 238), (235, 231, 222), "#EFECE3"
PALETTE = [RED2, ORANGE, BLUE, GREEN, NAVY, "#7A4FA3"]


def black(s): return ImageFont.truetype(str(FONTS / "ArchivoBlack-Regular.ttf"), int(s * K))
def dm(s, w="Regular"): return ImageFont.truetype(str(FONTS / f"DMSans-{w}.ttf"), int(s * K))


class Canvas:
    def __init__(self):
        self.im = Image.new("RGB", (W * K, H * K))
        grad = Image.linear_gradient("L").resize((W * K, H * K))
        self.im = Image.composite(Image.new("RGB", self.im.size, PAPER2), Image.new("RGB", self.im.size, PAPER1), grad).convert("RGBA")
        self.d = ImageDraw.Draw(self.im)
        for y in range(30, H, 46):
            for x in range(30 + (y // 46 % 2) * 23, W, 46):
                self.d.ellipse([(x - 3) * K, (y - 3) * K, (x + 3) * K, (y + 3) * K], fill=DOT)

    def rr(self, b, r, fill=None, outline=None, width=0):
        self.d.rounded_rectangle([v * K for v in b], r * K, fill=fill, outline=outline, width=int(width * K))

    def ell(self, b, fill=None, outline=None, width=0):
        self.d.ellipse([v * K for v in b], fill=fill, outline=outline, width=int(width * K))

    def t(self, xy, text, f, fill, anchor="la"): self.d.text((xy[0] * K, xy[1] * K), text, font=f, fill=fill, anchor=anchor)
    def tw(self, text, f): return self.d.textlength(text, font=f) / K

    def shadow(self, b, r, blur=10, dy=5, alpha=36, ellipse=False):
        """Ombre douce dessinée sur un petit calque seulement (rapide)."""
        pad = blur * 3
        x0, y0, x1, y1 = b
        lw, lh = int(x1 - x0 + 2 * pad), int(y1 - y0 + 2 * pad)
        layer = Image.new("RGBA", (lw * K, lh * K), (0, 0, 0, 0))
        ld = ImageDraw.Draw(layer)
        box = [pad * K, (pad + dy) * K, (pad + x1 - x0) * K, (pad + dy + y1 - y0) * K]
        (ld.ellipse if ellipse else (lambda bb, **kw: ld.rounded_rectangle(bb, r * K, **kw)))(box, fill=(20, 22, 31, alpha))
        layer = layer.filter(ImageFilter.GaussianBlur(blur * K))
        self.im.alpha_composite(layer, (int((x0 - pad) * K), int((y0 - pad) * K)))
        self.d = ImageDraw.Draw(self.im)

    def out(self): return self.im.resize((W, H), Image.LANCZOS).convert("RGB")


def _wrap(cv, text, f, width):
    lines, cur = [], ""
    for w in text.split():
        if cv.tw((cur + " " + w).strip(), f) <= width: cur = (cur + " " + w).strip()
        else: lines.append(cur); cur = w
    return lines + [cur] if cur else lines


def _icon(key, size):
    if key.startswith("m_"):  # marchés : barres + flèche aux couleurs de la marque
        import cairosvg
        svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 200"><rect x="28" y="112" width="34" height="60" rx="10" fill="{ORANGE}"/>'
               f'<rect x="83" y="82" width="34" height="90" rx="10" fill="{BLUE}"/><rect x="138" y="48" width="34" height="124" rx="10" fill="{RED2}"/>'
               f'<path d="M30 92 L82 60 L112 72 L170 28" stroke="{INK}" stroke-width="10" fill="none" stroke-linecap="round" stroke-linejoin="round"/>'
               f'<path d="M142 26 L172 26 L172 56" stroke="{INK}" stroke-width="10" fill="none" stroke-linecap="round" stroke-linejoin="round"/></svg>')
        return Image.open(io.BytesIO(cairosvg.svg2png(bytestring=svg.encode(), output_width=size, output_height=size))).convert("RGBA")
    from . import decor
    return decor.render(key, size)


def _title(cv, head):
    """Lignes du titre (3 au plus, police réduite si besoin) ; le dernier mot est dans le bloc rouge."""
    words = head.upper().split()
    for size in range(96, 59, -4):
        f = black(size)
        lines = _wrap(cv, " ".join(words), f, 1040)
        if len(lines) <= 3 and all(cv.tw(l, f) <= 1040 for l in lines):
            break
    # le dernier mot (le sujet) passe en bloc rouge : il doit tenir sur sa ligne avec ses voisins
    last = lines[-1].split()
    while cv.tw(lines[-1], f) + 40 > 1040 and len(last) > 1:
        lines[-1] = " ".join(last[:-1]); lines.append(last[-1]); last = lines[-1].split()
    y = 54
    for i, line in enumerate(lines):
        if i == len(lines) - 1:
            parts = line.split()
            n_kw = 2 if len(parts) > 2 and len(parts[-1]) < 3 else 1  # « 7 », « 50 » : le chiffre reste avec le mot qui précède
            rest, kw = parts[:-n_kw], " ".join(parts[-n_kw:])
            lead = " ".join(rest) + (" " if rest else "")
            cv.t((60, y), lead, f, INK)
            x = 60 + cv.tw(lead, f)
            cv.rr((x - 14, y + size * .09, x + cv.tw(kw, f) + 16, y + size * 1.03), 8, fill=RED)
            cv.t((x, y), kw, f, "white")
        else:
            cv.t((60, y), line, f, INK)
        y += size * 1.08
    return y


def draw_ranking(ds, board, rows=10):
    cv = Canvas()
    data, names, entity = board["values"], board["names"], board["entity"]
    subnames, groups = board.get("subnames", {}), board.get("groups", {})
    top = sorted(data.items(), key=lambda kv: -kv[1])
    rank = {k: i + 1 for i, (k, _) in enumerate(top)}
    hl = board["highlight"]
    shown = top[:rows]
    if hl and hl not in [k for k, _ in shown]:
        shown = top[:rows - 1] + [(hl, data[hl])]  # le pays mis en avant apparaît toujours, avec son vrai rang

    y = _title(cv, ds["head"])
    # sous-titre : bloc encre (zone / période) + texte en majuscules
    fs = dm(30, "Medium")
    pill = board["pill"].upper()
    pw = cv.tw(pill, dm(30, "Bold")) + 28
    ys = y + 14
    cv.rr((60, ys - 4, 60 + pw, ys + 42), 5, fill=INK)
    cv.t((60 + 14, ys + 19), pill, dm(30, "Bold"), "white", "lm")
    sub_lines = _wrap(cv, ds["sub"].upper(), fs, 1330 - (60 + pw + 18) + 0)
    x_sub = 60 + pw + 18
    cv.t((x_sub, ys + 19), sub_lines[0], fs, INK, "lm")
    if len(sub_lines) > 1:
        cv.t((x_sub, ys + 19 + 40), " ".join(sub_lines[1:]), fs, INK, "lm")
        ys += 40
    y = ys + 82

    # icône en pastille, en haut à droite
    cx, cy, r = 1285, 160, 122
    cv.shadow((cx - r, cy - r, cx + r, cy + r), r, blur=12, dy=8, alpha=50, ellipse=True)
    cv.ell((cx - r, cy - r, cx + r, cy + r), fill="white", outline=INK, width=12)
    ic = _icon(ds["key"], int(r * 1.15 * K))
    cv.im.alpha_composite(ic, (int((cx - r * .575) * K), int((cy - r * .575) * K)))
    cv.d = ImageDraw.Draw(cv.im)

    # couleurs par catégorie
    gcol = dict(board.get("group_colors", {}))
    order = []
    for k, _ in shown:
        g = groups.get(k)
        if g and g not in order:
            order.append(g)
    for g in order:
        if g not in gcol:
            gcol[g] = PALETTE[len([c for c in gcol.values() if c in PALETTE]) % len(PALETTE)]
    color = lambda k: gcol.get(groups.get(k), BLUE)  # noqa: E731

    # légende
    size = 28
    while size > 18 and sum(70 + cv.tw(g, dm(size, "Bold")) + 34 for g in order) > 1330:
        size -= 2
    f2, lx = dm(size, "Bold"), 60
    for g in order:
        cv.rr((lx, y - 14, lx + 46, y + 14), 14, fill=gcol[g]); cv.t((lx + 56, y), g, f2, INK, "lm"); lx += 56 + cv.tw(g, f2) + 34
    lo, hi = min(v for _, v in shown), max(v for _, v in shown)
    truncated = not (lo <= 0 or (hi - lo) / hi > 0.55)
    zero = 0 if not truncated else lo - (hi - lo) * 0.9
    note = ds.get("axis_note") or ("BARS DO NOT START AT ZERO" if truncated else "")
    y += 36
    if note:
        cv.t((60, y + 4), note, dm(21, "Bold"), GREY, "lm")
        y += 34

    # cartes du bas : positions fixes
    ch = 236
    cy0 = 1800 - 72 - 22 - ch
    # lignes
    n = len(shown)
    pitch = min(104, (cy0 - 16 - y) / n)
    bh = min(58, pitch - 32)
    x0 = 500
    fmt = ds["fmt"]
    labw = max(cv.tw(fmt(v), black(38)) for _, v in shown) + 20
    maxw = 1380 - x0 - labw
    for i, (k, v) in enumerate(shown):
        cyr = y + i * pitch + pitch / 2
        if k == hl:
            cv.rr((40, cyr - pitch / 2 + 4, 1410, cyr + pitch / 2 - 4), 24, outline=INK, width=4)
        cv.t((108, cyr), str(rank[k]), dm(32, "Bold"), GREY, "rm")
        if k in subnames:
            cv.t((136, cyr - 13), names[k], black(36), INK, "lm")
            cv.t((136, cyr + 20), subnames[k][:30], dm(22), GREY, "lm")
        else:
            f3 = dm(36, "Bold")
            while cv.tw(names[k], f3) > 340 and f3.size > 22 * K:
                f3 = ImageFont.truetype(f3.path, f3.size - 2)
            cv.t((136, cyr), names[k], f3, INK, "lm")
        frac = 0.18 + 0.82 * ((v - zero) / (hi - zero)) if hi > zero else 1
        wd = maxw * frac
        cv.rr((x0, cyr - bh / 2, x0 + wd, cyr + bh / 2), bh / 2, fill=color(k))
        cv.t((x0 + wd + 16, cyr), fmt(v), black(38), INK, "lm")

    # cartes : le premier, et le repère médian
    (hf, hv), (lf, lv) = top[0], top[-1]
    ai = board.get("ai")
    med = board.get("median_value", sorted(data.values())[len(data) // 2])
    mfmt = ds.get("median_fmt", fmt)
    if ai:
        small1 = ai["fact"]
    elif lv and hv / lv >= 1.3 and not ds.get("no_ratio"):
        small1 = f"{hv / lv:.1f}x the lowest ({names[lf]})"
    else:
        small1 = f"Lowest: {names[lf]} ({fmt(lv)})"
    cards = [(46, 716, color(hf), f"{names[hf]} · NO. 1".upper(), fmt(hv), small1),
             (728, 1394, ORANGE, f"MEDIAN {entity.upper()}", mfmt(med), board["median_note"])]
    for xa, xb, col, lab, big, sm in cards:
        cv.shadow((xa, cy0, xb, cy0 + ch), 26, blur=10, dy=5, alpha=34)
        cv.rr((xa, cy0, xb, cy0 + ch), 26, fill="white")
        cv.rr((xa, cy0 + 24, xa + 9, cy0 + ch - 24), 4, fill=col)
        cv.t((xa + 32, cy0 + 44), lab, black(26), col, "lm")
        cv.t((xa + 32, cy0 + 112), big, black(80), INK, "lm")
        ls = _wrap(cv, sm, dm(25), xb - xa - 64)[:2]
        for j, l in enumerate(ls):
            cv.t((xa + 32, cy0 + 172 + j * 31), l, dm(25), GREY, "lm")
    # pied
    src = board["source_text"] + (" Not financial advice." if board.get("scope") == "markets" else "")
    f4 = dm(23)
    while cv.tw("Source: " + src, f4) > 1320 and f4.size > 14 * K:
        f4 = ImageFont.truetype(f4.path, f4.size - 2)
    sw = cv.tw("Source: " + src, f4) + 44
    cv.rr((W - 36 - sw, 1724, W - 36, 1776), 22, fill=(255, 255, 255, 175))
    cv.t((W - 58, 1750), "Source: " + src, f4, GREY, "rm")
    return cv.out()
