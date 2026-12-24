"""Chemins, journal, état et requêtes HTTP communs au service marchés."""
import datetime as dt
import hashlib
import os
import re
import sys
import time
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from shorts import store  # noqa: E402

NY = ZoneInfo("America/New_York")
STATE = store.STATE / "markets"
OUT = store.OUTPUT / "markets"
LOG_FILE = OUT / "markets.log"
# Certains sites officiels (Fed, BLS) refusent les clients sans identité : agent navigateur + contact (MARKETS_CONTACT = ton e-mail)
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36 ClosingRanksBot/1.0"
                    + (f" (contact: {os.environ['MARKETS_CONTACT']})" if os.environ.get("MARKETS_CONTACT") else ""),
      "Accept": "application/rss+xml, application/xml, text/xml, application/json;q=0.9, */*;q=0.8"}


def now_ny():
    return dt.datetime.now(NY)


def emit(line):
    stamp = now_ny().strftime("%Y-%m-%d %H:%M:%S ET")
    text = f"[{stamp}] {line}"
    print(text, flush=True)
    try:
        OUT.mkdir(parents=True, exist_ok=True)
        with open(LOG_FILE, "a") as f:
            f.write(text + "\n")
    except OSError:
        pass


def read(name, default):
    return store._read(STATE / name, default)


def write(name, data):
    store._write(STATE / name, data)


def get_json(url, params=None, retries=3, timeout=45, headers=None):
    """GET JSON avec nouveaux essais ; l'erreur finale ne contient jamais la clé d'API."""
    err = None
    for attempt in range(retries):
        try:
            r = requests.get(url, params=params, timeout=timeout, headers={**UA, **(headers or {})})
            if r.status_code in (401, 402, 403):
                raise RuntimeError(f"accès refusé ({r.status_code}) par {url.split('?')[0]} : clé absente, invalide ou offre insuffisante")
            if r.status_code == 429:
                raise RuntimeError(f"quota dépassé (429) sur {url.split('?')[0]}")
            r.raise_for_status()
            return r.json()
        except RuntimeError:
            raise
        except (requests.RequestException, ValueError) as e:
            err = re.sub(r"(apikey|token|api_key)=[^&\s'\"]+", r"\1=***", str(e), flags=re.I)
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"{url.split('?')[0]} : {err}")


def get_text(url, retries=3, timeout=45):
    err = None
    for attempt in range(retries):
        try:
            r = requests.get(url, timeout=timeout, headers=UA)
            r.raise_for_status()
            try:
                return r.content.decode("utf-8-sig")   # sinon requests devine mal l'encodage (flux de la Fed avec BOM)
            except UnicodeDecodeError:
                return r.text
        except requests.RequestException as e:
            err = e
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"{url} : {err}")


def count_call(n=1):
    """Compte les appels FMP du jour (offre gratuite : 250 par jour) ; lève une erreur au-delà du plafond."""
    day = now_ny().date().isoformat()
    c = read("calls.json", {})
    if c.get("day") != day:
        c = {"day": day, "fmp": 0}
    if c["fmp"] + n > int(os.environ.get("FMP_DAILY_LIMIT", 240)):
        raise RuntimeError(f"plafond de {os.environ.get('FMP_DAILY_LIMIT', 240)} appels FMP par jour atteint")
    c["fmp"] += n
    write("calls.json", c)


def digest(s):
    return hashlib.sha1(s.encode("utf-8", "ignore")).hexdigest()[:16]


def numbers(text):
    """Tous les nombres d'un texte, sans séparateur de milliers (pour vérifier qu'aucun chiffre n'est inventé)."""
    return {n.replace(",", "").rstrip(".") for n in re.findall(r"\d[\d,]*\.?\d*", text)}
