"""Pipeline du Copilot (refonte v2, P6.6) : une étape = un module, testée seule.

question -> `entree` -> `semantique` (contexte Neo4j, LLM n° 1, validation) -> `decision` (PDP)
-> `compilation` -> `controle` (seconde barrière) -> audit « requête » -> anti-inférence
-> `execution` (paramètres liés, k-anonymat de sortie) -> `sortie` (graphique, synthèse).
Le LLM n'intervient qu'à l'étape `semantique` : il produit un JSON, jamais du SQL ni une décision.
L'orchestrateur est `sga.pep.copilote.copilote.Copilote`.
"""
