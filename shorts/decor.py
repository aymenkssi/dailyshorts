"""Illustrations vectorielles (SVG) qui décorent les infographies : une par thème, dessinées une fois pour toutes
(rendu identique chaque jour, aucune génération au hasard). Rasterisées avec cairosvg."""
import io

import cairosvg
from PIL import Image

RED, ORANGE, GOLD, CREAM, DARK, BLUE = "#B3203A", "#F08A3C", "#F5C242", "#FFF6E8", "#2A0F1F", "#7FB6E6"
SHADOW = '<ellipse cx="200" cy="372" rx="150" ry="16" fill="#000" opacity=".14"/>'


def _wrap(body):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 400"><defs>'
            f'<linearGradient id="r" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#D4473D"/><stop offset="1" stop-color="{RED}"/></linearGradient>'
            f'<linearGradient id="o" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#F6A24F"/><stop offset="1" stop-color="{ORANGE}"/></linearGradient>'
            f'<linearGradient id="g" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#FFE08A"/><stop offset="1" stop-color="#E9A82A"/></linearGradient>'
            f'<linearGradient id="b" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#BFE0FA"/><stop offset="1" stop-color="{BLUE}"/></linearGradient>'
            f'</defs>{SHADOW}{body}</svg>')


def house():
    return _wrap(f'''<rect x="95" y="190" width="210" height="170" rx="8" fill="{CREAM}"/>
<rect x="95" y="330" width="210" height="30" rx="6" fill="#E8D5BC"/>
<rect x="265" y="110" width="28" height="70" fill="#8C5A3C"/><rect x="258" y="104" width="42" height="14" rx="4" fill="#6E4430"/>
<path d="M70 205 L200 85 L330 205 Z" fill="url(#r)"/><path d="M70 205 L200 85 L330 205 L310 205 L200 106 L90 205Z" fill="#8E1830" opacity=".35"/>
<rect x="172" y="250" width="56" height="110" rx="10" fill="url(#o)"/><circle cx="215" cy="308" r="5" fill="{GOLD}"/>
<rect x="115" y="235" width="44" height="44" rx="6" fill="url(#b)"/><rect x="241" y="235" width="44" height="44" rx="6" fill="url(#b)"/>
<path d="M137 235 v44 M115 257 h44 M263 235 v44 M241 257 h44" stroke="{CREAM}" stroke-width="4"/>
<g transform="translate(300 262) rotate(8)"><rect x="-4" y="0" width="8" height="70" fill="#8C5A3C"/><rect x="-50" y="-4" width="100" height="46" rx="8" fill="#fff" stroke="{RED}" stroke-width="5"/><circle cx="-26" cy="19" r="9" fill="{GOLD}"/><rect x="-8" y="12" width="46" height="7" rx="3" fill="{RED}"/></g>''')


def car():
    return _wrap(f'''<path d="M40 300 C40 262 60 248 98 244 L140 180 C150 168 164 164 180 164 H258 C276 164 290 172 300 186 L330 242 C356 248 368 266 368 300 Z" fill="url(#o)"/>
<path d="M148 184 L116 242 H196 V176 H172 C162 176 154 178 148 184Z" fill="url(#b)"/><path d="M210 176 V242 H312 L284 190 C278 180 270 176 258 176Z" fill="url(#b)"/>
<rect x="40" y="288" width="328" height="22" rx="8" fill="#C86A25"/><rect x="340" y="262" width="26" height="14" rx="6" fill="{GOLD}"/><rect x="40" y="266" width="18" height="12" rx="5" fill="{RED}"/>
<circle cx="120" cy="312" r="40" fill="{DARK}"/><circle cx="120" cy="312" r="20" fill="#CFCFD6"/><circle cx="120" cy="312" r="7" fill="#8A8A96"/>
<circle cx="296" cy="312" r="40" fill="{DARK}"/><circle cx="296" cy="312" r="20" fill="#CFCFD6"/><circle cx="296" cy="312" r="7" fill="#8A8A96"/>''')


def coins():
    def stack(x, n, y0=340):
        out = ""
        for i in range(n):
            y = y0 - i * 24
            out += (f'<ellipse cx="{x}" cy="{y + 14}" rx="62" ry="22" fill="#C98A1B"/><rect x="{x - 62}" y="{y - 6}" width="124" height="20" fill="#E9A82A"/>'
                    f'<ellipse cx="{x}" cy="{y - 6}" rx="62" ry="22" fill="url(#g)"/><ellipse cx="{x}" cy="{y - 6}" rx="44" ry="14" fill="none" stroke="#C98A1B" stroke-width="4"/>')
        return out
    return _wrap(f'''<rect x="150" y="80" width="210" height="120" rx="10" fill="#5FB57B" transform="rotate(10 255 140)"/><rect x="164" y="94" width="182" height="92" rx="6" fill="none" stroke="#fff" stroke-width="4" opacity=".7" transform="rotate(10 255 140)"/><circle cx="262" cy="144" r="26" fill="#fff" opacity=".7" transform="rotate(10 255 140)"/>
{stack(110, 3)}{stack(255, 5)}
<circle cx="255" cy="190" r="0" fill="none"/>''')


def cap():
    return _wrap(f'''<path d="M110 220 V290 C110 330 290 330 290 290 V220 L200 262 Z" fill="#3A1A2C"/>
<path d="M200 90 L368 170 L200 250 L32 170 Z" fill="{DARK}"/><path d="M200 90 L368 170 L200 250 Z" fill="#43202F"/>
<path d="M200 170 L330 180 V270" stroke="{GOLD}" stroke-width="7" fill="none" stroke-linecap="round"/><circle cx="330" cy="176" r="10" fill="{GOLD}"/>
<path d="M322 270 h16 l8 44 h-32z" fill="url(#g)"/>''')


def train():
    return _wrap(f'''<path d="M110 340 L60 372 M290 340 L340 372" stroke="#8A8A96" stroke-width="10" stroke-linecap="round"/>
<rect x="100" y="70" width="200" height="270" rx="44" fill="url(#r)"/><rect x="100" y="270" width="200" height="22" fill="#8E1830" opacity=".4"/>
<rect x="124" y="100" width="152" height="110" rx="22" fill="url(#b)"/><path d="M200 100 V210" stroke="{CREAM}" stroke-width="6"/>
<rect x="150" y="226" width="100" height="26" rx="8" fill="{GOLD}"/><circle cx="138" cy="310" r="16" fill="{GOLD}"/><circle cx="262" cy="310" r="16" fill="{GOLD}"/>
<path d="M170 70 V40 M230 70 V40 M130 40 H270" stroke="{DARK}" stroke-width="7" stroke-linecap="round"/>''')


def laptop():
    return _wrap(f'''<g transform="translate(-4 10) scale(.92)"><rect x="80" y="90" width="240" height="170" rx="16" fill="{DARK}"/><rect x="94" y="104" width="212" height="142" rx="8" fill="url(#b)"/>
<path d="M114 220 L158 176 L190 202 L236 140 L286 190" stroke="{RED}" stroke-width="9" fill="none" stroke-linecap="round" stroke-linejoin="round"/>
<circle cx="236" cy="140" r="9" fill="{GOLD}"/><path d="M50 262 H350 L330 300 C328 306 322 310 316 310 H84 C78 310 72 306 70 300Z" fill="#CFCFD6"/><rect x="160" y="262" width="80" height="10" rx="5" fill="#9A9AA6"/>
<path d="M326 250 h54 v50 c0 12 -10 20 -22 20 h-10 c-12 0 -22 -8 -22 -20z" fill="{CREAM}"/><path d="M380 262 c20 0 20 38 0 38" stroke="{CREAM}" stroke-width="8" fill="none"/></g>''')


def bike():
    return _wrap(f'''<circle cx="100" cy="270" r="72" fill="none" stroke="{DARK}" stroke-width="14"/><circle cx="300" cy="270" r="72" fill="none" stroke="{DARK}" stroke-width="14"/>
<path d="M100 270 L170 160 H260 L300 270 M170 160 L210 270 H100 M260 160 L210 270" stroke="url(#r)" stroke-width="14" fill="none" stroke-linecap="round" stroke-linejoin="round"/>
<path d="M250 150 L270 120 H310" stroke="{DARK}" stroke-width="12" fill="none" stroke-linecap="round"/><rect x="140" y="138" width="60" height="16" rx="8" fill="{DARK}"/>
<circle cx="210" cy="270" r="14" fill="{GOLD}"/><circle cx="100" cy="270" r="10" fill="{GOLD}"/><circle cx="300" cy="270" r="10" fill="{GOLD}"/>''')


def people():
    def p(x, y, col, r=40):
        return (f'<path d="M{x - r * 1.6} 350 C{x - r * 1.6} {y + r * 1.5} {x + r * 1.6} {y + r * 1.5} {x + r * 1.6} 350Z" fill="{col}"/>'
                f'<circle cx="{x}" cy="{y}" r="{r}" fill="#F2C7A5"/>'
                f'<path d="M{x - r} {y + 4} C{x - r - 4} {y - r - 14} {x + r + 4} {y - r - 14} {x + r} {y + 4} C{x + r * .5} {y - r * .5} {x - r * .5} {y - r * .5} {x - r} {y + 4}Z" fill="{DARK}"/>'
                f'<circle cx="{x - r * .35}" cy="{y + 8}" r="4" fill="{DARK}"/><circle cx="{x + r * .35}" cy="{y + 8}" r="4" fill="{DARK}"/>'
                f'<path d="M{x - 10} {y + 22} q10 9 20 0" stroke="#B5523B" stroke-width="4" fill="none" stroke-linecap="round"/>')
    return _wrap(p(95, 190, "url(#o)", 36) + p(305, 190, "url(#b)", 36) + p(200, 160, "url(#r)", 44))


def medal():
    return _wrap(f'''<path d="M130 40 L200 170 L270 40 H230 L200 100 L170 40Z" fill="url(#r)"/><path d="M170 40 L200 100 L230 40Z" fill="{CREAM}"/>
<circle cx="200" cy="250" r="100" fill="url(#g)"/><circle cx="200" cy="250" r="78" fill="none" stroke="#C98A1B" stroke-width="6"/>
<path d="M200 190 L219 236 L268 240 L231 272 L242 320 L200 294 L158 320 L169 272 L132 240 L181 236Z" fill="{RED}"/>''')


def bubbles():
    return _wrap(f'''<g transform="translate(-6 18) scale(.92)"><path d="M50 100 H270 a30 30 0 0 1 30 30 V220 a30 30 0 0 1 -30 30 H140 L90 300 V250 H50 a30 30 0 0 1 -30 -30 V130 a30 30 0 0 1 30 -30Z" fill="url(#r)"/>
<circle cx="90" cy="175" r="14" fill="{CREAM}"/><circle cx="160" cy="175" r="14" fill="{CREAM}"/><circle cx="230" cy="175" r="14" fill="{CREAM}"/>
<path d="M350 170 H200 a28 28 0 0 0 -28 28 V290 a28 28 0 0 0 28 28 H300 L340 356 V318 H350 a28 28 0 0 0 28 -28 V198 a28 28 0 0 0 -28 -28Z" fill="url(#b)" transform="translate(20 -20)"/>
<path d="M232 236 H340 M232 270 H312" stroke="#fff" stroke-width="12" stroke-linecap="round" transform="translate(20 -20)"/></g>''')


def heart():
    return _wrap(f'''<path d="M200 345 C60 250 40 150 95 105 C140 70 185 90 200 130 C215 90 260 70 305 105 C360 150 340 250 200 345Z" fill="url(#r)"/>
<path d="M110 150 C112 125 135 112 155 120" stroke="#fff" stroke-width="10" fill="none" stroke-linecap="round" opacity=".5"/>
<path d="M60 215 H140 L165 170 L205 270 L235 205 H340" stroke="{CREAM}" stroke-width="12" fill="none" stroke-linecap="round" stroke-linejoin="round"/>''')


def leaf():
    return _wrap(f'''<path d="M200 350 C110 330 55 250 75 140 C85 85 120 55 165 45 C250 85 330 150 320 250 C315 305 265 345 200 350Z" fill="#4FA66A"/>
<path d="M200 350 C200 270 215 190 258 118" stroke="#2F7A49" stroke-width="12" fill="none" stroke-linecap="round"/>
<path d="M205 290 C165 280 135 245 120 205 M212 235 C180 225 160 195 150 165 M222 180 C250 175 275 155 290 130" stroke="#2F7A49" stroke-width="8" fill="none" stroke-linecap="round"/>
<circle cx="300" cy="300" r="30" fill="{GOLD}"/>''')


def globe():
    return _wrap('''<circle cx="200" cy="200" r="150" fill="url(#b)"/>
<path d="M125 120 C150 90 190 95 200 125 C210 150 180 165 160 160 C140 175 150 205 125 215 C100 200 100 150 125 120Z M235 150 C270 130 310 150 305 190 C300 225 265 220 255 250 C235 245 225 205 235 150Z M180 260 C205 250 235 275 225 310 C205 330 170 305 180 260Z" fill="#4FA66A"/>
<ellipse cx="200" cy="200" rx="150" ry="55" fill="none" stroke="#fff" stroke-width="5" opacity=".6"/><ellipse cx="200" cy="200" rx="60" ry="150" fill="none" stroke="#fff" stroke-width="5" opacity=".6"/>
<path d="M110 85 C150 55 250 55 290 85" stroke="#fff" stroke-width="10" fill="none" stroke-linecap="round" opacity=".6"/>''')


def chart():
    return _wrap(f'''<rect x="60" y="250" width="70" height="100" rx="12" fill="#E8683A"/>
<rect x="165" y="195" width="70" height="155" rx="12" fill="#F4A03A"/>
<rect x="270" y="130" width="70" height="220" rx="12" fill="{GOLD}"/>
<path d="M55 205 L150 140 L215 165 L335 70" stroke="#2F7A49" stroke-width="16" fill="none" stroke-linecap="round" stroke-linejoin="round"/>
<path d="M290 62 L345 62 L345 117" stroke="#2F7A49" stroke-width="16" fill="none" stroke-linecap="round" stroke-linejoin="round"/>''')


ICONS = {"chart": chart, "heart": heart, "leaf": leaf, "globe": globe, "house": house, "car": car, "coins": coins, "cap": cap, "train": train, "laptop": laptop, "bike": bike,
         "people": people, "medal": medal, "bubbles": bubbles}
BY_DATASET = {"income": "coins", "pci": "coins", "gini": "coins", "poverty": "coins", "age": "people", "hhsize": "people",
              "married": "people", "native": "people", "pop": "people", "rent": "house", "homevalue": "house",
              "homeowners": "house", "year": "house", "alone": "house", "commute": "car", "drivealone": "car",
              "novehicle": "car", "wfh": "laptop", "internet": "laptop", "transit": "train", "bachelors": "cap",
              "foreign": "bubbles", "spanish": "bubbles", "veterans": "medal", "bikewalk": "bike",
              "m_gainers": "chart", "m_losers": "chart", "m_mcap": "coins", "m_volume": "chart", "m_sectors": "chart", "m_mag7": "chart",
              "gdp_pc": "coins", "gdp": "coins", "wpop": "people", "life": "heart", "unemp": "people", "infl": "coins",
              "wnet": "laptop", "co2": "leaf", "wurban": "house", "educ": "cap", "health": "heart", "fert": "people",
              "old": "people", "exports": "globe", "renew": "leaf", "infant": "heart", "mobile": "laptop", "forest": "leaf",
              "growth": "coins", "military": "medal", "density": "people", "popgrow": "people"}


def render(dataset_key, size):
    """Illustration du thème, en RGBA, size × size pixels."""
    svg = ICONS[BY_DATASET.get(dataset_key, "people")]()
    png = cairosvg.svg2png(bytestring=svg.encode(), output_width=size, output_height=size)
    return Image.open(io.BytesIO(png)).convert("RGBA")
