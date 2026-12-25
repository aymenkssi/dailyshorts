"""Cours de clôture du S&P 500 (Financial Modeling Prep) et classements prêts à dessiner.

Peu d'appels : liste de l'indice (1 appel par semaine) + cotations par paquets de 100 (6 appels par jour).
L'historique des clôtures est gardé en local : les classements hebdomadaires n'ont donc besoin d'aucun appel de plus.
"""
import datetime as dt
import os

from . import common as C

FMP = "https://financialmodelingprep.com/stable"
HISTORY_DAYS = 20

SECTOR_ETFS = {
    "XLK": "Technology", "XLF": "Financials", "XLV": "Health Care", "XLY": "Cons. Discretionary",
    "XLP": "Cons. Staples", "XLE": "Energy", "XLI": "Industrials", "XLB": "Materials",
    "XLU": "Utilities", "XLRE": "Real Estate", "XLC": "Comm. Services",
}
MAG7 = {"AAPL": "Apple", "MSFT": "Microsoft", "GOOGL": "Alphabet", "AMZN": "Amazon", "NVDA": "Nvidia", "META": "Meta", "TSLA": "Tesla"}
TAGS = "#stocks #investing #stockmarket #wallstreet #sp500"


class MarketClosed(RuntimeError):
    """Pas de nouvelle séance (week-end, jour férié) ou données pas encore à jour."""


def _key():
    k = os.environ.get("FMP_API_KEY", "").strip()
    if not k or k == "...":
        raise RuntimeError("FMP_API_KEY manquante (clé gratuite : site.financialmodelingprep.com), à mettre dans markets.env")
    return k


def fmp(path, **params):
    C.count_call()
    return C.get_json(f"{FMP}/{path}", params={**params, "apikey": _key()})


# ---------------- univers ----------------
def constituents():
    """S&P 500 : {symbole: {name, sector}}, rafraîchi une fois par semaine."""
    cache = C.read("sp500.json", {})
    week = C.now_ny().strftime("%G-%V")
    if cache.get("week") == week and len(cache.get("symbols", {})) >= 450:
        return cache["symbols"]
    try:
        rows = fmp("sp500-constituent")
        if not isinstance(rows, list) or len(rows) < 450:
            raise RuntimeError(f"liste du S&P 500 inattendue ({len(rows) if isinstance(rows, list) else type(rows).__name__} lignes)")
        syms = {r["symbol"]: {"name": r.get("name") or r["symbol"], "sector": r.get("sector", "")} for r in rows if r.get("symbol")}
    except RuntimeError as e:
        if "(402)" not in str(e) and "(403)" not in str(e):
            raise
        C.emit("FMP : liste du S&P 500 non incluse dans l'offre → repli sur Wikipédia")
        syms = wiki_constituents()
    C.write("sp500.json", {"week": week, "symbols": syms})
    return syms


def wiki_constituents():
    """S&P 500 depuis la page publique Wikipédia (symbole, nom, secteur) : repli sans clé.
    Analyse tolérante : on prend le premier tableau de la page dont les lignes ressemblent à « SYMBOLE | Société | Secteur »."""
    import html as _h
    import re
    page = C.get_text("https://en.wikipedia.org/wiki/List_of_S%26P_500_companies")
    best = {}
    for table in re.findall(r"<table\b.*?</table>", page, flags=re.S | re.I):
        syms = {}
        for row in re.findall(r"<tr\b[^>]*>(.*?)</tr>", table, flags=re.S | re.I):
            cells = [_h.unescape(re.sub(r"<[^>]+>", "", c)).replace("\xa0", " ").strip()
                     for c in re.findall(r"<t[dh]\b[^>]*>(.*?)</t[dh]>", row, flags=re.S | re.I)]
            if len(cells) >= 3 and re.fullmatch(r"[A-Z]{1,5}([.\-][A-Z])?", cells[0]) and cells[1] and cells[2]:
                syms[cells[0].replace("-", ".")] = {"name": cells[1], "sector": cells[2]}
        if len(syms) > len(best):
            best = syms
    if len(best) < 450:
        raise RuntimeError(f"liste Wikipédia du S&P 500 inattendue ({len(best)} lignes lues, page de {len(page)} caractères : {page[:80]!r})")
    return best


def _num(row, *keys):
    for k in keys:
        v = row.get(k)
        if isinstance(v, (int, float)):
            return float(v)
    return None


def finnhub_quotes(symbols):
    """Repli gratuit : une cotation par symbole (limite 60 par minute, soit ~9 minutes pour l'indice).
    Pas de volume ni de capitalisation : ces deux classements sont alors ignorés."""
    import time
    key = os.environ.get("FINNHUB_API_KEY", "").strip()
    if not key or key == "...":
        raise RuntimeError("FINNHUB_API_KEY manquante : nécessaire quand l'offre FMP ne donne pas accès aux cotations")
    out = {}
    for sym in symbols:
        for attempt in range(3):
            try:
                r = C.get_json("https://finnhub.io/api/v1/quote", params={"symbol": sym, "token": key}, retries=1)
                break
            except RuntimeError as e:
                if "429" not in str(e):
                    r = None
                    break
                time.sleep(30)
        else:
            r = None
        time.sleep(1.1)
        if isinstance(r, dict) and r.get("c") and r.get("dp") is not None and r.get("t"):
            out[sym] = {"price": float(r["c"]), "chg": float(r["dp"]), "mcap": 0.0, "vol": 0.0, "name": sym, "ts": float(r["t"])}
    return out


def _fmp_refused():
    """Vrai si l'offre FMP a déjà refusé les cotations aujourd'hui (évite de réessayer à chaque appel)."""
    return C.read("provider.json", {}).get("day") == C.now_ny().date().isoformat()


def quotes(symbols):
    """Cotations normalisées : {symbole: {price, chg, mcap, vol, name, ts}} (FMP, sinon Finnhub)."""
    syms = list(symbols)
    if _fmp_refused():
        return finnhub_quotes(syms)
    try:
        return _fmp_quotes(syms)
    except RuntimeError as e:
        if "(402)" not in str(e) and "(403)" not in str(e):
            raise
        C.emit("FMP : cotations non incluses dans l'offre → repli sur Finnhub (sans volume ni capitalisation)")
        C.write("provider.json", {"day": C.now_ny().date().isoformat(), "name": "finnhub"})
        return finnhub_quotes(syms)


def _fmp_quotes(syms):
    out = {}
    for i in range(0, len(syms), 100):
        rows = fmp("batch-quote", symbols=",".join(syms[i:i + 100]))
        if not isinstance(rows, list):
            raise RuntimeError(f"réponse inattendue de batch-quote : {str(rows)[:200]}")
        for r in rows:
            price = _num(r, "price")
            chg = _num(r, "changePercentage", "changesPercentage")
            if r.get("symbol") and price and chg is not None:
                out[r["symbol"]] = {"price": price, "chg": chg, "mcap": _num(r, "marketCap") or 0.0,
                                    "vol": _num(r, "volume") or 0.0, "name": r.get("name") or r["symbol"],
                                    "ts": _num(r, "timestamp") or 0.0}
    return out


def snapshot(force=False):
    """Cotations de clôture du jour (S&P 500 + ETF de secteurs), enregistrées dans l'historique.
    Lève MarketClosed si la séance n'a pas eu lieu ou si les données ne sont pas à jour."""
    today = C.now_ny().date()
    hist = C.read("history.json", {})
    if not force and today.isoformat() in hist and hist[today.isoformat()].get("complete"):
        return load_snapshot(today.isoformat())
    cons = constituents()
    q = quotes(list(cons) + list(SECTOR_ETFS))
    for sym, v in q.items():
        if v["name"] == sym and sym in cons:
            v["name"] = cons[sym]["name"]
    n_sp = sum(1 for s in q if s in cons)
    if n_sp < 450:
        raise RuntimeError(f"seulement {n_sp} cotations du S&P 500 reçues (450 minimum) : données refusées")
    fresh = [v for v in q.values() if v["ts"] and dt.datetime.fromtimestamp(v["ts"], C.NY).date() == today]
    if len(fresh) < 0.8 * len(q):
        raise MarketClosed(f"{len(fresh)}/{len(q)} cotations datent d'aujourd'hui : pas de séance ou données pas encore à jour")
    day = {"complete": True, "px": {s: round(v["price"], 4) for s, v in q.items()}}
    hist[today.isoformat()] = day
    for old in sorted(hist)[:-HISTORY_DAYS]:
        del hist[old]
    C.write("history.json", hist)
    C.write("today.json", {"day": today.isoformat(), "quotes": q})
    return {"day": today.isoformat(), "quotes": q, "constituents": cons}


def load_snapshot(day):
    t = C.read("today.json", {})
    if t.get("day") != day:
        raise MarketClosed("cotations du jour absentes : relance la récupération")
    return {"day": day, "quotes": t["quotes"], "constituents": constituents()}


def week_change(symbols, day):
    """Variation sur 5 séances à partir de l'historique local ; None s'il manque des jours."""
    hist = C.read("history.json", {})
    days = sorted(d for d in hist if d <= day and hist[d].get("complete"))
    if len(days) < 6 or days[-1] != day:
        return None
    a, b = hist[days[-6]]["px"], hist[days[-1]]["px"]
    return {s: (b[s] / a[s] - 1) * 100 for s in symbols if s in a and s in b and a[s]}


# ---------------- formats ----------------
def pct(v):
    return f"{v:+.2f}%"


def money(v):
    if v >= 1e12:
        return f"${v / 1e12:.2f}T"
    if v >= 1e9:
        return f"${v / 1e9:.0f}B"
    return f"${v / 1e6:.0f}M"


def _board(vals, names, day, pill, universe, extra=None):
    d = dt.date.fromisoformat(day)
    return {"values": vals, "names": names, "entity": "stock", "plural": "stocks", "pill": pill, "highlight": None,
            "scope": "markets", "year": d.year, "median_note": f"Median {universe} (of {len(vals)})",
            "source": f"SOURCE: END-OF-DAY PRICES, {d.strftime('%b %d, %Y').upper()} (FINANCIAL MODELING PREP). NOT FINANCIAL ADVICE.",
            "source_text": f"End-of-day prices, {d.strftime('%B %d, %Y')} (Financial Modeling Prep).", "tags": TAGS,
            "facts_extra": extra or []}


def _ds(key, head, sub, fmt, **kw):
    return {"key": key, "head": head, "sub": sub, "fmt": fmt, "tags": TAGS, **kw}


def _signed(vals):
    """Classement avec valeurs positives et négatives : les barres utilisent des valeurs décalées (> 0),
    l'affichage restitue la vraie variation."""
    lo = min(vals.values())
    shift = 1 - lo if lo <= 0 else 0
    shifted = {k: v + shift for k, v in vals.items()}
    fmt = (lambda x: pct(x - shift)) if shift else pct
    return shifted, fmt


def _label(sym, snap):
    return snap["quotes"][sym]["name"]


def _build(kind, snap):
    q, cons, day = snap["quotes"], snap["constituents"], snap["day"]
    sp = {s: v for s, v in q.items() if s in cons}
    names = {s: s for s in q}
    ctx = lambda syms: [f"{s} is {q[s]['name']}." for s in syms]  # noqa: E731

    if kind in ("gainers", "losers"):
        sign = 1 if kind == "gainers" else -1
        top = sorted(sp, key=lambda s: -sign * sp[s]["chg"])[:10]
        vals = {s: abs(sp[s]["chg"]) for s in top}
        med = sorted(v["chg"] for v in sp.values())[len(sp) // 2]
        fmt = (lambda v: f"+{v:.2f}%") if sign == 1 else (lambda v: f"-{v:.2f}%")
        head = "BIGGEST S&P 500 GAINERS" if sign == 1 else "BIGGEST S&P 500 LOSERS"
        ds = _ds("m_" + kind, head, "Price change, %", fmt, gap_fmt=lambda v: f"{v:.2f} points")
        b = _board(vals, names, day, "TODAY", "S&P 500 stock", ctx(top) + [f"Median S&P 500 stock moved {pct(med)} today."])
        b["median_note"] = f"Median S&P 500 stock (of {len(sp)})"
        b["median_value"] = med
        ds["median_fmt"] = pct
        return ds, b

    if kind == "mcap":
        top = sorted(sp, key=lambda s: -sp[s]["mcap"])[:10]
        if not sp[top[0]]["mcap"]:
            raise RuntimeError("capitalisations absentes des cotations")
        vals = {s: sp[s]["mcap"] for s in top}
        ds = _ds("m_mcap", "BIGGEST COMPANIES BY MARKET CAP", "Market capitalization, US$", money, no_ratio=True)
        b = _board(vals, names, day, "S&P 500", "S&P 500 company", ctx(top))
        b["median_value"] = sorted(v["mcap"] for v in sp.values())[len(sp) // 2]
        b["median_note"] = f"Median S&P 500 company (of {len(sp)})"
        return ds, b

    if kind == "volume":
        top = sorted(sp, key=lambda s: -sp[s]["price"] * sp[s]["vol"])[:10]
        if not sp[top[0]]["vol"]:
            raise RuntimeError("volumes absents des cotations")
        vals = {s: sp[s]["price"] * sp[s]["vol"] for s in top}
        ds = _ds("m_volume", "MOST TRADED STOCKS", "Dollar volume traded, US$", money)
        b = _board(vals, names, day, "TODAY", "S&P 500 stock", ctx(top))
        b["median_value"] = sorted(v["price"] * v["vol"] for v in sp.values())[len(sp) // 2]
        b["median_note"] = f"Median S&P 500 stock (of {len(sp)})"
        return ds, b

    if kind in ("sectors", "week_sectors"):
        if kind == "week_sectors":
            wk = week_change(SECTOR_ETFS, day)
            if wk is None:
                raise RuntimeError("historique insuffisant pour la semaine")
            chg = wk
        else:
            chg = {s: q[s]["chg"] for s in SECTOR_ETFS if s in q}
        if len(chg) < 11:
            raise RuntimeError(f"{len(chg)} ETF de secteurs seulement")
        vals, fmt = _signed(chg)
        lbl = dict(SECTOR_ETFS)
        ds = _ds("m_sectors", "S&P 500 SECTORS", "Sector ETF price change, %",
                 fmt, gap_fmt=lambda v: f"{v:.2f} points", no_ratio=True)
        b = _board(vals, lbl, day, "THIS WEEK" if kind == "week_sectors" else "TODAY", "sector", [])
        b["plural"] = "sectors"
        b["entity"] = "sector"
        b["median_note"] = "Median sector (of 11)"
        ds["axis_note"] = "BARS START AT THE LOWEST VALUE"
        b["rows"] = 11
        return ds, b

    if kind == "mag7":
        chg = {s: q[s]["chg"] for s in MAG7 if s in q}
        if len(chg) < 7:
            raise RuntimeError("cotations des Magnificent 7 incomplètes")
        vals, fmt = _signed(chg)
        ds = _ds("m_mag7", "THE MAGNIFICENT 7 STOCKS", "Price change, %", fmt, gap_fmt=lambda v: f"{v:.2f} points", no_ratio=True)
        b = _board(vals, {s: s for s in MAG7}, day, "TODAY", "of the 7", [f"{s} is {n}." for s, n in MAG7.items()])
        b["rows"] = 7
        b["median_note"] = "Median of the Magnificent 7"
        ds["axis_note"] = "BARS START AT THE LOWEST VALUE"
        return ds, b

    if kind in ("week_gainers", "week_losers"):
        wk = week_change(sp, day)
        if wk is None:
            raise RuntimeError("historique insuffisant pour la semaine")
        sign = 1 if kind == "week_gainers" else -1
        top = sorted(wk, key=lambda s: -sign * wk[s])[:10]
        vals = {s: abs(wk[s]) for s in top}
        med = sorted(wk.values())[len(wk) // 2]
        fmt = (lambda v: f"+{v:.2f}%") if sign == 1 else (lambda v: f"-{v:.2f}%")
        ds = _ds("m_" + kind.replace("week_", ""), "S&P 500 WEEKLY " + ("GAINERS" if sign == 1 else "LOSERS"),
                 "Price change over 5 trading days, %", fmt, gap_fmt=lambda v: f"{v:.2f} points")
        b = _board(vals, names, day, "THIS WEEK", "S&P 500 stock", ctx(top) + [f"Median S&P 500 stock moved {pct(med)} this week."])
        b["median_note"] = f"Median S&P 500 stock (of {len(wk)})"
        b["median_value"] = med
        ds["median_fmt"] = pct
        return ds, b

    raise ValueError(f"classement inconnu : {kind}")


GROUP_COLORS = {"Tech & Comms": "#1C70B0", "Health Care": "#248C60", "Energy & Industry": "#E88C1E", "Other": "#BE2440"}
_TECH = {"Technology", "Information Technology", "Communication Services"}
_HEALTH = {"Healthcare", "Health Care"}
_ENERGY = {"Energy", "Industrials", "Utilities", "Basic Materials", "Materials"}
ETF_SECTOR = {"XLK": "Technology", "XLC": "Communication Services", "XLV": "Healthcare", "XLE": "Energy", "XLI": "Industrials",
              "XLB": "Basic Materials", "XLU": "Utilities", "XLF": "Financial Services", "XLY": "Consumer Cyclical",
              "XLP": "Consumer Defensive", "XLRE": "Real Estate"}


def group_of(sector):
    """Catégorie de couleur d'un secteur (4 catégories fixes, les mêmes sur toutes les images)."""
    if sector in _TECH:
        return "Tech & Comms"
    if sector in _HEALTH:
        return "Health Care"
    if sector in _ENERGY:
        return "Energy & Industry"
    return "Other"


def build(kind, snap):
    """(ds, board) d'un classement ; lève MarketClosed/RuntimeError si les données manquent."""
    ds, b = _build(kind, snap)
    cons, q = snap["constituents"], snap["quotes"]
    sec = lambda s: ETF_SECTOR.get(s) or cons.get(s, {}).get("sector", "")  # noqa: E731
    b["groups"] = {k: group_of(sec(k)) for k in b["values"]}
    b["group_colors"] = GROUP_COLORS
    if kind not in ("sectors", "week_sectors"):
        b["subnames"] = {k: (q[k]["name"] if k in q else cons.get(k, {}).get("name", "")) for k in b["values"]}
    if kind in ("gainers", "losers", "mcap", "volume", "week_gainers", "week_losers"):
        n = sum(1 for s in snap["quotes"] if s in snap["constituents"])
        b["facts_extra"] = b.get("facts_extra", []) + [f"Ranked among {n} S&P 500 stocks."]
    return ds, b


# Deux classements par jour (créneau 1 = après la clôture, créneau 2 = en soirée). Chaque créneau est une liste
# de repli : le premier classement qui fonctionne est publié. Samedi : classement de la semaine sur la dernière séance.
PLAN = {
    0: [["week_gainers", "gainers"], ["sectors"]],
    1: [["gainers"], ["mcap"]],
    2: [["losers"], ["volume"]],
    3: [["gainers"], ["sectors"]],
    4: [["week_sectors", "sectors"], ["mag7"]],
    5: [None, ["week_losers"]],       # créneau 1 : infographie statistique (voir scheduler.run_info)
}
KINDS = ["gainers", "losers", "mcap", "volume", "sectors", "mag7", "week_gainers", "week_losers", "week_sectors"]


def todays_slots(weekday):
    """[créneau 1, créneau 2] : listes de classements de repli (None = autre travail ce jour-là)."""
    slots = PLAN.get(weekday, [None, None])
    # volume / capitalisation indisponibles avec le repli gratuit : on retombe sur un autre classement
    return [(sl + [k for k in ("sectors", "mag7", "gainers") if k not in sl]) if sl else sl for sl in slots]


def last_snapshot(max_age_days=4):
    """Dernière séance enregistrée (pour le samedi) ; MarketClosed si trop ancienne."""
    t = C.read("today.json", {})
    if not t.get("day") or (C.now_ny().date() - dt.date.fromisoformat(t["day"])).days > max_age_days:
        raise MarketClosed("aucune séance récente enregistrée")
    return load_snapshot(t["day"])
