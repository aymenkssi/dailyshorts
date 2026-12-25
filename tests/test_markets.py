"""Tests du service marchés avec données simulées (aucun réseau). Lancer : python tests/test_markets.py"""
import datetime as dt
import os
import random
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
tmp = Path(tempfile.mkdtemp())
from shorts import store  # noqa: E402

store.STATE, store.OUTPUT = tmp / "state", tmp / "output"
store.SETTINGS_FILE = store.STATE / "settings.json"
from markets import common as C, data as D, news as N, queue as Q, render as R, publish as PUB, scheduler as S  # noqa: E402

for mod in (C, Q):
    mod.STATE = store.STATE / "markets"
C.OUT = store.OUTPUT / "markets"
C.LOG_FILE = C.OUT / "markets.log"

random.seed(1)
now = C.now_ny()
TODAY = now.date()
ts = dt.datetime.combine(TODAY, dt.time(16, 0), C.NY).timestamp()
syms = [f"S{i:03d}" for i in range(500)]
_orig_constituents, _orig_quotes = D.constituents, D.quotes
D.constituents = lambda: {s: {"name": f"Company {i}", "sector": "Tech"} for i, s in enumerate(syms)}


def fake_quotes(symbols, ts=ts):
    return {s: {"price": 50 + i % 200, "chg": random.uniform(-6, 7), "mcap": 1e9 * (500 - i), "vol": 1e6 * (1 + i % 40),
                "name": f"Company {i}", "ts": ts} for i, s in enumerate(symbols)} | \
           {e: {"price": 100.0, "chg": random.uniform(-2, 2), "mcap": 0.0, "vol": 1e6, "name": e, "ts": ts} for e in list(D.SECTOR_ETFS) + list(D.MAG7)}


D.quotes = fake_quotes
ok = 0


def check(name, cond):
    global ok
    assert cond, name
    ok += 1
    print("ok  ", name)


# 1. classements : tous les types se dessinent
snap = D.snapshot()
check("snapshot enregistré", C.read("history.json", {}).get(TODAY.isoformat(), {}).get("complete"))
I_ai = R.I.ai_texts
R.I.ai_texts = lambda ds, b: None
hist = C.read("history.json", {})
base = hist[TODAY.isoformat()]["px"]
for k in range(1, 7):  # historique factice de 6 séances pour les classements hebdomadaires
    d = (TODAY - dt.timedelta(days=7 - k)).isoformat()
    hist[d] = {"complete": True, "px": {s: v * random.uniform(0.9, 1.05) for s, v in base.items()}}
C.write("history.json", hist)
for kind in D.KINDS:
    post = R.make(kind, snap, C.OUT / "boards")
    check(f"classement {kind}", Path(post["jpg"]).stat().st_size > 20000 and "Not financial advice" in post["text"])

# 2. données périmées ou clôture absente → MarketClosed
D.quotes = lambda symbols: fake_quotes(symbols, ts=ts - 3 * 86400)
C.write("history.json", {})
try:
    D.snapshot(force=True)
    check("données périmées refusées", False)
except D.MarketClosed:
    check("données périmées refusées", True)
D.quotes = fake_quotes
D.quotes_few = None

# 3. flux RSS
RSS = """<rss><channel><item><title>Federal Reserve issues FOMC statement</title><link>https://x.test/a</link>
<description>The Committee decided to maintain the target range at 4-1/4 to 4-1/2 percent.</description>
<pubDate>{d}</pubDate></item></channel></rss>"""
from email.utils import format_datetime  # noqa: E402
items = N.parse_feed(RSS.format(d=format_datetime(dt.datetime.now(dt.timezone.utc))), "Federal Reserve")
check("flux RSS lu", len(items) == 1 and items[0]["tier"] == 1)
ATOM = '<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>T</title><link href="https://y.test/b"/><updated>2026-01-02T10:00:00Z</updated></entry></feed>'
check("flux Atom lu", len(N.parse_feed(ATOM, "X")) == 1)

# 4. garde-fous du texte
it = {"title": "Acme Corp reports record quarterly revenue of $12.5 billion", "summary": "Revenue rose 8% from a year earlier, the company said Tuesday.",
      "source": "Reuters", "tier": 2, "url": "https://r.test/1"}
good = "📈 Acme Corp said its quarterly revenue reached $12.5 billion, an 8% increase from the same period last year, according to Reuters."
check("texte conforme accepté", N.check_text(good, it) == good)
for label, bad in [
    ("nombre inventé", good.replace("8%", "18%")),
    ("conseil d'achat", good + " Investors should buy the stock before it climbs."),
    ("prévision", good + " The shares will surge next week for sure."),
    ("lien", good + " Read https://x.test now."),
    ("ticker inventé", good + " Watch $ZZZ."),
    ("copie de la source", "Acme Corp reports record quarterly revenue of $12.5 billion and revenue rose 8% from a year earlier, the company said Tuesday, per Reuters."),
    ("trop court", "Acme did well."),
]:
    try:
        N.check_text(bad, it)
        check("refusé : " + label, False)
    except ValueError:
        check("refusé : " + label, True)

# 5. rédaction : bonne réponse, puis mauvaise (repli officiel / abandon)
calls = []
def fake_llm(sys_, user, chk, max_tokens=900):
    """Comme le vrai llm_json : une erreur de contrôle ou d'IA devient RuntimeError."""
    try:
        if not calls:
            raise ValueError("IA indisponible")
        return chk({"text": calls[0]})
    except Exception as e:  # noqa: BLE001
        raise RuntimeError(str(e))


N.llm_json = fake_llm
calls.append(good)
p = N.write_post(it)
check("post assemblé", "Source: Reuters" in p and p.endswith("#stocks #markets #investing") and "Not financial advice." in p)
calls.clear()
check("source non officielle sans IA : pas de post", N.write_post(it) is None)
off = dict(it, tier=1, source="Federal Reserve")
check("officiel sans IA : repli en titre", "Federal Reserve: Acme" in N.write_post(off))
calls.append(good + " buy now")
check("texte refusé par le code : abandon", N.write_post(it) is None)

# 5b. actualités des plus gros mouvements du jour
os.environ["FINNHUB_API_KEY"] = "k"
snap_now = C.read("today.json", {})
snap_now["quotes"]["S007"]["chg"] = 12.3
C.write("today.json", snap_now)
_gj = C.get_json
C.get_json = lambda url, params=None, **k: [{"headline": "Company 7 wins a big contract", "summary": "Deal worth $2 billion.", "url": "https://n.test/7", "datetime": time.time(), "source": "Reuters"}] if "company-news" in url else _gj(url, params, **k)
mv = N.movers_items()
check("mouvement du jour : actualité reprise avec le % dans la source", len(mv) == 1 and "+12.3%" in mv[0]["summary"])
C.get_json = _gj


# 5c. repli gratuit : offre FMP sans accès (402) → Wikipédia + Finnhub
_real_get_text, _real_get_json, _real_sleep = C.get_text, C.get_json, time.sleep
sym = lambda i: chr(65 + i // 676) + chr(65 + i // 26 % 26) + chr(65 + i % 26)  # noqa: E731
rows = "".join(f'<tr>\n<td><a rel="nofollow" class="external text" href="https://x/{sym(i)}">{sym(i)}</a>\n</td>\n<td><a href="/wiki/C{i}" title="C">Company {i}</a></td>\n<td>{"Information Technology" if i % 2 else "Financials"}</td>\n<td>Hardware</td></tr>' for i in range(500))
wiki_html = '<table class="infobox"><tr><td>A</td><td>b</td><td>c</td></tr></table><table class="wikitable sortable sticky-header" id="constituents">\n<tbody><tr><th>Symbol</th><th>Security</th></tr>' + rows + "</tbody></table><table><tr><td>X</td></tr></table>"
os.environ["FINNHUB_API_KEY"] = "k"
os.environ["FMP_API_KEY"] = "k"
for f in ("sp500.json", "provider.json", "history.json", "today.json"):
    (C.STATE / f).unlink(missing_ok=True) if hasattr(C, "STATE") else None
C.write("sp500.json", {}); C.write("provider.json", {}); C.write("history.json", {}); C.write("today.json", {})
now_ts = time.time()


def fake_json(url, params=None, **k):
    if "financialmodelingprep" in url:
        raise RuntimeError("accès refusé (402) par " + url)
    if "finnhub.io/api/v1/quote" in url:
        return {"c": 100.0, "dp": random.uniform(-3, 3), "t": now_ts}
    return _real_get_json(url, params, **k)


C.get_text = lambda url, **k: wiki_html if "wikipedia" in url else _real_get_text(url, **k)
C.get_json = fake_json
time.sleep = lambda x: None
_mock_cons, _mock_quotes = D.constituents, D.quotes
D.constituents, D.quotes = _orig_constituents, _orig_quotes
try:
    cons_fb = D.constituents()
    check("repli : liste du S&P 500 lue sur Wikipédia", len(cons_fb) == 500 and cons_fb[sym(1)]["sector"] == "Information Technology")
    q_fb = D.quotes([sym(1), sym(2)])
    check("repli : cotations Finnhub sans volume", len(q_fb) == 2 and q_fb[sym(1)]["vol"] == 0.0)
    check("repli : le refus FMP est mémorisé pour la journée", D._fmp_refused())
    try:
        ds_v, _ = D.build("volume", {"day": C.now_ny().date().isoformat(), "quotes": {s: {**q_fb[sym(1)], "name": s} for s in cons_fb}, "constituents": cons_fb})
        check("repli : classement volume refusé", False)
    except RuntimeError:
        check("repli : classement volume refusé (données absentes)", True)
    sl = D.todays_slots(2)
    check("repli : créneaux avec classements de secours", sl[1][0] == "volume" and "sectors" in sl[1])
finally:
    C.get_text, C.get_json, time.sleep = _real_get_text, _real_get_json, _real_sleep
    D.constituents, D.quotes = _mock_cons, _mock_quotes
    C.write("provider.json", {})

# 5d. proxy réservé à Facebook
os.environ.pop("MARKETS_PROXY", None)
check("proxy : aucun par défaut", PUB.proxies() is None)
os.environ["MARKETS_PROXY"] = "socks5h://u:p@10.0.0.1:1080"
seen = {}
_rg = PUB.requests.get
PUB.requests.get = lambda url, **k: seen.update(proxies=k.get("proxies")) or type("R", (), {"ok": True, "json": lambda self: {}})()
PUB.fb_get("https://graph.facebook.com/x")
PUB.requests.get = _rg
check("proxy : appliqué aux appels Facebook", seen["proxies"] == {"http": "socks5h://u:p@10.0.0.1:1080", "https": "socks5h://u:p@10.0.0.1:1080"})
os.environ.pop("MARKETS_PROXY")

# 6. file d'approbation, historique
Q.add({"id": "abc12345abc12345", "kind": "news", "text": "x", "title": "t"})
check("file : ajout", len(Q.items()) == 1)
Q.set_status("abc12345abc12345", "approved")
check("file : approbation", Q.items()[0]["status"] == "approved")
Q.push_command("news")
check("commande", Q.commands() == ["news"] and Q.pop_command("news") and not Q.commands())

# 7. publication en mode test : rien n'est envoyé
PUB.requests.post = lambda *a, **k: (_ for _ in ()).throw(AssertionError("envoi réseau en mode test"))
r = PUB.send("news", "hello", None, test=True)
check("mode test : aucun envoi", "TEST" in r and list((C.OUT / "test").glob("*.txt")))

# 8. planificateur : un tour complet, puis pas de doublon
store.save_settings({"markets_on": True, "markets_test": True, "markets_board_at": "00:00", "markets_board2_at": "00:00"})
S.N.collect = lambda: []
S.tick()
done = C.read("state.json", {}).get("boards", {}).get(TODAY.isoformat(), [])
if TODAY.weekday() < 5:
    check("planificateur : deux classements publiés dans la journée", done == ["slot1", "slot2"] and sum(1 for p in Q.posts() if p["kind"].startswith("board:")) == 2)
    n = len(Q.posts())
    S.tick()
    check("planificateur : pas de doublon", len(Q.posts()) == n)
else:
    check("planificateur : rien le week-end", not done)

# 9. infographie statistique du samedi (données Census simulées), même moteur et même style
import json  # noqa: E402
from shorts import infographic as INF  # noqa: E402
geo = json.loads((ROOT / "assets" / "us_states.json").read_text())
vals = {k: random.uniform(55000, 110000) for k in geo}
INF.census_fetch = lambda d: (2024, vals)
store.save_settings({"info_europe": False, "info_world": False, "info_china": False, "info_americas": False})  # pas de réseau : États-Unis seulement
R.I.ai_texts = I_ai if False else (lambda ds, b: None)
INF.ai_texts = lambda ds, b: None
post = R.make_info("2026-12-26", C.OUT / "info" / "t")
from PIL import Image  # noqa: E402
check("infographie : image 1440x1800", Image.open(post["jpg"]).size == (1440, 1800))
check("infographie : texte sans emoji de médaille", "\U0001F947" not in post["text"] and "#" in post["text"])
Q.push_command("info")
n = len(Q.posts())
S.tick()
check("infographie : commande de l'admin publiée (mode test)", len(Q.posts()) == n + 1 and Q.posts()[-1]["kind"] == "info")
print(f"\n{ok} contrôles réussis")
