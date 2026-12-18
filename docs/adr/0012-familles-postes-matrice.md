# ADR 0012 — Familles, postes et matrice d'accès

**Statut :** proposé (2026-12-11, étape 0 de la refonte) — **à valider par l'encadrante avant l'étape 1**.
**Référence :** `docs/RAPPORT_EXPERT_REFONTE.md`, parties 3 et 14 (questions 1, 5).
**Remplace** les 5 profils des ADR 0005 et 0006.

## Contexte
Les 5 profils du cahier portent à la fois le modèle de droits, la direction et le niveau MLS (incohérence I1).
Le périmètre réel est le siège (département Retail et Marketing) plus les fonctions de contrôle et d'administration ; pas les agences.

## Décision
- **6 familles** portent le RBAC : DIR (Direction et Pilotage), MKT (Marketing et Fidélisation), PRD (Produits et Digital),
  DAT (Études et Data), AUD (Conformité et Audit), ADM (Administration). Aucune famille « Réseau ».
- Une personne occupe un **poste** ; le poste donne **une** famille et des attributs (`produit` pour PRD).
  Personne ne reçoit de droit directement.
- La **matrice famille × groupe de colonnes** (8 groupes, 6 modes : REFUSE, AGREGE, GENERALISE, PSEUDONYMISE, CLAIR,
  EXPORT_FINALISE) vit dans `policy/matrice.yaml`, versionnée et validée par le DPO. Le catalogue des colonnes vit dans
  `policy/catalogue.yaml` (source de vérité unique, corrige I2 et I3).
- Habilitations MLS dérivées de la famille : DIR 4, MKT 3, PRD 3, DAT 4, AUD 0, ADM 0.
- Séparation des tâches : AUD et ADM ne se cumulent avec aucune famille qui voit des données ; un gestionnaire RH ne modifie pas sa
  propre affectation. Appliquée dans midPoint **et** revérifiée dans le PDP.

## Points à faire valider (partie 14)
Regroupement en 6 familles ; droit du chef de produit à une liste nominative (le rapport suppose **non**) ; « Engagement » indicateur ou montant.

## Conséquences
Les claims `mls` et `direction` disparaissent du jeton ; `famille`, `poste`, `produit`, `valid_until` les remplacent. Réécriture du PDP à l'étape 2.
