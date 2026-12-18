# ADR 0015 — Couche sémantique Neo4j et compilateur SQL : le LLM n'écrit plus de SQL

**Statut :** proposé (2026-12-11, étape 0 de la refonte) — **à valider par l'encadrante avant l'étape 1**.
**Référence :** `docs/RAPPORT_EXPERT_REFONTE_2.md`, parties 6 et 7.
**Remplace** une partie de l'ADR 0009, **complète** l'ADR 0007.

## Décision
- Neo4j devient la **couche sémantique** (tables, colonnes, jointures `JOINT_AVEC`, indicateurs, dimensions, synonymes, `PEUT_VOIR`).
  Il est **généré** depuis `policy/catalogue.yaml`, `policy/matrice.yaml`, `semantic/modele.yaml` : jamais édité à la main.
  Il ne porte plus la révocation ni les bitsets (voir ADR 0016).
- Le LLM n° 1 produit une **requête sémantique JSON** (schéma contraint) à partir du sous-graphe **visible** pour la famille et le
  poste ; il ne voit jamais l'existence des colonnes interdites.
- Un **compilateur déterministe** écrit le SQL (jointures par plus court chemin, généralisation, `COUNT(DISTINCT id_client)`,
  `HAVING >= 15`). `sql_guard` reste en défense en profondeur (jointures déclarées seulement, pas de MIN/MAX sur AGREGE).
- Le LLM n° 2 (synthèse) reste facultatif et ne voit que le résultat déjà filtré.
- Neo4j indisponible → `503 semantique_indisponible` (échec fermé).
- `pipeline.ask` (~180 lignes) est découpé en étapes nommées : `entree`, `semantique`, `decision`, `compilation`, `controle`, `execution`, `sortie`.

## Conséquences
Suppression de la génération SQL et de sa relance (une étape LLM de moins, environ 40 % de latence en moins) ; la surface d'injection SQL
par le LLM disparaît. Le principe « le LLM ne décide jamais » (ADR 0002) est inchangé.
