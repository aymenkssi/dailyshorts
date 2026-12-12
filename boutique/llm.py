"""Appel aux modèles de langage avec validation de la réponse.

Réutilise l'accès de la chaîne d'histoires (shorts/script_writer.py) : Claude (abonnement) puis FreeLLMAPI
puis Cloudflare, avec la même bascule quand la limite de l'abonnement Claude est atteinte.
"""
import json
import re

from shorts import script_writer as sw


def parse_json(text):
    """Premier objet JSON de la réponse (les balises ```json éventuelles sont retirées)."""
    text = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.M).strip()
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("pas d'objet JSON dans la réponse")
    return json.loads(text[start:end + 1])


def call(system, user, validate, purpose="write", tries=2, max_tokens=6000, temperature=0.8):
    """Essaie chaque modèle (tries fois) jusqu'à obtenir un JSON que validate(data) accepte.
    validate lève une exception (avec un message lisible) si la réponse ne convient pas, et renvoie les données."""
    err = None
    for ep in sw._endpoints(purpose):
        for _ in range(tries):
            try:
                return validate(parse_json(sw._chat(ep, system, user, temperature=temperature, max_tokens=max_tokens)))
            except Exception as e:  # noqa: BLE001  -> erreur ou réponse refusée : on réessaie puis on passe au suivant
                err = e
                print(f"  {ep[0]}/{ep[3]} : échec ({str(e)[:200]})")
                if ep[0] == "claude" and sw._CLAUDE_OFF:
                    print("  limite de l'abonnement Claude atteinte : FreeLLMAPI prend le relais")
                    break
    raise RuntimeError(f"Texte impossible à générer : {err}")
