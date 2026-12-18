# ADR 0006 — Politique du PDP (RBAC, ABAC, MLS, SoD, UCON, k-anonymat)

**Statut :** accepté (Phase 3) — matrice et modèle validés par l'équipe.

## Contexte
La section 6 du cahier décrit les droits des 5 profils en prose. Cet ADR en fixe la forme exécutable.
Le PDP est déterministe et sans LLM (ADR 0002). Verdicts : *Accordé*, *Accordé avec Masquage*, *Refusé*.

## Décision

### Requête et décision
- Entrée : identité vérifiée (Phase 2), colonnes demandées, requête agrégée ou non, `cohort_size`
  (plus petite cohorte de clients du résultat), heure courante (avec fuseau).
- Sortie : verdict, traitement par colonne (`CLEAR`, `MASKED`, `HASHED`, `AGGREGATE_ONLY`, `DENIED`),
  violations par colonne et par requête (preuve pour le journal d'audit, Phase 4).
- **Fail-closed** : aucune colonne, colonne inconnue, `cohort_size` absent, habilitation manquante → refus.
- **Une colonne refusée refuse la requête** ; le détail par colonne (`denied_columns`) permet à
  l'optimiseur NSGA-II de l'écarter.

### Matrice RBAC (C clair, M masqué `***`, H haché, A agrégat seul, — refusé)
| Groupe de colonnes | Analyste_Marketing | Data_Scientist | Product_Owner | Data_Engineer | Auditeur_Interne |
|---|---|---|---|---|---|
| `radical` | M | H | — | — | — |
| Profil, segment, actif, CSM, date d'entrée (5) | C | C | A | — | — |
| `age`, `wilaya`, `code_agence` | C | C | — | — | — |
| Scores (attrition, appétence ×5) | C | C | A pour épargne, carte, PPI, PPO ; — pour attrition et appli | — | — |
| Équipement (8) | C | C | A pour `top_epargne`, `top_carte`, `pack` ; — pour les autres | — | — |
| Crédits (4 colonnes Haute) | A | C | A | — | — |
| Flux T1 (12) | A | C | — | — | — |

### MLS (Bell-LaPadula à compartiments)
- Rang de sensibilité : Faible = 1, Moyenne = 2, Haute = 3. Compartiments : Métier, Technique, Audit.
- Habilitations : Analyste (Métier, 2), Data_Scientist (Métier, 3), Product_Owner (Métier, 2),
  Data_Engineer (Technique, 3), Auditeur (Audit, 3). Les 39 colonnes sont du compartiment Métier.
- Accès autorisé si compartiment identique et rang d'habilitation ≥ rang effectif de la colonne.
- Masquage, pseudonymisation et agrégation **déclassent d'un niveau** (plancher 1) : c'est ce qui permet
  à l'Analyste (rang 2) de voir les crédits et flux en agrégat et le `radical` masqué.

### ABAC, SoD, UCON, k-anonymat
- ABAC : le compartiment Métier exige la direction « Pôle Commercial Retail & Marketing ».
- SoD : Data_Engineer et Auditeur_Interne n'accèdent jamais aux données clients (défense en profondeur :
  RBAC, MLS, ABAC et SoD refusent chacun indépendamment).
- UCON : `valid_until` dépassé → tout est refusé (borne incluse : accès valide jusqu'à `valid_until`).
  Réévalué à chaque requête.
- k-anonymat : `cohort_size ≥ k = 15` exigé pour **toute** requête sur des données clients, y compris
  les requêtes non agrégées du Data_Scientist (`radical` haché). Les colonnes « agrégat seul » exigent
  de plus `aggregated = true`. La détection d'attaques par différence relève de la Phase 7.

### Deux moteurs, une politique
- `decide` (Z3) rend la décision finale d'une requête utilisateur : les règles sont posées en logique
  (rôle symbolique, tables encodées en cascades de `If`) et résolues par le solveur.
- `decide_fast` (Python pur) sert l'optimiseur (Phase 5), qui évalue la politique des milliers de fois.
- Un test exhaustif impose que les deux produisent des `Decision` strictement identiques.
- `verify_invariants` prouve par Z3, sur toutes les entrées possibles : Data_Engineer et Auditeur jamais
  servis ; `radical` jamais en clair ; expiration et cohorte < k bloquent tout ; « agrégat seul » jamais
  hors agrégat ; Product_Owner toujours agrégé ; colonnes Haute et flux en clair réservés au Data_Scientist.
  Un test vérifie qu'une politique laxiste fait échouer ces preuves.

## Conséquences
- La politique est une donnée (`Policy`, `default_policy()`), versionnée (`policy_version` dans chaque décision).
- Le catalogue des colonnes (sensibilité, compartiment) est injectable : en Phase 4 il viendra de Neo4j.
- Couverture de branches de `sga.pdp` imposée à 100 % (`--cov-fail-under=100` dans les options pytest ;
  `--no-cov` pour un lancement partiel).
