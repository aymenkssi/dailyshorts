"""Actualités importantes pour la Page : collecte → note d'importance (IA) → rédaction (IA) → contrôles → texte.

Garde-fous, tous appliqués par du code (l'IA ne décide pas seule) :
- sources : communiqués officiels (Fed, SEC, BLS) et fil d'actualité Finnhub, jamais de page recopiée ;
- le texte est une reformulation : aucun nombre absent de la source, pas plus de 7 mots d'affilée identiques ;
- ni conseil, ni prévision, ni lien/ticker inventé ; mention de la source et « not financial advice ».
"""
import html
import json
import os
import re
import time
import xml.etree.ElementTree as ET

from . import common as C
from . import data as D

OFFICIAL = [
    ("Federal Reserve", "https://www.federalreserve.gov/feeds/press_all.xml"),
    ("U.S. SEC", "https://www.sec.gov/news/pressreleases.rss"),
    ("U.S. Bureau of Labor Statistics", "https://www.bls.gov/feed/bls_latest.rss"),
]
MAX_AGE_H = 8
FORBIDDEN = re.compile(
    r"\b(buy|sell|short it|should|must|guarantee[ds]?|price target|recommend\w*|to the moon|can't lose|will (?:surge|soar|crash|plunge|skyrocket|"
    r"rally|tank|double)|going to (?:surge|soar|crash|plunge)|act now|don't miss)\b", re.I)
HASHTAGS = "#stocks #markets #investing"
DISCLAIMER = "Not financial advice."


# ---------------- collecte ----------------
def _clean(t):
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", t or "")).split())


def _tag(el):
    return el.tag.rsplit("}", 1)[-1].lower()


def _epoch(txt):
    from email.utils import parsedate_to_datetime
    try:
        return parsedate_to_datetime(txt).timestamp()
    except (TypeError, ValueError):
        import datetime as dt
        try:
            return dt.datetime.fromisoformat((txt or "").replace("Z", "+00:00")).timestamp()
        except ValueError:
            return 0.0


def parse_feed(xml_text, source, tier=1):
    """RSS 2.0 ou Atom → éléments normalisés."""
    out = []
    try:
        root = ET.fromstring(xml_text.lstrip("\ufeff \r\n\t"))
    except ET.ParseError as e:
        raise RuntimeError(f"réponse qui n'est pas un flux RSS (page web ou blocage ?) : {xml_text[:60]!r}") from e
    for it in root.iter():
        if _tag(it) not in ("item", "entry"):
            continue
        f = {_tag(c): c for c in it}
        title = _clean(f["title"].text) if "title" in f else ""
        link = (f["link"].text or f["link"].get("href", "")) if "link" in f else ""
        summ = _clean((f.get("description") or f.get("summary") or f.get("content") or ET.Element("x")).text or "")
        when = _epoch((f.get("pubdate") or f.get("published") or f.get("updated") or ET.Element("x")).text)
        if title and link:
            out.append({"id": C.digest(link.strip()), "title": title, "summary": summ[:600], "url": link.strip(),
                        "source": source, "ts": when, "tier": tier})
    return out


def official_items():
    extra = [tuple(x.split("|", 1)) for x in os.environ.get("MARKETS_RSS_EXTRA", "").split(",") if "|" in x]
    out = []
    for name, url in OFFICIAL + extra:
        try:
            out += parse_feed(C.get_text(url), name, tier=1)
        except Exception as e:  # noqa: BLE001  -> une source en panne ne bloque pas les autres
            C.emit(f"source {name} indisponible : {str(e)[:150]}")
    return out


def finnhub_items():
    key = os.environ.get("FINNHUB_API_KEY", "").strip()
    if not key or key == "...":
        return []
    try:
        rows = C.get_json("https://finnhub.io/api/v1/news", params={"category": "general", "token": key})
    except RuntimeError as e:
        C.emit(f"Finnhub indisponible : {e}")
        return []
    out = []
    for r in rows if isinstance(rows, list) else []:
        if r.get("headline") and r.get("url"):
            out.append({"id": C.digest(r["url"]), "title": _clean(r["headline"]), "summary": _clean(r.get("summary"))[:600],
                        "url": r["url"], "source": r.get("source") or "Finnhub", "ts": float(r.get("datetime") or 0), "tier": 2})
    return out


def movers_items(min_move=7.0, max_symbols=3):
    """Actualités des sociétés du S&P 500 qui ont le plus bougé à la dernière séance (cotations déjà enregistrées)."""
    key = os.environ.get("FINNHUB_API_KEY", "").strip()
    t = C.read("today.json", {})
    if not key or key == "..." or not t.get("quotes"):
        return []
    import datetime as dt
    day = dt.date.fromisoformat(t["day"])
    if (C.now_ny().date() - day).days > 1:
        return []
    cons = D.constituents()
    big = sorted((s for s in t["quotes"] if s in cons and abs(t["quotes"][s]["chg"]) >= min_move), key=lambda s: -abs(t["quotes"][s]["chg"]))[:max_symbols]
    out = []
    for sym in big:
        q = t["quotes"][sym]
        try:
            rows = C.get_json("https://finnhub.io/api/v1/company-news", params={
                "symbol": sym, "from": (day - dt.timedelta(days=1)).isoformat(), "to": day.isoformat(), "token": key})
        except RuntimeError as e:
            C.emit(f"Finnhub {sym} indisponible : {e}")
            continue
        for r in (rows if isinstance(rows, list) else [])[:2]:
            if r.get("headline") and r.get("url"):
                lead = f"{q['name']} ({sym}) moved {q['chg']:+.1f}% in the last trading session. "
                out.append({"id": C.digest(r["url"]), "title": _clean(r["headline"]), "summary": (lead + _clean(r.get("summary")))[:600],
                            "url": r["url"], "source": r.get("source") or "Finnhub", "ts": float(r.get("datetime") or 0), "tier": 2})
    return out


def collect():
    """Éléments récents, jamais traités, sans doublon d'un fil à l'autre."""
    seen = C.read("seen.json", {})
    keys = {v.get("k") for v in seen.values()}
    fresh, now = [], time.time()
    for it in official_items() + finnhub_items() + movers_items():
        tkey = " ".join(re.sub(r"[^a-z0-9 ]", "", it["title"].lower()).split()[:8])
        if it["id"] in seen or tkey in keys or not it["ts"] or now - it["ts"] > MAX_AGE_H * 3600:
            continue
        keys.add(tkey)
        it["tkey"] = tkey
        fresh.append(it)
    return sorted(fresh, key=lambda i: (i["tier"], -i["ts"]))


def mark_seen(items):
    """Retient les éléments étudiés (publiés ou écartés) pour ne pas les réexaminer ; oubli après 3 jours."""
    now = time.time()
    seen = {k: v for k, v in C.read("seen.json", {}).items() if now - v.get("t", 0) < 3 * 86400}
    for it in items:
        seen[it["id"]] = {"k": it.get("tkey", ""), "t": now}
    C.write("seen.json", seen)


# ---------------- IA ----------------
def llm_json(system, user, check, max_tokens=900):
    """Interroge les modèles dans l'ordre habituel (Claude, FreeLLMAPI, Cloudflare) ; `check` valide et renvoie le résultat."""
    from shorts import script_writer as sw
    last = None
    for ep in [e for e in sw._endpoints("write") for _ in range(2)]:
        try:
            txt = re.sub(r"^```(?:json)?|```$", "", sw._chat(ep, system, user, temperature=0.3, max_tokens=max_tokens).strip(), flags=re.M)
            return check(json.loads(txt[txt.find("{"):txt.rfind("}") + 1]))
        except Exception as e:  # noqa: BLE001
            last = e
            C.emit(f"  IA actualités ({ep[0]}) : refusé ({str(e)[:140]})")
    raise RuntimeError(f"IA indisponible : {last}")


SCORE_SYS = (
    "You are the news editor of a US stock-market social media page followed by retail investors. "
    "Score each item from 0 to 10 for how important and market-relevant it is TODAY for US equity investors: "
    "9-10 = market-moving (Fed rate decision or statement, CPI/jobs/GDP release, major index move, mega-cap earnings or merger, "
    "major SEC or regulatory action on markets); 7-8 = clearly relevant (notable earnings, big sector news, important economic data); "
    "0-6 = minor, local, opinion, promotional, repeated, or not about US markets. "
    'Reply with JSON only: {"items": [{"id": "...", "score": 0, "topic": "3-5 word topic"}]}.'
)


def score(items):
    """{id: (score, topic)} pour les éléments donnés (40 au plus)."""
    items = items[:40]
    user = "\n".join(f"{i['id']} | {i['source']} | {i['title']} | {i['summary'][:220]}" for i in items)

    def check(d):
        ok = {x["id"]: (float(x["score"]), str(x.get("topic", ""))[:60]) for x in d["items"] if x.get("id") in {i["id"] for i in items}}
        if not ok:
            raise ValueError("aucune note exploitable")
        return ok
    return llm_json(SCORE_SYS, user, check, max_tokens=2500)


WRITE_SYS = (
    "You write one short Facebook post (English) for a US stock-market information page, from ONE news item. "
    "Rules: neutral and factual; 2-3 sentences, 250-450 characters; you may start with one fitting emoji; "
    "rewrite in your own words (never copy phrases); use ONLY facts and numbers present in the item; "
    "no investment advice, no 'buy/sell/should', no price predictions, no hype; no links; no hashtags; "
    "name the source organization once in the text. "
    'Reply with JSON only: {"text": "..."}.'
)


def _longest_run(a, b):
    """Plus longue suite de mots identique entre deux textes (contrôle d'originalité)."""
    wa = re.findall(r"[a-z0-9']+", a.lower())
    wb = " ".join(re.findall(r"[a-z0-9']+", b.lower()))
    best = 0
    for i in range(len(wa)):
        for n in range(best + 1, len(wa) - i + 1):
            if " ".join(wa[i:i + n]) in wb:
                best = n
            else:
                break
    return best


def check_text(text, item):
    """Lève ValueError si le texte ne respecte pas les règles ; sinon renvoie le texte nettoyé."""
    text = text.strip()
    src = f"{item['title']} {item['summary']} {item['source']}"
    if not 120 <= len(text) <= 560:
        raise ValueError(f"longueur {len(text)}")
    extra = C.numbers(text) - C.numbers(src)
    if extra:
        raise ValueError(f"nombres absents de la source : {sorted(extra)}")
    if FORBIDDEN.search(text):
        raise ValueError(f"formulation interdite : {FORBIDDEN.search(text).group(0)}")
    if re.search(r"https?://|www\.|#\w", text):
        raise ValueError("lien ou hashtag dans le texte")
    for t in re.findall(r"\$[A-Z]{1,5}\b", text):
        if t not in src:
            raise ValueError(f"ticker absent de la source : {t}")
    run = _longest_run(text, item["title"] + " " + item["summary"])
    if run > 7:
        raise ValueError(f"{run} mots recopiés de la source")
    return text


def write_post(item, link=True):
    """Texte final de la publication, ou None si aucune rédaction valable."""
    user = f"Source: {item['source']}\nTitle: {item['title']}\nSummary: {item['summary'] or '(none)'}"
    try:
        text = llm_json(WRITE_SYS, user, lambda d: check_text(str(d["text"]), item), max_tokens=500)
    except RuntimeError as e:
        C.emit(f"  rédaction impossible : {e}")
        if item["tier"] != 1:
            return None
        text = f"{item['source']}: {item['title']}"  # communiqué officiel (domaine public) : titre tel quel
    parts = [text, "", f"Source: {item['source']}" + (f"\n{item['url']}" if link else ""), DISCLAIMER, "", HASHTAGS]
    return "\n".join(parts)


# ---------------- calendrier des résultats ----------------
def earnings_week_post(start, end):
    """Texte du dimanche : les plus grosses sociétés du S&P 500 qui publient leurs résultats la semaine à venir."""
    import datetime as dt
    rows = D.fmp("earnings-calendar", **{"from": start.isoformat(), "to": end.isoformat()})
    cons = D.constituents()
    mcap = {s: v.get("mcap", 0) for s, v in C.read("today.json", {}).get("quotes", {}).items()}
    mine = [r for r in rows if isinstance(rows, list) and r.get("symbol") in cons and r.get("date")]
    if len(mine) < 3:
        return None
    best = sorted(mine, key=lambda r: -mcap.get(r["symbol"], 0))[:14]
    by_day = {}
    for r in sorted(best, key=lambda r: r["date"]):
        by_day.setdefault(r["date"], []).append(r["symbol"])
    lines = [f"📅 Earnings week ahead ({start.strftime('%b %d')}–{end.strftime('%b %d')}): S&P 500 companies reporting", ""]
    for d, syms in by_day.items():
        lines.append(f"{dt.date.fromisoformat(d).strftime('%a %b %d')}: {', '.join(syms)}")
    lines += ["", "Which report are you watching? 👇", "", "Source: Financial Modeling Prep earnings calendar. Dates can change.", DISCLAIMER, "", HASHTAGS + " #earnings"]
    return "\n".join(lines)
