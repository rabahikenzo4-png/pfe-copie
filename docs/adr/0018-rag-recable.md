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

## Mesure (P8.6, 2026-12-19)
`python -m sga.rag evaluer` : 30 questions (`rag/evaluation/questions.json`), embeddings `nomic-embed-text` (Ollama, CPU du portable), corpus de 40 documents (brouillon). 10 questions règlent le seuil (8 positives, 2 hors corpus), 20 le mesurent (16 positives, 4 hors corpus). Règle fixée avant la mesure : le seuil est le milieu des seuils optimaux du jeu de réglage.
Rapport complet : `reports/phase8_eval.json` (ignoré par Git).

| Recherche | rappel@4 | MRR | seuil réglé | positives répondues | hors corpus écartées |
|---|---|---|---|---|---|
| hybride (RRF) | 0,94 | 0,89 | 0,70 | 12 / 16 | 4 / 4 |
| plein texte seul | 0,94 | 0,87 | 0,70 | 12 / 16 | 4 / 4 |
| vecteurs seuls | 1,00 | 0,88 | 0,70 | 12 / 16 | 4 / 4 |

**Lecture, sans l'enjoliver :**
- Le classement est bon (le bon document est premier dans 19 des 24 questions positives, parmi les 4 premiers dans 23), mais **l'hybride n'apporte pas de gain mesurable** sur ce corpus : 40 documents d'un extrait chacun, une recherche par vecteurs seule fait aussi bien. L'hybride se justifie par la robustesse (mots rares, sigles : « HMAC »), pas par ces chiffres.
- **Le seuil généralise mal.** Les similarités de `nomic-embed-text` sont serrées : 0,61 à 0,81 pour le bon document, 0,58 à 0,68 pour le meilleur extrait d'une question hors corpus. Les deux plages se chevauchent. Le seuil réglé (0,70) écarte toutes les questions hors corpus mais perd 4 questions positives sur 16 à la mesure (exactitude 0,80). Un seuil plus bas répondrait à plus de questions positives et laisserait passer des extraits hors sujet (jamais des extraits non visibles : la visibilité ne dépend pas du seuil).
- Le jeu est petit (30 questions) et rédigé par l'assistant : les écarts de quelques points ne sont pas significatifs. À refaire avec le corpus validé par l'encadrante et des questions de vrais utilisateurs.
- Le seuil est la constante `SEUIL_DEFAUT` de `sga.rag.fusion` ; le fixer plus bas est un choix de produit (préférer répondre avec un extrait peu sûr, ou préférer le silence), à trancher avec l'encadrante.
