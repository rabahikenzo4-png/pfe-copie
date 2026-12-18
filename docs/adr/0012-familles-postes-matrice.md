# ADR 0012 — Familles, postes et matrice d'accès

**Statut :** proposé (2026-12-11), révisé le 2026-12-18 (refonte v2 : 5 familles).
**Référence :** `docs/RAPPORT_EXPERT_REFONTE_2.md`, parties 3 et 14 (questions 2 et 6).
**Remplace** les 5 profils des ADR 0005 et 0006.

## Contexte
Les 5 profils du cahier portent à la fois le modèle de droits, la direction et le niveau MLS (incohérence I1).
Le périmètre réel est le siège (département Retail et Marketing) plus la fonction de contrôle ; pas les agences.
La v1 prévoyait une sixième famille, ADM (RH et IAM), supprimée avec midPoint et le parcours RH (ADR 0019).

## Décision
- **5 familles** portent le RBAC : DIR (Direction et Pilotage), MKT (Marketing et Fidélisation), PRD (Produits et Digital),
  DAT (Études et Data), AUD (Conformité et Audit). Aucune famille « Réseau » ni « Administration ».
- Un compte occupe **un seul poste** ; le poste donne **une** famille et, pour PRD seulement, un `produit` (portée ABAC).
  Personne ne reçoit de droit directement.
- La **matrice famille × groupe de colonnes** (8 groupes, 6 modes : REFUSE, AGREGE, GENERALISE, PSEUDONYMISE, CLAIR,
  EXPORT_FINALISE) et la **liste fermée des postes** vivent dans `policy/matrice.yaml`, versionnée et validée par le DPO.
  Le catalogue des colonnes vit dans `policy/catalogue.yaml` (source de vérité unique, corrige I2 et I3).
  Formats figés : `policy/schemas/matrice.schema.json` et `catalogue.schema.json` (P0.3).
- Habilitations MLS dérivées de la famille : DIR 4, MKT 3, PRD 3, DAT 4, AUD 0.
- AUD ne voit aucune donnée client ; il consulte le journal, révoque les comptes, mène la revue des accès et choisit
  sur le front de Pareto.
- Séparation des tâches : structurelle (un compte, un poste) et dynamique sur les actions (S1 à S4, ADR 0013 et 0019).

## Points à faire valider (partie 14)
Regroupement en 5 familles ; droit du chef de produit à une liste nominative (le rapport suppose **non**) ;
« Engagement » indicateur ou montant.

## Conséquences
Les claims `role`, `mls` et `direction` disparaissent du jeton ; `famille`, `poste`, `produit`, `valid_until` les remplacent
(`docs/contrats/jeton.md`). Réécriture du PDP en phase P2.
