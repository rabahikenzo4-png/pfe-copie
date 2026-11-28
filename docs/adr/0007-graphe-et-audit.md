# ADR 0007 — Graphe de connaissances Neo4j et journal d'audit chaîné

**Statut :** accepté (Phase 4)

## Journal d'audit (PostgreSQL, ajout seul)
- Table `audit_log(seq, ts, actor_sub, actor_role, event_type, payload, prev_hash, hash)`.
  `payload` est le JSON canonique (clés triées, sans espaces, UTF-8) stocké en texte : ce sont les octets
  exacts couverts par le hash. `ts` est un texte UTC au format fixe `YYYY-MM-DDTHH:MM:SS.uuuuuuZ`.
- `hash = sha256(champs)` avec, pour chaque champ (`prev_hash`, `seq`, `ts`, `actor_sub`, `actor_role`,
  `event_type`, `payload`), la concaténation `longueur_en_octets:valeur`. Le premier `prev_hash` est 64 zéros.
  La formule est implémentée à l'identique en SQL (`audit_hash`) et en Python (`sga.audit.chain`) ; un test
  d'intégration impose qu'elles donnent le même résultat.
- Écriture : uniquement par `audit_append(...)` (SECURITY DEFINER, verrou consultatif) qui calcule `seq`,
  `prev_hash`, `hash`. Le rôle `sga_audit_writer` n'a **aucun droit sur la table**, seulement `EXECUTE`
  sur cette fonction : il ne peut ni forger un hash, ni bifurquer la chaîne.
- Triggers : `UPDATE`, `DELETE`, `TRUNCATE` interdits pour tous ; toute insertion, même directe, doit
  prolonger la chaîne (`seq` contigu, `prev_hash` = dernier hash).
- Lecture : `sga_auditor` (lecture seule). `sga_data_engineer` n'a aucun droit (SoD : ne lit ni ne modifie
  le journal). `sga_app_reader` et `sga_loader` non plus.
- `python -m sga.audit verify [--dsn] [--expect-head HASH]` recalcule toute la chaîne et signale la première
  entrée altérée : `hash_mismatch`, `prev_hash_mismatch`, `seq_gap`. Un administrateur qui désactiverait les
  triggers est donc détecté. `--expect-head` (hash de tête conservé **hors de la base**, obtenu par
  `python -m sga.audit head`) détecte aussi la suppression des dernières entrées ou la réécriture complète.

## Passerelle de gouvernance (`sga.pep.gateway`)
1 décision PDP = 1 entrée d'audit (y compris les refus). Ordre : décision, **audit (obligatoire)**, historique
Neo4j (au mieux). Si l'écriture d'audit échoue, l'exception se propage : aucune décision n'est retournée
(fail-closed). Le PDP reste pur (aucune entrée-sortie).

## Graphe Neo4j
- Nœuds : `Role`, `Direction`, `Column`, `User`, `Query`. Relations : `BELONGS_TO`, `CAN_ACCESS {mode}`,
  `HAS_ROLE`, `MEMBER_OF`, `ISSUED`, `REQUESTED`.
- **Catalogue** : sensibilité, rang et compartiment des 39 colonnes (`load_catalog` → `ColumnMeta`, accepté
  par le PDP).
- **Projection de la politique** : les relations `CAN_ACCESS` sont régénérées depuis la politique du PDP
  (source de vérité : code validé et prouvé par Z3, ADR 0006) ; un test garantit l'identité.
- **Historique** : un nœud `Query` par décision, clé `audit_seq`. C'est une projection du journal d'audit :
  l'écriture est au mieux (échec journalisé) et `python -m sga.graph rebuild-history` la recrée, de façon
  idempotente, depuis le journal. La détection d'attaques par différence (Phase 7) devra tolérer ce délai.
- Amorçage idempotent (`MERGE`) : `python -m sga.graph seed` ; `infra/neo4j/seed/seed.cypher` est généré par
  le même code (`--write-cypher`).
- Neo4j Community n'a pas de contrôle d'accès fin : le graphe ne contient aucune donnée client.

## Hors périmètre (reporté)
- Route HTTP de consultation du journal pour l'Auditeur : Phase 9 (nécessite d'étendre le PDP à la
  ressource « journal d'audit »).
- Pas d'endpoint public de décision : `cohort_size` est calculé côté serveur (Phase 6), jamais fourni par le client.
