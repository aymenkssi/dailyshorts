"""Publication sur la Page Facebook « marchés » (Page, jeton et mode test propres à ce service)."""
import os
import shutil
import time

import requests

from publish import platforms as P

from . import common as C


def proxies():
    """Proxy (par exemple américain) réservé aux appels Facebook : MARKETS_PROXY=http://utilisateur:motdepasse@hôte:port
    ou socks5h://hôte:port. Vide = connexion directe. Les autres appels (données, actualités) ne passent pas par là."""
    u = os.environ.get("MARKETS_PROXY", "").strip()
    return {"http": u, "https": u} if u else None


def fb_get(url, **kw):
    return requests.get(url, proxies=proxies(), **kw)


def fb_post(url, **kw):
    return requests.post(url, proxies=proxies(), **kw)


def page_token():
    """(identifiant de Page, jeton de Page). MARKETS_FB_ACCESS_TOKEN, sinon le jeton déjà utilisé pour l'autre Page
    (un jeton d'utilisateur système couvre toutes les Pages du portefeuille business)."""
    page = os.environ.get("MARKETS_FB_PAGE_ID", "").strip()
    tok = os.environ.get("MARKETS_FB_ACCESS_TOKEN") or os.environ.get("FB_ACCESS_TOKEN") or os.environ.get("IG_ACCESS_TOKEN", "")
    if not page or page == "..." or not tok or tok == "...":
        raise RuntimeError("Page non configurée : MARKETS_FB_PAGE_ID et un jeton (MARKETS_FB_ACCESS_TOKEN ou FB_ACCESS_TOKEN) dans markets.env")
    try:
        r = fb_get(f"{P._fb_base()}/{page}", params={"fields": "access_token", "access_token": tok}, timeout=30)
        if r.ok and r.json().get("access_token"):
            return page, r.json()["access_token"]
    except requests.RequestException:
        pass
    return page, tok


def _fail(r):
    raise RuntimeError(f"Facebook {r.status_code} : {r.text[:400]}")


def post_text(text):
    page, token = page_token()
    r = fb_post(f"{P._fb_base()}/{page}/feed", timeout=90, data={"message": text, "published": "true", "access_token": token})
    if not r.ok:
        _fail(r)
    return r.json().get("id", "")


def post_photo(jpg, text):
    page, token = page_token()
    with open(jpg, "rb") as f:
        r = fb_post(f"{P._fb_base()}/{page}/photos", timeout=180,
                          data={"caption": text, "published": "true", "access_token": token}, files={"source": f})
    if not r.ok:
        _fail(r)
    return r.json().get("post_id") or r.json().get("id", "")


def send(kind, text, jpg=None, test=True):
    """Publie (ou, en mode test, enregistre dans output/markets/test/ sans rien envoyer). Renvoie un identifiant lisible."""
    if test:
        d = C.OUT / "test"
        d.mkdir(parents=True, exist_ok=True)
        stem = f"{time.strftime('%Y%m%d-%H%M%S')}-{kind.replace(':', '-')}"
        (d / f"{stem}.txt").write_text(text)
        if jpg:
            shutil.copy(jpg, d / f"{stem}.jpg")
        return f"TEST (rien envoyé) → output/markets/test/{stem}"
    return "facebook " + (post_photo(jpg, text) if jpg else post_text(text))
