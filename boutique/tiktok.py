"""Envoi de la vidéo produit en brouillon dans la boîte de réception TikTok du compte de la BOUTIQUE.

Réutilise l'envoi de la chaîne d'histoires (publish/platforms.py), avec un jeton à part
(state/boutique/tiktok_token.json, créé depuis Admin > Boutique > Réglages > « Connecter le compte TikTok ») :
le compte de la boutique n'est pas celui de la chaîne.

Seul le mode brouillon existe, volontairement : l'API de TikTok ne permet pas d'ajouter le lien produit
TikTok Shop. Tu finis la publication dans l'appli (légende, produit, mentions).
"""
import json
import os
import time

import requests

from boutique import store
from publish import platforms

TOKEN = store.STATE / "tiktok_token.json"


def token():
    if not TOKEN.exists():
        raise RuntimeError("compte TikTok de la boutique non connecté (Admin > Boutique > Réglages)")
    tok = json.loads(TOKEN.read_text())
    if time.time() > tok.get("expires_at", 0) - 600:
        r = requests.post(f"{platforms.TT}/oauth/token/", data={
            "client_key": os.environ["TIKTOK_CLIENT_KEY"],
            "client_secret": os.environ["TIKTOK_CLIENT_SECRET"],
            "grant_type": "refresh_token", "refresh_token": tok["refresh_token"]}, timeout=60)
        r.raise_for_status()
        new = r.json()
        tok.update(access_token=new["access_token"], refresh_token=new["refresh_token"],
                   expires_at=time.time() + new["expires_in"])
        store.write(TOKEN, tok)
    return tok["access_token"]


def send_draft(video):
    """Envoie la vidéo en brouillon ; renvoie un message de résultat."""
    h = {"Authorization": f"Bearer {token()}", "Content-Type": "application/json; charset=UTF-8"}
    video = platforms.light_copy(video)
    pid = platforms._tiktok_upload(h, f"{platforms.TT}/post/publish/inbox/video/init/", {}, video)
    st = platforms._tiktok_status(h, pid, {"SEND_TO_USER_INBOX", "PUBLISH_COMPLETE"})
    return f"brouillon envoyé dans la boîte de réception TikTok de la boutique ({st}, publish_id {pid})"
