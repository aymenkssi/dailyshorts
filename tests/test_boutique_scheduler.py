import datetime as dt
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Europe/Paris")


def test_tick_generates_then_waits_for_approval(tmp_state, monkeypatch):
    from boutique import scheduler
    from boutique import store
    monkeypatch.setattr(scheduler, "LOG_FILE", tmp_state / "output" / "scheduler.log")
    monkeypatch.setattr(scheduler, "PERSONA_FLAG", tmp_state / "state" / "persona" / ".regen")
    calls = []

    def fake_run(day, label, args, retries=0):
        calls.append(args)
        if args == ["--no-publish"]:
            (store.day_dir(day) / "final.mp4").write_bytes(b"x")
        else:
            store.set_flag(day, "done")
        return True

    monkeypatch.setattr(scheduler, "run", fake_run)
    store.save_settings({"generate_at": "06:00", "publish_at": "12:00", "require_approval": True, "publish_tiktok": True,
                         "auto_days": [0, 1, 2, 3, 4, 5, 6]})
    day = "2026-12-12"
    scheduler.tick(dt.datetime(2026, 12, 12, 5, 0, tzinfo=TZ))
    assert calls == []                                    # trop tôt
    scheduler.tick(dt.datetime(2026, 12, 12, 6, 1, tzinfo=TZ))
    assert calls == [["--no-publish"]]                    # création
    scheduler.tick(dt.datetime(2026, 12, 12, 12, 5, tzinfo=TZ))
    assert len(calls) == 1                                # pas approuvée : rien n'est envoyé
    store.set_flag(day, "approved")
    scheduler.tick(dt.datetime(2026, 12, 12, 12, 6, tzinfo=TZ))
    assert calls[-1] == [] and store.day_status(day)["state"] == "envoyée"
    scheduler.tick(dt.datetime(2026, 12, 12, 12, 7, tzinfo=TZ))
    assert len(calls) == 2                                # déjà envoyée


def test_tick_generate_now_and_failed_generation_not_looping(tmp_state, monkeypatch):
    from boutique import scheduler
    from boutique import store
    monkeypatch.setattr(scheduler, "LOG_FILE", tmp_state / "output" / "scheduler.log")
    monkeypatch.setattr(scheduler, "PERSONA_FLAG", tmp_state / "state" / "persona" / ".regen")
    calls = []
    monkeypatch.setattr(scheduler, "run", lambda day, label, args, retries=0: calls.append(args) or False)
    store.save_settings({"generate_at": "06:00", "auto_days": "5"})  # le 12/12/2026 est un samedi (5)
    now = dt.datetime(2026, 12, 12, 7, 0, tzinfo=TZ)
    scheduler.tick(now)
    scheduler.tick(now)
    assert len(calls) == 1                                # échec : pas de boucle infinie
    store.set_flag("2026-12-12", "generate_now")          # bouton « Créer la vidéo maintenant »
    scheduler.tick(now)
    assert len(calls) == 2


def test_on_demand_by_default(tmp_state, monkeypatch):
    """Aucun jour coché : rien n'est créé tout seul, seulement avec « Créer la vidéo maintenant »."""
    from boutique import scheduler, store
    monkeypatch.setattr(scheduler, "LOG_FILE", tmp_state / "output" / "scheduler.log")
    monkeypatch.setattr(scheduler, "PERSONA_FLAG", tmp_state / "state" / "persona" / ".regen")
    calls = []
    monkeypatch.setattr(scheduler, "run", lambda day, label, args, retries=0: calls.append(args) or True)
    assert store.get_settings()["auto_days"] == "" and store.schedule_text() == "à la demande"
    now = dt.datetime(2026, 12, 12, 9, 0, tzinfo=TZ)
    scheduler.tick(now)
    assert calls == []
    store.set_flag("2026-12-12", "generate_now")
    scheduler.tick(now)
    assert calls == [["--no-publish"]]
    store.save_settings({"auto_days": [0, 3]})
    assert store.schedule_text() == "lundi, jeudi à 06:00"


def test_remix_flag(tmp_state, monkeypatch):
    from boutique import scheduler, store
    monkeypatch.setattr(scheduler, "LOG_FILE", tmp_state / "output" / "scheduler.log")
    monkeypatch.setattr(scheduler, "PERSONA_FLAG", tmp_state / "state" / "persona" / ".regen")
    calls = []
    monkeypatch.setattr(scheduler, "run", lambda day, label, args, retries=0: calls.append(args) or True)
    day = "2026-12-12"
    store.day_dir(day).mkdir(parents=True)
    (store.day_dir(day) / "final.mp4").write_bytes(b"x")
    store.set_flag(day, "remix")
    scheduler.tick(dt.datetime(2026, 12, 12, 9, 0, tzinfo=TZ))
    assert calls == [["--remix", "--no-publish"]] and not store.has_flag(day, "remix")
