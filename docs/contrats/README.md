# Contrats figés de la refonte v2 (phase P0.3)

Ces six contrats permettent aux phases P1 à P9 d'avancer en parallèle sans se bloquer
(`docs/PLAN_REFONTE_V2.md`, partie 4). Ils sont validés automatiquement par
`backend/tests/test_contrats.py`.

| Contrat | Fichier | Exemple | Utilisé par |
|---|---|---|---|
| Catalogue des données | `policy/schemas/catalogue.schema.json` | `policy/exemples/catalogue.exemple.yaml` | P1, P2, P6, P7 |
| Matrice d'accès et postes | `policy/schemas/matrice.schema.json` | `policy/exemples/matrice.exemple.yaml` | P2, P3, P6, P7 |
| Comptes | `policy/schemas/utilisateurs.schema.json` | `policy/exemples/utilisateurs.exemple.yaml` | P3 |
| Jeton et session | `docs/contrats/jeton.md` | — | P3, P9 |
| Requête sémantique (sortie du LLM) | `semantic/requete.schema.json` | `semantic/exemples/requetes.exemple.json` | P5, P6 |
| Routes de l'API | `docs/contrats/api.md` | — | P3, P6, P9 |
| Corpus de l'optimiseur (ajouté en P7.1) | `policy/schemas/corpus.schema.json` | `policy/exemples/corpus.exemple.yaml` (et le vrai `policy/corpus_optimiseur.yaml`) | P7 |
| Front de Pareto (ajouté en P7.1) | `docs/contrats/front.schema.json` | `docs/contrats/front.exemple.json` | P7, P9 (page AUD) |
| Document du RAG (ajouté en P8.1) | `rag/document.schema.json` (en-tête YAML) | `rag/exemples/document.exemple.md` (et les vrais `rag/corpus/*.md`) | P8, P9 |
| Modèle sémantique (ajouté en P6.1) | `semantic/modele.schema.json` | `semantic/exemples/modele.exemple.yaml` (et le vrai `semantic/modele.yaml`) | P6, P7 |

**Évolution du contrat du catalogue (P1).** Deux champs optionnels ont été ajoutés à une colonne de flux :
`mois` (1 à 12) et `mesure` (`debit_montant`, `debit_freq`, `credit_montant`, `credit_freq`), pour que la vue
matérialisée soit générée sans nom de colonne en dur. Aucune phase existante n'est affectée.

**Évolution du contrat de la matrice (P2).** Un champ optionnel `plafond_export` (nombre maximal de lignes d'un
export, 5000 par défaut) a été ajouté. Aucune phase existante n'est affectée.

**Règle.** Modifier un contrat après P0 impose de :
1. mettre à jour le schéma, l'exemple et ce tableau dans le même commit ;
2. faire passer `test_contrats.py` ;
3. prévenir les phases listées dans la colonne « Utilisé par ».
