"""Vérification de la configuration, à lancer sur le VPS :  docker compose run --rm markets python -m markets.check
Ne publie rien. Contrôle la clé FMP, la liste du S&P 500, les champs de cotation, un classement d'essai,
Finnhub, les flux officiels et la Page Facebook (lecture seule)."""
import os
import sys

from . import common as C
from . import data as D
from . import news as N

OK, KO = "OK  ", "ÉCHEC"
bad = 0


def step(name, fn):
    global bad
    try:
        print(OK, name, "—", fn())
    except Exception as e:  # noqa: BLE001
        bad += 1
        print(KO, name, "—", str(e)[:300])


def fmp_key():
    D._key()
    return "clé présente"


def sp500():
    return f"{len(D.constituents())} sociétés"


def quote_fields():
    q = D.quotes(["AAPL", "MSFT", "XLK"])
    if len(q) < 3:
        raise RuntimeError(f"seulement {len(q)}/3 cotations lisibles : champs de la réponse FMP différents de ceux attendus")
    a = q["AAPL"]
    import datetime as dt
    src = " [source : Finnhub, repli gratuit]" if D._fmp_refused() else ""
    return f"{src}AAPL {a['price']:.2f} ({a['chg']:+.2f}%), cotation du {dt.datetime.fromtimestamp(a['ts'], C.NY):%Y-%m-%d %H:%M} ET"


def snapshot():
    if D._fmp_refused():
        return "repli Finnhub actif : la collecte complète (~9 min, 1 appel par société) n'est pas lancée par ce contrôle ; elle se fera à 16:40 ET"
    try:
        snap = D.snapshot()
    except D.MarketClosed as e:
        return f"marché fermé ou pas à jour (normal le week-end) : {e}"
    out = []
    for kind in ("gainers", "sectors"):
        ds, b = D.build(kind, snap)
        out.append(f"{kind}: {b['rows'] if 'rows' in b else len(b.get('values', []))} lignes")
    return ", ".join(out)


def finnhub():
    if not os.environ.get("FINNHUB_API_KEY", "").strip():
        return "pas de clé (facultatif)"
    return f"{len(N.finnhub_items())} articles"


def rss():
    n = N.official_items()
    return f"{len(n)} communiqués (Fed, SEC, BLS)"


def facebook():
    from . import publish as PUB
    ip = ""
    if PUB.proxies():
        import requests
        try:
            who = requests.get("https://api.ipify.org?format=json", proxies=PUB.proxies(), timeout=20).json()["ip"]
            ip = f" — sortie par le proxy, IP {who}"
        except (requests.RequestException, ValueError, KeyError) as e:
            raise RuntimeError(f"MARKETS_PROXY défini mais injoignable : {str(e)[:120]}")
    page, token = PUB.page_token()
    import requests
    r = PUB.fb_get(f"https://graph.facebook.com/{os.environ.get('FB_GRAPH_VERSION') or 'v23.0'}/{page}", params={"fields": "name,id", "access_token": token}, timeout=30)
    if not r.ok:
        raise RuntimeError(f"{r.status_code} {r.text[:200]} — MARKETS_FB_PAGE_ID doit être l'identifiant numérique de la Page (pas celui du profil personnel)")
    j = r.json()
    own = os.environ.get("MARKETS_FB_ACCESS_TOKEN") or os.environ.get("FB_ACCESS_TOKEN") or os.environ.get("IG_ACCESS_TOKEN", "")
    if token == own or not j.get("name"):
        raise RuntimeError(f"Page vue sans nom (id {j.get('id')}) et sans jeton de Page : le jeton n'a pas les droits sur cette Page. "
                           "Il faut être administrateur de la Page (contrôle total) et un jeton avec pages_show_list, pages_manage_posts, pages_read_engagement ; "
                           "si le jeton est celui d'un utilisateur système, assigner la Page à cet utilisateur dans Meta Business Suite")
    return f"Page « {j.get('name')} » (id {j.get('id')}), jeton de Page obtenu{ip}"


for n, f in [("clé FMP", fmp_key), ("liste S&P 500", sp500), ("champs de cotation", quote_fields), ("classements", snapshot),
             ("Finnhub", finnhub), ("flux officiels", rss), ("Page Facebook", facebook)]:
    step(n, f)
sys.exit(1 if bad else 0)
