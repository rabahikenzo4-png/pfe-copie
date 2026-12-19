"""Optimiseur NSGA-II de la matrice d'accès (refonte v2, P7, ADR 0017).

Hors ligne : il propose des matrices candidates, le PDP et Z3 tranchent, le DPO choisit. Aucun
import LLM ici (contrat import-linter). Il ne lit que le catalogue, la matrice, `modele.yaml` et
le corpus.
"""
