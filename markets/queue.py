"""File d'approbation et historique des publications (fichiers JSON de state/markets/), sans dépendance externe :
utilisé aussi par l'interface d'administration."""
import datetime as dt
import time

from shorts import store

STATE = store.STATE / "markets"


def _r(name, default):
    return store._read(STATE / name, default)


def _w(name, data):
    store._write(STATE / name, data)


def items():
    return _r("queue.json", [])


def add(entry):
    q = items()
    q.append({"status": "pending", "created": time.time(), **entry})
    _w("queue.json", q[-60:])


def set_status(item_id, status):
    q = items()
    for it in q:
        if it.get("id") == item_id and it.get("status") in ("pending", "approved"):
            it["status"] = status
            it["decided"] = time.time()
            _w("queue.json", q)
            return True
    return False


def expire(hours=10):
    """Les actualités en attente depuis trop longtemps ne sont plus d'actualité."""
    q, changed = items(), False
    for it in q:
        if it.get("status") == "pending" and time.time() - it.get("created", 0) > hours * 3600:
            it["status"] = "expired"
            changed = True
    if changed:
        _w("queue.json", q)


def posts():
    return _r("posts.json", [])


def record(entry):
    p = posts()
    p.append({"ts": time.time(), "day": dt.date.today().isoformat(), **entry})
    _w("posts.json", p[-300:])


def commands():
    d = STATE / "cmd"
    return sorted(x.name for x in d.iterdir()) if d.exists() else []


def push_command(name):
    d = STATE / "cmd"
    d.mkdir(parents=True, exist_ok=True)
    (d / name).touch()


def pop_command(name):
    f = STATE / "cmd" / name
    if f.exists():
        f.unlink()
        return True
    return False
