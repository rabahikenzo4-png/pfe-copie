# Contrat : routes principales de l'API

> Figé en phase P0.3 pour permettre au frontend (P9) d'avancer sur des maquettes pendant que le
> backend se construit. La documentation OpenAPI générée par FastAPI (`/docs`) fera foi dès que les
> routes existent ; toute divergence avec ce fichier est un défaut à corriger d'un côté ou de l'autre.

## 1. Conventions

- JSON en UTF-8, noms de champs en `snake_case` français.
- Authentification : cookie `sga_acces` ou en-tête `Authorization: Bearer` (voir `jeton.md`).
- Erreurs : statut HTTP plus un corps uniforme, sans jamais de détail interne (pile, SQL, valeur secrète) :

  ```json
  {"erreur": "code_court", "detail": "Phrase lisible par l'utilisateur."}
  ```

- `422 requete_invalide` : le `detail` nomme les champs fautifs, **jamais leur valeur** (un mot de passe mal formé
  ne doit pas revenir dans la réponse).
- Un refus du PDP renvoie `{"erreur": "acces_refuse", "detail": "...", "motif": ["famille" | "ucon" | "sod_violation"]}`.
- Codes transverses : `401` (authentification), `403 acces_refuse` (décision du PDP, avec `motif`),
  `422 requete_invalide`, `429 trop_de_requetes`, `503 <composant>_indisponible`.
- Toute route qui lit ou exporte des données écrit dans le journal d'audit chaîné.

## 2. Authentification (P3)

| Méthode et route | Corps | Réponse | Remarques |
|---|---|---|---|
| `POST /auth/connexion` | `{"login", "mot_de_passe"}` | `204` et cookies | Même `401 identifiants_invalides` pour un login inconnu, un mauvais mot de passe, un compte verrouillé, désactivé ou expiré (la raison réelle n'est que dans le journal d'audit). Login insensible à la casse. `429` au-delà de 10 tentatives par minute et par adresse |
| `POST /auth/rafraichir` | — (cookie `sga_session`) | `204` et nouveaux cookies | Refusé si le compte est révoqué ou inactif |
| `POST /auth/deconnexion` | — | `204` | Supprime la session et inscrit une révocation |
| `GET /.well-known/jwks.json` | — | JWKS | Public |
| `GET /auth/demo/profils` | — | `[{"sub", "nom", "prenom", "famille", "poste", "produit"}]` | **Seulement si `SGA_ENV=dev`**, sinon la route n'existe pas (`404`) |
| `POST /auth/demo/session` | `{"sub"}` | `204` et cookies | Idem, et journalisé |

## 3. Socle commun (toutes les familles)

| Méthode et route | Réponse |
|---|---|
| `GET /health` | `{"status": "ok"}` |
| `GET /moi` | `{"sub", "login", "nom", "prenom", "famille", "poste", "produit", "valid_until"}` |
| `GET /mes-acces` | `{"famille", "famille_libelle", "poste_libelle", "produit", "habilitation", "finalites", "k", "valid_until", "groupes": [{"groupe", "libelle", "sensibilite", "mode", "export", "portee", "explication", "colonnes"}], "indicateurs": [{"nom", "libelle", "produits"}], "dimensions": [{"nom", "libelle"}]}` |
| `GET /etat-llm` *(phase P5)* | `{"mode": "mock" \| "local" \| "remote", "disponible": bool}` |
| `GET /mes-questions` | `{"questions": [{"audit_seq", "date", "question", "statut", "motif"}]}` : les 50 dernières questions de l'utilisateur, relues dans l'audit (`SGA_AUDITOR_DSN`, sinon `503 historique_indisponible`). Pas de favoris |
| `POST /requete` | Corps : une requête sémantique (`semantic/requete.schema.json`). Même réponse et même chaîne que `/ask`, sans LLM, audit marqué `origine = requete`. 60 par minute et par utilisateur |

## 4. Copilot (P6)

`POST /ask`

Limites (P4) : `429 trop_de_requetes` (en-tête `Retry-After`) au-delà de 10 questions par minute et par utilisateur ;
`503 file_saturee` quand la file d'attente devant le LLM est pleine ou que l'attente dépasse 30 s ;
`503 llm_indisponible` quand le moteur de langage ne répond pas (station éteinte : moins de 6 s).

```json
{"question": "Taux de détention de l'épargne par wilaya", "finalite": "pilotage", "page": "dir/carte"}
```

- `finalite` est **déclarée par l'utilisateur**, jamais déduite par le LLM. Elle est obligatoire pour un
  export et doit figurer dans les finalités de sa famille (`policy/matrice.yaml`).
- `page` (facultatif) donne le contexte de la page en cours au Copilot.

Réponse `200` :

```json
{
  "statut": "ok",
  "outil": "donnees",
  "requete_semantique": {"outil": "donnees", "indicateurs": [{"nom": "taux_detention", "produit": "epargne"}], "dimensions": ["wilaya"]},
  "colonnes": ["wilaya", "taux_detention"],
  "lignes": [["Oran", 0.42], ["Alger", 0.39]],
  "groupes_masques": 3,
  "graphique": {"type": "barres", "option_echarts": {}},
  "synthese": "Le taux de détention de l'épargne est le plus élevé à Oran (42 %).",
  "equivalences": [],
  "mode_llm": "remote",
  "audit_seq": 1842
}
```

`statut` vaut `ok`, `refus` ou `erreur`. Un refus porte `motif` (`rbac`, `abac`, `mls`, `ucon`, `sod`, `k_anonymat`,
`inference`, `finalite`, `hors_perimetre`), `explication`, `mode_llm` et `audit_seq` :
`{"statut": "refus", "motif": "mls", "explication": "…", "mode_llm": "mock", "audit_seq": 31}`. Une `erreur` (SQL non compilable,
non conforme au contrôle, ou lecture impossible) n'a pas de `motif` et ne donne aucun détail interne : le code précis n'est que dans
l'audit (`copilote_refus`, champ `code`). `k_anonymat` couvre aussi un groupe du résultat sous le seuil (rien n'est rendu).
`audit_seq` est celui de l'entrée « requête » du journal. Les codes `503 llm_indisponible` et
`503 semantique_indisponible` signalent un composant arrêté.

**Réponse documentaire (P8.4).** Quand le LLM classe la question comme documentaire, `/ask` ne lit aucune donnée : il cite jusqu'à 4 extraits du corpus visibles du profil (famille, habilitation et produit du jeton, jamais de la question), sans second LLM.
`{"statut": "ok", "outil": "document", "extraits": [{"document", "titre", "categorie", "texte", "similarite"}], "synthese", "mode_llm", "audit_seq"}`.
Sans document pertinent (sous le seuil de similarité), `extraits` est vide et `synthese` le dit : ce n'est pas un refus. L'audit (`copilote_document`) garde les identifiants des extraits, jamais leur texte. Un résultat inutilisable (extrait non visible, autre modèle d'embedding) donne `statut = erreur` et un `copilote_refus` (`document:fuite` ou `document:modele`). `503 documents_indisponible` : base documentaire arrêtée.
**Explication d'un refus (P8.5).** Un refus dont le motif a un document de politique (`rbac`, `abac`, `mls`, `ucon`, `k_anonymat`, `finalite`, `inference`) porte `"reference": {"document", "titre", "texte"}`, choisi par table (jamais par recherche) et seulement s'il est visible du profil ; `sod`, `hors_perimetre` et les `erreur` n'en ont pas. L'audit ne garde que l'identifiant. Les définitions du dictionnaire des indicateurs visibles sont aussi injectées dans le prompt du LLM n° 1 (contrat de sortie inchangé).

Profil sans donnée ouverte (AUD) : le LLM n'est pas appelé, la question va directement à la recherche documentaire (audit : `requete.route = contexte_vide`). Sans document pertinent, ou sans recherche documentaire configurée, le refus `rbac` / `contexte_vide` d'origine s'applique.

## 5. Marketing (P9.5)

| Méthode et route | Rôle |
|---|---|
| `GET /mkt/campagnes` | Campagnes et leurs exports (critères, effectif, demandeur, validateur) |
| `POST /mkt/campagnes` | Créer une campagne : `{"nom"}` (3 à 80 caractères), `201` |
| `POST /mkt/exports` | `{"id_campagne", "requete_semantique": {"outil": "donnees", "filtres": [...]}}` ; `{"statut": "ok", "id_export", "nb_lignes", "audit_seq"}`, ou un refus au format du Copilot (`k_anonymat`, `plafond`, `inference`…) |
| `POST /mkt/exports/{id}/valider` | Validation par un **autre** membre MKT (SoD S2, sinon `403 sod_violation`) ; `409 deja_valide` |
| `GET /mkt/exports/{id}/fichier` | CSV (`;`, UTF-8), par **l'auteur** seulement, après validation (`409 non_valide`) |

Critères permis : `wilaya`, `tranche_age`, `score_attrition`, `score_appetence_*` (au moins un). Le fichier porte le
radical, la tranche d'âge, la wilaya et les scores qui ont servi de critère. Entre 15 et 5 000 clients. La liste
n'est jamais stockée : elle est relue à chaque téléchargement, droits revérifiés et téléchargement journalisé.
L'aperçu passe par la chaîne du Copilot (k-anonymat, anti-recoupement). `503 campagnes_indisponibles` sans `SGA_MKT_DSN`.

## 6. Conformité et Audit (P3, P4, P7 et P9)

| Méthode et route | Rôle |
|---|---|
| `GET /aud/journal` | Journal filtrable (`sub`, `type`, `verdict`, dates), paginé |
| `GET /aud/journal/verification` | Vérification de la chaîne de hachage |
| `GET /aud/refus` | Refus agrégés par motif |
| `GET /aud/alertes-inference` | Alertes d'attaque par différence |
| `GET /aud/exports` | Exports de ciblage à contrôler (critères et validations, aucune ligne client) |
| `GET /aud/comptes` | Comptes : poste, famille, statut, dernière connexion, échéance |
| `POST /aud/comptes/{sub}/revocation` | `{"motif"}` (3 à 200 caractères) ; refusé sur son propre compte (SoD S1) ; invalide les jetons, ferme les sessions **et bloque le compte** ; réponse `{"sub", "revoque_le"}` |
| `GET /aud/revues/{campagne}` | État de la revue des accès ; `campagne` au format `AAAA-T1` à `AAAA-T4` |
| `POST /aud/revues/{campagne}/{sub}` | `{"decision": "confirme" \| "a_revoquer", "commentaire"}` ; refusé sur soi-même |
| `GET /aud/optimiseur/front` | Front de Pareto de la dernière exécution |
| `POST /aud/optimiseur/choix` | Choix d'une matrice : produit une proposition de `matrice.yaml` (fusion par une autre personne, SoD S3) |

**Réalisé en P9.3** (`sga.pep.conformite`) ; chaque consultation est inscrite au journal (`audit_consultation`) **avant** la lecture, `503` sinon. `/aud/exports` est réalisé avec P9.5 ; `/aud/optimiseur/choix` ne l'est pas.

- `GET /aud/journal?sub&type&verdict&du&au&page` : `{"total", "page", "taille": 50, "types": [...], "entrees": [{"seq", "date", "sub", "famille", "type", "verdict", "detail"}]}`, plus récentes d'abord ; `verdict` : `ok`, `refus`, `erreur`, `echec`, `alerte` ; `du`, `au` : `AAAA-MM-JJ` (UTC, inclus).
- `GET /aud/journal/verification` : `{"ok", "entrees", "tete", "erreur", "seq_rompue"}`.
- `GET /aud/refus` : `{"motifs": [{"motif", "statut", "total"}]}`.
- `GET /aud/alertes-inference` : `{"alertes": [{"seq", "date", "sub", "famille", "ecart", "requete_seq", "question", "avec_seq", "avec_question"}]}`.
- `GET /aud/optimiseur/front` : contenu de `reports/phase7_front.json` (`front.schema.json`), `404 front_absent` sinon.

Toutes ces routes exigent `famille = AUD` ; aucune ne renvoie de donnée client.
