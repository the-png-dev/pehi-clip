# 🎬 Pehi-Clip

[![Licence : MIT](https://img.shields.io/badge/licence-MIT-brightgreen?style=flat-square)](LICENSE)
[![Open source](https://img.shields.io/badge/open%20source-oui-blue?style=flat-square)](LICENSE)
[![CI](https://github.com/the-png-dev/pehi-clip/actions/workflows/ci.yml/badge.svg)](https://github.com/the-png-dev/pehi-clip/actions/workflows/ci.yml)
[![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-3776ab?style=flat-square)](pyproject.toml)

[English](README.md) · **Français**

**Transformer des lives, podcasts et interviews en clips courts — sans couper au hasard.**

**Pehi-Clip est un projet open source, publié sous licence MIT.** Il ne découpe
pas une vidéo en tranches de trente secondes : il transcrit, comprend ce qui se
dit, repère les passages qui tiennent debout, vérifie les citations, puis
construit des clips verticaux sous-titrés. L'utilisateur garde la main : il
choisit les passages, ajuste les coupes, lance le rendu.

> La valeur ne réside pas dans la capacité à couper une vidéo. Elle réside dans
> la capacité à savoir quelles parties méritent d'être coupées.

## Ce qui est livré

- Import **fichier** ou **lien** (yt-dlp), métadonnées ffprobe, audio 16 kHz.
- Transcription locale **faster-whisper** avec horodatage mot par mot et cache.
- Analyse **DeepSeek via OpenCode Go** en trois temps (blocs chevauchants,
  vérification de complétude, classement global), avec citations verbatim
  vérifiées et séquences non tronquées.
- Scoring pondéré sur six critères, calculé côté serveur.
- Coupes **ancrées au mot et à la phrase**, séquences complètes, marges
  contextuelles, durée contrôlée.
- Montage ffmpeg : 9:16 / 1:1 / 16:9 / 4:5, recadrage visage (OpenCV), fond flou
  en repli, sous-titres ASS mot par mot, accroche, watermark, barre de
  progression.
- **Correction des sous-titres** ligne par ligne dans l'éditeur : la correction
  est ancrée aux mots et réappliquée au rendu suivant, sans retranscrire.
- **Publication YouTube et TikTok** : OAuth, upload résumable, `publishAt` natif
  côté YouTube, ordonnanceur local et mode brouillon côté TikTok.
- **Studio Lyrics (Whisper + Cinetic)** : dépose un morceau ou une voix et
  obtiens une vidéo lyrics virale du **morceau entier** — Whisper transcrit mot
  à mot, les lignes sont regroupées puis éditables, et le moteur Cinetic anime
  chaque mot sur le tempo avec sept styles visuels (`viral`, `neon`, `aura`,
  `punch`, `cinema`, `karaoke`, `retro`), des fonds procéduraux, un visualiseur
  réactif à l'audio, les formats 9:16 / 1:1 / 16:9 et un surlignage des mots à
  l'image près. Un studio waveform permet ensuite d'ajuster les paroles et de
  choisir les **séquences à garder** (glisser sur la waveform, poignées, hook
  15 s autour de la tête de lecture) ; le rendu concatène uniquement ces
  passages et recale les paroles dessus.
- **Interface bilingue (français / anglais)** avec bascule immédiate ; les
  messages serveur, le diagnostic, les presets de sous-titres et la CLI suivent
  le même choix.
- Interface React : tableau de bord, import, cartes de passages, éditeur,
  réglages.
- API FastAPI asynchrone (table `jobs` + worker) et CLI Typer équivalente.
- Mode `mock` déterministe : tout le pipeline fonctionne sans clé IA.

## Langues

L'anglais est la langue de référence : le README anglais, l'interface de repli,
les messages de l'API et la CLI démarrent en anglais. Le français reste complet,
partout.

- L'interface détecte la langue du navigateur (`en`/`fr`), conserve le choix dans
  `localStorage`, et propose une bascule dans la barre latérale et dans les
  Réglages.
- Les appels API envoient `Accept-Language` ; le réglage `ui_language` conservé
  en base pilote aussi les traitements en arrière-plan et la CLI.
- `PEHI_LANG=fr` ou `pehi --lang fr …` bascule la CLI. `--help` suit
  `PEHI_LANG` (Typer le fige à l'import).
- Les titres, descriptions et justifications générés par l'IA suivent la
  **langue de la transcription**, pas celle de l'interface.

## Démarrage

Prérequis : **Python 3.12+**, [uv](https://docs.astral.sh/uv/), **ffmpeg 7** avec
libass/drawtext, **Node 20+**, ~2 Go libres (modèle Whisper + node_modules).

```bash
cp .env.example .env          # clé OpenCode Go, ou configuration dans Réglages
make setup                    # uv sync + npm install
make build                    # compile l'interface
uv run pehi serve             # http://127.0.0.1:8720
```

En développement, deux terminaux :

```bash
uv run pehi serve             # API + worker sur :8720
cd web && npm run dev         # interface sur :5173 (proxy /api)
```

Premier lancement : Whisper télécharge le modèle `small` (~480 Mo) au moment de
la première transcription. Le cache évite de recommencer.

### Docker

```bash
docker build -t pehi-clip .
docker run --rm -p 8720:8720 -v pehi-data:/data pehi-clip
```

Les médias, la base SQLite et le modèle Whisper restent dans le volume `/data`.
L'image installe ffmpeg avec libass et les polices Liberation/DejaVu.

### Wheel

`make wheel` compile l'interface puis l'embarque dans le wheel Python :
`pip install pehi_clip-*.whl` sert l'interface sans Node.

## Le pipeline

### 1. Import

Le fichier original n'est **jamais déplacé** : un lien symbolique est créé dans
`data/media/<projet>/`. Un import par lien passe par yt-dlp (1080p max, pas de
playlist). ffprobe récupère durée, dimensions, fps ; l'audio est extrait en PCM
16 kHz mono.

### 2. Transcription

`faster-whisper` en local, VAD activé, `word_timestamps=True`. Chaque segment
porte son texte, ses bornes et ses mots. Le résultat est mis en cache par
empreinte du fichier + modèle + langue.

### 3. Compréhension

Une vidéo de quatre heures ne part jamais en un seul appel :

1. **Fenêtrage** : blocs d'environ 6 000 caractères, 90 s de recouvrement.
2. **Passe locale** : le modèle renvoie des candidats JSON avec une citation
   verbatim et une note 0-10 par critère.
3. **Garde-fou** : une citation absente du texte du bloc est rejetée. Les
   timecodes ne viennent pas du modèle, ils viennent des segments retrouvés.
4. **Complétude** : le prompt exige une séquence entière (mise en situation →
   chute), et une passe batchée vérifie ensuite si le début ou la fin manque.
   Les phrases nécessaires sont recopiées verbatim puis ancrées ; un passage
   dont la séquence complète dépasse le budget est écarté, pas tronqué.
5. **Passe globale** : déduplication, classement, réécriture des titres. Le
   modèle voit le début et la fin de chaque citation et privilégie la version
   la plus complète en cas de doublon.
6. **Score calculé par nous** (jamais par le modèle) :

| Critère | Pondération |
|---|---:|
| Potentiel de controverse | 20 |
| Intensité émotionnelle | 20 |
| Capacité à susciter des réactions | 20 |
| Originalité / surprise | 15 |
| Autonomie du passage | 15 |
| Valeur informative | 10 |

### 4. Sélection

La citation est localisée mot par mot dans la transcription, puis les bornes
sont ajustées au début et à la fin de la phrase réelle — même quand Whisper a
coupé cette phrase sur plusieurs segments. Les `context_before` /
`context_after` fournis par le modèle sont ancrés et inclus, et une phrase de
conclusion collée (« Donc… ») est rattachée à l'anecdote. Les marges de 0,35 s
et 0,6 s ne débordent jamais sur le mot voisin.

La durée minimale (12 s) s'obtient en ajoutant des phrases entières, jamais un
segment coupé. La durée cible reste 90 s ; pour finir une phrase, le clip peut
aller jusqu'à 95 s (la tolérance de l'API et du rendu). Au-delà, le passage est
**écarté** : on préfère ne pas produire un clip plutôt que publier une histoire
coupée.

### 5. Montage

Une seule passe ffmpeg par clip :

- **Cadrage** : détection de visage OpenCV sur des images échantillonnées,
  trajectoire médiane lissée, crop 9:16. Si les visages sont trop rares ou
  incohérents (moins de 40 % des images), l'image entière reste visible sur un
  fond flou : on ne fabrique pas un crop à partir d'un point de détection douteux.
- **Sous-titres ASS animés** : 1-5 mots par ligne, mot prononcé mis en scène
  (pop, rebond, zoom, shake, karaoké), surlignage couleur / halo / souligné,
  position bas-milieu-haut, neuf presets dont `hormozi`, `neon` et `vivid`.
- **Habillage** : accroche en haut pendant 4 s, watermark optionnel, barre de
  progression.
- **Export** : H.264 yuv420p, AAC 160 k, `loudnorm` -16 LUFS, `+faststart`,
  1080×1920 (ou 1080×1080 / 1920×1080 / 1080×1350).

### Sous-titres dynamiques

Le style se règle dans l'éditeur, avec un aperçu animé avant le rendu. Le moteur
ASS n'ajoute qu'une passe ffmpeg : aucune image intermédiaire.

| Preset | Intention |
|---|---|
| `impact` | Capitales, mot actif ambre, pop |
| `clean` | Bas de casse, vert d'eau, zoom discret |
| `punch` | 2 mots, rouge corail, shake |
| `hormozi` | Halo épais, jaune citron, contours noirs |
| `karaoke` | Remplissage natif `\kf` mot par mot |
| `neon` | Halo cyan et zoom lumineux |
| `bounce` | Écrasement / détente sur chaque mot |
| `cinema` | Sobre, souligné, 5 mots par ligne |
| `vivid` | Couleurs alternées à chaque mot |

Chaque preset est une base ; le clip peut surcharger l'animation, le
surlignage, la position, la teinte d'accent, la taille et le nombre de mots. Les
valeurs invalides ou hors bornes sont ramenées au preset, jamais transmises
telles quelles à libass.

Les sous-titres se corrigent ligne par ligne dans l'éditeur. Les corrections
sont stockées au niveau des mots, donc elles survivent à un changement de
nombre de mots par ligne, et le rendu les applique avant la mise en page ASS.

### 6. Publication YouTube et TikTok (optionnelle)

Le clip rendu peut être envoyé sur YouTube ou TikTok depuis l'éditeur. Le worker
s'en occupe comme d'un rendu : la table `publications` porte la plateforme, le
titre, la description, la visibilité, le mode d'envoi et l'échéance.

**YouTube**

1. **OAuth** : Réglages → Publication reçoit l'identifiant et le secret d'un
   client OAuth Google (scope `youtube.upload` + lecture de la chaîne). Le
   bouton « Connecter YouTube » ouvre le consentement ; le retour OAuth est
   capté sur `/api/oauth/youtube/callback`. Les jetons restent dans
   `app_settings` (base locale), jamais dans les réponses API.
2. **Envoi immédiat** : la vidéo part tout de suite, en publique, non répertoriée
   ou privée.
3. **Programmation** : l'envoi démarre immédiatement en privé avec
   `status.publishAt` ; YouTube rend la vidéo publique à l'heure choisie, même
   si Pehi-Clip est arrêté. L'upload résumable se fait par blocs de 8 Mio avec
   reprise en cas de coupure réseau.

**TikTok**

1. **OAuth PKCE** : client key + secret de l'application TikTok (Login Kit),
   scopes `user.info.basic`, `video.upload`, `video.publish`. Le retour est
   capté sur `/api/oauth/tiktok/callback`. TikTok exige en général une URL de
   redirection HTTPS : `TIKTOK_REDIRECT_URI` permet de pointer vers un tunnel
   (Cloudflare, ngrok…) quand Pehi-Clip reste en local.
2. **Publication directe** ou **brouillon** : le mode direct publie sur le
   compte ; le mode brouillon dépose le MP4 dans la boîte de réception TikTok,
   où l'utilisateur ajoute la couverture et finalise depuis son téléphone.
3. **Programmation locale** : TikTok n'a pas d'équivalent à `publishAt`. Une
   publication programmée reste dans la base et le worker déclenche l'envoi à
   l'échéance. **Le serveur doit donc tourner à ce moment-là.** L'upload se fait
   par blocs de 10 Mio (minimum 5 Mio par bloc) et le statut définitif est
   interrogé ensuite (`processing` → `published` ou `failed`).
4. **Suivi** : la page Publications liste les envois à venir et l'historique,
   permet d'annuler avant l'envoi et de relancer un échec. Un clip déjà publié
   doit être supprimé sur la plateforme : l'API ne le retire pas.

Une application TikTok non auditée ne peut publier en direct qu'en privé
(`SELF_ONLY`) ; le mode brouillon contourne cette limite. Côté YouTube, l'API
comptabilise 1 600 unités par upload sur les 10 000 unités quotidiennes par
défaut, soit **≈ 6 clips/jour**. Une application OAuth Google en mode « test »
voit son refresh token expirer au bout de 7 jours ; il faut la passer en
production (ou reconnecter chaque semaine).

### 7. Studio Motion (motion design IA)

Des films typographiques autonomes générés depuis un brief. Le directeur IA
écrit un script JSON (scènes, textes, emphase, palette, transitions), l'éditeur
permet de modifier chaque champ, et le moteur dessine les images avec Skia +
HarfBuzz avant de les envoyer à ffmpeg. Le studio vit à côté du pipeline de
clips : le rendu des clips existants n'est pas modifié.

- **Brief et contexte** : titre, brief (20 à 4000 caractères), transcription ou
  notes collées en option, ou un projet Pehi-Clip source (titre, meilleurs
  passages, extrait de transcription). Format `16:9` (1920×1080), `9:16`
  (1080×1920) ou `1:1` (1080×1080), 30 ou 60 i/s, durée cible 4–60 s, palette
  curatée (`midnight`, `coral`, `sage`, `amber`, `ink`, `plum`) ou auto, musique
  optionnelle.
- **Templates** : `brand`, `kinetic_title`, `exchange`, `roll`, `stat`,
  `passing_words`, `end_card` et **`custom`** — une scène Python exécutée dans
  un sous-processus isolé. `custom` définit `setup(ctx)` (facultatif) et
  `render_frame(t, i, ctx)` qui renvoie une image RGB ; `ctx` expose
  width/height/fps/duration/palette, `ctx.assets["nom"]`,
  `ctx.fonts["sans"]`, `ctx.logo`, et tout le toolkit Cinetic est importable
  (`from pehi.motion.cinetic import lettering, kinetic, fx, stage, motion,
  rhythm, sound, review, study…`). En mode **Cinetic**, l'IA peut mélanger
  templates et scènes custom ; le code généré est testé puis réparé
  automatiquement par l'IA en cas d'erreur. Le mode **Templates** reste
  disponible pour les films typographiques rapides.
- **Contexte de marque et kits** : un film porte un profil de marque complet
  (nom, baseline, positionnement, audience, ton, preuves, offres, CTA, mentions
  légales, site, liens) avec palette, typographie et logo. L'IA le reçoit comme
  contexte faisant autorité et ne doit rien inventer. L'éditeur a deux onglets —
  **Édition** (médias + scènes) et **Contexte & marque** (brief, transcription,
  formulaire de marque, logo, palette, typographie, kits). Les kits de marque
  (`motion_brand_kits`) se réutilisent entre films : créez-en un depuis un film
  (logo inclus) ou enregistrez le film courant comme kit, puis appliquez-le en un
  clic ou choisissez-le à la création d'un nouveau film.
- **Recherche automatique par l'IA** : lors du planning, le directeur artistique
  IA décide lui-même quelles icônes/photos supplémentaires embelliraient le
  film, interroge les fournisseurs ouverts, télécharge le meilleur résultat et
  le stocke avec sa licence/attribution — l'utilisateur n'a jamais à choisir
  les icônes. Le script voit ensuite les vrais noms d'assets et les utilise
  dans ses scènes custom. `POST /api/motion/{id}/resources/auto` (et le bouton
  **Auto (IA)** du panneau Médias) lance la même sélection à la demande sur un
  film existant sans régénérer son script ; `MOTION_AUTO_RESOURCES=false`
  désactive la recherche automatique lors du planning.
- **Ressources web et crédits** : recherchez et importez icônes et images depuis
  le web directement dans la bibliothèque du film — **Iconify**, **Openverse** et
  **Wikimedia Commons** ne demandent aucune clé ; **Flaticon** fonctionne avec
  une clé API optionnelle saisie dans le panneau Médias (stockée dans
  `app_settings` ou `MOTION_FLATICON_API_KEY`, jamais renvoyée par l'API).
  L'import direct par URL est protégé contre le SSRF (http/https public
  uniquement, redirections revalidées, taille limitée). Chaque asset importé
  conserve son URL source, son auteur, sa licence et son attribution ; le
  panneau copie une feuille de crédits prête à l'emploi
  (`GET /api/motion/{id}/credits`). Vous restez responsable des droits de ce que
  vous importez.
- **Médias et audio** : uploadez ou importez depuis le web images, vidéos, audio
  et SFX dans la bibliothèque du film (`motion_assets`) ; les scènes custom les
  lisent via `ctx.assets` ; les cues audio (`asset`, `at`, `gain_db`, `loop`)
  sont mixés avec la musique dans ffmpeg (`amix`, `delay`, `volume`, `loudnorm`).
- **Transitions** (scène entrante) : `cut`, `resolution_cut`, `bands`, `seam`,
  `matte`, `rack`, avec durée par scène.
- **Édition** : timeline de scènes (ajout, duplication, ordre, suppression,
  jusqu'à 12 scènes), template ou éditeur de code Python,
  kicker/texte/sous-texte/lignes/emphase, fond (`auto`, `solid`, `grid`,
  `glow`), transition, palettes et couleurs hexadécimales, typographie (Inter
  ou Geist + JetBrains Mono), logo (SVG ou PNG), bibliothèque de médias, cues
  audio, **aperçu d'image** par scène (`GET /api/motion/{id}/preview`).
  Enregistrer marque le film à re-rendre ; **Rendre** enregistre d'abord si
  nécessaire.
- **Outils Cinetic en CLI** : `pehi motion tempo|study|review <film>` enrobent
  les outils de rythme/étude/revue sur les films rendus ; `pehi motion sound`,
  `rhythm`, `listen`, `fx-preview` passent la main aux programmes Cinetic
  vendus (`sound.py suggest music …`, `rhythm.py`, `listen.py`,
  `fx_preview.py`).
- **Travaux et stockage** : table `motion_films`, travaux `motion_plan` et
  `motion_render` dans la même file SQLite et le même worker,
  `data/motion/<id>.mp4` + poster. Le fournisseur **mock** écrit un script
  multi-scènes déterministe : tout le studio fonctionne hors-ligne et en test.
- **CLI** :

```bash
uv run pehi motion create "Film de lancement v2 : une idée, dite plus vite." \
  --format 9:16 --duration 18 --palette coral --render
uv run pehi motion list
uv run pehi motion show <film>
uv run pehi motion render <film>
uv run pehi motion delete <film>
```

Le rendu utilise les polices variables embarquées Inter ou Geist + JetBrains
Mono (`MOTION_FONT` les remplace), `skia-python`, `uharfbuzz`, `scipy`,
`opencv-python-headless` et `numpy` (wheels précompilées ; Docker installe les
libs runtime de Skia). Le toolkit Cinetic Studio v3 complet, ses références et
ses outils HTML sous `src/pehi/motion/cinetic/` sont adaptés de
[Cinetic Studio](https://github.com/Leonxlnx/cinetic) (MIT © 2026 Leonxlnx) ;
voir `THIRD_PARTY_NOTICES.md`.

### 8. Studio Lyrics (vidéos lyrics virales)

Un studio dédié aux vidéos lyrics, bâti sur la même transcription Whisper et le
même moteur de rendu Cinetic. Dépose une piste audio (MP3, M4A, WAV, AAC, OGG,
FLAC, OPUS) ou un fichier vidéo (son audio est extrait). **Tout le morceau** est
transcrit et rendu par défaut ; les morceaux sont acceptés jusqu'à
`LYRICS_MAX_DURATION_S` (600 s par défaut).

- **Whisper mot à mot** : faster-whisper transcrit avec les horodatages des
  mots, les apostrophes/traits d'union/ponctuations orphelines sont recollés,
  puis les mots sont regroupés en lignes courtes (4–5 mots) coupées sur les
  silences et la ponctuation.
- **Sept styles visuels** : `viral` (capitales grasses, mot actif jaune, barres
  sur le tempo), `neon` (halo cyan, contour magenta), `aura` (halos pastel,
  mots flottants), `punch` (crème/corail, mots claqués, tempo marqué), `cinema`
  (capitales fines, large interlettrage, soulignement), `karaoke` (remplissage
  progressif mot à mot), `retro` (lignes de scan VHS, aberration chromatique).
  Chaque style définit la typographie, l'animation du mot actif, le fond, les
  particules, le grain et la réaction au tempo.
- **Tempo et réactivité audio** : `rhythm.analyze` de Cinetic fournit le tempo
  et la grille de temps ; l'analyseur de spectre et la pulsation animent les
  halos du fond, les barres du visualiseur et les pics du texte. Sans
  pulsation détectée, l'enveloppe RMS/graves prend le relais.
- **Formats et sortie** : 9:16 (1080×1920, défaut), 1:1 (1080×1080), 16:9
  (1920×1080), 30 ou 60 i/s, H.264 + AAC (loudness normalisée à −14 LUFS),
  poster généré depuis la vidéo rendue.
- **Édition** : après transcription, modifie le texte, le début et la fin de
  chaque ligne (les lignes inchangées gardent leurs timings de mots, les lignes
  modifiées sont redistribuées), change style/format/cadence/langue,
  retranscris, puis relance le rendu. Les lignes peuvent aussi être saisies à
  la main si l'audio n'a pas de parole.
- **Séquences à garder (studio)** : une timeline waveform affiche les pics
  audio, les blocs de paroles, les blocs de séquences et une tête de lecture
  synchronisée avec le lecteur audio. Glisse sur la waveform pour garder un
  passage, déplace un bloc, redimensionne ses poignées (ou ajuste début/fin
  numériquement), ajoute un hook de 15 s autour de la tête de lecture, ou
  laisse les séquences vides pour garder tout le morceau. Les séquences sont
  stockées par rapport au morceau complet ; le script lyrics complet est
  conservé. Au rendu, les séquences gardées sont extraites avec ffmpeg,
  concaténées, les paroles sont tronquées puis recalées sur la nouvelle
  timeline, et l'analyse audio tourne sur la piste concaténée. Modifier les
  séquences marque la vidéo à re-rendre sans relancer Whisper.
- **API / jobs / stockage** : table `lyric_videos`, travaux `lyrics_transcribe`
  et `lyrics_render` dans la même file SQLite et le même worker, fichiers dans
  `data/lyrics/<id>/` (`source.*`, `audio.m4a`) et `data/lyrics/<id>.mp4` +
  poster ; endpoints REST sous `/api/lyrics` (`GET`, `POST` multipart, `PATCH`,
  `POST /render`, `POST /transcribe`, `DELETE`, `GET /file`, `/poster`,
  `/audio`).
- **CLI** :

```bash
uv run pehi lyrics create chanson.mp3 --style neon --format 9:16 --render
uv run pehi lyrics create chanson.mp4 --style karaoke --start 30 --end 55 --no-render
uv run pehi lyrics list
uv run pehi lyrics show <lyric>
uv run pehi lyrics render <lyric>
uv run pehi lyrics delete <lyric>
```

## Interface

![Tableau de bord](docs/screenshots/tableau-de-bord.png)
![Passages détectés](docs/screenshots/passages.png)
![Éditeur de clip](docs/screenshots/editeur.png)

| Écran | Rôle |
|---|---|
| **Tableau de bord** | Stats, projets récents, état des traitements |
| **Nouveau projet** | Dépôt de fichier ou lien, titre, langue parlée |
| **Projet** | Progression, cartes de passages (score, catégorie, citation, justification), filtre, transcription, clips |
| **Éditeur** | Points de coupe, format, cadrage, sous-titres animés (preset, animation, halo, position, accent), correction des sous-titres ligne par ligne, aperçu, accroche, watermark, rendu, téléchargement, **publication YouTube / TikTok** |
| **Motion** | Films motion design IA : brief, contexte/transcription, projet source, format, durée, cadence, palette, musique optionnelle |
| **Film motion** | Onglets **Édition** (bibliothèque de médias avec recherche web/import + crédits, timeline de scènes template/code, textes, emphase, durée, transition) et **Contexte & marque** (brief, transcription, profil de marque, logo, palette, typographie, kits) ; musique, progression du rendu, aperçu vidéo, téléchargement, régénération avec instruction |
| **Lyrics** | Vidéos lyrics : dépôt audio/vidéo, titre, style visuel, format, cadence, langue (tout le morceau par défaut) |
| **Vidéo lyrics** | Studio waveform avec **séquences à garder** (glisser pour garder un passage, poignées, hook 15 s, tête de lecture synchronisée à l'audio), aperçu/lecteur, progression ; onglet **Paroles** (éditeur de lignes horodatées, ajout/suppression) et onglet **Style et format** (style, format, cadence, langue) ; enregistrer, rendre, retranscrire, supprimer |
| **Publications** | Envois à venir, historique, statuts, annulation et relance, par plateforme |
| **Réglages** | Langue de l'interface, IA, YouTube, TikTok, Whisper, montage, diagnostic, commandes |

## Page vitrine

La landing page se trouve dans [`site/`](site/index.html) : une page HTML/CSS/JS
autonome, sans dépendance (anglais / français, polices auto-hébergées, aucun build,
~120 Ko de CSS + JS). Pour la servir en local :

```bash
make site        # http://127.0.0.1:8090
```

## CLI

```bash
uv run pehi analyze <fichier-ou-url>        # pipeline complet
uv run pehi analyze <vidéo> --mock          # sans IA (heuristique locale)
uv run pehi list                            # projets
uv run pehi show <projet>                   # passages + clips
uv run pehi render <projet> --all --aspect 9:16
uv run pehi render <projet> --all --preset hormozi --animation bounce
uv run pehi clips
uv run pehi motion create "<brief>" --format 9:16 --duration 18 --palette coral --render
uv run pehi motion list                     # films motion
uv run pehi motion show <film>              # scènes et transitions
uv run pehi motion render <film>            # rendu MP4
uv run pehi lyrics create chanson.mp3 --style viral --format 9:16 --render
uv run pehi lyrics list                     # vidéos lyrics
uv run pehi lyrics show <lyric>             # lignes horodatées
uv run pehi lyrics render <lyric>           # rendu MP4
uv run pehi doctor                          # ffmpeg, IA, Whisper, disque
uv run pehi clean [--all]                   # caches (et médias)

PEHI_LANG=fr uv run pehi list               # sortie française
uv run pehi --lang en list                  # sortie anglaise
```

## Configuration (`.env`)

| Variable | Défaut | Rôle |
|---|---|---|
| `AI_PROVIDER` | `opencode-go` | `opencode-go`, `deepseek`, `custom` ou `mock` |
| `AI_MODEL` | `deepseek-v4.1-flash` | modèle du fournisseur |
| `AI_BASE_URL` | — | endpoint libre (fournisseur `custom`) |
| `AI_API_KEY` | — | clé générique (fournisseur `custom`) |
| `OPENCODE_API_KEY` | — | clé OpenCode Go |
| `DEEPSEEK_API_KEY` | — | clé DeepSeek directe |
| `OPENCODE_SESSION` | dérivée | en-tête `x-opencode-session` |
| `WHISPER_MODEL` | `small` | `tiny`, `base`, `small`, `medium` |
| `WHISPER_DEVICE` | `cpu` | `cpu` ou `mps` (expérimental, ~2× sur M1) |
| `WHISPER_COMPUTE_TYPE` | `int8` | quantification CTranslate2 |
| `LANGUAGE` | `fr` | langue parlée ; vide = auto |
| `WINDOW_CHARS` / `WINDOW_OVERLAP_S` | 6000 / 90 | découpage de l'analyse |
| `AI_COMPLETENESS_PASS` | `true` | vérifie débuts/fins et ajoute les phrases manquantes (une requête en plus) |
| `MAX_MOMENTS` | 12 | passages conservés |
| `CLIP_MIN_S` / `CLIP_MAX_S` | 12 / 90 | bornes de durée |
| `SUBTITLE_PRESET` | `impact` | style par défaut (`impact`, `clean`, `punch`, `hormozi`, `karaoke`, `neon`, `bounce`, `cinema`, `vivid`) |
| `FONT_FAMILY` | `Helvetica Neue` | police libass |
| `YOUTUBE_CLIENT_ID` / `YOUTUBE_CLIENT_SECRET` | — | client OAuth Google (ou Réglages → Publication) |
| `PUBLIC_BASE_URL` | `http://127.0.0.1:8720` | URL utilisée pour les URI de retour OAuth |
| `YOUTUBE_CATEGORY_ID` | `22` | catégorie YouTube (22 = People & Blogs) |
| `TIKTOK_CLIENT_KEY` / `TIKTOK_CLIENT_SECRET` | — | client Login Kit TikTok (ou Réglages → Publication) |
| `TIKTOK_REDIRECT_URI` | — | URI de retour TikTok explicite (HTTPS, tunnel…) |
| `MOTION_FPS` | `30` | cadence par défaut du Studio Motion (`30` ou `60`) |
| `MOTION_DEFAULT_DURATION_S` | `18` | durée cible par défaut |
| `MOTION_MIN_DURATION_S` / `MOTION_MAX_DURATION_S` | `4` / `60` | bornes de durée |
| `MOTION_FONT` | — | chemin TTF/OTF explicite ; vide = Inter embarquée |
| `MOTION_AUDIO_MAX_MB` | `25` | limite d'envoi de la musique |
| `MOTION_ASSET_MAX_MB` | `100` | limite d'envoi des médias (images, vidéos, audio) |
| `MOTION_SCENE_TIMEOUT_S` | `300` | durée max d'un sous-processus de scène custom |
| `MOTION_AI_MAX_TOKENS` | `7000` | budget de sortie IA en mode Cinetic (code custom) |
| `MOTION_FLATICON_API_KEY` | — | clé API Flaticon optionnelle pour la recherche d'icônes (ou saisie dans le panneau Médias) |
| `MOTION_AUTO_RESOURCES` | `true` | lors du planning, l'IA choisit et télécharge seule les icônes/images web utiles |
| `LYRICS_FPS` | `30` | cadence par défaut du Studio Lyrics (`30` ou `60`) |
| `LYRICS_MAX_AUDIO_MB` | `80` | limite d'envoi de la source lyrics (audio ou vidéo) |
| `LYRICS_MAX_DURATION_S` | `600` | durée maximale d'un morceau accepté par le Studio Lyrics |
| `DATA_DIR` / `DB_PATH` | `data` / `data/pehi.sqlite` | stockage local |
| `PEHI_LANG` | — | langue de repli de la CLI et de l'API (`en`/`fr`) ; sinon le réglage de l'interface |

OpenCode Go exige l'en-tête `x-opencode-session` (sans lui : `400
MissingSessionID`) et facture les tokens de raisonnement. Le client envoie
`reasoning_effort: "none"` et rejoue sans ce levier si le serveur le refuse.

### Changer d'IA sans redémarrer

**Réglages → Intelligence** permet de choisir le fournisseur, le modèle et la
clé. Quatre fournisseurs : OpenCode Go, DeepSeek, **Compatible OpenAI** (URL
libre : OpenRouter, Groq, Ollama, LM Studio, vLLM…) et le mode hors-ligne.

- **Charger les modèles** interroge `GET /models` de l'endpoint et alimente le
  champ modèle (liste filtrable). Sur OpenCode Go, 36 modèles sont exposés.
- **Tester la connexion** valide la clé sans enregistrer.
- La configuration enregistrée est stockée dans `data/pehi.sqlite` (table
  `app_settings`), **jamais renvoyée par l'API** (seule une terminaison masquée
  est exposée), et prioritaire sur le `.env`. « Revenir au .env » l'efface.
- Elle est relue **au début de chaque analyse** : aucun redémarrage du serveur.
  La transcription et les clips ne dépendent pas de ce réglage.

Ne partage pas `data/pehi.sqlite` si tu y as enregistré une clé : elle y est
stockée en clair, comme dans un `.env` local.

## Architecture du code

```
src/pehi/
├─ api.py            FastAPI, streaming Range, service du build React
├─ cli.py            commandes Typer/Rich
├─ config.py         Settings (pydantic-settings) + contrats fournisseurs
├─ ai_config.py      configuration IA à chaud : base, .env, masquage, validation
├─ i18n.py           négociation de langue, messages EN/FR, langue stockée
├─ youtube.py        OAuth Google, upload résumable, publishAt
├─ tiktok.py         OAuth PKCE, init direct/inbox, upload, statut
├─ publications.py   réglages OAuth, jetons, ordonnanceur, exécution
├─ subtitle_editing.py  vue éditable des sous-titres (corrections par mot)
├─ db.py             schéma SQLite idempotent (WAL)
├─ repo.py           accès projets / segments / passages / clips / publications
├─ jobs.py           file de travaux atomique
├─ worker.py         exécution des jobs, états, reprise
├─ models.py         modèles Pydantic (segment, critères, passage)
├─ motion/
│  ├─ models.py      script motion, scènes, transitions, palette
│  ├─ plan.py        direction IA, normalisation, réparation
│  ├─ mock.py        script hors-ligne déterministe
│  ├─ templates.py   templates de scènes Skia (dont custom et marque)
│  ├─ custom.py      helpers de test/aperçu des scènes custom
│  ├─ custom_runner.py  exécution des scènes Python en sous-processus
│  ├─ assets.py      validation, stockage, métadonnées/crédits, noms uniques des médias
│  ├─ resources.py   fournisseurs web (Iconify/Openverse/Wikimedia/Flaticon), import URL, crédits
│  ├─ autoresources.py  l'IA choisit, télécharge et crédite seule les ressources web utiles
│  ├─ fonts.py       chargement Inter/Geist/JetBrains Mono
│  ├─ prompts.py     prompts motion intégrant le contexte de marque
│  ├─ transitions.py composition fx entre scènes
│  ├─ render.py      images Skia → ffmpeg, mix audio, poster, aperçu
│  └─ cinetic/       noyau Skia/HarfBuzz/OpenCV adapté de Cinetic (MIT)
├─ lyrics/
│  ├─ models.py      script lyrics, lignes, mots, validation
│  ├─ presets.py     7 styles visuels, formats, palettes
│  ├─ timeline.py    mots Whisper → lignes, retiming, séquences gardées + recalage
│  ├─ audio.py       audio de travail AAC, sondes de durée, waveform
│  └─ render.py      analyse tempo/spectre, moteur de rendu lyrics Skia → ffmpeg
├─ ai/
│  ├─ client.py      OpenAI-compatible : OpenCode Go, DeepSeek
│  └─ mock.py        analyse heuristique hors-ligne
└─ pipeline/
   ├─ ingest.py      ffprobe, yt-dlp, audio, poster
   ├─ transcribe.py  faster-whisper + cache
   ├─ prompts.py     prompts, schéma JSON, grille
   ├─ analyze.py     fenêtres, passes locales/globale
   ├─ select.py      ancrage mot/phrase, complétude, marges, déduplication
   ├─ reframe.py     détection visage, plan de crop
   ├─ subtitles.py   ASS mot par mot, accroche, watermark
   └─ render.py      graphe ffmpeg et rendu
web/src/             React 19 + TypeScript + Tailwind 4, dictionnaires EN/FR
```

Le worker peut tourner dans le processus de l'API (fil de fond) ou séparément
(`pehi work`). Remplacer SQLite par une vraie file (Redis/Celery) ne touche ni
les moteurs ni l'API : seule la table `jobs` change d'implémentation.

## Tests

```bash
uv run ruff check .
uv run pytest                 # suite complète, dont trois rendus MP4 réels
cd web && npm run build       # typecheck + build
make check                    # ruff + pytest + typecheck React
```

La CI exécute ruff, pytest, le typecheck/build React et l'image Docker à chaque
push et pull request (`.github/workflows/ci.yml`).

La suite couvre : localisation des citations, ancrage au mot et à la phrase,
débuts/fins coupés par Whisper, chute « Donc… », contexte avant/après, refus
d'une séquence trop longue, fusion des bornes, passe de complétude, top-up de la
passe globale, fenêtre d'analyse en échec non fatale, durée et marges,
déduplication, fenêtrage, parsing tolérant des réponses du modèle, contrat
OpenCode Go, ASS, placement des mots, import (sans déplacement du fichier),
cycle des jobs, pipeline worker complet (transcription simulée), échec de rendu
non fatal, API et streaming Range, cadrage (visage stable, détections
incohérentes, crop mobile sans virgule dans l'expression ffmpeg), trois rendus
verticaux vérifiés à ffprobe, publications YouTube / TikTok (URL OAuth, échange
et rafraîchissement de jetons, PKCE, upload résumable par blocs, erreurs de
quota, échéance `publishAt`, ordonnanceur local TikTok, polling de statut, échec
d'envoi non fatal pour le clip), corrections de sous-titres au mot, et
négociation de langue EN/FR avec parité des dictionnaires.

## Mesures sur cette machine (M1, 8 cœurs, 16 Go)

| Étape | Mesure |
|---|---|
| Whisper `small` int8, VAD, mots horodatés | 53 s d'audio en **11,1 s** (~4,8× temps réel) |
| Chargement du modèle déjà en cache | 1,5 s |
| Analyse DeepSeek (1 fenêtre + sélection + complétude) | ~15-20 s, 2 requêtes |
| Rendu 1080×1920 d'un clip de 28 s (veryfast, fond flou) | **11,7 s** |
| Poids du modèle Whisper sur disque | 464 Mo |

Extrapolation : un live de 4 h demande ~50 min de transcription sur ce Mac, plus
quelques minutes d'analyse et de rendu.

## Limites connues

- **Pas de diarisation** : `speaker_id` existe mais reste vide (pyannote
  demanderait un token Hugging Face et ~1 Go de modèles). Le recadrage suit le
  visage dominant, pas « qui parle ».
- **Trajectoire de recadrage linéaire** entre le début et la fin du clip, et
  seulement quand la détection est fiable. En dessous de 40 % d'images avec un
  visage cohérent, le rendu passe en fond flou. Un locuteur qui va et vient n'est
  pas suivi image par image.
- **Correction des sous-titres** : l'éditeur réécrit des lignes entières (l'API
  stocke la correction au niveau des mots) ; le recalage temporel d'un mot
  isolé n'est pas exposé dans l'interface.
- **Import par lien** : uniquement du contenu dont tu as les droits ; la source
  doit rester accessible pendant le traitement.
- **Vitesse** : Whisper `small` sur ce Mac M1 traite environ cinq fois le temps
  réel (mesuré : 53 s en 11 s). Un live de 4 h demande ~50 min de transcription.
- **Disque** : le modèle Whisper et les clips s'accumulent ; `pehi clean --all`
  nettoie les médias sans toucher à la base.
- **Séquences trop longues** : une histoire complète qui dépasse 95 s (90 s de
  cible + 5 s de tolérance) est écartée plutôt que coupée. Pour la garder,
  augmente `CLIP_MAX_S` ou découpe-la à la main dans l'éditeur.
- **TikTok programmé = serveur allumé** : TikTok n'a pas de `publishAt`. Une
  publication programmée est déclenchée par le worker à l'échéance ; si
  Pehi-Clip est arrêté à ce moment-là, l'envoi attend le prochain démarrage.
  Les applications TikTok non auditées sont limitées aux publications privées
  en mode direct (passer par le mode brouillon pour publier depuis l'app).
- **Quota YouTube** : ≈ 6 envois par jour avec le quota API par défaut, et une
  application OAuth en mode test perd son refresh token au bout de 7 jours.

## Dépannage

| Symptôme | Piste |
|---|---|
| `MissingSessionID` | `OPENCODE_API_KEY` absente ou mauvais fournisseur |
| `clé refusée (401/403)` | clé OpenCode Go invalide ou forfait inactif |
| `Insufficient Balance` | compte DeepSeek direct sans solde → repasser en `opencode-go` |
| Analyse vide | passe en `--mock` pour vérifier le reste du pipeline |
| Rendu très lent | `preset`/`crf` dans `.env`, ou clip trop long |
| Téléchargement Whisper bloqué | relance avec `HF_HUB_DISABLE_XET=1` (le CDN simple passe mieux que Xet sur certains réseaux) |
| `transcription échouée : metadata_errors` | PyAV 19 a retiré l'argument ; le projet épingle `av<17` |
| `espace disque insuffisant` | `uv run pehi clean --all` |
| YouTube : `redirect_uri_mismatch` | l'URI affichée dans Réglages doit être déclarée à l'identique dans Google Cloud Console |
| YouTube : `quotaExceeded` | quota API atteint (~6 envois/jour) — attendre le lendemain ou demander une augmentation |
| YouTube : `invalid_grant` au refresh | refresh token expiré (mode test, 7 jours) — reconnecter le compte |
| TikTok : `redirect_uri` refusée | l'URI doit être enregistrée dans le portail et souvent en HTTPS (`TIKTOK_REDIRECT_URI`) |
| TikTok : `scope` / `unauthorized` | ajouter Login Kit + Content Posting API et les scopes, puis reconnecter |
| TikTok : `spam_risk_too_many_posts` | limite de publications TikTok atteinte — attendre |
| TikTok : `privacy_level` refusé | application non auditée : publier en privé ou passer par le mode brouillon |

## Open source et contributions

Pehi-Clip est un **logiciel open source** distribué sous **licence MIT** — voir
[LICENSE](LICENSE). Concrètement, tu peux :

- l'utiliser sans limite, y compris pour des projets commerciaux ;
- le modifier et le redistribuer ;
- l'auto-héberger, sans dépendre d'un service tiers.

Seule condition : conserver l'avis de copyright et la permission dans les copies
ou parties substantielles du logiciel.

Les contributions sont bienvenues : bug, idée, amélioration du pipeline ou de
l'interface. Ouvre une issue pour en discuter, puis une pull request. Avant
d'envoyer :

```bash
make check   # ruff + pytest + typecheck React
```

Si tu publies une version modifiée, garde l'avis de copyright d'origine (et, par
courtoisie, un lien vers ce dépôt).
