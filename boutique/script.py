"""Le script de la vidéo produit : écrit par l'IA à partir de la fiche produit, puis contrôlé.

Règles fixes, vérifiées par du code (pas seulement demandées à l'IA) :
- le personnage est virtuel : il ne dit jamais avoir utilisé, testé, acheté ou porté le produit ;
- rien d'autre que la fiche : pas de promesse de santé, de résultat garanti, ni d'urgence inventée ;
- pas de prix si la fiche n'en donne pas.
Un script qui enfreint une règle est refusé et redemandé ; s'il n'y a pas moyen, la journée échoue
(rien n'est publié) et le journal dit pourquoi.
"""
import json
import re

from boutique import llm
from boutique import products

WORDS_PER_SECOND = 2.8  # débit mesuré de la voix française de Kokoro (ff_siwis) à vitesse 1.0, pauses comprises

# Le personnage parle de son expérience personnelle du produit : interdit (c'est un faux témoignage)
EXPERIENCE = [
    r"\bj['’]\s*(?:l['’]|les\s+|en\s+)?(?:utilise|use|adore|achète|porte|teste|essaie|essaye|applique|mets)\b",
    r"\bj['’]\s*(?:l['’]|les\s+|en\s+)?ai\s+(?:testé|essayé|acheté|commandé|adoré|reçu|utilisé|porté|pris|appliqué|mis)",
    r"\bje\s+(?:l['’]|les\s+|le\s+|la\s+|m['’]en\s+)?(?:utilise|teste|porte|mets|achète|applique|sers)\b",
    r"\bje\s+ne\s+(?:peux|pourrais)\s+plus\s+m['’]en\s+passer",
    r"\bdepuis\s+que\s+j['’]",
    r"\bdepuis\s+\w+\s+(?:jours?|semaines?|mois|ans?)\s*,?\s*(?:je|j['’])",
    r"\bj['’]en\s+suis\s+(?:fan|ravie|accro|folle|dingue)",
    r"\b(?:ma|mes|mon)\s+(?:peau|cheveux|teint|visage|corps|cuisine|appartement|maison|voiture|chien|chat|bébé)\b",
    r"\bchez\s+moi\b",
    r"\bpersonnellement\b",
    r"\bmoi\s*,?\s*j['’]",
    r"\b(?:testé|approuvé)\s+par\s+moi\b",
]
# Promesses et pressions : autorisées seulement si la fiche produit les contient mot pour mot
CLAIMS = [
    r"\bguéri\w*", r"\bsoign\w*", r"\bmiracle\w*", r"\bmiraculeu\w*", r"\bcliniquement\b",
    r"\bgaranti\w*", r"\b100\s?%", r"\bmeilleur\w*\s+du\s+monde\b", r"\bsans\s+aucun\s+risque\b",
    r"\bstock\s+limité\b", r"\bdernières?\s+pièces?\b", r"\bplus\s+que\s+\d+", r"\bdépêche[sz]?[- ]?(?:toi|vous)\b",
    r"\bce\s+soir\s+seulement\b", r"\boffre\s+limitée\b", r"\bavant\s+qu['’]il\s+ne\s+soit\s+trop\s+tard\b",
]
PRICE = re.compile(r"\d[\d\s,.]*\s*(?:€|euros?\b)|€\s*\d", re.I)


def _text(script):
    return " ".join([script.get("caption", "")] + [s.get("narration", "") for s in script.get("scenes", [])])


def compliance_issues(script, product):
    """Liste des règles enfreintes (vide si le script est conforme)."""
    text = _text(script)
    low = text.lower()
    facts = " ".join([product.get("facts", ""), product.get("price", ""), product.get("angle", "")]).lower()
    issues = []
    for pat in EXPERIENCE:
        m = re.search(pat, low)
        if m:
            issues.append(f"faux témoignage (« {m.group(0)} ») : le personnage est virtuel, il présente "
                          "le produit sans dire l'avoir utilisé")
    for pat in CLAIMS:
        m = re.search(pat, low)
        if m and not re.search(pat, facts):
            issues.append(f"promesse ou pression absente de la fiche produit (« {m.group(0)} »)")
    if not product.get("price") and PRICE.search(text):
        issues.append("prix cité alors que la fiche n'en donne pas")
    return issues


def validate(product, seconds):
    """Fonction de validation pour llm.call : structure, longueur, médias, règles."""
    n_media = len(product["media"])
    target = seconds * WORDS_PER_SECOND

    def check(data):
        scenes = data.get("scenes")
        if not isinstance(scenes, list) or not 3 <= len(scenes) <= 14:
            raise ValueError("il faut entre 3 et 14 plans")
        for k in ("title", "caption"):
            if not isinstance(data.get(k), str) or not data[k].strip():
                raise ValueError(f"champ « {k} » manquant")
        tags = data.get("hashtags") or []
        data["hashtags"] = [re.sub(r"[#\s]", "", str(t)) for t in tags if str(t).strip()][:6]
        for s in scenes:
            if s.get("type") not in ("persona", "product"):
                raise ValueError("chaque plan doit être de type persona ou product")
            if not str(s.get("narration", "")).strip():
                raise ValueError("plan sans narration")
            if s["type"] == "persona":
                if not str(s.get("shot", "")).strip():
                    raise ValueError("plan du personnage sans description (shot)")
            else:
                try:
                    s["media"] = int(s.get("media"))
                except (TypeError, ValueError):
                    raise ValueError("plan produit sans numéro de média")
                if not 0 <= s["media"] < n_media:
                    raise ValueError(f"média {s['media']} inexistant (il y en a {n_media})")
        if not any(s["type"] == "product" for s in scenes):
            raise ValueError("aucun plan ne montre le produit")
        if not any(s["type"] == "persona" for s in scenes):
            raise ValueError("le personnage n'apparaît jamais")
        words = sum(len(s["narration"].split()) for s in scenes)
        if not 0.7 * target <= words <= 1.35 * target:
            raise ValueError(f"{words} mots au lieu d'environ {round(target)}")
        issues = compliance_issues(data, product)
        if issues:
            raise ValueError("script refusé : " + " ; ".join(issues))
        return data

    return check


SYSTEM = """Tu écris des scripts de vidéos TikTok courtes, en français, présentées par un personnage VIRTUEL
(une présentatrice générée par IA, signalée comme telle à l'écran). Les vidéos font la promotion d'un produit
vendu sur TikTok Shop, avec un lien d'affiliation.

Règles absolues (un script qui en enfreint une sera rejeté automatiquement) :
1. Le personnage n'existe pas : il ne dit JAMAIS avoir utilisé, testé, essayé, acheté, reçu ou porté le
   produit, ni parler de « sa peau », « sa maison », « chez moi », « depuis que je l'utilise »… Il PRÉSENTE
   le produit : ce que c'est, à quoi il sert, comment il marche, pour qui, ce qui le rend pratique.
2. Tu n'affirmes rien qui ne soit pas dans la fiche produit. Aucune promesse de santé, de résultat
   garanti, de « miracle ». Aucune urgence inventée (« stock limité », « dépêche-toi »…).
3. Pas de prix si la fiche n'en donne pas. Pas de comparaison avec une marque concurrente nommée.
4. Ton naturel de créatrice de contenu, phrases courtes, à l'oral."""


def write(product, persona, seconds=30):
    """Script de la vidéo du jour pour ce produit (dict validé)."""
    words = round(seconds * WORDS_PER_SECOND)
    media_list = "\n".join(
        f"  {i} : {'vidéo' if products.is_video(m) else 'photo'} « {m} »" for i, m in enumerate(product["media"]))
    user = f"""Fiche produit (seule source d'information autorisée) :
- Nom : {product['name']}
- Prix : {product.get('price') or 'non communiqué (ne cite aucun prix)'}
- Caractéristiques et usage : {product['facts']}
- Public visé : {product.get('audience') or 'non précisé'}
- Angle souhaité : {product.get('angle') or 'au choix'}

Médias réels du produit filmés par le créateur (les plans « product » les montrent, dans l'ordre que tu choisis) :
{media_list}

Personnage : {persona['name']}, ton {persona['tone']}.

Écris une vidéo verticale d'environ {seconds} secondes :
- Narration totale : environ {words} mots (entre {round(words * 0.8)} et {round(words * 1.2)}).
- {max(4, words // 13)} à {max(5, words // 8)} plans ; chaque narration fait 5 à 16 mots.
- Plan 1 : le personnage face caméra, une accroche forte en moins de 2 secondes (une question, un problème
  du quotidien, une surprise), sans dire le nom du produit tout de suite.
- Ensuite, alterne : plans « product » (le produit en vrai, chaque média au moins une fois si possible ; les
  vidéos pour les démonstrations) et plans « persona » (le personnage explique, réagit).
- Dernier plan : invitation à découvrir le produit via le lien de la vidéo, sans pression.
- « shot » (plans persona seulement), en anglais, 10 à 30 mots : cadrage (medium shot, close-up…), expression,
  geste. Le produit n'apparaît JAMAIS dans ces plans (mains vides ou gestes naturels).
- « caption » : la légende TikTok, 1 ou 2 phrases, sans hashtag.

Réponds UNIQUEMENT avec un objet JSON, sans markdown :
{{
  "title": "titre interne court",
  "caption": "légende TikTok",
  "hashtags": ["3 à 6 hashtags sans #"],
  "scenes": [
    {{"type": "persona", "narration": "mots dits pendant ce plan", "shot": "medium shot, smiling, ..."}},
    {{"type": "product", "narration": "mots dits pendant ce plan", "media": 0}}
  ]
}}"""
    check = validate(product, seconds)
    script = llm.call(SYSTEM, user, check, max_tokens=4000)
    return review(script, product, check)


def review(script, product, check):
    """Relecture par un second passage : retire ce qui n'est pas dans la fiche. Le script relu doit passer la
    même validation ; sinon on garde le premier (déjà conforme)."""
    user = (f"Fiche produit :\n{json.dumps({k: product.get(k, '') for k in ('name', 'price', 'facts', 'audience')}, ensure_ascii=False)}\n\n"
            f"Script :\n{json.dumps(script, ensure_ascii=False)}\n\n"
            "Vérifie chaque affirmation du script contre la fiche produit. Réécris uniquement les phrases qui "
            "affirment quelque chose d'absent de la fiche, ou où le personnage parle d'une expérience personnelle "
            "du produit. Garde la même structure (mêmes plans, mêmes types, mêmes numéros de média) et à peu "
            "près le même nombre de mots. Réponds UNIQUEMENT avec le JSON complet corrigé.")
    try:
        return llm.call(SYSTEM, user, check, purpose="check", tries=1, max_tokens=4000, temperature=0.3)
    except Exception as e:  # noqa: BLE001
        print(f"  relecture impossible, script initial conservé (il est déjà conforme) : {str(e)[:200]}")
        return script


def full_caption(script, disclosure):
    """Légende à coller dans TikTok : texte, mention obligatoire, hashtags."""
    tags = " ".join(f"#{t}" for t in script.get("hashtags", []))
    return f"{script['caption'].strip()}\n\n{disclosure}\n{tags}".strip()
