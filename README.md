# Daily Shorts — chaque jour une vidéo d'histoire de 4 min + un Short d'accroche

**Installation pas à pas : voir [DEPLOIEMENT.md](DEPLOIEMENT.md).**

## Fonctionnement

| Étape | Service (gratuit) | Secours automatique |
|---|---|---|
| Script de la vidéo longue, puis du Short d'accroche | Claude (ton abonnement Pro/Max, via Claude Code), sinon FreeLLMAPI `auto:smart` (Gemini, Groq, Cerebras, Mistral…) | FreeLLMAPI, puis Cloudflare gpt-oss-120b |
| Vérification des faits | Claude, sinon FreeLLMAPI `fusion` (plusieurs modèles + un juge) | `auto:smart`, puis Cloudflare |
| Images (~33 en 16:9 + ~10 en 9:16, style anime) | Cloudflare FLUX.2 klein, taille la plus nette que permet le quota (jusqu'à 1920 × 1088), un portrait de référence par personnage pour garder les mêmes visages | FreeLLMAPI (NVIDIA, SiliconFlow…) |
| Voix off + minutage des mots | Kokoro, dans le conteneur | — |
| Montage | ffmpeg + Pillow : zoom/pan fluide, fondus enchaînés, poussière de lumière, étalonnage et vignettage, sous-titres mot à mot (1920×1080 et 1080×1920) | — |
| Récapitulatif hebdomadaire | Wikipédia « Current events » (6 jours), script neutre vérifié contre la source, images symboliques sans personne réelle | vidéo d'histoire si l'actualité est indisponible |
| Publication | YouTube et Facebook : vidéo longue + Short (avec le lien vers la longue) ; Instagram et TikTok : le Short | chaque cible indépendante |

Coût : 0 € en plus de ton abonnement Claude (facultatif). Le quota gratuit Cloudflare (10 000 « neurons »/jour) couvre les deux vidéos ; s'il est épuisé, les images passent par FreeLLMAPI. Pas d'animation IA des personnages : aucun service gratuit ne le permet au quotidien.

## Déploiement

Docker Compose derrière Traefik, comme Waselni : `freellmapi` (local uniquement), `shorts` (planificateur interne : création à `GENERATE_AT`, publication à `PUBLISH_AT`, heure de Paris) `admin` (interface d'administration sur `daily.creationapp.academy` : réglages, file de sujets, validation avant publication, historique, statistiques, journal) et `media` (sert `/shorts/*.mp4` pour Instagram et Facebook).

## Commandes

```bash
docker compose up -d --build                                  # démarrer / mettre à jour
docker compose logs -f shorts                                 # suivre le pipeline
docker compose exec shorts python tools/check_services.py     # tester les services
docker compose exec shorts python main.py --no-publish        # générer sans publier
docker compose exec shorts python main.py --date 2026-11-12   # reprendre un jour (étapes faites sautées)
```

## Points d'attention

- **TikTok** : sans audit de ton app TikTok, les publications via API restent privées.
- **Instagram** : via l'API, seules les vidéos de 5 à 90 s vont dans l'onglet Reels : garde `SHORT_SECONDS` sous 90.
- **Facebook** : publication sur une Page (vidéo longue + Reel), jeton de l'utilisateur système du portefeuille business ; vidéos publiques dès la publication.
- **YouTube** : Shorts jusqu'à 3 min ; vidéo marquée « contenu synthétique ». Démarre en `YOUTUBE_PRIVACY=private` pour relire.
- **Exactitude** : même avec `fusion`, des erreurs restent possibles ; les textes sont dans `output/<date>/scripts.json`.
- **FreeLLMAPI** : projet tiers prévu pour un usage personnel ; les conditions de chaque fournisseur s'appliquent. Son tableau de bord est publié sur un sous-domaine, accessible seulement après connexion à l'admin, puis avec son propre mot de passe.
- **Personnaliser** : style visuel → `STYLE` dans `shorts/script_writer.py` ; sous-titres → haut de `shorts/editing.py` ; voix → `KOKORO_VOICE` ; modèles → `.env`.

## Boutique : une vidéo produit par jour (TikTok Shop)

Module `boutique/`, onglet **Boutique** de l'admin, conteneur `boutique` (même image, son propre planificateur :
une vidéo produit ne retarde jamais les vidéos d'histoire).

À chaque vidéo (**à la demande** par défaut, ou certains jours choisis dans Boutique > Réglages), il prend le prochain produit de la file (une fiche + **tes** photos et vidéos de l'échantillon reçu),
écrit un script en français, fait parler un personnage virtuel et monte une vidéo verticale de ~30 s, puis l'envoie
**en brouillon** dans la boîte TikTok du **compte de la boutique** (jeton à part de celui de la chaîne).
Tu ajoutes le lien produit TikTok Shop dans l'appli et tu publies : l'API de TikTok ne permet pas de l'ajouter.

| Étape | Réutilise | Ajout de la boutique |
|---|---|---|
| Script | `shorts/script_writer.py` (Claude, puis FreeLLMAPI, puis Cloudflare) | écrit uniquement à partir de la fiche, relu, puis contrôlé par du code |
| Voix | Kokoro | voix française `ff_siwis`, minutage des mots estimé (Kokoro ne le donne qu'en anglais) |
| Images du personnage | — / `shorts/media_gen.py` (Cloudflare FLUX.2) | par défaut **tes images du personnage** (déposées dans Boutique > Personnage), donc le même visage dans toutes les vidéos ; sinon images générées avec le portrait de référence ; le produit n'est jamais dessiné |
| Montage | `shorts/editing.py` (sous-titres, zoom/pan, parallaxe) | tes photos/vidéos posées entières sur fond flou, mention permanente, bandeau final |
| Envoi | `publish/platforms.py` (TikTok) | brouillon uniquement, compte de la boutique |

Règles vérifiées par le code (`boutique/script.py`), pas seulement demandées à l'IA :

- **« Image virtuelle · Collaboration commerciale »** incrusté pendant toute la vidéo et ajouté à la légende
  (« Image virtuelle » est obligatoire en France pour un personnage généré par IA, loi du 9 juin 2023 ; la mention
  garde ce début même si elle est modifiée dans les réglages) ;
- **pas de faux témoignage** : « je l'utilise », « j'ai testé », « depuis que j'ai… », « ma peau », « chez moi »… →
  script refusé et redemandé ;
- **rien d'autre que la fiche** : « garanti », « miracle », « 100 % », « stock limité », « dépêche-toi »… refusés
  sauf s'ils sont écrits dans la fiche ; pas de prix si la fiche n'en donne pas.

Dans l'appli TikTok, à chaque publication : « Divulgation du contenu commercial » et l'étiquette
« Contenu généré par l'IA » (rappelé sous la vidéo dans l'admin).

```bash
docker compose logs -f boutique                                      # suivre la boutique
docker compose exec boutique python -m boutique.main --persona       # créer le portrait du personnage
docker compose exec boutique python -m boutique.main --no-publish    # créer la vidéo produit du jour
pip install -r requirements-dev.txt && python -m pytest -q tests     # tests de la boutique (sans IA, ffmpeg requis)
```

Fichiers : `state/boutique/` (produits et médias, personnage, réglages, jeton TikTok), `output/boutique/<jour>/`.
Coût : ~1 000 neurons Cloudflare par vidéo produit, pris sur le même quota gratuit que la chaîne.

**Avatar parlant (Higgsfield ou autre)** : sous chaque vidéo, l'admin propose un **kit** (pour chaque plan du
personnage : son image et l'extrait exact de la voix, plus un mode d'emploi). Tu génères l'avatar parlant dans
Higgsfield (image + audio), tu déposes les clips plan par plan, et « Remonter la vidéo » refait le montage avec eux
(`python -m boutique.main --remix`) : les lèvres tombent pile, puisque la voix de la vidéo est la même. Les plans
sans clip restent comme avant ; l'approbation est remise à zéro pour que tu revoies la vidéo.
