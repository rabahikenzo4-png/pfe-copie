# ADR 0010 — RAG sécurisé, graphiques et anti-inférence (Phase 7)

**Statut :** en cours (Phase 7). Cette version consigne la décision déjà appliquée dans le code
(`inference_ok`) ; le reste du plan validé (RAG, graphiques, détecteur) sera complété au fil de la phase.

## Décision 1 — `inference_ok` : obligatoire, jamais de valeur par défaut

Le PDP reçoit le verdict du détecteur d'attaques par différence sous forme d'un booléen
`DecisionRequest.inference_ok` (le calcul des ensembles de clients reste hors PDP, comme `cohort_size`).

- **Le champ n'a aucune valeur par défaut.** Une valeur par défaut à `True` aurait été fail-open : un
  appelant qui oublie le paramètre contournerait silencieusement l'anti-inférence. Désormais, l'omettre
  lève un `TypeError` à la construction.
- **Seuls `True` et `False` sont acceptés** (`TypeError` sinon) : `None`, `0`, `1`, `""` sont refusés
  plutôt que interprétés. `False` signifie « inférence détectée **ou** détecteur indisponible ».
- **Règle globale du PDP** : `inference_ok = False` ajoute la violation `inference` et refuse toutes les
  colonnes, comme `ucon` et `k_anonymity`. Implémentée dans le moteur Python et dans Z3 ; le test
  d'équivalence exhaustif couvre désormais `inference_ok` (360 contextes) et `verify_invariants` prouve
  `inference_bloque_tout` (9 invariants).
- **Audit** : `inference_ok` figure dans le champ `request` de chaque entrée `pdp_decision`.
- **Appelants** (tous explicites) :
  - le pipeline (`sga.pep.pipeline`) obtient la valeur de `_inference_ok(...)`, point d'insertion du
    détecteur ; la sonde de refus pour besoins non satisfaits utilise `True` (provisoire, comme la cohorte) ;
  - l'optimiseur utilise `True` : sonde optimiste, l'inférence dépendant du résultat réel (groupes exacts)
    que seul le serveur connaît ; la décision finale reste celle du PDP via la passerelle.
- **Garanties testées** (`tests/test_inference_explicit.py`) : omission → `TypeError` ; valeur non
  booléenne → `TypeError` ; un test AST impose que chaque `DecisionRequest(...)` de `src/` passe
  `inference_ok` ; le pipeline transmet toujours un booléen explicite au PDP et applique un verdict `False`
  (refus `pdp_denied`, aucune exécution). Le helper de test `req(...)` garde `inference_ok=True` par
  commodité : ce défaut n'existe que dans les tests.

### Limite actuelle
`CopilotPipeline._inference_ok` renvoie `True` tant que le détecteur (`sga.tools.inference`) n'est pas
écrit : **aucune attaque par différence n'est encore bloquée en production**. À remplacer avant la
validation de la Phase 7 ; le détecteur devra être fail-closed (Neo4j ou base d'inférence indisponible →
`False`, code de refus `inference_indisponible`).

## Reste à consigner (plan validé, voir `docs/HANDOFF.md` §2 et §3)
RAG filtré par MLS à trois niveaux (PDP, row-level security, contrôle Python), détecteur par bitsets
(`0 < |A Δ B| < k`, requêtes libérées seulement), graphiques déterministes bloqués sous k = 15, schéma
d'intention étendu (`tool`, `chart`), ainsi que les décisions de Phase 6 non encore écrites
(relance unique du LLM, précision stricte, substitutions signalées).
