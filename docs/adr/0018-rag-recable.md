# ADR 0018 — RAG recâblé : corpus, étiquetage par famille, recherche hybride, seuil

**Statut :** proposé (2026-12-11, étape 0 de la refonte) — **à valider par l'encadrante avant l'étape 1**.
**Référence :** `docs/RAPPORT_EXPERT_REFONTE_2.md`, partie 9.
**Remplace** la décision 3 de l'ADR 0010.

## Décision
- Trois usages : enrichir le prompt du LLM n° 1 (le graphe donne la structure, le RAG le sens), répondre aux questions documentaires,
  expliquer les refus.
- Corpus synthétique de 30 à 40 documents ; chaque document porte `familles` autorisées et `rang` (1 à 4).
  RLS sur `familles && current_setting('sga.famille')` et `rang <= habilitation`. Contrôle à trois niveaux (PDP, RLS, `ensure_visible`)
  et phrases-témoins `CANARY-…` conservés.
- Recherche hybride (`tsvector` français + pgvector, fusion RRF), **seuil de similarité** (sinon « aucun document pertinent »).
- Évaluation : 30 questions, rappel@4 et MRR ; questions documentaires ajoutées au benchmark. Ré-ingestion par somme de contrôle.
