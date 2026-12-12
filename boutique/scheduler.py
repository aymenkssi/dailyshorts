"""Planificateur de la boutique (conteneur « boutique », à côté de celui de la chaîne d'histoires).
Piloté par Admin > Boutique > Réglages ; il relit tout chaque minute. Lancement : python -m boutique.scheduler

- auto_days + generate_at : création automatique certains jours (sans l'envoyer) ; sinon à la demande
  (bouton « Créer la vidéo maintenant »)
- publish_at  : envoi en brouillon TikTok (si la validation est exigée : seulement une fois approuvée)
- actions de l'admin : « Créer maintenant », « Envoyer maintenant », remontage avec les clips d'avatar parlant,
  nouveau portrait du personnage
Il rattrape une étape manquée au démarrage, réessaie après un échec et fait le ménage des anciens jours.
Tout ce qu'il affiche est aussi écrit dans output/boutique/scheduler.log, lu par l'admin.
"""
import datetime as dt
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from boutique import persona, store  # noqa: E402

TZ = ZoneInfo(os.environ.get("RUN_TZ", "Europe/Paris"))
RETRIES = int(os.environ.get("RUN_RETRIES", 2))
RETRY_WAIT = int(os.environ.get("RUN_RETRY_MINUTES", 20)) * 60
KEEP_OUTPUT_DAYS = int(os.environ.get("KEEP_OUTPUT_DAYS", 30))
LOG_FILE = store.OUTPUT / "scheduler.log"
PERSONA_FLAG = persona.DIR / ".regen"


def emit(line):
    print(line, flush=True)
    try:
        with open(LOG_FILE, "a") as f:
            f.write(line + "\n")
    except OSError:
        pass


def log(msg):
    emit(f"[{dt.datetime.now(TZ):%Y-%m-%d %H:%M:%S}] {msg}")


def run(day, label, args, retries=RETRIES):
    """Lance boutique.main (avec nouveaux essais) ; renvoie True si tout a réussi."""
    store.set_flag(day, "running")
    try:
        for attempt in range(1, retries + 2):
            log(f"{label} du {day} (essai {attempt})")
            proc = subprocess.Popen([sys.executable, "-m", "boutique.main", "--date", day, *args], cwd=ROOT,
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            for line in proc.stdout:
                emit(line.rstrip("\n"))
            code = proc.wait()
            if code == 0:
                log(f"{label} du {day} : terminé")
                return True
            log(f"{label} du {day} : échec (code {code})")
            if attempt <= retries:
                log(f"nouvel essai dans {RETRY_WAIT // 60} min")
                time.sleep(RETRY_WAIT)
        return False
    finally:
        if store.day_dir(day).exists():
            store.set_flag(day, "running", False)


def cleanup(now):
    for d in store.OUTPUT.iterdir() if store.OUTPUT.exists() else []:
        if d.is_dir() and store.valid_day(d.name) and now.timestamp() - d.stat().st_mtime > KEEP_OUTPUT_DAYS * 86400:
            shutil.rmtree(d, ignore_errors=True)
            log(f"ménage : {d.name} supprimé")
    try:
        lines = LOG_FILE.read_text().splitlines()
        if len(lines) > 3000:
            LOG_FILE.write_text("\n".join(lines[-3000:]) + "\n")
    except OSError:
        pass


def tick(now):
    s = store.get_settings()
    day = now.date().isoformat()
    at = lambda hhmm: dt.datetime.combine(now.date(), dt.time.fromisoformat(hhmm), TZ)  # noqa: E731

    if PERSONA_FLAG.exists():
        PERSONA_FLAG.unlink(missing_ok=True)
        log("nouveau portrait du personnage…")
        subprocess.call([sys.executable, "-m", "boutique.main", "--persona"], cwd=ROOT)

    st = store.day_status(day)
    f = st["flags"]
    if f["rejected"] or f["done"] or f["running"]:
        return
    # clips d'avatar parlant déposés dans l'admin : nouveau montage avec ces clips
    if f["remix"] and st["video"]:
        store.set_flag(day, "remix", False)
        run(day, "remontage avec les clips du personnage", ["--remix", "--no-publish"], retries=0)
        return
    # création : à l'heure prévue (ou rattrapage), une seule série d'essais par jour
    auto = now.weekday() in store.auto_days(s)  # jour de création automatique (sinon : à la demande)
    if not st["video"] and (f["generate_now"] or (auto and not f["gen_tried"] and now >= at(s["generate_at"]))):
        store.set_flag(day, "generate_now", False)
        store.set_flag(day, "gen_tried")
        run(day, "création", ["--no-publish"])
        st = store.day_status(day)
        f = st["flags"]
    # envoi en brouillon TikTok
    if st["video"] and s["publish_tiktok"] and not f["done"] and not f["rejected"]:
        due = now >= at(s["publish_at"]) and not f["failed"]
        allowed = f["approved"] or not s["require_approval"]
        if f["publish_now"] or (due and allowed):
            store.set_flag(day, "publish_now", False)
            if not run(day, "envoi TikTok", []):
                store.set_flag(day, "failed")


def main():
    store.OUTPUT.mkdir(parents=True, exist_ok=True)
    log("planificateur de la boutique démarré")
    last_cleanup = None
    while True:
        now = dt.datetime.now(TZ)
        try:
            tick(now)
            if last_cleanup != now.date():
                cleanup(now)
                last_cleanup = now.date()
        except Exception as e:  # noqa: BLE001  -> on log et on continue la boucle
            log(f"erreur du planificateur : {e}")
        time.sleep(60)


if __name__ == "__main__":
    main()
