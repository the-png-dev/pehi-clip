## Contexte

Le pipeline actuel fait bien deux choses : DeepSeek propose une **citation verbatim**, puis `select.py` retrouve cette citation dans la transcription et ajuste les bornes. Mais rien ne garantit que la citation couvre **toute la séquence** : le prompt demande « un passage fort », pas « le récit complet », et l'ancrage s'arrête au segment près.

J'ai reproduit le problème sur ton clip `c_393b67bd5f66` (projet « Négoce sans diplôme », 21,25–48,81 s) :

- il démarre au milieu de la phrase « Il y a vingt ans, j'ai monté **ma / première affaire avec 300 euros en poche** » ;
- il s'arrête juste avant la chute « **Donc si tu attends la permission de quelqu'un, tu vas attendre longtemps** » (48,86 s), pourtant collée à la phrase précédente.

Causes dans le code :

1. `prompts.py` ne demande jamais de couvrir le début et la fin de l'histoire.
2. `select.py` ne remonte/descend qu'à **2 segments maximum** et teste seulement le premier/dernier caractère d'un segment. Or Whisper coupe au milieu des phrases : le résultat s'arrête au milieu d'une phrase.
3. L'extension pour la **durée minimale** ajoute des segments sans vérifier qu'ils finissent une phrase (visible sur les passages « Le Real a payé… », « Arsenal… », « Mourinho… »).
4. `context_before` / `context_after`, demandés au modèle, ne sont **jamais utilisés** pour étendre le clip.
5. Si la citation complète dépasse la durée max, `select.py` **tronque la fin** silencieusement au lieu de refuser.
6. La passe globale ne voit que les 220 premiers caractères des citations et peut donc choisir une version tronquée ; elle peut aussi renvoyer trop peu d'identifiants sans être complétée.

## Objectif

- Ne jamais commencer ou finir au milieu d'une phrase.
- Faire couvrir par la citation toute la séquence (mise en situation → chute).
- Ne jamais tronquer une fin pour respecter la durée : si la séquence complète ne tient pas, on écarte le passage plutôt que de publier une histoire coupée.
- Mieux couvrir les blocs : une fenêtre en échec ne doit pas faire échouer toute l'analyse, et la passe globale ne doit pas perdre de candidats inutilement.

## Modifications prévues

### 1. `src/pehi/pipeline/prompts.py` — contrat de complétude

- Ajouter des règles explicites dans `SYSTEM` :
  - `quote` doit couvrir **la séquence entière**, du premier mot de la mise en situation au dernier mot de la conclusion/chute.
  - Pour une anecdote/un récit : commencer à « Il y a vingt ans… », « Un jour… », etc., et inclure la chute.
  - Ne jamais s'arrêter sur une phrase qui appelle une suite ; vérifier la ligne suivante de la transcription.
  - Si la séquence complète dépasse la durée max, choisir un autre passage complet plutôt que de la couper.
- `build_window_prompt()` reçoit `clip_max_s` et l'affiche comme budget.
- Renforcer `context_before` / `context_after` : phrases exactes, elles seront incluses dans le clip ; y mettre la mise en situation ou la conclusion si la citation ne peut pas les contenir.
- `build_global_prompt()` : envoyer le début **et la fin** de chaque citation (au lieu des 220 premiers caractères), ajouter le numéro de fenêtre, et interdire de retenir une version tronquée quand une version complète existe.

### 2. `src/pehi/pipeline/select.py` — ancrage au mot et à la phrase

Réécrire l'ajustement des bornes en s'appuyant sur les **mots horodatés déjà présents** (`Segment.words`), pas seulement sur les segments :

- Construire une timeline de tokens (mot, début, fin, segment) avec repli si `words` est vide.
- Retrouver la citation au niveau des tokens (exact puis flou, comme `locate_quote` aujourd'hui), en gardant `locate_quote()` compatible pour les tests.
- **Début** : remonter jusqu'au premier mot de la phrase/utterance (ponctuation terminale précédente ou silence), sans limite arbitraire de 2 segments.
- **Fin** : descendre jusqu'au mot qui termine la phrase, même si Whisper a coupé la phrase sur plusieurs segments.
- **Chute** : si la citation finit proprement mais que la phrase suivante commence par un marqueur de conclusion (`donc`, `voilà`, `bref`, `au final`, `en conclusion`, `c'est pour ça`…), l'inclure si elle est collée (< 1,2 s).
- **Contexte** : localiser `context_before` / `context_after` et étendre les bornes jusqu'à leurs phrases complètes, uniquement si elles sont adjacentes (< 5 s).
- **Durée minimale** : étendre par phrases complètes, jamais par segments arbitraires.
- **Durée maximale** : conserver la tolérance actuelle de `clip_max_s + 5` (celle de l'API et du rendu). Si la séquence complète dépasse ce plafond dur, renvoyer `None` avec un log explicite — plus de troncature silencieuse.
- **Marges** : `clip_margin_before_s` / `clip_margin_after_s` appliquées au mot, sans chevaucher le mot voisin.
- `dedupe()` : quand deux candidats sont doublons, fusionner les bornes (union) si le total reste sous le plafond dur, au lieu de garder seulement le meilleur score.

### 3. `src/pehi/pipeline/analyze.py` — passe de complétude et couverture

- Passer `clip_max_s` au prompt de fenêtre.
- **Passe de complétude** (une requête batchée, configurable) après l'ancrage :
  - pour chaque passage, fournir la citation + 2 phrases avant + 3 phrases après ;
  - demander `add_before` / `add_after` : phrases exactes manquantes, ou vides si le passage est complet ;
  - ancrer ces ajouts par recherche verbatim, étendre les bornes, et écarter le passage si la séquence complète dépasse le plafond dur ;
  - en cas d'échec IA, garder les passages actuels et logguer un avertissement.
- Nouveau réglage `ai_completeness_pass: bool = True` (`AI_COMPLETENESS_PASS`), désactivable pour économiser une requête.
- **Résilience** : une fenêtre en `AiError` ne fait plus échouer toute l'analyse ; on continue les autres, on loggue, et on ne relance l'erreur que si aucune fenêtre n'a produit de passage.
- **Couverture** : logguer les fenêtres sans candidat et les citations non ancrées ; si la passe globale renvoie moins d'identifiants que `max_moments`, compléter avec les meilleurs candidats restants (déjà dédupliqués) au lieu de perdre des passages.

### 4. Petits ajustements

- `config.py` : ajouter `ai_completeness_pass`, et une propriété `clip_hard_max_s` (`clip_max_s + 5`) pour centraliser la tolérance ; l'utiliser dans `select.py`, `api.py` et `render.py`.
- `.env.example` : documenter `AI_COMPLETENESS_PASS=true`.
- `README.md` : mettre à jour les sections « Compréhension », « Sélection », la table de configuration et les limites (séquence trop longue = écartée, pas coupée).

### 5. Tests

Adapter `tests/test_select.py` (le test `standalone=False` doit maintenant vérifier l'usage de `context_before`, plus l'extension arbitraire d'un segment) et ajouter :

- démarrage au début d'une phrase dont Whisper a coupé le premier mot sur le segment précédent ;
- fin de phrase sur plusieurs segments, y compris quand la durée minimale force l'extension ;
- inclusion de la chute « Donc… » après une phrase complète ;
- refus d'une séquence complète trop longue au lieu de la troncature ;
- fusion des bornes dans `dedupe()` ;
- prompt de fenêtre contenant le contrat de complétude et la durée max ;
- application des ajouts `add_before` / `add_after` de la passe de complétude, avec rejet si l'ajout n'est pas verbatim ou dépasse le plafond ;
- top-up de la passe globale et fenêtre en échec non fatale (avec un faux client IA).

## Vérification

```bash
uv run pytest
uv run ruff check .
make check        # ruff + pytest + typecheck/build React
```

Puis vérification ciblée sur les données existantes : rejouer `resolve_candidate` avec la citation et le `context_before` du moment « La peur n'est pas une raison d'immobilisme » et vérifier que le nouveau clip démarre sur « Un jour… » (et non « première affaire… »), se termine sur une phrase complète, et inclut « Donc si tu attends… » si la passe de complétude est active.

Les clips déjà rendus ne sont pas modifiés automatiquement : il faudra relancer l'analyse du projet (`POST /api/projects/{id}/analyze`) pour appliquer le nouveau découpage, puis relancer les rendus.