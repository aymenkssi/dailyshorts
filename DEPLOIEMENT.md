# Guide de déploiement — Docker + Traefik (comme Waselni)

Daily Shorts se déploie comme Waselni : une pile **Docker Compose** derrière le **Traefik** déjà en place sur le VPS (réseau externe `web`, entrée `websecure`, certificats `letsencrypt`).

| Conteneur | Rôle | Exposition |
|---|---|---|
| `dailyshorts-freellmapi` | routeur de LLM gratuits | `llm.daily.creationapp.academy` (après connexion à l'admin) et `127.0.0.1:3001` |
| `dailyshorts-pipeline` | crée chaque nuit à 1 h une vidéo longue (4 min) et un Short d'accroche, puis les publie à 16 h 47 (heure de Paris) (heure de Paris) | aucune |
| `dailyshorts-admin` | interface d'administration sur `daily.creationapp.academy` | via Traefik, mot de passe |
| `dailyshorts-media` | sert `https://aymendridi.com/shorts/*.mp4` pour Instagram et Facebook | via Traefik |

Les commandes se lancent sur le VPS, sauf les blocs marqués **(PC)**. `user@IP_VPS` = ton accès SSH.

---

## 1. Vérifier le VPS

```bash
docker compose version                    # Compose v2
docker network ls | grep -w web           # le réseau de Traefik utilisé par Waselni
docker ps --format '{{.Names}}' | grep -i traefik
free -h                                   # 4 Go conseillés (voix + build)
df -h /                                   # ~10 Go libres (image ~2 Go + vidéos)
```

S'il manque de la RAM (moins de 4 Go), ajoute du swap :

```bash
sudo fallocate -l 4G /swapfile && sudo chmod 600 /swapfile
sudo mkswap /swapfile && sudo swapon /swapfile
echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab
```

Le domaine `aymendridi.com` doit déjà être routé par Traefik (portfolio). Sinon, ajoute un enregistrement DNS A vers le VPS : Traefik obtiendra le certificat tout seul au premier accès.

---

## 2. Récupérer le projet et préparer les secrets

```bash
sudo git clone https://github.com/aymenkssi/dailyshorts.git /opt/dailyshorts
sudo chown -R $USER:$USER /opt/dailyshorts
cd /opt/dailyshorts

# Dossiers montés dans le conteneur (il tourne avec l'UID 1000, pas en root)
mkdir -p state output public
sudo chown -R 1000:1000 state output public

# Clé de chiffrement de FreeLLMAPI
printf "ENCRYPTION_KEY=%s\n" "$(openssl rand -hex 32)" > freellmapi.env
chmod 600 freellmapi.env
cat freellmapi.env        # ⚠️ copie la clé dans ton gestionnaire de mots de passe

# Configuration du pipeline
cp .env.example .env && chmod 600 .env
```

Comme pour Waselni, les secrets sont dans des fichiers `.env` à côté du `docker-compose.yml` : ils sont exclus de Git, ne les committe jamais.

---

## 3. Démarrer FreeLLMAPI et le configurer

```bash
docker compose up -d freellmapi
docker compose ps                                          # "healthy" après ~30 s
docker compose logs freellmapi | grep -i "setup code"      # code de première connexion
```

### 3a. Créer des clés gratuites (navigateur)

| Fournisseur | Où créer la clé |
|---|---|
| Groq | console.groq.com/keys |
| Cerebras | cloud.cerebras.ai → API Keys |
| Mistral | console.mistral.ai → API Keys (plan gratuit « Experiment ») |
| OpenRouter | openrouter.ai/settings/keys |
| NVIDIA (LLM + images de secours) | build.nvidia.com → Get API Key |
| Google AI Studio (Gemini) | aistudio.google.com/apikey — l'offre gratuite est restreinte pour les services destinés à l'UE, à toi de juger |

### 3b. Ouvrir le tableau de bord

**(PC)** — laisse la fenêtre ouverte :

```bash
ssh -L 3001:127.0.0.1:3001 user@IP_VPS
```

Puis http://localhost:3001 :

1. Crée le compte admin avec le *setup code*.
2. Page **Keys** : colle chaque clé fournisseur.
3. Copie la **clé unifiée** `freellmapi-…` (en haut de la page Keys).
4. **Playground** : teste `auto:smart`.
5. **Fusion** : choisis 3 modèles de fournisseurs différents + un juge.

---

## 4. Cloudflare Workers AI (images)

dash.cloudflare.com → **AI → Workers AI → Use REST API** : copie l'**Account ID**, puis **Create a Workers AI API Token** (affiché une seule fois). Gratuit, sans carte bancaire.

La taille des images s'adapte au quota gratuit (10 000 « neurons » par jour) : 1920 × 1088 pour une vidéo de 4 min, un peu moins pour le récapitulatif de 6 min. `IMAGE_NEURON_BUDGET` (9 000 par défaut) fixe la part du quota réservée aux images. Le plan choisi est noté dans `output/<date>/plan.json` et dans le journal.

---

## 4 bis. Claude (ton abonnement Pro ou Max) — facultatif

Claude écrit et vérifie les scripts ; FreeLLMAPI prend le relais si le jeton manque ou si la limite de l'abonnement est atteinte. Claude Code est déjà installé dans l'image du pipeline.

1. Créer le jeton (valable un an), une seule fois :

   ```bash
   docker compose run --rm -it shorts claude setup-token
   ```

   Ouvre l'adresse affichée sur ton PC, connecte-toi à ton compte Claude, autorise, puis colle le code demandé dans le terminal. Le jeton s'affiche : copie-le.
2. Dans `.env` : `CLAUDE_CODE_OAUTH_TOKEN=<le jeton>` (et `CLAUDE_MODEL=sonnet`, ou `opus`).
3. `docker compose up -d shorts`, puis vérifier : `docker compose exec shorts python tools/check_services.py` → ligne `Claude (abonnement)`.

Ce jeton donne accès à ton compte Claude : traite-le comme un mot de passe (jamais dans Git, `chmod 600 .env`). Il est lié à ton usage personnel : l'usage reste dans les limites de ton abonnement (environ 4 à 6 requêtes par jour), partagées avec ton usage de Claude. Pour le renouveler dans un an, refais l'étape 1. Pour le désactiver : décoche « Écrire et vérifier les scripts avec Claude » dans **Réglages**.

---

## 5. Remplir `.env`

```bash
nano /opt/dailyshorts/.env
```

| Variable | Valeur |
|---|---|
| `SHORTS_DOMAIN` | `aymendridi.com` |
| `LLM_API_KEY` | clé unifiée de l'étape 3b |
| `CF_ACCOUNT_ID`, `CF_API_TOKEN` | étape 4 |
| `GENERATE_AT` | `01:00` : création des vidéos (heure de Paris) |
| `PUBLISH_AT` | `16:47` : publication le même jour |
| `PUBLISH_*` | `false` pour l'instant |

`LLM_BASE_URL` et `PUBLIC_VIDEO_DIR` sont fixés par `docker-compose.yml`, ne les ajoute pas.

---

## 6. Construire et démarrer la pile

```bash
cd /opt/dailyshorts
docker compose up -d --build        # 1er build : 5 à 15 min (torch, Kokoro)
docker compose ps                   # 3 conteneurs "running"
docker compose logs -f shorts       # "planificateur démarré … prochaine vidéo : …" — Ctrl+C pour quitter
```

Vérifier que la route Traefik répond :

```bash
echo test | sudo tee public/test.mp4 >/dev/null
curl -I https://aymendridi.com/shorts/test.mp4    # 200 + Content-Type: video/mp4
sudo rm public/test.mp4
```

---

## 7. Tester sans publier

```bash
docker compose exec shorts python tools/check_services.py     # toutes les lignes [OK]
docker compose exec shorts python main.py --no-publish        # 20 à 40 min (vidéo longue + Short)
```

Le premier passage télécharge le modèle de voix (~330 Mo, gardé dans le volume `kokoro_cache`).

**(PC)** Récupère la vidéo :

```bash
scp user@IP_VPS:/opt/dailyshorts/output/<date>/long/final.mp4 longue.mp4
scp user@IP_VPS:/opt/dailyshorts/output/<date>/short/final.mp4 short.mp4
```

Vérifie la synchronisation voix/sous-titres, les images et les faits (`output/<date>/scripts.json`). Pour refaire le même jour : `sudo rm -rf output/<date>`.

---

## 8. YouTube

**Navigateur** — console.cloud.google.com :

1. **Nouveau projet** → **API et services → Bibliothèque** → *YouTube Data API v3* → **Activer**.
2. **Google Auth Platform → Commencer** : nom, e-mail, audience **Externe**.
3. **Accès aux données → Ajouter des champs d'application** → `.../auth/youtube.upload`.
4. **Audience → Publier l'application** (« En production » ; sinon le jeton expire tous les 7 jours).
5. **Clients → Créer un client → Application de bureau** → **Télécharger le JSON**.

**(PC)** — une seule fois, il faut Python :

```bash
git clone https://github.com/aymenkssi/dailyshorts.git && cd dailyshorts
python -m pip install google-auth-oauthlib
python tools/youtube_auth.py CHEMIN/VERS/client_secret_xxx.json
```

Choisis le compte **de la chaîne** → « Google n'a pas validé cette application » → **Paramètres avancés → Accéder à … → Continuer**. Puis :

```bash
scp state/youtube_token.json user@IP_VPS:/tmp/
```

**VPS** :

```bash
sudo install -o 1000 -g 1000 -m 600 /tmp/youtube_token.json /opt/dailyshorts/state/ && rm /tmp/youtube_token.json
```

---

## 9. Instagram

1. Appli Instagram : **Paramètres → Type de compte et outils** → compte **professionnel**, compte **public**.
2. developers.facebook.com → **Créer une application** → cas d'utilisation **Autre** → type **Entreprise**.
3. Produit **Instagram → Configurer** → **Générer des jetons d'accès → Ajouter un compte** → connecte ton compte, accepte la publication de contenu → **Générer un jeton**.
4. Identifiant du compte :

   ```bash
   curl -s "https://graph.instagram.com/v23.0/me?fields=user_id,username&access_token=TON_JETON"
   ```

5. Dans `.env` : `IG_ACCESS_TOKEN`, `IG_USER_ID` (= `user_id`), `PUBLIC_VIDEO_BASE_URL=https://aymendridi.com/shorts`.

Le pipeline rafraîchit le jeton chaque semaine. Si Meta exige l'*App Review* pour publier, soumets la permission `instagram_business_content_publish`.

---

## 9 bis. Facebook

Le pipeline publie sur ta **Page** Facebook (pas sur un profil personnel) : la vidéo longue comme vidéo de la Page, puis le Short comme Reel, avec le lien vers la vidéo longue. Il réutilise l'appli Meta et le portefeuille business d'Instagram.

1. **Créer la Page** (si besoin) : facebook.com → **Pages → Créer une Page**. Nom : « Anime Storytelling · History & News », catégorie **Média/actualités** ou **Créateur de vidéos**. Visuels : dossier `08_Facebook` de la charte graphique. Textes : section Facebook du kit de lancement.
2. **Lier Instagram à la Page** (conseillé) : Page → **Paramètres → Comptes liés → Instagram**.
3. **Ajouter la Page au portefeuille business** : business.facebook.com → **Paramètres → Comptes → Pages → Ajouter**.
4. **L'attribuer à l'utilisateur système** déjà créé pour Instagram : **Utilisateurs → Utilisateurs système** → ton utilisateur → **Attribuer des éléments → Pages** → la Page → **Contrôle total**.
5. **Générer un nouveau jeton** pour cet utilisateur système (même appli), en cochant en plus des permissions Instagram : `pages_show_list`, `pages_read_engagement`, `pages_manage_posts`, et `read_insights` pour les vues dans les statistiques. Expiration : **Jamais**.
6. Dans `.env` : remplace `IG_ACCESS_TOKEN` par ce nouveau jeton (il sert aux deux), ou mets-le dans `FB_ACCESS_TOKEN` si tu préfères garder deux jetons séparés.
7. Vérifier et récupérer l'identifiant de la Page :

   ```bash
   docker compose run --rm shorts python tools/facebook_check.py
   ```

   Copie la ligne `FB_PAGE_ID=…` dans `.env`, puis :

   ```bash
   docker compose up -d shorts admin
   ```

8. Coche **Facebook** dans la page **Réglages** de l'admin.

Facebook limite les Reels publiés par API à 30 par 24 h et par Page (on en publie 1). Les vidéos sont publiques dès la publication : une Page n'a pas de mode privé.

---

## 10. TikTok

**Navigateur** — developers.tiktok.com → **Manage apps → Connect an app** :

1. Icône, nom, catégorie, description ; plateforme **Web** : `https://aymendridi.com`. Pour l'audit, prévois une page de conditions d'utilisation et une page de confidentialité sur ton site.
2. **Login Kit** → Redirect URI `https://aymendridi.com/tiktok-callback` (la page n'a pas besoin d'exister).
3. **Content Posting API** → active **Direct Post**.
4. Scopes : `user.info.basic`, `video.publish`.
5. **Client key / Client secret** → `TIKTOK_CLIENT_KEY`, `TIKTOK_CLIENT_SECRET` dans `.env`, puis `docker compose up -d shorts`.
6. En mode **Sandbox**, ajoute ton compte TikTok aux utilisateurs de test.
7. **Mode de publication** (page **Réglages** de l'admin) :
   - **Brouillon** (par défaut, scope `video.upload`) : chaque vidéo arrive dans ta boîte de réception TikTok ; tu la publies en public depuis l'appli, en collant la légende affichée sur la page de la journée dans l'admin. Fonctionne sans validation de l'appli. TikTok limite à 5 brouillons en attente par 24 h.
   - **Direct** (scope `video.publish`) : sans validation de l'appli par TikTok, accepté seulement sur un compte privé, et les vidéos restent visibles par toi seul, même après la validation. La validation exige un écran de relecture avant chaque publication.

**VPS** — autoriser ton compte :

```bash
docker compose run --rm shorts python tools/tiktok_auth.py
```

Ouvre l'URL affichée, autorise, puis colle **vite** l'URL complète de la page `tiktok-callback?code=…` (le code expire en quelques minutes).

---

## 11. Activer la publication

Dans `.env` : `PUBLISH_YOUTUBE=true` (et les autres quand ils sont prêts), puis :

```bash
docker compose up -d shorts                               # recharge le .env
docker compose exec shorts python main.py                 # premier passage réel
cat output/$(TZ=Europe/Paris date +%F)/published.json     # youtube_long, youtube_short, instagram, tiktok, facebook_long, facebook : "OK …"
```

En cas d'erreur sur une plateforme : corrige et relance la même commande (la vidéo n'est pas regénérée, les plateformes réussies sont sautées).

À partir de là, le conteneur crée les vidéos **chaque nuit à `GENERATE_AT`** et les publie **à `PUBLISH_AT`**. Il rattrape une étape manquée s'il redémarre après l'heure prévue, réessaie deux fois en cas d'échec (toutes les 30 min), supprime les dossiers de travail de plus de 30 jours et les vidéos publiques de plus de 7 jours.

Après quelques jours de relecture : `YOUTUBE_PRIVACY=public`, puis `docker compose up -d shorts`.

---

## Interface d'administration

Deux adresses, servies par Traefik :

| Adresse | Contenu | Protection |
|---|---|---|
| `https://daily.creationapp.academy` | tableau de bord, vidéos, validation, file de sujets, réglages, statistiques, journal | mot de passe de l'admin |
| `https://llm.daily.creationapp.academy` | tableau de bord FreeLLMAPI complet (clés des fournisseurs) | connexion à l'admin **puis** mot de passe FreeLLMAPI |

### Mise en place

1. **DNS** : crée deux enregistrements A vers l'adresse IP du VPS : `daily.creationapp.academy` et `llm.daily.creationapp.academy`. Vérifie avec `dig +short daily.creationapp.academy`.
2. **Mot de passe** (12 caractères minimum, seule son empreinte est stockée) :

   ```bash
   cd /opt/dailyshorts
   git pull
   python3 tools/admin_password.py        # crée admin.env
   ```

3. **Démarrage** :

   ```bash
   docker compose up -d --build
   docker compose ps                      # 4 conteneurs : freellmapi, shorts, admin, media
   ```

4. Ouvre `https://daily.creationapp.academy` (le certificat est obtenu au premier accès, compte quelques secondes).

### Ce que pilote l'admin

- **Réglages** : heures de création et de publication, durées, plateformes actives, visibilité YouTube, validation obligatoire, ligne éditoriale, voix. Ils sont enregistrés dans `state/settings.json`, pris en compte dans la minute, et **priment sur le `.env`**.
- **Sujets** : file de sujets imposés ; file vide = l'IA choisit.
- **Récapitulatif de l'actualité** : chaque dimanche (réglable), la vidéo d'histoire est remplacée par un récapitulatif mondial de 6 minutes et son Short, à partir des pages « Current events » de Wikipédia des 6 jours précédents. Le serveur doit pouvoir joindre `en.wikipedia.org`.
- **Validation** : si elle est exigée, les vidéos créées la nuit attendent ton approbation ; sans approbation le jour même, rien n'est publié. Boutons : Approuver, Publier maintenant, Refuser, Refaire.
- **Statistiques** : une ligne par vidéo publiée, avec son format (Longue / Short). YouTube demande l'autorisation avec le droit de lecture (`tools/youtube_auth.py`). TikTok demande les scopes `user.info.stats` (totaux) et `video.list` (détail par vidéo, vidéos publiques uniquement) dans ton appli TikTok, puis `tools/tiktok_auth.py`. Pour les vues Instagram, ajoute la permission `instagram_manage_insights` à la configuration Meta et génère un nouveau jeton ; sans elle, les J'aime et commentaires s'affichent quand même. Pour les vues Facebook, c'est la permission `read_insights`.

### Sécurité

- Changer le mot de passe : relance `python3 tools/admin_password.py` puis `docker compose up -d admin`.
- 5 mots de passe faux bloquent l'adresse IP pendant 15 minutes ; la session dure 12 heures.
- FreeLLMAPI en ligne expose l'outil qui détient tes clés de fournisseurs : garde un mot de passe FreeLLMAPI différent de celui de l'admin. Pour le retirer d'Internet, supprime le bloc `labels` du service `freellmapi` dans `docker-compose.yml` ; le tunnel SSH (`ssh -L 3001:127.0.0.1:3001 …`) continue de fonctionner.

---

## Entretien

| Action | Commande (dans `/opt/dailyshorts`) |
|---|---|
| Suivre le pipeline | `docker compose logs -f shorts` |
| État des conteneurs | `docker compose ps` |
| Relancer un jour | `docker compose exec shorts python main.py --date AAAA-MM-JJ` |
| Changer les heures, les plateformes, la voix | page **Réglages** de l'admin |
| Mettre en pause | `docker compose stop shorts` |
| Mettre à jour le pipeline | `git pull && docker compose up -d --build shorts` |
| Mettre à jour FreeLLMAPI | `docker compose pull freellmapi && docker compose up -d freellmapi` |
| Sauvegarder | `.env`, `freellmapi.env`, `state/`, et le volume FreeLLMAPI : `docker run --rm -v dailyshorts_freellmapi_data:/d -v $PWD:/b alpine tar czf /b/freellmapi-data.tgz -C /d .` |

## Dépannage

| Symptôme | Cause probable | Solution |
|---|---|---|
| `network web declared as external, but could not be found` | réseau Traefik absent ou nommé autrement | `docker network ls` ; adapter le nom dans `docker-compose.yml` |
| `curl` sur `/shorts/` renvoie 404 Traefik | route non prise | `docker compose logs media` ; vérifier `SHORTS_DOMAIN` et l'entrée `websecure` de ton Traefik |
| `Permission denied` sur `state/` ou `output/` | dossiers pas à l'UID 1000 | `sudo chown -R 1000:1000 state output public` |
| FreeLLMAPI KO dans `check_services` | conteneur pas « healthy » | `docker compose logs freellmapi` |
| FreeLLMAPI 401 | mauvaise clé | recopier la clé unifiée dans `LLM_API_KEY`, `docker compose up -d shorts` |
| « texte généré via cloudflare » | modèles FreeLLMAPI saturés ou indisponibles | ajouter des fournisseurs dans la page Keys |
| Build ou voix tués (`Killed`) | manque de RAM | swap (étape 1) |
| YouTube `invalid_grant` | jeton révoqué ou appli restée en « Test » | étape 8.4 puis refaire l'autorisation |
| Instagram `ERROR` | URL vidéo injoignable | refaire le test `curl -I` de l'étape 6 |
| Facebook `(#200)` ou `(#10)` | permission ou Page non attribuée au jeton | étape 9 bis, points 4 et 5, puis `tools/facebook_check.py` |
| `claude/sonnet : échec (… limit …)` | limite de l'abonnement atteinte | rien à faire : FreeLLMAPI a écrit le script ; Claude reprend à la remise à zéro |
| `claude/… : échec (… OAuth … / Invalid … token)` | jeton expiré ou révoqué | étape 4 bis, point 1 |
| Facebook `non connecté` | `FB_PAGE_ID` absent de `.env` | `tools/facebook_check.py`, puis `docker compose up -d shorts admin` |
| TikTok `unaudited_client_can_only_post_to_private_accounts` | audit non validé | compte TikTok en privé ou `PUBLISH_TIKTOK=false` |


## Connecter TikTok depuis l'admin (page « Comptes »)

1. Dans le portail TikTok for Developers > ton appli > **Login Kit**, déclare l'adresse de retour :
   `https://daily.creationapp.academy/tiktok/callback` (et le domaine du site, `/terms`, `/privacy`).
2. `TIKTOK_CLIENT_KEY` / `TIKTOK_CLIENT_SECRET` dans `.env`, puis `docker compose up -d --build admin`.
3. Admin > **Comptes** > « Se connecter avec TikTok » : le jeton est enregistré dans `state/` (le pipeline le réutilise et le renouvelle).
   « Déconnecter » révoque l'autorisation chez TikTok.
4. Scopes demandés : `user.info.basic`, `user.info.stats`, `video.list`, `video.upload` (modifiable via `TIKTOK_SCOPES`).

## Heure de publication par plateforme

Admin > Réglages > Publication : une heure par plateforme (YouTube, Instagram, TikTok, Facebook). Vide = heure générale.
Le planificateur publie chaque plateforme à son heure ; la journée est close quand toutes ont un résultat.
Bouton **Envoyer à TikTok** (tableau de bord et page d'une journée) : renvoie le Short en brouillon, même déjà publié.
Après `git pull` : `docker compose up -d --build shorts admin`.

## Short d'actualité quotidien (test)

Lundi à samedi : vidéo longue d'histoire + Short de ~90 s sur l'actualité des deux jours précédents (Wikipédia, Current events,
vérifié contre la source). Dimanche : récap hebdomadaire (long + Short). Réglages > Contenu : case « Short d'actualité » et durée
(80 s + phrase d'abonnement ≈ 85-90 s). Si la source est indisponible, le Short d'accroche habituel est créé.
Description du Short sur YouTube/Facebook : lien « Today's story » vers la vidéo longue du jour.

## Effet de profondeur (parallaxe)

Chaque plan est animé avec une carte de profondeur (Depth Anything V2 « small », CPU) : l'avant-plan bouge plus que l'arrière-plan.
Le modèle (~100 Mo) est téléchargé au premier passage dans le volume de cache. Compter 1 à 3 min de calcul pour les cartes de profondeur
+ ~4 min de rendu en plus pour la vidéo longue. Réglages > Contenu > « Effet de profondeur » pour le couper. Modèle indisponible = zoom simple.
Après `git pull` : `docker compose up -d --build shorts` (nouvelle dépendance : opencv).

## Image d'ouverture fixe des vidéos d'actualité

`docker compose exec shorts python set_intro.py 2026-12-03` fixe la 1re image du Short de ce jour comme ouverture de tous
les Shorts d'actu et du récap du dimanche (long + Short). `set_intro.py --clear` revient aux images générées.
L'image est gardée dans `state/news_intro.jpg`. Elle ne s'applique qu'aux vidéos créées ensuite.

## Renvoyer une ancienne vidéo

Page d'une journée (Vidéos > date) : boutons « Envoyer le Short » et « Envoyer la vidéo longue » par plateforme, valables aussi pour les jours passés (tant que les fichiers sont gardés : `KEEP_OUTPUT_DAYS`, 30 par défaut).

## Infographie statistique (monde, avec accent Amériques / Europe / Chine)

Une fois par semaine, un classement en anglais avec la source en bas de l'image. Les zones tournent dans un cycle fixe
(États-Unis → Europe → Monde → Chine vs le monde → Amériques ; zones activables dans Réglages) :
- **États-Unis** : U.S. Census Bureau, American Community Survey 5 ans (**clé gratuite obligatoire** :
  https://api.census.gov/data/key_signup.html, dans `.env` : `CENSUS_API_KEY=...`), 25 jeux de données, 51 États.
- **Europe / Monde / Amériques / Chine** : Banque mondiale, World Development Indicators (API publique, sans clé),
  22 indicateurs, pays de plus d'1 million d'habitants. En mode « Chine », la Chine est toujours montrée avec son vrai rang.
Une IA (Claude, sinon FreeLLMAPI) rédige l'accroche de la légende et la phrase « Did you know? » à partir des seuls chiffres calculés ; tout nombre cité absent de ces faits est refusé, et le texte standard prend alors le relais (case « rédigées par l'IA » dans Réglages).
Aucune donnée n'est inventée : chaque jeu est téléchargé, vérifié (nombre de pays, valeurs plausibles) puis dessiné ;
s'il est indisponible, un autre jeu, puis une autre zone, est essayé.

**Depuis la fusion, ces infographies ne sont plus générées par le conteneur des vidéos** : l'ancienne publication quotidienne (Instagram, Facebook, TikTok) est supprimée. Elles sont créées par le service **Marchés**, **le samedi** (heure de New York réglable), dans le même style que les classements boursiers (1440 × 1800), et publiées sur la Page Closing Ranks uniquement.

1. Réglages > « Marchés » : case « Samedi : une infographie statistique », heure, zones en rotation (une par samedi) et texte IA.
2. **Avant la première fois**, vérifier les données depuis le VPS :
   `docker compose run --rm markets python -m shorts.infographic --check` (une ligne par jeu de données, haut et bas, y compris le rang de la Chine). `CENSUS_API_KEY` reste dans `.env`.
3. Page Marchés de l'admin : bouton « Infographie USA / monde » pour en créer une tout de suite. En mode test, l'image est enregistrée dans `output/markets/test/`.
4. Trois essais automatiques espacés de 20 minutes ; résultats dans la page Marchés et `output/markets/info/<jour>/`.

## Boutique (vidéos produit TikTok Shop)

Rien à ajouter au `.env` : la boutique réutilise les clés de la chaîne (Claude, FreeLLMAPI, Cloudflare, app TikTok).

```bash
cd /opt/dailyshorts && git pull
docker compose up -d --build          # crée le conteneur dailyshorts-boutique et met à jour l'admin
docker compose logs -f boutique
```

Puis dans l'admin, onglet **Boutique** :

1. **Personnage** : dépose l'image de ton personnage (et éventuellement quelques variantes, verticales de préférence). La première devient le portrait de référence ; en mode « Mes images », ce sont elles qui apparaissent dans toutes les vidéos.
2. **Produits** : ajoute un produit (fiche recopiée du vendeur) avec tes photos et vidéos de l'échantillon.
3. **Vidéo du jour** : « Créer la vidéo maintenant », puis regarde le résultat (5 à 15 minutes).
   Pour que le personnage parle vraiment : « Télécharge le kit » sous la vidéo, génère les clips dans Higgsfield
   (image + audio de chaque plan), dépose-les, puis « Remonter la vidéo avec ces clips ».
4. **Réglages** : « Connecter le compte TikTok de la boutique ». Sur l'écran de TikTok, vérifie que tu es connecté
   avec le compte de la boutique (pas celui de la chaîne) avant d'autoriser. Même app TikTok, même adresse de retour.
   Coche ensuite « Envoyer en brouillon dans ma boîte TikTok ».

Par défaut : création **à la demande** (bouton « Créer la vidéo maintenant » ; ou coche des jours dans Réglages), envoi du brouillon à 12:00, et rien ne part sans ta validation.

## Service « Marchés » (Page Facebook dédiée, séparé des vidéos)

Un conteneur à part (`markets`) publie sur une **autre Page Facebook** : un classement boursier en image par séance (S&P 500, secteurs, capitalisations, etc.) et, selon l'importance, des textes courts sur l'actualité (communiqués de la Fed, de la SEC, du BLS, et fil Finnhub), plus le dimanche 18 h (New York) les résultats d'entreprises de la semaine. Tout est informatif : « Not financial advice » sur chaque publication, jamais de conseil d'achat/vente ni de prévision.

1. Crée la Page, puis `cp markets.env.example markets.env && chmod 600 markets.env` et remplis `MARKETS_FB_PAGE_ID`, `FMP_API_KEY` (gratuit, 250 appels/jour ; le service en utilise ~6 par classement) et, si tu veux, `FINNHUB_API_KEY`.
2. `docker compose up -d --build markets admin`
3. Contrôle : `docker compose run --rm markets python -m markets.check` (clé, liste S&P 500, champs de cotation, flux, Page ; rien n'est publié).
4. Admin → **Réglages → Marchés** : coche « Activer », **laisse « Mode test » coché** pendant quelques jours : les images et textes sont enregistrés dans `output/markets/test/` et visibles dans la page **Marchés**, sans rien envoyer. Décoche le mode test quand les résultats te conviennent.
5. Option « Je valide chaque actualité » : les textes attendent ton clic dans la page Marchés (ils expirent après 10 h).

Garde-fous des textes d'actualité (appliqués par le code, pas par l'IA) : aucun chiffre absent de la source, pas plus de 7 mots d'affilée recopiés, mots interdits (buy, sell, should, price target, will surge…), pas de ticker ou de lien inventé, plafond par jour et écart minimal de 45 min, un même sujet n'est pas republié sous 24 h.

À vérifier avant de monétiser : les conditions d'usage de l'offre FMP choisie (l'offre gratuite peut exclure un usage commercial) ; le programme de monétisation Facebook (sur invitation) et ses règles sur les contenus répétitifs/non originaux.
**Sans offre FMP payante** (erreur 402) : le service bascule seul sur Wikipédia (liste du S&P 500) et Finnhub (cotations, ~9 min par collecte, nécessite `FINNHUB_API_KEY`). Les classements volume et capitalisation sont alors remplacés par un autre classement (secteurs, Magnificent 7 ou hausses). Avec une offre FMP incluant `batch-quote`, tout est rétabli sans rien changer.

**Sortie par une IP américaine (facultatif)** : `MARKETS_PROXY=` dans `markets.env` (proxy HTTP ou SOCKS d'un serveur situé aux États-Unis). Seuls les appels vers Facebook passent par là ; `markets.check` affiche l'IP de sortie.

**Deux classements par jour** (heure de New York, réglables) : le 1er à 16:40 après la clôture, le 2e à 20:00 (soirée américaine). Programme : lundi hausses de la semaine + secteurs ; mardi hausses du jour + capitalisations ; mercredi baisses + titres les plus échangés ; jeudi hausses + volumes ; vendredi secteurs de la semaine + Magnificent 7 ; samedi infographie statistique + baisses de la semaine ; dimanche calendrier des résultats (texte).
**Actualités texte** (jusqu'à 4 par jour, lundi à vendredi, 6 h 30 à 21 h) : communiqués Fed / SEC / BLS, fil Finnhub, et actualités des sociétés du S&P 500 qui ont bougé de 7 % ou plus à la dernière séance (nécessite `FINNHUB_API_KEY`). Pas de classement les jours fériés (données non datées du jour).

### Style graphique (charte Closing Ranks)
Tous les classements (bourse, États, pays) sont dessinés par `shorts/chart2.py` : 1440 × 1800, fond papier, titre Archivo Black avec le dernier mot dans un bloc rouge, barres en pilule colorées par catégorie (secteur, région du Census, continent), deux cartes (n° 1 et médiane), source en pied. Polices dans `assets/fonts/` (Archivo Black et DM Sans, licence OFL). L'ancien dessin (1080 × 1350) est gardé sous le nom `draw_ranking_legacy`.
