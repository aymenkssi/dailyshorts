"""Planificateur du service « marchés » (heure de New York), piloté par les réglages de l'admin.

- classements : deux par jour, après la clôture (16:40 par défaut) et en soirée (20:00) ; samedi : classement de la semaine ;
- actualités : en semaine de 6 h 30 à 21 h, toutes les 20 minutes ; plafond par jour, écart minimal entre deux publications ;
- infographie statistique (États-Unis / monde) : samedi ;
- calendrier des résultats : dimanche 18 h ;
- file d'approbation : publie ce que tu as approuvé dans l'admin ; commandes des boutons de l'admin.
Tout ce qui est publié passe par markets.publish.send : en mode test, rien ne part vers Facebook.
"""
import datetime as dt
import os
import sys
import time
import traceback

from . import common as C
from . import data as D
from . import news as N
from . import publish as PUB
from . import queue as Q
from . import render as R

TICK = 30
NEWS_EVERY = int(os.environ.get("MARKETS_NEWS_EVERY_MIN", 20)) * 60
NEWS_GAP = int(os.environ.get("MARKETS_NEWS_GAP_MIN", 45)) * 60
NEWS_FROM, NEWS_TO = (6, 30), (21, 0)
RETRY_WAIT = 20 * 60
MAX_TRIES = 3


def st():
    return C.read("state.json", {})


def save(s):
    C.write("state.json", s)


def _hm(t):
    h, m = t.split(":")
    return int(h), int(m)


def _after(now, hm):
    return (now.hour, now.minute) >= hm


def _backoff(s, job, now):
    """True si le travail doit attendre avant un nouvel essai."""
    return time.time() < s.get("retry", {}).get(job, 0)


def _fail(s, job, err):
    tries = s.setdefault("tries", {})
    tries[job] = tries.get(job, 0) + 1
    s.setdefault("retry", {})[job] = time.time() + RETRY_WAIT
    C.emit(f"ÉCHEC {job} (essai {tries[job]}/{MAX_TRIES}) : {str(err)[:300]}")
    s["last_error"] = {"job": job, "error": str(err)[:300], "ts": time.time()}


def publish(kind, text, jpg, settings, extra=None):
    try:
        res = PUB.send(kind, text, jpg, test=settings["markets_test"])
        ok = True
    except Exception as e:  # noqa: BLE001
        res, ok = str(e)[:300], False
    Q.record({"kind": kind, "text": text[:600], "result": res, "ok": ok, "test": settings["markets_test"], **(extra or {})})
    C.emit(("publié : " if ok else "ÉCHEC de publication : ") + f"{kind} → {res}")
    if not ok:
        raise RuntimeError(res)
    return res


# ---------------- classements ----------------
def run_slot(s, settings, now, slot):
    """Publie le classement du créneau 1 ou 2 du jour (en essayant les classements de repli dans l'ordre)."""
    day = now.date().isoformat()
    group = D.todays_slots(now.weekday())[slot - 1]
    done = s.setdefault("boards", {}).setdefault(day, [])
    if not group or f"slot{slot}" in done or done == ["closed"]:
        return
    try:
        snap = D.last_snapshot() if now.weekday() == 5 else D.snapshot()
    except D.MarketClosed as e:
        if now.hour >= 21:  # les cotations auraient dû arriver : jour férié
            s["boards"][day] = ["closed"]
            C.emit(f"pas de classement aujourd'hui : {e}")
        else:
            s.setdefault("retry", {})["boards"] = time.time() + 15 * 60
            C.emit(f"cotations pas encore à jour, nouvel essai dans 15 min : {e}")
        return
    publish_board(group, snap, settings)
    done.append(f"slot{slot}")


def publish_board(group, snap, settings):
    last = None
    for kind in group:
        try:
            post = R.make(kind, snap, C.OUT / "boards")
            publish("board:" + kind, post["text"], post["jpg"], settings, {"title": post["title"]})
            return kind
        except D.MarketClosed:
            raise
        except Exception as e:  # noqa: BLE001  -> essaie le classement de repli
            last = e
            C.emit(f"classement {kind} impossible : {str(e)[:200]}")
    raise last


def run_board_now(settings, now, kind):
    """Bouton de l'admin : un classement précis, tout de suite (republié même s'il l'a déjà été)."""
    snap = D.snapshot() if now.weekday() < 5 else D.last_snapshot()
    publish_board([kind], snap, settings)


# ---------------- actualités ----------------
def _similar(a, b):
    wa, wb = set(a.lower().split()), set(b.lower().split())
    return bool(wa and wb) and len(wa & wb) / min(len(wa), len(wb)) >= 0.6


def run_news(s, settings, now, force=False):
    day = now.date().isoformat()
    s.setdefault("news", {})
    if s["news"].get(day, 0) >= settings["markets_news_max"] and not force:
        return
    if not force and time.time() - s.get("last_news", 0) < NEWS_GAP:
        return
    items = N.collect()
    if not items:
        return
    C.emit(f"actualités : {len(items)} nouveaux éléments à noter")
    scores = N.score(items)
    low = [i for i in items if i["id"] in scores and scores[i["id"]][0] < settings["markets_news_min_score"]]
    N.mark_seen(low + [i for i in items if i["id"] not in scores])
    good = sorted((i for i in items if i["id"] in scores and scores[i["id"]][0] >= settings["markets_news_min_score"]),
                  key=lambda i: (-scores[i["id"]][0], i["tier"], -i["ts"]))
    recent = [t for ts, t in s.get("topics", []) if time.time() - ts < 24 * 3600]
    for it in good:
        score, topic = scores[it["id"]]
        if any(_similar(topic, t) for t in recent):
            N.mark_seen([it])
            continue
        text = N.write_post(it, link=settings["markets_news_link"])
        N.mark_seen([it])
        if not text:
            continue
        s["topics"] = [x for x in s.get("topics", []) if time.time() - x[0] < 24 * 3600] + [[time.time(), topic]]
        meta = {"title": it["title"][:140], "source": it["source"], "score": score, "topic": topic}
        if settings["markets_news_approval"] and not force:
            Q.add({"id": it["id"], "kind": "news", "text": text, **meta})
            C.emit(f"actualité en attente d'approbation : {it['title'][:90]} (note {score:g})")
        else:
            publish("news", text, None, settings, meta)
            s["news"][day] = s["news"].get(day, 0) + 1
            s["last_news"] = time.time()
        return
    C.emit("actualités : rien d'assez important cette fois")


# ---------------- infographie statistique du samedi ----------------
def run_info(s, settings, now):
    out = C.OUT / "info" / now.date().isoformat()
    post = R.make_info(now.date().isoformat(), out)
    publish("info", post["text"], post["jpg"], settings, {"title": post["title"]})


# ---------------- calendrier des résultats ----------------
def run_earnings(s, settings, now):
    start = now.date() + dt.timedelta(days=(7 - now.weekday()) % 7 or 7) if now.weekday() != 6 else now.date() + dt.timedelta(days=1)
    text = N.earnings_week_post(start, start + dt.timedelta(days=4))
    if not text:
        C.emit("calendrier des résultats : pas assez de sociétés du S&P 500, publication ignorée")
        return
    publish("earnings", text, None, settings, {"title": f"Earnings week of {start.isoformat()}"})


# ---------------- file d'approbation et commandes ----------------
def run_queue(s, settings):
    day = C.now_ny().date().isoformat()
    for it in Q.items():
        if it.get("status") != "approved":
            continue
        try:
            publish("news", it["text"], None, settings, {"title": it.get("title", ""), "source": it.get("source", "")})
            Q.set_status(it["id"], "published")
            s.setdefault("news", {})[day] = s["news"].get(day, 0) + 1
            s["last_news"] = time.time()
        except Exception as e:  # noqa: BLE001
            C.emit(f"publication de l'élément approuvé impossible : {str(e)[:200]}")
            Q.set_status(it["id"], "pending")


def run_commands(s, settings, now):
    for cmd in Q.commands():
        Q.pop_command(cmd)
        C.emit(f"commande reçue : {cmd}")
        try:
            if cmd.startswith("board_"):
                run_board_now(settings, now, cmd[6:])
            elif cmd == "news":
                run_news(s, settings, now, force=True)
            elif cmd == "earnings":
                run_earnings(s, settings, now)
            elif cmd == "info":
                run_info(s, settings, now)
        except Exception as e:  # noqa: BLE001
            C.emit(f"commande {cmd} : échec ({str(e)[:250]})")
            s["last_error"] = {"job": cmd, "error": str(e)[:300], "ts": time.time()}


# ---------------- boucle ----------------
def tick():
    from shorts import store
    settings = store.get_settings()
    now = C.now_ny()
    s = st()
    tok = os.environ.get("MARKETS_FB_ACCESS_TOKEN") or os.environ.get("FB_ACCESS_TOKEN") or os.environ.get("IG_ACCESS_TOKEN", "")
    configured = bool(os.environ.get("MARKETS_FB_PAGE_ID", "").strip() and tok.strip() and tok.strip() != "...")
    C.write("heartbeat.json", {"ts": time.time(), "on": settings["markets_on"], "test": settings["markets_test"], "configured": configured})
    if not settings["markets_on"]:
        return
    day = now.date().isoformat()
    s["boards"] = {d: v for d, v in s.get("boards", {}).items() if d >= (now.date() - dt.timedelta(days=7)).isoformat()}
    s["news"] = {d: v for d, v in s.get("news", {}).items() if d >= (now.date() - dt.timedelta(days=7)).isoformat()}
    Q.expire()
    run_commands(s, settings, now)
    run_queue(s, settings)

    weekday = now.weekday() < 5
    # classements : deux créneaux par jour (après la clôture, puis en soirée)
    if now.weekday() < 6:
        for slot, key in ((1, "markets_board_at"), (2, "markets_board2_at")):
            job = f"boards{slot}:{day}"
            group = D.todays_slots(now.weekday())[slot - 1]
            if group and _after(now, _hm(settings[key])) and f"slot{slot}" not in s.get("boards", {}).get(day, []) \
                    and s.get("boards", {}).get(day) != ["closed"] and not _backoff(s, "boards", now) \
                    and s.get("tries", {}).get(job, 0) < MAX_TRIES:
                try:
                    run_slot(s, settings, now, slot)
                except Exception as e:  # noqa: BLE001
                    s.setdefault("tries", {})[job] = s.get("tries", {}).get(job, 0) + 1
                    _fail(s, "boards", e)
    # actualités
    if settings["markets_news"] and weekday and NEWS_FROM <= (now.hour, now.minute) < NEWS_TO and time.time() - s.get("news_poll", 0) >= NEWS_EVERY \
            and not _backoff(s, "news", now):
        s["news_poll"] = time.time()
        try:
            run_news(s, settings, now)
        except Exception as e:  # noqa: BLE001
            _fail(s, "news", e)
    # infographie statistique : samedi, à l'heure choisie
    if settings["markets_info"] and now.weekday() == 5 and _after(now, _hm(settings["markets_info_at"])) and s.get("info") != day \
            and not _backoff(s, "info", now):
        try:
            run_info(s, settings, now)
            s["info"] = day
        except Exception as e:  # noqa: BLE001
            s["info_tries"] = s.get("info_tries", 0) + 1
            if s["info_tries"] >= MAX_TRIES:
                s["info"], s["info_tries"] = day, 0
            _fail(s, "info", e)
    # calendrier des résultats : dimanche à partir de 18 h
    if settings["markets_earnings"] and now.weekday() == 6 and _after(now, (18, 0)) and s.get("earnings") != day and not _backoff(s, "earnings", now):
        try:
            run_earnings(s, settings, now)
            s["earnings"] = day
        except Exception as e:  # noqa: BLE001
            s["earnings_tries"] = s.get("earnings_tries", 0) + 1
            if s["earnings_tries"] >= MAX_TRIES:
                s["earnings"] = day
            _fail(s, "earnings", e)
    save(s)


def main():
    C.emit("service marchés démarré")
    while True:
        try:
            tick()
        except Exception:  # noqa: BLE001  -> le service ne s'arrête jamais
            C.emit("erreur inattendue :\n" + traceback.format_exc()[-800:])
        time.sleep(TICK)


if __name__ == "__main__":
    sys.exit(main())
