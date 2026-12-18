# ADR 0008 — Optimiseur NSGA-II : sous-ensemble minimal de colonnes

**Statut :** accepté (Phase 5)

## Contexte
Le cahier demande un vecteur binaire de 39 variables optimisé par NSGA-II (`pymoo`) entre utilité métier
et moindre privilège, avec, sur 20 questions annotées, une sélection minimale exacte, sans colonne refusée
par le PDP, en moins de 2 secondes. Il ne définit ni « utilité », ni « exacte », ni les questions.

## Décision

### Modèle
- Une question est décrite par des **besoins** : chacun a une importance et des **colonnes de substitution**
  avec une qualité de couverture dans ]0, 1] (ex. « activité » : `top_client_actif` 1,0 ou `top_csm` 0,6).
  Le texte → besoins relève du LLM (Phase 6) ; ici les besoins sont fournis (ce que le LLM devra extraire).
- **Utilité** d'une sélection = somme, sur les besoins, de `importance × meilleure qualité` parmi les colonnes
  choisies (maximum, pas somme : une colonne de plus pour un besoin déjà couvert n'apporte rien).
- **Exposition** = somme de poids `{1, 2, 4}` selon le rang de sensibilité **effectif** de la colonne pour le
  rôle (Faible, Moyenne, Haute). Masquage, hachage et agrégation déclassent d'un niveau (plancher 1), comme
  dans le PDP (ADR 0006).
- Contexte `aggregated` et `cohort_size` : fournis par l'appelant serveur, jamais décidés par l'optimiseur.

### Algorithme
1. **Sonde PDP** (`decide_fast` sur les colonnes candidates). Les décisions par colonne sont indépendantes
   (vérifié par un test sur sous-ensembles aléatoires). Une violation de niveau requête (UCON, k-anonymat)
   donne un résultat vide, sans optimisation.
2. Les colonnes non candidates ou refusées sont fixées à 0 ; le problème reste un vecteur de 39 variables.
3. **NSGA-II** minimise `(−utilité, exposition)` avec la contrainte « zéro colonne refusée ». Échantillonnage
   sur les colonnes autorisées (avec les deux extrêmes du front : sélection vide et toutes colonnes autorisées),
   croisement à deux points, mutation par inversion de bits, réparation qui remet à 0 les colonnes interdites,
   `seed=42`. La population est bornée par la taille de l'espace de recherche (`2^n / 4`) pour éviter que
   l'élimination des doublons ne s'épuise sur de petits espaces.
4. **Sélection sur le front** (ordre lexicographique) : utilité maximale, puis exposition minimale, puis moins de
   colonnes, puis ordre canonique des 39 variables.
5. **Garde-fou** : la sélection retenue est revérifiée par `decide_fast` (jamais de verdict « Refusé »).

### Limites et responsabilités
- L'optimiseur **propose** ; la décision finale reste celle du PDP (Z3) dans la passerelle de gouvernance.
- Un besoin sans colonne autorisée est « non satisfait » (`unmet_needs`) ; la sélection peut être vide
  (Data_Engineer, Auditeur_Interne, cohorte < k, accès expiré) : c'est un résultat normal, pas une erreur.
- Aucun import LLM dans `sga.optimizer` (contrat `lint-imports` et test AST, comme pour `sga.pdp`).

## Vérification
- 20 questions annotées (`tests/optimizer/questions.py`) couvrant les 5 profils, avec substitutions, colonnes
  refusées, besoins impossibles, cohorte trop petite.
- Chaque sélection doit égaler **l'annotation et l'optimum d'un oracle d'énumération exhaustive**, recalculé
  sans réutiliser le code de l'optimiseur. Robustesse sur plusieurs graines ; déterminisme à graine fixe.
- Aucune colonne refusée, vérifié avec `decide_fast` et avec Z3 ; temps < 2 s par question (optimiseur avec
  `decide_fast` ; la vérification finale Z3 est mesurée à part). Le premier appel charge pymoo/scipy
  (coût d'import, hors mesure).
