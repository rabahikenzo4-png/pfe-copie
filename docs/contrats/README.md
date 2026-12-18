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

**Règle.** Modifier un contrat après P0 impose de :
1. mettre à jour le schéma, l'exemple et ce tableau dans le même commit ;
2. faire passer `test_contrats.py` ;
3. prévenir les phases listées dans la colonne « Utilisé par ».
